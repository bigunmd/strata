#!/usr/bin/env bash
# Use installed headers or extract only the matching Ubuntu development package.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ -f /usr/include/seccomp.h ]]; then exit 0; fi
dir=.toolchain/seccomp
mkdir -p "$dir"
version=$(dpkg-query -W -f='${Version}' libseccomp2)
info=$(apt-cache show "libseccomp-dev=$version")
path=$(awk '/^Filename:/ {print $2; exit}' <<<"$info")
hash=$(awk '/^SHA256:/ {print $2; exit}' <<<"$info")
if ! echo "$hash  $dir/dev.deb" | sha256sum --check --status 2>/dev/null; then
    curl -fsSL "https://archive.ubuntu.com/ubuntu/$path" -o "$dir/dev.deb" ||
        curl -fsSL "https://security.ubuntu.com/ubuntu/$path" -o "$dir/dev.deb"
fi
echo "$hash  $dir/dev.deb" | sha256sum --check
dpkg-deb -x "$dir/dev.deb" "$dir"
