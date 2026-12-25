# Build your first app

Square Lab squares a number twice, once in JavaScript and once in Rattle. You will build it outside the Strata checkout, sign it locally and open it without changing the browser.

## 1. Prepare Strata

Use Linux x86-64 or Ubuntu 24.04 under WSL 2. Check the [toolchain and display requirements](../runtime.md#setup) and [native sandbox requirements](../linux-sandbox.md#requirements). A graphical display is only needed for preview. Start at the root of the Strata checkout and keep this shell open.

```sh
make setup
make all
```

Setup needs network access once. The SDK uses the checkout's pinned tools. No global SDK installation is required.

## 2. Create a workspace

```sh
SDK="$PWD/sdk/strata"
WORK=$(mktemp -d)
export STRATA_SDK_HOME="$WORK/developer"
APP="$WORK/square-lab"
PKG="$APP/dist/square-lab-0.1.0.strata"
printf 'Workspace: %s\n' "$WORK"
"$SDK" new "$APP"
"$SDK" check "$APP"
```

The check reports `square-lab`, `0.1.0` and `linux-x86_64`. It validates the project layout without compiling or executing the app. Explore [app.toml](../../sdk/starter/app.toml), [the UI](../../sdk/starter/app.js) and [the calculation](../../sdk/starter/src/main.rt).

## 3. Sign and verify

Review the starter before signing. This command creates an SDK-only development key and trusted public key in the temporary workspace. The regular browser library remains unchanged.

```sh
"$SDK" publisher
"$SDK" build "$APP"
"$SDK" verify "$PKG"
```

Check that the package digest and publisher match across both results. Keep the developer directory private and outside the app. For ongoing work choose a persistent SDK home before creating a key. A temporary workspace may disappear on reboot.

## 4. Run the trusted example

```sh
"$SDK" test "$PKG" --cases "$APP/cases.json" --allow-cpu
"$SDK" preview "$PKG"
```

The test explicitly permits CPU execution for these cases. Expect `"passed": 5`. Preview opens a separate temporary library without saved permissions.

- Choose **Run Web**. The default input `12` gives `144` without a prompt.
- Choose **Run Native CPU** and decline. Check that Web still works.
- Choose **Run Native CPU** again. Select CPU and **Allow once**. The result shows `144` and **Native CPU · Rattle**.
- Close a tab during a native job and use Task Manager to return to the same calculation. A completed tab closes normally. Close the window to discard the preview library.

## 5. Make it yours

Change the title in `app.toml`, the page heading in `index.html` and the app version to `0.1.1`. Run `check` and `build` again, then use `$APP/dist/square-lab-0.1.1.strata` for the remaining steps. The previous release stays intact.

For a calculation change, update `app.js`, `src/main.rt` and [cases.json](../../sdk/starter/cases.json) together. Keep the input grammar and limits consistent in both implementations. Keep `strata.js` unchanged. A new project can use `new DIRECTORY --id my-app` to select another package ID.

[API and troubleshooting](reference.md) · [Agent workflow](agents.md)
