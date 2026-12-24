# Build and launch contract

## Setup

Use x86-64 Linux with AVX2, Bash, Git, GNU Make, GNU coreutils, awk, sed, grep, GCC, rustup and Python 3.11+. Use a project path without spaces. For the GUI on Ubuntu 24.04 use WSLg or a Linux display, `python3-gi`, `gir1.2-gtk-3.0` and `gir1.2-webkit2-4.1`. The GUI test also needs `xvfb` and `xauth`.

`make setup` needs network access. It fetches the pinned [Rattle source](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56) under `.toolchain/`, installs Rust nightly 2026-08-15 and its Linux musl target through user rustup, then builds AnTT with Cargo. The default Rust toolchain is unchanged. Further builds and launches can run offline.

`make runtime`, `make pore-volume` and `make echo` build separate ELF files in `build/linux-x86_64/`. The official [stage 0 compiler](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/reference/stage0) compiles each Rattle program with a minimal local `core` in `platform/linux-x86_64/`. It supplies single-byte Linux I/O and the required language items. This avoids building the full standard library. See `build/<name>.log` for progress.

The build rejects skipped definitions and code stubs. Stage 0 uses `--unproved` and omits checks such as borrow checking. Passing tests provide no formal safety guarantee. The full self-hosted compiler has not been built or tested here.

## One launch

1. The host looks up a trusted local directory in `registry.toml` and reads its `app.toml`. The browser loads only the registered local HTML. The page submits a string through `window.webkit.messageHandlers.strata.postMessage`. It cannot choose a command, executable, or grant. The native CPU switch resets when the tab reloads.
2. `host/launcher.py` identifies the host OS and architecture. It requires both a platform adapter and an exact manifest variant. There is no cross-platform fallback. WSL 2 reports Linux. Windows and macOS selection and refusal are tested with simulated platform values only.
3. The host sends three bytes followed by the app payload to `strata-runtime` over stdin, then closes the pipe. The header is protocol version (1), requested capability (1 for CPU) and grant (0 or 1). The runtime accepts 1 through 1024 payload bytes. Exit codes are 0 for approval, 64 for a malformed request, 65 for denial, 66 for oversized input and 74 for I/O failure.
4. Only on approval does the Python process adapter start the selected executable with the original payload. Each subprocess has a five-second timeout. The browser waits on a worker thread and passes the exit code and UTF-8 output or a launch error to `window.onStrataResult`. The CLI forwards the app streams and exit code.

This is an admission check for trusted programs. Both processes retain the user's OS permissions. The CPU grant does not restrict other system calls or prevent direct execution. No third-party content, package installation or isolation is supported.

## Extending Strata

Build a new app independently, add its target-specific binary name to its manifest, and register the directory. Include an `index.html` for the browser. The tests register `tests/echo` temporarily and send the same input to two native apps without changing the runtime.

Next steps include a package identity and permission model, an offline job queue with cancellation, OS isolation and quotas before third-party code, and separate native adapters once Rattle supports more targets.
