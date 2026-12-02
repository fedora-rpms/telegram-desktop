#!/usr/bin/env python3
"""Fetch the pinned sources during rpmbuild %prep in a networked Copr chroot."""

import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import tarfile
import tempfile


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def download(source, cache):
    """A cached file is usable only when its pinned checksum matches."""
    target = cache / source["filename"]
    if target.is_file() and sha256(target) == source["sha256"]:
        print(f"Verified cached source: {source['name']}", flush=True)
        return target
    temporary = target.with_name(target.name + ".part")
    try:
        subprocess.run(
            [
                "curl", "--fail", "--location", "--silent", "--show-error",
                "--proto", "=https", "--proto-redir", "=https",
                "--retry", "5", "--retry-delay", "2", "--retry-connrefused",
                "--connect-timeout", "30", "--max-time", "600",
                "--output", str(temporary), source["url"],
            ],
            check=True,
        )
        actual = sha256(temporary)
        if actual != source["sha256"]:
            raise RuntimeError(
                f"SHA-256 mismatch for {source['name']}: "
                f"expected {source['sha256']}, got {actual}"
            )
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    print(f"Downloaded and verified: {source['name']}", flush=True)
    return target


def extract(source, archive, builddir, cache):
    """Unpack a known archive root, preserving Cargo-owned dotfiles."""
    target = builddir / source["directory"]
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise RuntimeError(f"Refusing to overwrite a nonempty source tree: {target}")
    prefix = PurePosixPath(source["archive_prefix"])
    with tempfile.TemporaryDirectory(prefix="extract-", dir=cache) as directory:
        staging = Path(directory)
        with tarfile.open(archive, "r:gz") as stream:
            members = stream.getmembers()
            for member in members:
                name = PurePosixPath(member.name)
                if not name.is_relative_to(prefix) or ".." in name.parts:
                    raise RuntimeError(f"Unexpected archive path: {member.name}")
            # data_filter checks links and rejects devices and escaping paths.
            stream.extractall(staging, members=members, filter="data")
        extracted = staging / prefix
        if not extracted.is_dir():
            raise RuntimeError(f"Missing archive root: {prefix}")
        # Keep the directory created by %setup: it is the prep shell's cwd.
        target.mkdir(parents=True, exist_ok=True)
        for child in extracted.iterdir():
            child.replace(target / child.name)


def verify_vendor(rustroot):
    count = 0
    manifests = sorted((rustroot / "vendor").glob("*/.cargo-checksum.json"))
    if not manifests:
        raise RuntimeError("Cargo did not produce any vendored dependencies")
    for manifest in manifests:
        for filename, expected in json.loads(manifest.read_text())["files"].items():
            path = manifest.parent / filename
            if not path.is_file() or sha256(path) != expected:
                raise RuntimeError(f"Cargo source integrity check failed: {path}")
            count += 1
    print(f"Cargo source integrity: {len(manifests)} crates, {count} files", flush=True)


def collect_licenses(rustroot, mainroot):
    destination = mainroot / "licenses-rust"
    components = [rustroot / "tlottie", rustroot / "wallet-engine"]
    components.extend(sorted((rustroot / "vendor").iterdir()))
    for component in components:
        for source in component.iterdir():
            if source.name.upper().startswith(("LICENSE", "COPYING", "NOTICE")):
                target = destination / component.name / source.name
                target.parent.mkdir(parents=True, exist_ok=True)
                if source.is_dir():
                    shutil.copytree(source, target, dirs_exist_ok=True)
                else:
                    shutil.copy2(source, target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--builddir", required=True, type=Path)
    parser.add_argument("--lockfile", required=True, type=Path)
    parser.add_argument("--bindgen-lockfile", required=True, type=Path)
    parser.add_argument("--cargo-manifest", required=True, type=Path)
    parser.add_argument("--version", required=True)
    args = parser.parse_args()

    manifest = json.loads(args.manifest.read_text())
    if manifest["version"] != args.version:
        raise RuntimeError("SPEC version and source manifest version differ")
    builddir = args.builddir.resolve()
    builddir.mkdir(parents=True, exist_ok=True)
    cache = builddir / "download-cache"
    cache.mkdir(exist_ok=True)
    sources = [*manifest["archives"], manifest["wallet_patch"]]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda source: download(source, cache), sources))
    # The manifest orders parent trees before their submodule trees.
    for source in manifest["archives"]:
        extract(source, cache / source["filename"], builddir, cache)

    rustroot = builddir / f"tdesktop-rust-{args.version}"
    mainroot = builddir / f"tdesktop-{args.version}-full"
    patch = cache / manifest["wallet_patch"]["filename"]
    subprocess.run(
        ["patch", "--batch", "--fuzz=0", "--no-backup-if-mismatch",
         "-d", str(rustroot / "wallet-engine"), "-p1", "-i", str(patch)],
        check=True,
    )
    umbrella = rustroot / "tdesktop_rust"
    (umbrella / "src").mkdir(parents=True)
    shutil.copy2(args.cargo_manifest, umbrella / "Cargo.toml")
    (umbrella / "src/lib.rs").write_text("pub use ::tlottie;\npub use ::wallet_engine;\n")
    lockfiles = [
        (args.lockfile, umbrella / "Cargo.lock"),
        (args.bindgen_lockfile, rustroot / "wallet-engine/bindgen/cpp/Cargo.lock"),
    ]
    for source, destination in lockfiles:
        shutil.copy2(source, destination)

    environment = os.environ.copy()
    environment.update({
        "CARGO_HOME": str(builddir / "cargo-home"),
        "CARGO_NET_OFFLINE": "false",
        "CARGO_NET_RETRY": "5",
        "CARGO_HTTP_TIMEOUT": "180",
        "CARGO_REGISTRIES_CRATES_IO_PROTOCOL": "sparse",
    })
    subprocess.run(
        ["cargo", "vendor", "--locked", "--versioned-dirs",
         "--manifest-path", "tdesktop_rust/Cargo.toml",
         "--sync", "wallet-engine/bindgen/cpp/bindgen/Cargo.toml", "vendor"],
        cwd=rustroot, env=environment, check=True, stdout=subprocess.DEVNULL,
    )
    for source, destination in lockfiles:
        if source.read_bytes() != destination.read_bytes():
            raise RuntimeError(f"Cargo changed a pinned lockfile: {destination}")
    (rustroot / ".cargo").mkdir(exist_ok=True)
    (rustroot / ".cargo/config.toml").write_text(
        '[source.crates-io]\nreplace-with = "vendored-sources"\n\n'
        '[source.vendored-sources]\ndirectory = "vendor"\n\n'
        '[net]\noffline = true\n'
    )
    environment["CARGO_NET_OFFLINE"] = "true"
    for cargo_manifest in ["tdesktop_rust/Cargo.toml", "wallet-engine/bindgen/cpp/bindgen/Cargo.toml"]:
        subprocess.run(
            ["cargo", "metadata", "--locked", "--offline", "--no-deps",
             "--format-version", "1", "--manifest-path", cargo_manifest],
            cwd=rustroot, env=environment, check=True, stdout=subprocess.DEVNULL,
        )
    verify_vendor(rustroot)
    collect_licenses(rustroot, mainroot)
    print(f"Prepared Telegram {args.version} and all bundled build dependencies", flush=True)


if __name__ == "__main__":
    main()
