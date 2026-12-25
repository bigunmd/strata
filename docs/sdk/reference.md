# SDK v1 reference

The [machine-readable contract](../../sdk/v1/contract.json) is also available through `sdk/strata --json contract`. This preview targets trusted local projects on Linux x86-64. Rattle stage 0 uses `--unproved`. A signature establishes provenance and integrity. It does not make unfamiliar code safe.

## Project layout

The root has a UTF-8 `app.toml`, a UTF-8 `index.html`, the listed resources, `src/main.rt` and a test file. Here is the [starter manifest](../../sdk/starter/app.toml).

```toml
sdk = 1
protocol = 2
actions = 1
id = "square-lab"
title = "Square Lab"
version = "0.1.0"
resources = ["strata.js", "app.js", "app.css"]

[modes.square]
label = "Square an integer"
requires = "cpu"
variants.linux-x86_64 = "square"
```

- `sdk` selects the development contract. `protocol` selects browser messaging. `actions` selects the consent API. All three are integers. The SDK rejects missing or incompatible contract versions. The browser still loads earlier protocol 2 packages without `sdk`. Older browsers may reject the new field.
- `version` identifies the app release. Use three decimal components of one to six digits each. Changed package bytes need a new version when the output exists. A replacement installation needs fresh grants.
- App and mode IDs match `[a-z][a-z0-9-]{0,62}`. Avoid `library` and bundled app IDs. Use 1–60 ASCII characters for the title, starting with a letter or digit. Spaces, dots, underscores and hyphens are also allowed. Use a short printable mode label.
- The v1 builder compiles one CPU mode. The variant value is the binary name, never a path. Use 1–81 lowercase letters, digits, underscores and hyphens with an alphanumeric first character. Strata resolves the signed variant.
- List each JS or CSS filename exactly once. Use lowercase letters, digits, hyphens and underscores for the stem, up to 80 characters. Include each once in HTML. Keep the [bridge](../../sdk/starter/strata.js) byte-identical and before the app script. The host replaces the markers while loading the package. Opening the template directly in a browser skips this step.

```html
<style><!-- include app.css --></style>
<script><!-- include strata.js --></script>
<script><!-- include app.js --></script>
```

The signed package includes the manifest, page, resources and compiled variant. Sources, cases and signing keys are excluded. Limits are 64 files and 32 MiB for the archive including its signature. See [package details](../packages.md).

## JavaScript

`window.Strata.version` is 1. Keep the Web path independent of the host. This example uses an input, a CPU button and an output.

```js
const button = document.querySelector("#cpu");
const field = document.querySelector("#number");
const output = document.querySelector("#result");

async function display(promise) {
    button.disabled = true;
    try {
        output.value = new TextDecoder().decode(await promise).trim();
    } catch (error) {
        output.value = error.code === "DENIED" ? "Web is still available" : error.message;
    } finally {
        button.disabled = false;
    }
}

Strata.ready.then(({supported, restored}) => {
    button.disabled = !supported;
    if (restored) {
        field.value = restored.input.trim();
        display(restored.result);
    }
});
button.onclick = () => {
    if (/^[0-9]{1,4}$/.test(field.value)) display(Strata.run("square", field.value + "\n"));
};
```

| Member | Result and behavior |
| --- | --- |
| `ready` | Resolves once with `{supported, storage, restored}`. Support indicates an action API, never a grant. Without a host, both flags are false and restoration is null. |
| `restored` | Null or `{mode, input, result}`. Await the existing result promise. Calling `run` would request another job. Restoration applies within a live browser window. |
| `run(mode, input)` | Resolves to stdout as `Uint8Array`. Pass a declared mode ID and 1–1024 UTF-8 bytes of text after user interaction. One native job per window. |
| `get(slot)` | Resolves to a UTF-8 string or null if absent. Choose `"data"` or `"cache"`. |
| `put(slot, text)` | Replaces one text record and resolves to the byte count. Data allows 65,536 bytes and cache 262,144. Validate app data before writing. |
| `strata-progress` | Listen on `window`. The event's `detail` is a native progress object. Progress is optional. Wait for the result promise even at 100%. |

