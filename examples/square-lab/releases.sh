#!/usr/bin/env bash
# Recreate two public demo artifacts in a NEW workspace using a dedicated SDK home.
set -euo pipefail
cd "$(dirname "$0")/../.."
work=$(realpath "$1")
: "${STRATA_SDK_HOME:?Select a dedicated SDK development home}"
for version in 0.1.0 0.2.0; do
    app="$work/$version"
    sdk/strata new "$app"
    sed -i "s/^version = .*/version = \"$version\"/" "$app/app.toml"
    sed -i '1i updates = "https://bigunmd.github.io/strata/apps/square-lab/latest.strata"' "$app/app.toml"
    sed -i 's/"app.js",/"app.js", "saved.js",/' "$app/app.toml"
    sed -i '/<\/main>/i\  <aside><button id="save">Save input</button> <span id="saved" role="status"></span></aside>' "$app/index.html"
    if [[ $version == 0.2.0 ]]; then
        sed -i '/<\/main>/i\  <aside>Quick example <button id="example">Try 42</button></aside>' "$app/index.html"
    fi
    echo '<script><!-- include saved.js --></script>' >>"$app/index.html"
    cp examples/square-lab/saved.js "$app/"
    sdk/strata check "$app"
    sdk/strata build "$app"
    sdk/strata test "$app/dist/square-lab-$version.strata" --cases "$app/cases.json" --allow-cpu
done
