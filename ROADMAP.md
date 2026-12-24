# Strata roadmap

Prefer Rattle for platform decisions. Move one decision at a time and keep shipping user features in parallel. Check off each item with a link to its test or a reproducible demo.

## Starting point

On Linux x86-64, the [Rattle runtime](runtime/src/main.rt) checks protocol, grants and input length. [Stage 0](scripts/build.sh) uses `--unproved`. There is no formal verification or OS sandbox.

The [Python host](host/launcher.py) selects and starts processes. [GTK and WebKit](browser/window.py) display JavaScript apps. [Pressure Lab](examples/pressure-lab/README.md) compares a Web Worker with C++/OpenMP and CUDA. [Signed packages](docs/packages.md) support trusted local apps and a loopback link demo only.

## Next platform steps

- [ ] Extend the [launch test table](tests/test_launch.py) across both protocols, missing or mismatched CPU/GPU grants, malformed headers and payloads of 0, 1, 1,024 and 1,025 bytes. Assert the expected status and zero app starts on denial.
- [ ] Specify a versioned request. The page supplies mode and input only. Python supplies normalized modes, variant IDs and requirements from a verified manifest, the detected target, adapter availability, grants and limits. Include examples for unsupported targets and missing variants.
- [ ] Have Rattle return approval with one exact variant ID or a denial reason. Python resolves only that ID in the same verified package and launches with the checked input. Reject invalid replies. Never accept commands or paths from a page.
- [ ] Compare Python and Rattle decisions on the same fixtures without launching twice. Resolve differences, then remove duplicate Python policy while retaining package verification and OS adapters.

## First user priority: storage and permissions

- [ ] Show package, saved data and cache sizes separately per app, alongside limits and grants. Clearing cache preserves saves. Revoking CPU or GPU blocks the next matching launch.
- [ ] Add app-scoped storage APIs. Reject writes over quota without damaging the previous save. Label which limits apply only to API calls.
- [ ] Save a Pressure Lab scenario. After a browser restart, restore grid, steps and well pressures with native grants off. Export and import only through user-selected files. Invalid imports leave the current scenario intact.
- [ ] Preview removal sizes and keep saved data by default. Test cancellation, explicit deletion and recovery after reinstall by the same publisher. Never restore permissions.

## Jobs and isolation

- [ ] Add progress and cancellation to [native jobs](host/jobs.py). Reopen a tab to the same job ID. Cancelling stops the process, frees resources and allows another run.
- [ ] Before running untrusted third-party code, enforce Linux filesystem and network isolation plus CPU, memory, disk and time limits. Test direct OS access outside the storage API. Refuse launch when enforcement is unavailable.
- [ ] Evaluate GPU access separately. Keep untrusted GPU jobs disabled until device access, resource limits and cleanup on cancellation are demonstrably enforced.

## Delivery and portability

- [ ] Publish a versioned SDK contract. An independent sample builds and runs without browser changes. Unsupported versions fail with a specific reason.
- [ ] Extend link delivery beyond localhost. Require user confirmation, publisher trust, signature, integrity and platform checks. Failed updates preserve the installed version and data.
- [ ] Track [Windows x86-64 and macOS ARM64/x86-64](host/targets.py) separately. Each needs a working Rattle build path, OS adapter and native install, launch, denial and cancellation tests. WSL 2 counts as Linux.

## Independent GUI experiment

- [ ] Try a Rattle entry point with GTK and WebKit through FFI or a thin adapter. Open a window, handle a click in a Rattle callback and exit cleanly. Compare build complexity and remaining glue with Python. Record whether to migrate, narrow the adapter or defer. No milestone depends on this experiment.
