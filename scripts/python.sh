#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$PATH"
uv_local="$PWD/.toolchain/uv-dist/bin/uv"
if [[ ! -x "$uv_local" ]]; then
    uv pip install --python /usr/bin/python3 --target .toolchain/uv-dist uv==0.14.0
fi
"$uv_local" python install --no-bin "$(cat .python-version)"

# Ubuntu 24.04 often has the GI runtime without development headers.
# Extract the matching package under the project, using the local APT index.
if ! pkg-config --exists girepository-2.0; then
    gi="$PWD/.toolchain/gi"
    lib="$gi/usr/lib/x86_64-linux-gnu"
    mkdir -p "$gi"
    version=$(dpkg-query -W -f='${Version}' libgirepository-2.0-0)
    info=$(apt-cache show "libgirepository-2.0-dev=$version")
    path=$(awk '/^Filename:/ {print $2; exit}' <<<"$info")
    hash=$(awk '/^SHA256:/ {print $2; exit}' <<<"$info")
    if ! echo "$hash  $gi/headers.deb" | sha256sum --check --status 2>/dev/null; then
        curl -fsSL "https://archive.ubuntu.com/ubuntu/$path" -o "$gi/headers.deb" ||
            curl -fsSL "https://security.ubuntu.com/ubuntu/$path" -o "$gi/headers.deb"
    fi
    echo "$hash  $gi/headers.deb" | sha256sum --check
    dpkg-deb -x "$gi/headers.deb" "$gi"
    ln -sfn /usr/lib/x86_64-linux-gnu/libgirepository-2.0.so.0 "$lib/libgirepository-2.0.so.0"
    sed -i "s|^prefix=.*|prefix=$gi/usr|;s|^Cflags:.*|Cflags: -I$gi/usr/include/glib-2.0|" \
        "$lib/pkgconfig/girepository-2.0.pc"
    export PKG_CONFIG_PATH="$lib/pkgconfig:${PKG_CONFIG_PATH:-}"
fi
"$uv_local" sync --locked
