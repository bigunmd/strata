#!/usr/bin/env bash
set -euo pipefail
app=${1:-./build/linux-x86_64/pore-volume}
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
count=0

check() {
    local request=$1 expected_code=$2 expected_output=${3:-} code=0
    printf '%s' "$request" > "$tmp/input"
    printf '%s' "$expected_output" > "$tmp/expected"
    timeout 5s "$app" < "$tmp/input" > "$tmp/actual" || code=$?
    if [[ $code != "$expected_code" ]] || ! cmp -s "$tmp/expected" "$tmp/actual"; then
        printf 'FAIL %q: exit %d (expected %d)\n' "$request" "$code" "$expected_code" >&2
        diff -u "$tmp/expected" "$tmp/actual" >&2 || true
        exit 1
    fi
    count=$((count + 1))
}

check $'1 1\n' 0 $'150\n'
check $'4 3\n' 0 $'2058\n'
check $'2 3\n' 0 $'987\n'
check $'3 2\n' 0 $'975\n'
check $'64 64\n' 0 $'716802\n'
check $'4096 1\n' 0 $'716781\n'
check $'4097 1\n' 3
check $'64 65\n' 3
check $'9999 9999\n' 3
check '' 2
check '4 3' 2
check $'0 3\n' 2
check $'1 0\n' 2
check $'02 3\n' 2
check $'1  2\n' 2
check $'a 2\n' 2
check $'1 -1\n' 2
check $'1 10000\n' 2
check $'1 1\n2 2\n' 2
check $'999999999999999999999999 1\n' 2

code=0
timeout 5s "$app" <<< '1 1' > /dev/full || code=$?
[[ $code == 4 ]] || { echo "Expected write failure (4), got $code" >&2; exit 1; }
echo "OK: $((count + 1)) pore-volume checks"
