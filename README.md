# Telegram Desktop 7.5.4 for Fedora Copr

## Build from Git in Copr

| SCM setting | Value |
| --- | --- |
| Type | Git |
| Clone URL | `https://github.com/fedora-rpms/telegram-desktop.git` |
| Committish | `main` |
| Subdirectory | Leave empty |
| Spec File | `telegram-desktop.spec` |
| SRPM build method | `make srpm` |

Copr runs `.copr/Makefile` in its SRPM builder. Keep Internet access disabled
in the binary RPM build chroots. The SRPM includes both source archives.
[Copr's `make srpm` documentation](https://docs.copr.fedorainfracloud.org/user_documentation.html#make-srpm)

## Source preparation

`download-sources.py` reads `sources-7.5.4.json` and verifies the SHA-256 of
each downloaded archive and patch. It creates these `Source` files for the spec:

| File | Contents |
| --- | --- |
| `tdesktop-7.5.4-full.tar.zst` | Official full release, repacked without the unused bundled system libraries and platform-specific binaries |
| `tdesktop-7.5.4-build-deps.tar.zst` | `tg_owt` with its release-pinned submodules, the Rust library sources, the complete Cargo vendor tree and license notices |
| `sources-7.5.4.json` | Upstream revisions, URLs and expected SHA-256 checksums |

The Rust library combines `tlottie`, patched `wallet-engine`, TinyASR,
TinyLID, `tmath` and `tmarkdown`. The speech recognition and language
identification model files are obtained by Telegram at runtime. The SRPM
keeps the `tmath` replay sources and TeX fonts used by the Qt renderer.

The full release includes `twidget`, `widget-sandbox` and `nova-safe`. One
`cargo vendor --locked` step covers the Telegram Rust library, wallet bindgen
and the `TelegramWidgetHelper` workspace. The script resolves all three Cargo
graphs offline with an empty cache before creating the dependency archive.
The binary build uses the same vendor tree for each component. It installs
`TelegramWidgetHelper` under the Fedora libexec directory.

Fedora packages provide Qt, `ffmpeg-free`, dav1d, Pango, libfido2, KF6CoreAddons and
other system dependencies. The spec identifies statically bundled components
with `Provides: bundled(...)`.

## Build the SRPM locally

From the Git checkout on Fedora:

```bash
sudo dnf install make rpm-build python3 /usr/bin/curl cargo rust patch tar zstd
make -f .copr/Makefile srpm spec=telegram-desktop.spec outdir="$PWD/srpm"
```

The source stage needs network access to the release, dependency archives and
crates.io. Temporary working files are removed when the target exits. Git
tracks the recipe and lockfiles. The generated source archives travel inside
the SRPM.

For a subsequent upstream update, check the Linux build recipe at the new
release tag for dependency pins. Update the spec version, the matching JSON
manifest and any affected Cargo lockfiles together. The widget lockfile comes
from the release archive.

[Telegram Desktop v7.5.4 release](https://github.com/telegramdesktop/tdesktop/releases/tag/v7.5.4) ·
[Upstream Linux build recipe](https://github.com/telegramdesktop/tdesktop/blob/v7.5.4/Telegram/build/docker/centos_env/Dockerfile)
