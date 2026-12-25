#!/usr/bin/env bash
set -euo pipefail
ulimit -c 0
umask 077
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
root=$PWD
cli=$PWD/sdk/strata
bin=$PWD/build/linux-x86_64
sdk() { "$cli" --json "$@" | jq -e 'select(.ok and .sdk==1) | .result'; }
reject() {
    local code=$1
    shift
    if "$cli" --json "$@" > "$work/error"; then echo "Unexpected success" >&2; exit 1; fi
    jq -e --arg code "$code" '.ok==false and .error.code==$code' "$work/error" >/dev/null
}
cd "$work"
export STRATA_SDK_HOME=$work/one
sdk contract | jq -e '.limits.data_bytes==65536 and .limits.cache_bytes==262144 and .limits.stdout_bytes==4194304'
reject INVALID new app --id ../other
sdk new app
reject EXISTS new app
sed -i 's/sdk = 1/sdk = true/' app/app.toml
reject VERSION check app
sed -i 's/sdk = true/sdk = 1/' app/app.toml
sdk check app
reject TRUST build app
sdk publisher --authority "$work/authority"
old=$(sdk build app | jq -er .package)
sdk verify "$old" | jq -e '.format==2 and .generation==1'
reject USAGE test "$old" --cases app/cases.json
sdk test "$old" --cases app/cases.json --allow-cpu | jq -e '.passed==5'
echo '[{}]' >bad
reject INVALID test "$old" --cases bad --allow-cpu
sed 's/144/145/' app/cases.json >bad
reject TEST test "$old" --cases bad --allow-cpu
head -c -1 "$old" > damaged.strata
reject VERIFY verify damaged.strata
mv one/private.key one/unavailable
sdk rotate --authority authority --out two
export STRATA_SDK_HOME=$work/two
sdk resign "$old" --from-home one --output next.strata | jq -e '.generation==2'
reject VERIFY verify "$old"
sed -i 's/0.1.0/0.2.0/' app/app.toml
printf '\n[save]\nvalue = [23, 42]\n' >>app/app.toml
sdk build app | jq -e '.version=="0.2.0"'
id=$(sdk verify next.strata | jq -er .publisher)
mkdir -p legacy/{apps,trust/pins/"$id",storage/"$id"/square-lab,permissions}
cp one/publisher/trust/local.pub legacy/trust/
tail -c +1985 two/publisher/trust/local.pub >legacy/trust/pins/"$id"/square-lab.cert
cp next.strata legacy/apps/square-lab.strata
printf 42 >legacy/storage/"$id"/square-lab/data
printf cache >legacy/storage/"$id"/square-lab/cache
printf '{}' >legacy/permissions/square-lab.json
before=$(find legacy -type f -exec sha256sum {} +)
"$bin/strata-migrate" legacy converted
if "$bin/strata-migrate" legacy converted 2>/dev/null; then exit 1; fi
test "$before" = "$(find legacy -type f -exec sha256sum {} +)"
cp damaged.strata legacy/apps/square-lab.strata
if "$bin/strata-migrate" legacy broken 2>/dev/null; then exit 1; fi
test ! -e broken
cd "$root"
"$bin/core-test" "$work"
export STRATA_PACKAGE_DIR="$work/out"
sdk package-dual examples/pressure-lab >/dev/null
file="$work/out/pressure-lab-1.3.0-dual.strata"
"$bin/solver-test" "$file" "$file.pub"
echo 'OK: SDK, signed Rattle cases, profile import and no overwrite'
