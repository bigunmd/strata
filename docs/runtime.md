# Build and launch contract

## Setup

Use Linux x86-64 with AVX2, Bash, Git, GNU utilities, Make, curl, pkg-config, rustup, GCC with C++20 and OpenMP, Perl, jq and OpenSSL development headers. The checkout path must have no spaces. See [desktop dependencies](desktop.md#run-on-linux-x86-64) for GTK, WebKit, SQLite and JsonCpp. Tests need Xvfb and xauth. See [Linux sandbox v1](linux-sandbox.md#requirements) for user namespaces and systemd. CUDA requires the reviewed module and NVIDIA WSL driver files. No nvcc is required.

Run `make setup` once with network access. Browser, signing, packaging and tests run offline after setup. Use `make test-https` separately for a live check of the Square Lab releases. Only the optional [demo server](packages.md#try-local-links) uses uv and CPython 3.15.3.

- `scripts/setup.sh` prepares the pinned [Rattle source](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56) and builds AnTT via Cargo. User rustup provides nightly 2026-08-15 with the Linux musl target. The default Rust toolchain stays unchanged.
- `make runtime`, `make pore-volume` and `make echo` independently compile Rattle through [stage 0](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/reference/stage0). A minimal local core in `platform/linux-x86_64/` supplies byte I/O and required language items. Builds reject skipped items and stubs. The full self-hosted compiler is not used. Stage 0 omits borrow checking and program proofs.
- `make pressure` builds the app's three C++ helpers for OpenMP and the CUDA Driver API. Numerical code and its UI live entirely under `examples/pressure-lab/`. The browser and Rattle gate handle no simulation parameters. The [package workflow](packages.md) builds and signs the example independently. The browser starts without the example or its build files.

## Launch protocol

1. A registered page can request a mode and input. The browser binds the request to the current app and tab. The [GTK dialog](../desktop/src/view.rt) collects the user’s selection before a calculation starts.
2. The [host](../desktop/bridge.hpp) obtains the actual target and checks for a local runtime adapter. It uses the bundled CPU module or rechecks the signed package, including its identity, file inventory and platform compatibility. WSL 2 reports Linux.
3. The [encoder](../desktop/runner.hpp) keeps a private list of file references and sends **all** declared variants to [Rattle](../runtime/src/selection.rt). Rattle matches the exact mode and platform, checks file availability, permission and payload, then returns one row ID or a reason for denial.
4. Only a successful, well-formed reply can start a process. The host resolves the ID against the same list, rejects foreign or unavailable files and passes the checked bytes without a shell. The [sandbox adapter](../platform/linux-x86_64/isolate.cpp) binds the approved file into a private read-only root. Installed apps use a temporary file under the package lock. The runtime and bundled apps have five-second timeouts. Packaged jobs have a 120-second timeout and stream progress events.

### Native actions

A signed protocol 2 manifest can opt into `actions = 1` and add a display `label` to each mode. The page sends `authorize` with an ordered list of unique native mode IDs and one input string. The host resolves the required capabilities from that manifest. [Access](../desktop/bridge.hpp) binds a fresh ticket to the selected modes, their order, the exact input and one live tab. Each `run` consumes one matching launch. The last launch or `finish` retires the ticket. The host still checks the installation instance and the launcher rechecks package identity. Every native run passes through Rattle.

Each [tab](../desktop/gtk.cpp) owns its WebKit message handler and action ticket. [Remembered grants](../desktop/packages.cpp) live in the private library database and bind the app ID, publisher, policy and exact archive. Reinstalling resets them even for identical bytes. The host rechecks grants on action and launch requests. The native [library](packages.md#native-permissions) can revoke a capability across tabs, including pending launches. Earlier protocol 2 packages use explicit tab or installation access. Bundled protocol 1 prompts directly on submit.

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
- The catalog contains no filenames or commands. Its order fixes the one-based IDs for this request. The payload limit is 1-1,024 bytes. The host rejects oversized page requests before launch. Approved payloads are never truncated.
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

See the [wire tests](../tests/native_core.cpp) and [host behavior tests](../tests/native_core.cpp).

### Storage frame 4

The host submits `[4, slot, length_lo, length_mid, length_hi]` followed by EOF. The little-endian 24-bit length counts the UTF-8 bytes of a complete replacement. [Rattle](../runtime/src/storage.rt) returns the three-byte little-endian limit on success, status 64 for malformed input, or 75 for an oversized record. A zero-length query gives the limit for the library. Slot 1 stores data (65,536 bytes) and slot 2 stores cache (262,144 bytes). The [adapter](../desktop/packages.cpp) owns all file access. A storage decision cannot launch an app.

### Local update frame 5

For the [native browser](desktop.md), the adapter verifies each required signature before requesting an update. It sends `[5, same_app, same_publisher]` with two Boolean bytes followed by three pairs of unsigned 24-bit little-endian values. Each pair gives the installed and proposed components in major, minor, patch order. Components are bounded at 999999. [Rattle](../runtime/src/release.rt) requires EOF and a strictly newer version. It returns byte `5` on success, status 64 on malformed frames, 76 on identity mismatch or 77 on a non-increasing version. Only a separate, explicitly confirmed recovery operation can switch back to the previous snapshot.

## Lifetime and isolation

The [Rattle controller](../desktop/src/main.rt) tracks five app tabs, a Task Manager tab and one native job. Closing the owner tab hides its page and clears temporary grants. **View** returns to its original job and page. No task survives a full window exit. [Task Manager](desktop.md#task-manager) keeps ten native launches for this session.

**Stop** retires pending launches and requests cancellation. The [Linux runner](../desktop/runner.hpp) owns the process group, checks cancellation before spawn and during stream reads, terminates the group and reaps its leader. Partial output is discarded. Driver cleanup can take longer. Only install trusted apps. Review the [sandbox limits](linux-sandbox.md) and [release policy](releases.md).
