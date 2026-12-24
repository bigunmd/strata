#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.cargo/bin:$PATH"
revision=3237c1496bb7566637d2bacf51c67d8c984d4e56
checkout=.toolchain/rattle
if [[ ! -e "$checkout" ]]; then
    mkdir -p .toolchain
    git init -q "$checkout"
    git -C "$checkout" fetch --depth=1 https://github.com/anthropics/rattle.git "$revision"
    git -C "$checkout" checkout -q --detach FETCH_HEAD
fi
if [[ $(git -C "$checkout" rev-parse HEAD) != "$revision" ]]; then
    echo "Expected Anthropic Rattle $revision in $checkout. Existing files left intact." >&2
    exit 1
fi
cd "$checkout/rattle"
if [[ ! -x build/cargo/release/antt ]]; then
    rustup toolchain install nightly-2026-08-15 --profile minimal \
        --target x86_64-unknown-linux-musl --no-self-update
    source bootstrap/steps.sh
    CARGO_BUILD_JOBS=6 build_antt --config profile.release.lto=false \
        --config profile.release.codegen-units=16
fi
echo "Ready: $PWD/build/cargo/release/antt"
