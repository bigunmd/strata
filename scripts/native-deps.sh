#!/usr/bin/env bash
# Extract Ubuntu 24.04 build dependencies locally from the authenticated APT index.
set -euo pipefail
cd "$(dirname "$0")/.."
dir=.toolchain/native
mkdir -p "$dir"
for package in libzip-dev libzip4t64 libtomlplusplus-dev; do
    info=$(apt-cache show "$package")
    path=$(awk '/^Filename:/ { print $2; exit }' <<<"$info")
    hash=$(awk '/^SHA256:/ { print $2; exit }' <<<"$info")
    test -n "$path" && test -n "$hash"
    file=$dir/${path##*/}
    if ! echo "$hash  $file" | sha256sum --check --status 2>/dev/null; then
        curl -fsSL "https://archive.ubuntu.com/ubuntu/$path" -o "$file"
    fi
    echo "$hash  $file" | sha256sum --check
    dpkg-deb -x "$file" "$dir"
done
touch "$dir/ready"
