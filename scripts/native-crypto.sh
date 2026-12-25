#!/usr/bin/env bash
# Use a private static EVP implementation for the desktop, never replace the OS library.
set -euo pipefail
cd "$(dirname "$0")/.."
version=3.5.10
sha=809c73022dfbda5dc7c6c6908cb838d59cbbace61c02f4e6b5cbf0b3c456ca03
mkdir -p .toolchain
cd .toolchain
file=openssl-$version.tar.gz
if ! echo "$sha  $file" | sha256sum -c --status 2>/dev/null; then
    curl --retry 2 -fsSL "https://github.com/openssl/openssl/releases/download/openssl-$version/$file" -o "$file"
fi
echo "$sha  $file" | sha256sum -c
tar -xzf "$file"
cd "openssl-$version"
./Configure linux-x86_64 no-shared no-tests no-module no-autoload-config
make -j"${JOBS:-8}" build_generated
make -j"${JOBS:-8}" libcrypto.a libssl.a
