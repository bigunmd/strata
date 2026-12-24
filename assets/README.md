# Strata icons

[The SVG](strata.svg) is the source for the browser window, toolbar and local distribution page. The page also serves a multi-size [favicon](favicon.ico). Pressure Lab keeps its own identity.

Run `make icons` after `make setup` with the GdkPixbuf SVG loader installed. The command writes `build/strata-icons.zip` and loose files under `build/icons/`. It needs no display. When revising the vector, copy the rebuilt `build/icons/web/favicon.ico` to `assets/favicon.ico` and commit both assets.

| Target | Files |
| --- | --- |
| Linux | Transparent PNGs in the hicolor directory layout |
| Web | SVG, PNGs from 16 to 1024 px and a 16/24/32/48 px favicon |
| Windows | Multi-image ICO with nine PNG sizes from 16 to 256 px |
| macOS | ICNS with standard and high-resolution representations up to 1024 px |

These are artwork exports. Native browser builds are currently available only for Linux x86-64.
