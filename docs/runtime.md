# Build and launch contract

## Setup

Use x86-64 Linux with AVX2, Git, Bash, Make, GNU utilities, GCC, G++ with OpenMP, curl, pkg-config, rustup and uv. The project path must have no spaces. For Ubuntu 24.04 the GUI needs a Linux display (WSLg works), GTK 3, WebKitGTK 4.1 and their typelibs, GLib and Cairo development files, and GIRepository 2.0. Tests use Xvfb and xauth. CUDA execution needs a compatible NVIDIA driver exposed as `libcuda.so.1`. The build does not require nvcc.

Run `make setup` once with network access. Run `make browser` or `make test` offline after setup.

- `scripts/python.sh` bootstraps a local uv 0.14.0 in `.toolchain/` from an existing uv. It installs the CPython version in `.python-version` through user-managed uv without creating bin links. The project pins CPython 3.15.3, PyGObject 3.58.2 and Pycairo 1.29.2 via `pyproject.toml` and `uv.lock`. Python bindings are built for that ABI in `.venv/`. GTK and WebKitGTK remain system libraries. If GI headers are missing on Ubuntu 24.04, setup obtains a matching development package from Ubuntu, checks its hash against the local APT index and extracts it under `.toolchain/gi`. No system packages are installed.
- `scripts/setup.sh` prepares the pinned [Rattle source](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56) and builds AnTT via Cargo. User rustup provides nightly 2026-08-15 with the Linux musl target. The default Rust toolchain stays unchanged.
- `make runtime`, `make pore-volume` and `make echo` independently compile Rattle through [stage 0](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/reference/stage0). A minimal local core in `platform/linux-x86_64/` supplies byte I/O and required language items. Builds reject skipped items and stubs. The full self-hosted compiler is not used. Stage 0 omits borrow checking and program proofs.
- `make pressure` builds the app's three C++ helpers for OpenMP and the CUDA Driver API. Numerical code and its UI live entirely under `examples/pressure-lab/`. The browser and Rattle gate handle no simulation parameters. The [package workflow](packages.md) builds and signs the example independently. The browser starts without the example or its build files.

To check the active interpreter and bindings after setup:

```sh
.toolchain/uv-dist/bin/uv run --locked --offline python -c 'import sys, gi; print(sys.version, gi.__version__, gi._gi.__file__)'
```

## Launch protocol

1. The browser resolves a `strata://` ID to a verified installed package or a bundled example from `registry.toml`. Only these local pages receive a message handler. The native library handles installation and removal. The host rejects external navigation and derives the app identity and grants from the active tab. The page can supply input and a declared mode, never an executable or grant.
2. `host/launcher.py` looks up the exact platform and binary in `app.toml`. The host requires a platform adapter and never falls back to a different OS. WSL 2 reports Linux. Tests simulate macOS and Windows selection and refusal.
3. The host sends three header bytes and the original payload to the Rattle process. The header contains a protocol version, one requested capability, and its actual grant or zero. Version 1 accepts CPU (1). Version 2 supports CPU (1) or GPU (2) per manifest mode. Rattle requires an exact grant and 1–1024 payload bytes. Exit codes are 0 for approval, 64 for invalid input, 65 for denial, 66 for oversize and 74 for I/O error.
4. On approval the host runs the selected executable from the verified package or bundled build with the original input and no shell. Runtime and v1 executables have a five-second timeout. Version 2 has a 120-second timeout and streams JSON events on stderr, with a binary result on stdout. The UI receives that result as base64. Errors are reported without substituting another solver.

## Lifetime and isolation

The browser window retains the latest v2 job per app in memory and accepts one active v2 job at a time. Closing a tab destroys its WebKit view and resets grants for future launches. A running native job keeps its original authorization. Reopening retrieves the same ID, inputs, progress and result. In a comparison only the currently executing native job survives tab closure. The tab owns the Web Worker and remaining comparison queue. Closing the whole window discards the session, and Python may wait for an already running subprocess to finish. There is no durable job store.

The executable and local app files must be trusted. This is a launch policy, with no OS sandbox, syscall restrictions, resource quotas or device isolation. A GPU grant authorizes a CUDA helper that also runs host code. Direct execution outside Strata bypasses the gate. Downloaded packages and untrusted pages are unsupported.
