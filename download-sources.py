#!/usr/bin/env python3
"""Prepare verified, offline build inputs for the Telegram Desktop SRPM."""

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


PACKAGING_ROOT = Path(__file__).resolve().parent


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
    excluded = [prefix / path for path in source.get("exclude", [])]
    with tempfile.TemporaryDirectory(prefix="extract-", dir=cache) as directory:
        staging = Path(directory)
        with tarfile.open(archive, "r:gz") as stream:
            members = []
            for member in stream.getmembers():
                name = PurePosixPath(member.name)
                if not name.is_relative_to(prefix) or ".." in name.parts:
                    raise RuntimeError(f"Unexpected archive path: {member.name}")
                if not any(name.is_relative_to(path) for path in excluded):
                    members.append(member)
            # data_filter checks links and rejects devices and escaping paths.
            stream.extractall(staging, members=members, filter="data")
        extracted = staging / prefix
        if not extracted.is_dir():
            raise RuntimeError(f"Missing archive root: {prefix}")
        target.mkdir(parents=True, exist_ok=True)
        for child in extracted.iterdir():
            child.replace(target / child.name)


def prune_release(mainroot):
    third_party = mainroot / "Telegram/ThirdParty"
    # These libraries and integrations are supplied by Fedora or disabled.
    system_libraries = (
        "QR", "expected", "fcitx-qt5", "fcitx5-qt", "hime", "hunspell",
        "jemalloc", "kimageformats", "libcbor", "libfido2", "lz4", "nimf",
        "range-v3", "xxHash",
    )
    widget_sandbox = third_party / "widget-sandbox"
    directories = [
        *(third_party / name for name in system_libraries),
        mainroot / "cmake/win_directx_helper/modules",
        widget_sandbox / "packages/quickjs-wasm/dist",
    ]
    for path in directories:
        if path.is_dir():
            shutil.rmtree(path)
    # The Linux helper builds Nova from source. These are mobile/browser assets.
    for pattern in ("*/android/gradle/wrapper/gradle-wrapper.jar", "packages/*/**/WidgetJS/*.qbc"):
        for path in widget_sandbox.glob(pattern):
            path.unlink()


def pack(destination, directory, *entries):
    subprocess.run(
        [
            "tar", "--sort=name", "--format=gnu", "--mtime=@0",
            "--owner=0", "--group=0", "--numeric-owner",
            "--use-compress-program=zstd -T1 -10", "-cf", str(destination),
            "-C", str(directory), "--", *entries,
        ],
        check=True,
    )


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
    third_party = mainroot / "Telegram/ThirdParty"
    components = [
        rustroot / "tlottie", rustroot / "wallet-engine", rustroot / "tinyasr",
        rustroot / "tinylid", rustroot / "tmath", rustroot / "tmarkdown",
        third_party / "twidget", third_party / "twidget/litehtml",
        third_party / "widget-sandbox", third_party / "nova-safe",
        third_party / "nova-safe/oxc", third_party / "nova-safe/num-bigint",
        third_party / "nova-safe/num-traits", third_party / "nova-safe/regress",
        third_party / "nova-safe/unicode-normalization",
    ]
    components.extend(sorted((rustroot / "vendor").iterdir()))
    for component in components:
        for source in component.iterdir():
            if source.name.upper().startswith(("LICENSE", "COPYING", "NOTICE", "THIRD_PARTY_NOTICES")):
                target = destination / component.name / source.name
                target.parent.mkdir(parents=True, exist_ok=True)
                if source.is_dir():
                    shutil.copytree(source, target, dirs_exist_ok=True)
                else:
                    shutil.copy2(source, target)
    shutil.copytree(rustroot / "tmath/replay/fonts/licences",
                    destination / "tmath/font-licences")

    # Keep every component's license paths and store identical files only once.
    licenses_by_content = {}
    for path in sorted(destination.rglob("*")):
        if not path.is_file():
            continue
        original = licenses_by_content.setdefault(path.read_bytes(), path)
        if path != original:
            path.unlink()
            path.symlink_to(os.path.relpath(original, path.parent))


