# Native desktop and UI kit

The [Rattle desktop](../desktop/src/main.rt) runs the bundled Pore Volume app and UI kit without Python or uv. It supports five independent tabs plus a pinned library and one CPU job per window. Use `make browser` for signed packages, Pressure Lab, persistent permissions and user profiles. That host still needs Python. Both paths require trusted apps.

## Run on Linux x86-64

Use the [Rattle toolchain](runtime.md#setup), C++20, OpenSSL development headers, GTK 3, WebKitGTK 4.1 and GIO Unix development files, a display and the [Linux sandbox prerequisites](linux-sandbox.md#requirements). Tests need Xvfb and xauth. WSLg works on Ubuntu 24.04. Build from the repository root.

```sh
make setup-native    # prepare AnTT and seccomp headers once
make native          # build Rattle executables, GTK adapter, Linux bootstrap and theme
make test-native     # exercise the real desktop in a disposable display
make browser-native
```

1. Open **UI kit**. Select a color to see its CSS property. Apply and reset a sample app name.
2. Open **Pore Volume**. Calculate the default 4 × 3 grid and cancel. The result reports denied CPU access.
3. Try again and choose **Allow once**. Expect **2058 L**. Run again to see a fresh prompt. Choose **Until tab closes** to reuse CPU access in that tab. **Revoke CPU** clears it for future runs.
4. Press **+** or **Ctrl+T** and open another copy. A 65 × 64 grid exceeds the app limit. The first copy keeps its own inputs, result and access. Use **Ctrl+Tab** and **Ctrl+Shift+Tab** to cycle. Use the tab's close button or **Ctrl+W** to close a copy.

Closing a running tab clears its grant but keeps its original view reserved. **View task** brings it back, even after completion. Return before starting another task. **Stop** cancels the job. Closing the window cancels and reaps active work. Pore Volume usually finishes too quickly to click Stop. The [desktop test](../tests/desktop.cpp) covers the race and separately stops a longer child process.

## Decision

Continue migrating browser behavior to Rattle in small steps. The [stage 0 compiler](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/reference/stage0) produces standalone executables. Its current build command has no external GTK link step. The [full compiler](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle) documents C callbacks and a substantially larger bootstrap. This preview uses a process boundary. Stage 0 uses `--unproved`.

- The [Rattle view](../desktop/src/view.rt) builds the tab strip, toolbar, library cards, task controls and consent prompt. The [GTK adapter](../desktop/display.hpp) creates widgets and applies patches. GTK paints the window and WebKit paints each local page. Tab switches preserve the existing WebViews.
- The [event adapter](../desktop/gtk.cpp) sends two bytes per event over a private pipe for the action and slot. The controller owns the active tab, job owner, pending request and grants. It rejects invalid transitions and replies with a zero-terminated display list limited to 8 KiB. Slots cannot be recycled while their worker still has a pending completion.
- The [Linux runner](../desktop/runner.hpp) submits a fixed one-row [frame 3](runtime.md#selection-frame-3) to the same runtime as the full browser. Its only native target is the trusted bundled example. The WebKit page supplies bounded input. The GTK prompt supplies consent. No WebKit message supplies a grant, path or executable. The reference page has no native bridge.
- Both hosts use the [same sandbox](../platform/linux-x86_64/isolate.cpp). The preview has no package installer, network navigation, persistent grants, separate task manager or profile writes. The runner gives each stage five seconds and accepts at most 64 output bytes. Treat the checkout, including the two local pages, as trusted.
- The native path adds a C++ build and a controller process, and avoids the CPython environment, GI bindings and interpreter startup for each sandbox. GTK widgets, signals, subprocess I/O and lifetime handling still need an adapter. Keep the full host available until [migration tests](../ROADMAP.md) cover its features.

## Style source

[UI kit v1](../ui/v1/README.md) defines semantic colors and typography for GTK and WebKit. Run `make ui-bundle` to export it. The full browser keeps the app's total visible. Expand **Storage and files** for saved data, cache, location, export and import. The shared kit leaves installed signed packages unchanged.