Strata controls [permission lifetimes](../packages.md#native-permissions), installation identity and [storage location](../packages.md#app-storage). Preview storage disappears when the window closes. Handle rejected promises by `error.code`. `INPUT` means invalid arguments, `UNAVAILABLE` missing API, `BUSY` an outstanding page action, `DENIED` user refusal, `STOPPED` cancellation, `NATIVE` a host or process error and `STORAGE` a record error. Present messages as text. Keep Web usable.

## Updates

Add a signed [HTTPS update channel](../releases.md#updates) and use the current bridge. Check `(await Strata.ready).updates` first. The optional `version` field identifies the running release. Older packages without a channel continue to work.

```js
const check = document.querySelector("#check");
const review = document.querySelector("#review");
const note = document.querySelector("#notice");
Strata.ready.then(info => { check.disabled = !info.updates; });
check.onclick = async () => {
    try {
        const report = await Strata.checkForUpdates();
        review.hidden = report.status !== "available";
        note.textContent = report.status + " " + (report.version || "");
    } catch (error) { note.textContent = error.message; }
};
review.onclick = () => Strata.requestUpdate().catch(e => { note.textContent = e.message; });
```

Call these methods only from explicit user actions. Neither takes a URL, path, grant or command. `checkForUpdates()` requests a download for comparison and returns `{status, version}` with `current`, `available` or `cancelled`. The version may be null after cancellation. `requestUpdate()` requests a fresh check and a native review. It can return `current` or `cancelled`. Successful installation closes the old tab, so save edits before requesting a review. Handle `UPDATE`, `UNAVAILABLE` and `BUSY` errors. See [Square Lab](../apps/square-lab/index.md) for both paths.

### Save compatibility

Keep the save format stable or version it explicitly. When a release declares a top-level `[save]` table, Strata checks the existing UTF-8 record before upgrading. The table must describe an exact flat JSON object of integers. Each key accepts either a nonempty list of allowed integers or an inclusive minimum, maximum and positive step. For example, a release that reads `{"number":42}` can declare the following table.

```toml
[save]
number = { min = 0, max = 9999, step = 1 }
```

This is also the import contract. Validate every record in application code. The host does not rewrite old records or infer formats from the version number. Test absent, compatible, malformed and incompatible records, then [restore each version](../releases.md#restore-a-version) and compare both saves. The app has no API for reading recovery files.

## Rattle process and test cases

The [starter entry point](../../sdk/starter/src/main.rt) uses [byte I/O](../../platform/linux-x86_64/src/lib.rt). Strata supplies the exact UTF-8 input on stdin followed by EOF. It adds no newline. Validate the entire input in native code even when JavaScript has checked it. Write the result to stdout and exit 0. Nonzero exits reject the page promise. Each newline-terminated JSON object on stderr is a progress event, for example `{"fraction":0.5}`. Use at most 128 events. The app has 4 MiB stdout, 1 MiB stderr and 120 seconds of elapsed time. Review all [resource limits](../linux-sandbox.md#per-job-limits).

`cases.json` is a list of 1–64 records. Each case compares the exact stdout bytes and exit status. This text harness accepts UTF-8 fixtures.

```json
[
  {"mode":"square","input":"12\n","stdout":"144\n","exit":0},
  {"mode":"square","input":"3.5\n","stdout":"","exit":2}
]
```

## CLI

Use `sdk/strata [--json] COMMAND` after [setup](quickstart.md). The SDK home defaults to `~/.local/share/strata-sdk/v1` and can be selected with `STRATA_SDK_HOME`. Keep it outside both the app and Strata.

| Command | Effect |
| --- | --- |
| `contract` | Print the SDK v1 contract. |
| `new DIR [--id ID]` | Copy the starter to a new project. Only the ID changes. |
| `check DIR` | Validate manifest, target, entry point, resources and bridge. Compilation and execution are separate. |
| `publisher` | Initialize or reuse the original v1 development publisher. |
| `publisher --authority NEW_FILE` | Create a fresh [dual-signature SDK home](signing.md) and separate offline authority. |
| `rotate --authority FILE --out NEW_HOME` | Certify the next pair of signing keys in a new SDK home. |
| `resign PACKAGE --from-home PREVIOUS_HOME --output FILE` | Verify an earlier release and sign the same files using the selected newer SDK home. |
| `build DIR` | Compile Rattle, sign, verify and write `DIR/dist/ID-VERSION.strata`. Serialize stage 0 builds within one checkout. |
| `verify PACKAGE` | Authenticate the package against the SDK publisher and check its contents and compatibility. |
| `test PACKAGE --cases FILE --allow-cpu` | Verify, install temporarily and run the reviewed cases through the runtime and Linux sandbox. |
| `preview PACKAGE` | Verify, open a disposable Strata library and wait for the window to close. |

## Diagnostics

| CLI code | Recovery |
| --- | --- |
| `USAGE` | Check argument order. Put `--json` before the command. CPU tests require explicit consent. |
| `EXISTS` | Choose a fresh project directory or bump the release version. |
| `VERSION` | Check the declared SDK, protocol and action versions against the installed tools. Migrate intentionally. |
| `INVALID` | Inspect the named manifest field, resource, case or host requirement. Restore the matching bridge if changed. |
| `BUILD` | Read the compiler output, check `src/main.rt` and the pinned toolchain. |
| `TRUST` | Check the selected development home and publisher setup. Preserve existing keys. |
| `VERIFY` | Check the publisher and original artifact. Never install altered bytes. |
| `TEST` | Compare the indicated case, including its final newline and expected exit code. |
| `IO` | Check paths, access and graphical display availability for preview. |

[Agent workflow](agents.md) · [Launch protocol](../runtime.md#launch-protocol)
