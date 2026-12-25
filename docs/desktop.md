# Native desktop and UI kit

The [Rattle desktop](../desktop/src/main.rt) runs one locally signed SDK app per profile, Pore Volume and the UI kit without Python or uv. It supports five independent tabs plus a pinned library and one CPU job per window. Use `make browser` for the full library, Pressure Lab, dual signatures, HTTPS and persistent permissions. That host still needs Python. Both paths require trusted apps.

## Run on Linux x86-64

Use the [Rattle toolchain](runtime.md#setup), C++20, OpenSSL, SQLite 3 and JsonCpp development headers, GTK 3, WebKitGTK 4.1 and GIO Unix development files, a display and the [Linux sandbox prerequisites](linux-sandbox.md#requirements). Tests need Xvfb and xauth. WSLg works on Ubuntu 24.04. Build from the repository root. The [dependency script](../scripts/native-deps.sh) checks Ubuntu packages against the local APT index and extracts libzip and toml++ under `.toolchain/native`. The first build needs network access or cached packages.

```sh
make setup-native    # prepare AnTT, seccomp headers and package dependencies
make native          # build Rattle executables, GTK adapter, Linux bootstrap and theme
make test-native     # exercise the real desktop in a disposable display
make browser-native
```

1. Open **UI kit**. Select a color to see its CSS property. Apply and reset a sample app name.
2. Open **Pore Volume**. Calculate the default 4 × 3 grid and cancel. The result reports denied CPU access.
3. Try again and choose **Allow once**. Expect **2058 L**. Run again to see a fresh prompt. Choose **Until tab closes** to reuse CPU access in that tab. **Revoke CPU** clears it for future runs.
4. Press **+** or **Ctrl+T** and open another copy. A 65 × 64 grid exceeds the app limit. The first copy keeps its own inputs, result and access. Use **Ctrl+Tab** and **Ctrl+Shift+Tab** to cycle. Use the tab's close button or **Ctrl+W** to close a copy.

Closing a running tab clears its grant but keeps its original view reserved. **View task** brings it back, even after completion. Return before starting another task. **Stop** cancels the job. Closing the window cancels and reaps active work. Pore Volume usually finishes too quickly to click Stop. The [desktop test](../tests/desktop.cpp) covers the race and separately stops a longer child process.

## Try a signed app

1. Run `make browser-native`. **Install** suggests the local Square Lab 0.1.0 file. Choose **Review**, check the publisher and confirm. Open the app, enter **23** and choose **Save input**. Both **Run Web** and **Run Native CPU** give **529**. Only the latter prompts for CPU access.
2. Close all copies of the app, then choose **Update**. Review the suggested 0.2.0 file. Cancelling leaves the old copy intact. Accept and reopen. The saved number survives, the cache starts empty and CPU needs fresh approval.
3. Choose **Try 42**, save and restart with the same profile. Close the tab and choose **Restore** to switch back to 0.1.0 with **23**. Restore again to get **42**. Each successful update replaces the previous recovery point.

The demo uses the repository's [public key](../examples/square-lab/publisher.b64) and [published files](apps/square-lab/index.md) offline. The private default profile is `~/.local/share/strata-native-v1` with standard XDG settings. Use a separate private directory per app and one window per directory. To try your own compatible SDK package, supply an independently verified raw 32-byte Ed25519 key and choose the package in the file dialog.

```sh
STRATA_NATIVE_PROFILE="$HOME/.local/share/strata-native-example" \
STRATA_NATIVE_KEY="$HOME/trusted-sdk.pub" make browser-native
```

The [package adapter](../desktop/packages.cpp) supports a subset of v1 archives. It accepts SDK 1, protocol 2, actions 1, one CPU mode, one Linux x86-64 module, a short ASCII title and embedded local resources. There is no schema migration, remote fetch, GPU or key enrollment. The host ignores update URLs. The [SDK bridge](../desktop/bridge.hpp) binds a ticket to the requesting tab, exact input and mode. The [controller](../desktop/src/main.rt) consumes the ticket once. Rattle checks storage sizes and compares versions. SQLite commits the verified archive, data, cache and recovery point in one profile database. Keep the profile and checkout private and trusted.

[Native tests](../tests/native_library.hpp) cover tampering, publisher and version mismatches, rollback on write failure, quota failures and both recovery directions. [The restart check](../tests/desktop.cpp) opens the saved app in a fresh process.

## Decision

Continue migrating browser behavior to Rattle in small steps. The [stage 0 compiler](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/reference/stage0) produces standalone executables. Its current build command has no external GTK link step. The [full compiler](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle) documents C callbacks and a substantially larger bootstrap. This preview uses a process boundary. Stage 0 uses `--unproved`.

- The [Rattle view](../desktop/src/view.rt) builds the tab strip, toolbar, library cards, task controls and consent prompt. The [GTK adapter](../desktop/display.hpp) creates widgets and applies patches. GTK paints the window and WebKit paints each local page. Tab switches preserve the existing WebViews.
- The [event adapter](../desktop/gtk.cpp) sends an action and slot over a private pipe. A library refresh also sends a fixed 96-byte caption field. The controller owns the active tab, job owner, pending request and grants. It rejects invalid transitions and replies with a zero-terminated display list limited to 8 KiB. Slots cannot be recycled while their worker still has a pending completion.
- The [Linux runner](../desktop/runner.hpp) submits a fixed one-row [frame 3](runtime.md#selection-frame-3) to the same runtime as the full browser. A signed app uses a verified temporary executable and the CPU profile. The WebKit page supplies bounded input. The GTK prompt supplies consent. No WebKit message supplies a grant, path or executable. The reference page has no native bridge.
- Both hosts use the [same sandbox](../platform/linux-x86_64/isolate.cpp). The preview has no network navigation, persistent grants or separate task manager. The runner gives each stage five seconds and accepts at most 64 output bytes. Treat the checkout, including the two local pages, as trusted.
- The native path adds a C++ build and a controller process, and avoids the CPython environment, GI bindings and interpreter startup for each sandbox. GTK widgets, signals, subprocess I/O and lifetime handling still need an adapter. Keep the full host available until [migration tests](../ROADMAP.md) cover its features.

## Style source

[UI kit v1](../ui/v1/README.md) defines semantic colors and typography for GTK and WebKit. Run `make ui-bundle` to export it. The full browser keeps the app's total visible. Expand **Storage and files** for saved data, cache, location, export and import. The shared kit leaves installed signed packages unchanged.
