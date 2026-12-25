# Strata UI kit v1

The dark tab rail frames a light workspace. Deep teal marks the main action. Mint and aqua identify Strata on dark surfaces. Red accompanies destructive actions and errors. Keep labels and states readable without relying on color.

## Use it

- Run `make ui` to build the GTK theme and offline `build/ui/index.html` gallery. Open the **UI kit** tab in `make browser-native` to try the same file.
- Run `make ui-bundle` with Info-ZIP to create `build/strata-ui-v1.zip`. It includes the gallery, GTK stylesheet, web styles, SVG and license.
- In an app, copy `tokens.css` and `web.css` into the project, declare both in `resources` and include them in that order. Strata leaves signed application styling under the publisher's control.

```html
<style>
<!-- include tokens.css -->
<!-- include web.css -->
</style>
<body class="strata">
  <h1>New scenario</h1>
  <label>Scenario name <input required></label>
  <button class="primary">Save</button>
  <button type="reset">Reset</button>
  <output class="success" aria-live="polite"></output>
</body>
```

## Signature and access controls

The host displays `verified.svg` only after checking a package. Show the verified signature types on hover and activation. Keep the permission warning and the explicit choices in the native dialog.

Pair CPU and GPU labels with a lock (`locked`), check (`granted` for a tab), clock (`once` for one action) or star (`saved` across restarts). Provide a focusable control with a descriptive accessible name. Show the scope and any revoke action when opened. Omit capabilities the app does not request.

## Task and storage surfaces

The native task tab uses compact rows with stable column widths, text states, a progress bar and separate View and Stop controls. Use the folder action on signed cards to keep file paths and secondary controls out of the library overview.

## Maintain it

Edit `tokens.css` for semantic colors, Lato with a local sans serif fallback, the 13/15/19/30 px type scale, spacing and radii. Keep existing token meanings stable within v1. Use a new directory for breaking changes. `web.css` defines opt-in web components. `gtk.css.in` styles the tab rail, toolbar, library, task manager and consent surfaces. The AWK compiler substitutes the same tokens into the shield SVG and GTK 3 CSS and rejects missing names.

Use one primary action at a time, keep native permission prompts outside WebKit, expose keyboard focus and pair status colors with text. The light theme uses short hover transitions on the web only when reduced motion is off. `make test-native` checks key contrast pairs and real component behavior. `make test-browser` covers the full browser.
