#!/usr/bin/env bash
# Also runs on an empty Pages runner with no SDK checkout dependencies.
set -euo pipefail
export PATH="$HOME/.cargo/bin:$PATH"
if [[ $(mdbook --version 2>/dev/null || :) != 'mdbook v0.5.3' ]]; then
    export PATH="$PWD/.toolchain/mdbook/bin:$PATH"
    if [[ $(mdbook --version 2>/dev/null || :) != 'mdbook v0.5.3' ]]; then
        cargo install --locked --root .toolchain/mdbook --version '=0.5.3' mdbook
    fi
fi
mkdir -p build/wiki
dir=$(mktemp -d "$PWD/build/book.XXXXXX")
trap 'rm -rf -- "$dir"' EXIT
cp tools/docs/book.toml "$dir/"
cp tools/docs/theme.css "$dir/"
perl tools/docs/pages.pl "$dir/src"
cp -r docs/apps/square-lab/*.strata "$dir/src/apps/square-lab/"
cp docs/pressure-lab.gif "$dir/src/"
cp assets/strata.svg "$dir/src/"
if [[ $* == serve ]]; then
    mdbook serve "$dir" --hostname 127.0.0.1 --port 8000 -d "$dir/local"
else
    mdbook build "$dir" -d "$dir/site"
    for page in search/search_index.json assets/strata.svg index.html sdk/agents/index.html sdk/quickstart/index.html sdk/v1/contract.json llms.txt llms-full.txt; do
        test -s "$dir/site/$page"
    done
    cmp docs/apps/square-lab/latest.strata "$dir/site/apps/square-lab/latest.strata"
    cp "$dir/Home.md" build/wiki/
    if [[ -e build/site ]]; then mv -T build/site "$dir/previous"; fi
    mv -T "$dir/site" build/site
fi
