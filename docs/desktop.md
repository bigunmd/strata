# Native desktop and UI kit

The [native preview](../desktop/gtk.cpp) runs the bundled Pore Volume app and UI kit without Python or uv. The full browser still uses Python for packages, profiles, updates, jobs and multi-tab behavior. Use `make browser` for Pressure Lab. Neither browser is intended for untrusted code.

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
3. Try again and choose **Allow once**. Expect **2058 L**. Each run needs a fresh grant. A 65 × 64 grid exceeds the app limit.
4. Switch back to **App library** or close the window. An in-flight example finishes under its timeout before the controller exits.

## Decision

Continue migrating browser behavior to Rattle in small steps. The [stage 0 compiler](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/reference/stage0) produces standalone executables. Its current build command has no external GTK link step. The [full compiler](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle) documents C callbacks and a substantially larger bootstrap. This preview uses a process boundary. Stage 0 uses `--unproved`.

- The GTK executable starts the persistent [Rattle controller](../desktop/src/main.rt). GTK forwards one-byte events over private pipes. Rattle selects the initial page and handles navigation, pending consent, refusal, one-shot launch, completion and shutdown. Invalid transitions are rejected. This is a Rattle event callback across processes, without an in-process C ABI callback.
- The [Linux runner](../desktop/runner.hpp) submits a fixed one-row [frame 3](runtime.md#selection-frame-3) to the same runtime as the full browser. Its only native target is the trusted bundled example. The WebKit page supplies bounded input. The GTK prompt supplies consent. No WebKit message supplies a grant, path or executable. The reference page has no native bridge.
- Both hosts use the [same sandbox](../platform/linux-x86_64/isolate.cpp). The preview has no package installer, network navigation, saved permissions, task manager or profile writes. Treat the checkout, including the two local pages, as trusted.
- The native path adds a C++ build and a controller process, and avoids the CPython environment, GI bindings and interpreter startup for each sandbox. GTK widgets, signals, subprocess I/O and lifetime handling still need an adapter. Keep the full host available until [migration tests](../ROADMAP.md) cover its features.

## Style source

[UI kit v1](../ui/v1/README.md) defines semantic colors and typography for GTK and WebKit. Run `make ui-bundle` to export it. The full browser keeps the app's total visible. Expand **Storage and files** for saved data, cache, location, export and import. The shared kit leaves installed signed packages unchanged.
