# Publish the developer docs

Edit the English Markdown in `docs/`. It works in the repository and feeds the site, the agent context files and a short Wiki index. The [contract](../sdk/v1/contract.json) and [logo](../assets/strata.svg) come from their original locations.

## Preview locally

Install Make, Perl and mdBook 0.5.3 or Cargo. Use the repository root as the working directory.

```sh
make docs
make docs-serve
```

Open the local URL printed by mdBook. Stop the development server with Ctrl+C and restart it after source changes. The [builder](../tools/docs/build.sh) uses mdBook 0.5.3 or installs it locally with Cargo and the release lockfile. No GTK, native builds, profile or signing key is needed.

`make docs` checks source links, the starter manifest, sample JSON and published files. Check the output before publishing.

| Output | Purpose |
| --- | --- |
| `build/site/index.html` | Searchable site with code copying and a light/dark switch |
| `build/site/search/search_index.json` | Page titles, canonical relative locations and Markdown for search clients |
| `build/site/llms.txt` | Short index with canonical links |
| `build/site/llms-full.txt` | Combined SDK guides and contract |
| `build/site/sdk/v1/contract.json` | Exact contract shipped with the CLI |
| `build/wiki/Home.md` | Optional entry page for the repository Wiki |

## GitHub Pages

The [workflow](../.github/workflows/docs.yml) builds on pull requests and pushes to `main`. Pull requests have read-only repository access and cannot deploy. The deploy job only consumes the Pages artifact from `main`. Only that job gets Pages and identity-token write access.

1. Publish the reviewed files to `main`. In **Settings → Pages → Build and deployment**, choose **GitHub Actions** as the source. See [GitHub's Pages workflow guide](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages).
2. Run **Developer documentation** on `main` once from Actions. Subsequent pushes to `main` deploy automatically when Pages is enabled.
3. Visit the deployment URL. Check the SDK quickstart, navigation, search, `llms.txt`, `llms-full.txt` and `sdk/v1/contract.json` under the project base path. Compare the JSON with `sdk/strata --json contract` in the deployed revision.

The configured site base is `https://bigunmd.github.io/strata/`. Update the URLs in the [site generator](../tools/docs/pages.pl) and [book configuration](../tools/docs/book.toml) for a fork or custom domain.

## Optional GitHub Wiki

After the guides reach `main`, copy the generated `build/wiki/Home.md` into a new Wiki home or merge its links into an existing page. Leave any community notes in place. The links follow `main` automatically. Refresh this short index when guides move. The workflow never writes to the separate Wiki repository. See [GitHub's Wiki overview](https://docs.github.com/en/communities/documenting-your-project-with-wikis/about-wikis) for visibility and indexing limits.
