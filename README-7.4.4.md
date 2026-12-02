# Telegram Desktop 7.4.4 — Fedora / Copr bootstrap SRPM

Updated from the supplied `telegram-desktop-7.4.2-2.fc45.src.rpm`.
The SPEC retains its Fedora 44/45/Rawhide system-library selection, combined
Rust static library, architecture list, runtime recommendations and CMake flags.

## Build in Copr

Upload `telegram-desktop-7.4.4-1.fc45.src.rpm` to your existing Copr project.
Enable Internet access **inside the binary-build chroots**. Network access only
in the SRPM builder is insufficient: downloads run in the SPEC's `%prep` stage.

No upstream source archives or Cargo vendor tree are included in this SRPM.
It contains only the SPEC, downloader, source manifest, two lockfiles, the
umbrella Cargo manifest and this README. `rpmbuild -bs` needs no network access.

During `%prep`, `download-sources.py`:

1. Downloads the official `tdesktop-7.4.4-full.tar.gz`, including all Telegram
   release submodules and bundled components.
2. Downloads the release-pinned tg_owt snapshot and its four source submodules:
   abseil-cpp, crc32c, libsrtp and libyuv. Their archive checksums and exact
   revisions are in `sources-7.4.4.json`; libyuv uses tg_owt's upstream GitLab URL.
3. Downloads tlottie, wallet-engine and the upstream `wallet-engine.patch`.
   Applies the patch with `--fuzz=0`. The patch is fetched rather than embedded.
4. Restores the exact umbrella and C++ bindgen lockfiles from the input SRPM.
   Downloads Cargo dependencies with `cargo vendor --locked --versioned-dirs`.
   There is no `cargo update` or unlocked dependency resolution.
5. Verifies vendored file hashes and collects Rust licenses for the binary RPM.

Every downloaded archive and patch has a pinned SHA-256 checksum. Cargo checks
registry crate checksums from the lockfiles. A mismatch stops the build before
compilation. A verified cache in the build directory avoids repeated downloads
within that build. Failed downloads do not leave a usable partial cache entry.

After preparation, Rust compilation and binding generation still use
`--locked --offline`; the vendor tree is created in the buildroot, not embedded
in the SRPM. The resulting binary RPM still reports `Provides: bundled(...)`
for the libraries it compiles statically. Moving downloads does not make those
libraries system dependencies.

System Qt, FFmpeg from Fedora (`ffmpeg-free-devel`), Pango, libfido2,
KF6CoreAddons, minizip and the other existing system dependencies are retained.
Rust and Cargo come from Fedora BuildRequires; no toolchain is downloaded by
the package. The minimum Rust version remains `1.96.1`.

## Recreate the SRPM

On Fedora, install `rpm-build`, extract the packaging ZIP and run:

```bash
topdir="$PWD/rpmbuild"
mkdir -p "$topdir"/{SOURCES,SPECS,SRPMS}
cp telegram-desktop.spec "$topdir/SPECS/"
cp download-sources.py sources-7.4.4.json tdesktop-rust-Cargo.lock \
   wallet-engine-cpp-Cargo.lock tdesktop-rust-Cargo.toml README-7.4.4.md \
   "$topdir/SOURCES/"
rpmbuild -bs --define "_topdir $topdir" --define 'dist .fc45' \
   "$topdir/SPECS/telegram-desktop.spec"
```

The `.fc45` tag names this source RPM. The unchanged `Release: 1%{?dist}` in
the SPEC lets each Copr chroot supply its own distribution tag for binary RPMs.

## Release pins

| Component | Revision |
| --- | --- |
| Telegram Desktop | `bf4f714036f21c750d535dab199c811b3f9bfdd4` (`v7.4.4`) |
| tg_owt | `020feec5c040fdae2cf752c2c2be62ddde7c236d` |
| abseil-cpp | `d7aaad83b488fd62bd51c81ecf16cd938532cc0a` |
| crc32c | `21fc8ef30415a635e7351ffa0e5d5367943d4a94` |
| libsrtp | `a566a9cfcd619e8327784aa7cff4a1276dc1e895` |
| libyuv | `04821d1e7d60845525e8db55c7bcd41ef5be9406` |
| tlottie | `92df98dc209bc39b1e567ec74a8c86a0af5239de` |
| wallet-engine | `e59e0d89d7ee90c388bf36e3334c5b276f396697` |
| desktop-app/patches | `23d349a3ff09dbc1fa8127ce39ba9223de0edf21` |

The dependency revisions are unchanged from 7.4.2 apart from the patches repo.
The new wallet patch adds TON parsing/writing limits without changing the
Cargo manifests, so the supplied two lockfiles are retained byte for byte.
tg_owt test-only nested repositories and wallet bindgen fixtures are not used
by this build, as in the supplied package.

Telegram release archive SHA-256:

```text
b563b3a35a5589f70f317297aa8dc4f19da065c393c3ae663ae11841b5ab0891
```

## Validation

The package is checked by assembling and unpacking the SRPM, running its
`%prep` stage with real source downloads and Cargo dependency preparation,
and verifying source checksums, patched manifests, Cargo lockfile preservation
and complete offline Cargo dependency graphs for both Rust entry points.
The networked prep verified 243 Cargo crates / 9,584 source files. All 9,804
existing tg_owt source files match the original archive byte for byte.

Full Rust/C++ compilation, linking, binary RPM generation and Fedora Copr
builds have not been run here. Those remain to be confirmed by the target build.

## Primary sources

- https://github.com/telegramdesktop/tdesktop/releases/tag/v7.4.4
- https://github.com/telegramdesktop/tdesktop/compare/v7.4.2...v7.4.4
- https://github.com/telegramdesktop/tdesktop/blob/v7.4.4/Telegram/build/docker/centos_env/Dockerfile
- https://github.com/telegramdesktop/tdesktop/blob/v7.4.4/Telegram/build/prepare/prepare.py
- https://github.com/desktop-app/patches/blob/23d349a3ff09dbc1fa8127ce39ba9223de0edf21/wallet-engine.patch
