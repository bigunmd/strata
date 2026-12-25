# Build and launch contract

## Setup

Use x86-64 Linux with AVX2, Git, Bash, Make, GNU utilities, GCC, G++ with C++20 and OpenMP, OpenSSL development headers, curl, pkg-config, rustup and uv. The project path must have no spaces. For Ubuntu 24.04 the GUI needs a Linux display (WSLg works), GTK 3, WebKitGTK 4.1 and their typelibs, GLib and Cairo development files, and GIRepository 2.0. Tests use Xvfb and xauth. Native execution requires [Linux sandbox v1](linux-sandbox.md#requirements). CUDA requires the reviewed module and compatible NVIDIA WSL driver files. The build does not require nvcc.

For a Python-free subset, see the [native desktop preview](desktop.md). Run `make setup` once with network access. Run `make browser` or `make test` offline after setup.

- `scripts/python.sh` bootstraps a local uv 0.14.0 in `.toolchain/` from an existing uv. It installs the CPython version in `.python-version` through user-managed uv without creating bin links. The project pins CPython 3.15.3, PyGObject 3.58.2 and Pycairo 1.29.2 via `pyproject.toml` and `uv.lock`. Python bindings are built for that ABI in `.venv/`. GTK and WebKitGTK remain system libraries. If GI headers are missing on Ubuntu 24.04, setup obtains a matching development package from Ubuntu, checks its hash against the local APT index and extracts it under `.toolchain/gi`. No system packages are installed.
- `scripts/setup.sh` prepares the pinned [Rattle source](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56) and builds AnTT via Cargo. User rustup provides nightly 2026-08-15 with the Linux musl target. The default Rust toolchain stays unchanged.
- `make runtime`, `make pore-volume` and `make echo` independently compile Rattle through [stage 0](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/reference/stage0). A minimal local core in `platform/linux-x86_64/` supplies byte I/O and required language items. Builds reject skipped items and stubs. The full self-hosted compiler is not used. Stage 0 omits borrow checking and program proofs.
- `make pressure` builds the app's three C++ helpers for OpenMP and the CUDA Driver API. Numerical code and its UI live entirely under `examples/pressure-lab/`. The browser and Rattle gate handle no simulation parameters. The [package workflow](packages.md) builds and signs the example independently. The browser starts without the example or its build files.

To check the active interpreter and bindings after setup:

```sh
.toolchain/uv-dist/bin/uv run --locked --offline python -c 'import sys, gi; print(sys.version, gi.__version__, gi._gi.__file__)'
```

## Launch protocol

1. A registered page can request a mode and input. The browser binds the request to the current app and tab. The [GTK dialog](../browser/permissions.py) collects the user’s selection before a calculation starts.
2. The [host](../host/launcher.py) obtains the actual target and checks for a local runtime adapter. It reads a trusted bundled manifest or locks and rechecks the signed package, including its identity, file inventory and platform compatibility. WSL 2 reports Linux.
3. The [encoder](../host/selection.py) keeps a private list of file references and sends **all** declared variants to [Rattle](../runtime/src/selection.rt). Rattle matches the exact mode and platform, checks file availability, permission and payload, then returns one row ID or a reason for denial.
4. Only a successful, well-formed reply can start a process. The host resolves the ID against the same list, rejects foreign or unavailable files and passes the checked bytes without a shell. The [sandbox adapter](../platform/linux-x86_64/isolate.cpp) binds the approved file into a private read-only root. Installed apps use a temporary file under the package lock. The runtime and bundled apps have five-second timeouts. Packaged jobs have a 120-second timeout and stream progress events.

### Native actions

A signed protocol 2 manifest can opt into `actions = 1` and add a display `label` to each mode. The page sends `authorize` with an ordered list of unique native mode IDs and one input string. The host resolves the required capabilities from that manifest. [Access](../host/access.py) binds a fresh ticket to the selected modes, their order, the exact input and one live tab. Each `run` consumes one matching launch. The last launch or `finish` retires the ticket. The host still checks the installation instance and the launcher rechecks package identity. Every native run passes through Rattle.

Each [tab](../browser/tab.py) owns its WebKit message handler and action ticket. [Remembered grants](../host/grants.py) live in a separate profile directory, keyed by app ID and bound to the full publisher fingerprint, package digest and Linux file instance (device, inode, change time). An instance change prompts again even for identical bytes. The host rechecks grants on action and launch requests. The native [library](packages.md#native-permissions) can revoke a capability across tabs, including pending launches. Earlier protocol 2 packages use explicit tab or installation access. Bundled protocol 1 prompts directly on submit.

### Selection frame 3

This private host-to-runtime format is independent of the package format and app protocol. Each invocation handles one request. Fields are unsigned bytes unless specified otherwise.

| In order | Encoding |
| --- | --- |
| Header | Frame version `3`, app protocol, target, adapter mask, grant mask, row count (1-64) |
| Requested mode | Length followed by 0-63 ASCII bytes |
| Each variant | Mode in the same format, target, required capability, file present (0 or 1) |
| Payload | Little-endian 16-bit length, exactly that many bytes, then EOF |

- Target bits are Linux x86-64 (1), Windows x86-64 (2), macOS arm64 (4) and macOS x86-64 (8). Each target is one bit. Only Linux has a working adapter. The host cannot invoke a missing adapter. Simulated masks in tests exercise policy only.
- App protocol 1 uses an unnamed CPU mode. Protocol 2 names match `[a-z][a-z0-9-]{0,62}`. Each row requires CPU (1) or GPU (2). Independent grants can combine to 3. A grant for one capability cannot substitute for the other.
- The catalog contains no filenames or commands. Its order fixes the one-based IDs for this request. The payload limit is 1-1,024 bytes. The host sends at most 1,025 bytes so an oversized request is rejected. Approved payloads are never truncated.
- Exit 0 must return exactly `[3, row_id]` on stdout. For example, given a Windows CPU row followed by a Linux CPU row for the requested mode, Linux with CPU access returns `[3, 2]`. With only the Windows row it returns status 69. Requesting Windows with only the Linux adapter returns 70.

| Exit | Reason |
| --- | --- |
| 64 | Malformed request, invalid app protocol or empty input |
| 65 / 67 | CPU / GPU permission denied |
| 66 | Input too long |
| 68 / 69 | Unknown mode / no variant for this target |
| 70 / 71 | No runtime adapter / missing executable |
| 72 / 73 | Invalid target / ambiguous match |
| 74 | Runtime I/O failure |

Older running hosts still send a three-byte header (app protocol 1 or 2, requested capability, individual grant) and payload. [The compatibility reader](../runtime/src/main.rt) returns status only, including 65 for either denied capability. New hosts send frame 3 for launch decisions and never retry a refusal with the older format. Existing packages need no rebuild. Restart an older host to use the new selection policy.

See the [wire tests](../tests/test_runtime_frame.py) and [host behavior tests](../tests/test_module_choice.py).

### Storage frame 4

The host submits `[4, slot, length_lo, length_mid, length_hi]` followed by EOF. The little-endian 24-bit length counts the UTF-8 bytes of a complete replacement. [Rattle](../runtime/src/storage.rt) returns the three-byte little-endian limit on success, status 64 for malformed input, or 75 for an oversized record. A zero-length query gives the limit for the library. Slot 1 stores data (65,536 bytes) and slot 2 stores cache (262,144 bytes). The [adapter](../host/storage.py) owns all file access. A storage decision cannot launch an app.

### Local update frame 5

For the [native preview](desktop.md), the adapter verifies both signatures before requesting an update. It sends `[5, same_app, same_publisher]` with two Boolean bytes followed by three pairs of unsigned 24-bit little-endian values. Each pair gives the installed and proposed components in major, minor, patch order. Components are bounded at 999999. [Rattle](../runtime/src/release.rt) requires EOF and a strictly newer version. It returns byte `5` on success, status 64 on malformed frames, 76 on identity mismatch or 77 on a non-increasing version. Only a separate, explicitly confirmed recovery operation can switch back to the previous snapshot.

## Lifetime and isolation

The window keeps one active native task and the latest job per app in memory. The separate **Task Manager** window shows the newest job. Closing it only hides the manager. Its timer includes admission and cleanup. Progress comes from valid numeric `fraction` events in [0, 1]. Until one arrives the bar pulses. A reported 100% does not complete the job. Strata waits for the process exit and result.

Switching tabs keeps each WebKit view alive. The host routes events by the owning tab ID. Closing a tab destroys its view and temporary grants. **Return to app** can attach a replacement tab to the same job, inputs, progress and result without changing a sibling tab. The host never restores an earlier installation’s job into a replacement package. The tab owns the Web Worker and the rest of the comparison queue. Closing the window stops the active native task and waits for cleanup. There is no durable job store.

**Stop** targets a job ID in this window. The [Linux adapter](../host/linux_process.py) starts each admission or app process in a separate session. The worker checks for cancellation before spawn and while draining both output streams. It signals only its own process group with SIGKILL before reaping the leader. This is a forced stop. A task that has already completed in the worker keeps its outcome even if GTK has not displayed it yet. The [job controller](../host/jobs.py) reports cancellation after releasing the package lock and temporary executable, discards partial output and ignores late events. Cancelling also retires unused launches in the action.

The sandbox blocks process forks and session changes. A [test](../tests/test_linux_sandbox.py) checks scope cleanup on cancellation. Stopping cannot undo file writes or guarantee when a device driver will reclaim every GPU resource.

Use trusted apps only. The [sandbox policy and limits](linux-sandbox.md) cover native app processes started by Strata. The GPU profile shares the host driver. Direct execution outside Strata bypasses these controls. Only trusted local files and the [loopback demo](packages.md#try-local-links) are supported.
