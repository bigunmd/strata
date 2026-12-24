#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ $(uname -s)-$(uname -m) != Linux-x86_64 ]]; then
    echo 'No native Rattle build adapter for this platform.' >&2
    exit 1
fi
rattle="$PWD/.toolchain/rattle/rattle"
export ANTT="$rattle/build/cargo/release/antt" ANTT_CACHE_DIR="$PWD/.toolchain/cache"
if [[ ! -x "$ANTT" ]]; then
    echo 'Run make setup first.' >&2
    exit 1
fi
if [[ "$PWD" =~ [[:space:]] ]]; then
    echo 'The stage 0 manifest requires paths without whitespace.' >&2
    exit 1
fi

# Stage 0 resumes from WORK without checking source changes.
output=${3:-build}
mkdir -p "$output/linux-x86_64"
WORK=$(mktemp -d "$PWD/build/stage0.XXXXXXXX")
export WORK JOBS=${JOBS:-3} JOB_MEMORY=${JOB_MEMORY:-2}
trap 'rm -rf -- "$WORK"' EXIT
cat > "$WORK/crates" <<EOF
core $PWD/platform/linux-x86_64/src/lib.rt
app $PWD/$1/src/main.rt
EOF

log="$output/$2.log"
echo "Building $2 (stage 0, --unproved). Log: $log"
if ! "$rattle/reference/stage0/stage0.sh" --unproved "$WORK/crates" "$WORK/program" >"$log" 2>&1; then
    tail -30 "$log" >&2
    exit 1
fi
if [[ -s "$WORK/skipped" || -s "$WORK/stubs" ]]; then
    echo "Incomplete stage 0 build. See $log." >&2
    exit 1
fi
mv "$WORK/program" "$output/linux-x86_64/$2"
