spec ?= telegram-desktop.spec
outdir ?= $(CURDIR)

package_dir := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/..)
spec_file := $(or $(strip $(spec)),telegram-desktop.spec)

.PHONY: srpm
srpm:
	@set -eu; \
	for tool in rpmbuild rpmspec python3 curl cargo rustc patch tar zstd; do \
	    if ! command -v "$$tool" >/dev/null; then \
	        dnf -y install rpm-build python3 /usr/bin/curl cargo rust patch tar zstd; \
	        break; \
	    fi; \
	done
	@set -eu; \
	mkdir -p "$(outdir)"; \
	topdir=$$(mktemp -d "$$(realpath -- "$(outdir)")/.telegram-srpm.XXXXXX"); \
	trap 'rm -rf -- "$$topdir"' EXIT; \
	version=$$(rpmspec -q --srpm --qf '%{version}' "$(spec_file)"); \
	python3 "$(package_dir)/download-sources.py" --version "$$version" --sourcedir "$$topdir/SOURCES"; \
	rpmbuild -bs --nodeps --define "_topdir $$topdir" "$(spec_file)"; \
	mv -- "$$topdir"/SRPMS/*.src.rpm "$(outdir)/"
