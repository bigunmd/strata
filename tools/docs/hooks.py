"""Build the website, agent context and Wiki entry from the same GitHub Markdown."""
import json
import os
from pathlib import Path
import re
import tomllib
from urllib.parse import urljoin

from mkdocs.structure.files import File

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"
CONTRACT = "sdk/v1/contract.json"
GUIDES = ("sdk/agents.md", "sdk/quickstart.md", "sdk/reference.md", "sdk/signing.md")
LINK = re.compile(r"\]\(([^)\s]+)\)")


def on_pre_build(config):
    """Keep copyable examples in sync with the starter without executing project code."""
    starter = ROOT / "sdk/starter"
    reference = (DOCS / "sdk/reference.md").read_text()
    manifest = (starter / "app.toml").read_text()
    if manifest not in reference:
        raise ValueError("Update the SDK reference to match the starter manifest.")
    contract = json.loads((ROOT / CONTRACT).read_text())
    app = tomllib.loads(manifest)
    if any(app[k] != contract[k] for k in ("sdk", "protocol", "actions")):
        raise ValueError("The starter versions differ from the SDK contract.")
    cases = json.loads((starter / "cases.json").read_text())
    for block in re.findall(r"^```json\n(.*?)\n```", reference, re.M | re.S):
        if any(case not in cases for case in json.loads(block)):
            raise ValueError("The reference contains a case absent from the starter.")


def on_files(files, config):
    for name in ("assets/strata.svg", CONTRACT):
        files.append(File.generated(config, name, content=(ROOT / name).read_bytes()))
    return files


def links(markdown, source, config, *, absolute=False):
    """GitHub renders relative source links. Pages needs the equivalent repository URLs."""
    def replace(match):
        href, sep, anchor = match[1].partition("#")
        if not href or ":" in href:
            return match[0]
        target = (source.parent / href).resolve()
        if not target.is_relative_to(ROOT) or not target.is_file():
            raise ValueError(f"Broken source link in {source.name}: {href}")
        relative = target.relative_to(ROOT).as_posix()
        if target.is_relative_to(DOCS):
            if not absolute:
                return match[0]
            path = target.relative_to(DOCS).as_posix()
            if path.endswith(".md"):
                path = path.removesuffix("index.md") if target.name == "index.md" else path.removesuffix(".md") + "/"
            url = urljoin(config.site_url, path)
        elif relative == CONTRACT:
            url = urljoin(config.site_url, CONTRACT) if absolute else os.path.relpath(DOCS / CONTRACT, source.parent)
        else:
            url = f"{config.repo_url}/blob/main/{relative}"
        return f"]({url}{sep}{anchor})"

    return LINK.sub(replace, markdown)


def on_page_markdown(markdown, page, config, files):
    return links(markdown, Path(page.file.abs_src_path), config)


def on_post_build(config):
    site = Path(config.site_dir)
    intro = "# Strata SDK v1\n\n> Local Linux x86-64 apps with a web UI and a native Rattle CPU mode."
    index = [intro, "\n## Guides\n"]
    full = [intro]
    wiki = ["# Strata developer guides\n", "Build a trusted local app with Strata SDK v1.\n"]
    for name in GUIDES:
        source = DOCS / name
        text = source.read_text(encoding="utf-8")
        title = text.splitlines()[0].removeprefix("# ")
        url = urljoin(config.site_url, name.removesuffix(".md") + "/")
        index.append(f"- [{title}]({url})")
        full.append(links(text, source, config, absolute=True))
        wiki.append(f"- [{title}]({config.repo_url}/blob/main/docs/{name})")
    index.append(f"- [Contract]({urljoin(config.site_url, CONTRACT)})")
    index.append(f"- [Combined SDK context]({urljoin(config.site_url, 'llms-full.txt')})")
    full.append("# SDK contract\n\n" + (ROOT / CONTRACT).read_text(encoding="utf-8"))
    (site / "llms.txt").write_text("\n".join(index) + "\n", encoding="utf-8")
    (site / "llms-full.txt").write_text("\n\n".join(full), encoding="utf-8")
    wiki.append(f"\n[All developer documentation]({config.repo_url}/blob/main/docs/index.md)")
    directory = ROOT / "build/wiki"
    directory.mkdir(exist_ok=True, parents=True)
    (directory / "Home.md").write_text("\n".join(wiki) + "\n", encoding="utf-8")
