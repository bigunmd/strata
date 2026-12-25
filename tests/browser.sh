#!/usr/bin/env bash
# Keep release keys, packages and profiles out of the developer's installation.
set -euo pipefail
umask 077
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export STRATA_SDK_HOME=$tmp/signer STRATA_PACKAGE_DIR=$tmp/out
sdk/strata publisher --authority "$tmp/authority" >/dev/null
sdk/strata package-dual examples/pressure-lab >/dev/null
export STRATA_NATIVE_KEY_2="$tmp/signer/publisher/trust/local.pub"
export STRATA_NATIVE_FIRST_2="$tmp/out/pressure-lab-1.3.0-dual.strata"
if [[ -c /dev/dxg && -e /usr/lib/wsl/lib/libcuda.so.1 ]]; then
    make test-native-lab
else
    echo "CUDA unavailable. Skipped the WSL GPU comparison."
fi
sdk/strata rotate --authority "$tmp/authority" --out "$tmp/new" >/dev/null
STRATA_SDK_HOME="$tmp/new" sdk/strata resign "$STRATA_NATIVE_FIRST_2" --from-home "$tmp/signer" --output "$tmp/replacement.strata" >/dev/null
export TEST_KEY="$STRATA_NATIVE_KEY_2" TEST_PACKAGE="$STRATA_NATIVE_FIRST_2" TEST_REPLACEMENT="$tmp/replacement.strata"
G_DEBUG=fatal-warnings GSETTINGS_BACKEND=memory GDK_BACKEND=x11 LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe \
    WEBKIT_DISABLE_COMPOSITING_MODE=1 xvfb-run -a timeout 35 build/linux-x86_64/desktop-test --signing
mkdir "$tmp/legacy"
cp examples/pressure-lab/{app.toml,index.html,*.js,app.css} "$tmp/legacy/"
sed -i '/^actions =/d' "$tmp/legacy/app.toml"
export STRATA_PACKAGE_DIR="$tmp/legacy-out"
sdk/strata package-dual "$tmp/legacy" >/dev/null
export TEST_PACKAGE="$tmp/legacy-out/pressure-lab-1.3.0-dual.strata"
G_DEBUG=fatal-warnings GSETTINGS_BACKEND=memory GDK_BACKEND=x11 LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe \
    WEBKIT_DISABLE_COMPOSITING_MODE=1 xvfb-run -a timeout 35 build/linux-x86_64/desktop-test --local