def vendor_rust(mainroot, patch, workdir):
    rustroot = mainroot / "tdesktop-rust"
    subprocess.run(
        ["patch", "--batch", "--forward", "--quiet", "--fuzz=0", "--no-backup-if-mismatch",
         "-d", str(rustroot / "wallet-engine"), "-p1", "-i", str(patch)],
        check=True,
    )
    for example in rustroot.glob("*/examples/android/gradle/wrapper/gradle-wrapper.jar"):
        example.unlink()
    for example in (rustroot / "tlottie/examples/web").glob("*.wasm"):
        example.unlink()
    umbrella = rustroot / "tdesktop_rust"
    (umbrella / "src").mkdir(parents=True)
    shutil.copy2(PACKAGING_ROOT / "tdesktop-rust-Cargo.toml", umbrella / "Cargo.toml")
    (umbrella / "src/lib.rs").write_text(
        "pub use ::tlottie;\n"
        "pub use ::wallet_engine;\n"
        "pub use ::tinyasr;\n"
        "pub use ::tinylid;\n"
        "pub use ::tmath_c;\n"
        "pub use ::tmarkdown_c;\n"
    )
    bindgen = rustroot / "wallet-engine/bindgen/cpp"
    widget = mainroot / "Telegram/ThirdParty/twidget/rust"
    shutil.copy2(PACKAGING_ROOT / "tdesktop-rust-Cargo.lock", umbrella / "Cargo.lock")
    shutil.copy2(PACKAGING_ROOT / "wallet-engine-cpp-Cargo.lock", bindgen / "Cargo.lock")

    cargo_manifests = [
        umbrella / "Cargo.toml", bindgen / "bindgen/Cargo.toml", widget / "Cargo.toml",
    ]
    lockfiles = {root / "Cargo.lock": (root / "Cargo.lock").read_bytes()
                 for root in (umbrella, bindgen, widget)}

    environment = os.environ.copy()
    environment.update({
        "CARGO_HOME": str(workdir / "cargo-home"),
        "CARGO_NET_OFFLINE": "false",
        "CARGO_NET_RETRY": "5",
        "CARGO_HTTP_TIMEOUT": "180",
        "CARGO_REGISTRIES_CRATES_IO_PROTOCOL": "sparse",
    })
    vendor = subprocess.run(
        ["cargo", "vendor", "--locked", "--versioned-dirs",
         "--manifest-path", str(cargo_manifests[0]),
         "--sync", str(cargo_manifests[1]), "--sync", str(cargo_manifests[2]),
         str(rustroot.relative_to(mainroot) / "vendor")],
        cwd=mainroot, env=environment, check=True, stdout=subprocess.PIPE, text=True,
    )
    # Keep Cargo's Git and registry replacements relocatable for the RPM build.
    # This parent config is also discovered from CMake's widget build directory.
    (mainroot / ".cargo").mkdir()
    (mainroot / ".cargo/config.toml").write_text(
        vendor.stdout.rstrip() + "\n\n[net]\noffline = true\n"
    )
    environment["CARGO_HOME"] = str(workdir / "cargo-offline-check")
    environment["CARGO_NET_OFFLINE"] = "true"
    for cargo_manifest in cargo_manifests:
        subprocess.run(
            ["cargo", "metadata", "--locked", "--offline",
             "--format-version", "1", "--manifest-path", str(cargo_manifest)],
            cwd=mainroot, env=environment, check=True, stdout=subprocess.DEVNULL,
        )
    for path, contents in lockfiles.items():
        if path.read_bytes() != contents:
            raise RuntimeError(f"Cargo changed a pinned lockfile: {path}")
    verify_vendor(rustroot)
    collect_licenses(rustroot, mainroot)


def prepare_sources(manifest, sourcedir, workdir):
    cache = workdir / "downloads"
    cache.mkdir()
    release, *dependencies = manifest["archives"]
    patch = manifest["wallet_patch"]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda source: download(source, cache), [release, *dependencies, patch]))

    extract(release, cache / release["filename"], workdir, cache)
    mainroot = workdir / release["directory"]
    prune_release(mainroot)
    pack(sourcedir / f"{mainroot.name}.tar.zst", workdir, mainroot.name)

    # The manifest orders the tg_owt archive before its submodule archives.
    for source in dependencies:
        extract(source, cache / source["filename"], workdir, cache)
    vendor_rust(mainroot, cache / patch["filename"], workdir)
    pack(sourcedir / f"tdesktop-{manifest['version']}-build-deps.tar.zst", mainroot,
         "Telegram/ThirdParty/tg_owt", "tdesktop-rust", ".cargo", "licenses-rust")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sourcedir", required=True, type=Path)
    parser.add_argument("--version", required=True)
    args = parser.parse_args()

    manifest_path = PACKAGING_ROOT / f"sources-{args.version}.json"
    manifest = json.loads(manifest_path.read_text())
    if manifest["version"] != args.version:
        raise RuntimeError("SPEC version and source manifest version differ")
    sourcedir = args.sourcedir.resolve()
    sourcedir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="telegram-sources-", dir=sourcedir.parent) as tmp:
        prepare_sources(manifest, sourcedir, Path(tmp))
    shutil.copy2(manifest_path, sourcedir / manifest_path.name)


if __name__ == "__main__":
    main()
