outdir ?= $(CURDIR)

package_dir := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/..)

.PHONY: srpm
srpm:
	@set -eu; \
	for tool in rpmbuild rpmspec python3 curl cargo rustc patch tar zstd; do \
	    if ! command -v "$$tool" >/dev/null; then \
	        dnf -y install rpm-build python3 /usr/bin/curl cargo rust patch tar zstd; \
	        break; \
	    fi; \
	done

# Copr passes the checkout directory as spec when the Spec File field is empty.
	@set -eu; \
	spec_file="$(strip $(spec))"; \
	if [ -z "$$spec_file" ] || [ -d "$$spec_file" ]; then \
	    spec_file="$(package_dir)/telegram-desktop.spec"; \
	fi; \
	mkdir -p "$(outdir)"; \
	topdir=$$(mktemp -d "$$(realpath -- "$(outdir)")/.telegram-srpm.XXXXXX"); \
	trap 'rm -rf -- "$$topdir"' EXIT; \
	version=$$(rpmspec -q --srpm --qf '%{version}' "$$spec_file"); \
	python3 "$(package_dir)/download-sources.py" --version "$$version" --sourcedir "$$topdir/SOURCES"; \
	cp -- "$(package_dir)/sframe-gcc16-vector-operations.patch" "$$topdir/SOURCES/"; \
	rpmbuild -bs --nodeps --define "_topdir $$topdir" "$$spec_file"; \
	mv -- "$$topdir"/SRPMS/*.src.rpm "$(outdir)/"
