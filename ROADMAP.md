# Strata roadmap

Prefer Rattle for platform decisions. Move one decision at a time and keep shipping user features in parallel. Check off each item with a link to its test or a reproducible demo.

## Starting point

On Linux x86-64, the [Rattle runtime](runtime/src/main.rt) selects the module and checks protocol, grants and input length. [Stage 0](scripts/build.sh) uses `--unproved`. The [Linux sandbox](docs/linux-sandbox.md) applies after admission. There is no formal verification.

The [Python host](host/launcher.py) verifies the package. Both desktop paths use the [native isolation adapter](platform/linux-x86_64/isolate.cpp). [GTK and WebKit](browser/window.py) display JavaScript apps. [Pressure Lab](examples/pressure-lab/README.md) compares a Web Worker with C++/OpenMP and CUDA. [Signed packages](docs/packages.md) support trusted apps installed from files or HTTPS.

## Launch decisions in Rattle

- [x] Capture allowed and denied requests for both app protocols, including grant mismatches and size boundaries. [Baseline tests](tests/test_module_choice.py)
- [x] Specify the [bounded selection frame](docs/runtime.md#selection-frame-3) and test malformed requests, missing builds and unsupported adapters. [Wire tests](tests/test_runtime_frame.py)
- [x] Return a single variant ID or denial reason from [Rattle](runtime/src/selection.rt). The [host](host/selection.py) keeps paths private and rejects invalid replies.
- [x] Compare the old and new selectors before removing Python selection. All 128 comparisons agreed. Keep the [same behavior tests](tests/test_module_choice.py) for future changes.

## First user priority: storage and permissions

- [x] Show package, saved data, cache, limits and exact total bytes per installed app in the [library](browser/library.py). [Clear cache without losing saves](examples/pressure-lab/tests/browser_saves.py).
- [x] Scope the [storage API](docs/packages.md#app-storage) by profile, publisher and app. [Test](examples/pressure-lab/tests/test_storage.py) quota enforcement and failed replacements.
- [x] [Restart Pressure Lab](examples/pressure-lab/tests/browser_saves.py) with saved grid, steps and well pressures. Keep native grants off and measurements empty.
- [x] Preview removal sizes and keep saved data by default. [Test cancellation, deletion and recovery](examples/pressure-lab/tests/browser_saves.py) after reinstall by the same publisher.
- [x] Show the data path, open the folder and [move one app's records](examples/pressure-lab/tests/test_locations.py) between volumes with a return to default. Keep the location across restarts.
- [x] [Export a save](examples/pressure-lab/tests/browser_locations.py) to a user-selected new file without cache, keys or permissions.
- [x] [Import a selected JSON save](examples/pressure-lab/tests/browser_consent.py) after schema checks and confirmation. Keep current settings on cancellation and write failures.
- [x] Show grants on the app card and [revoke remaining launches](examples/pressure-lab/tests/test_import_access.py) without losing the tab.
- [x] Explain native modes at install time. [Ask once per action or tab](examples/pressure-lab/tests/browser_consent.py), support independent CPU and GPU choices in a single comparison prompt, keep Web available and reset grants on replacement.
- [x] [Remember CPU and GPU separately](examples/pressure-lab/tests/test_grants.py) for a verified installation, revoke across tabs and reset on reinstall.

## Tabs, jobs and isolation

- [x] [Keep independent app tabs](examples/pressure-lab/tests/browser_tabs.py), open the library and standalone Task Manager from the menu and reconnect a closed owner without overwriting a sibling tab.

- [x] [Monitor and stop native tasks](examples/pressure-lab/tests/browser_tasks.py). Reopen the same job, stop the process group, release the package and run again. [Test startup and completion races](examples/pressure-lab/tests/test_jobs.py).
- [x] [Apply Linux isolation](tests/test_linux_sandbox.py) to native processes. Deny filesystem writes, restrict reads, block sockets and limit CPU, memory, tasks, elapsed time and output. Refuse launch without enforcement.
- [x] Limit [WSL GPU access](docs/linux-sandbox.md#shared-gpu-exception) to a reviewed binary with a separate grant. Keep the shared-driver limitation visible.
- [ ] Keep untrusted code disabled pending independent review of the host and sandbox. Require GPU isolation, device quotas and verifiable cleanup before expanding GPU support.

## Delivery and portability

- [x] Define [SDK v1](sdk/v1/contract.json). A standalone [Rattle app](sdk/starter/README.md) builds and runs without browser edits. Unknown SDK versions fail before installation.
- [x] Build searchable [developer docs](docs/index.md), an [agent workflow](docs/sdk/agents.md) and machine-readable context from one source.
- [x] Enable [GitHub Pages](https://bigunmd.github.io/strata/). Verify the [first deployment](https://github.com/bigunmd/strata/actions/runs/51593721439), [agent index](https://bigunmd.github.io/strata/llms.txt) and [published contract](https://bigunmd.github.io/strata/sdk/v1/contract.json).
- [x] [Install and update from HTTPS](docs/releases.md). Verify the publisher and platform, confirm the replacement and [preserve data on failure](tests/test_releases.py).
- [x] Offer hybrid TLS 1.3 key exchange on release downloads with a strict option. [Test classic and hybrid negotiation](tests/test_releases.py).
- [x] [Recover incompatible saves](docs/releases.md#restore-a-version). Confirm a clean start, keep one signed release and restore both versions with their own saves. [Exercise interruptions and disk errors](tests/test_recovery.py).
- [x] [Rotate release keys](docs/sdk/signing.md) per app and profile with native consent. [Recover from unavailable signing keys](tests/test_signing.py), reset grants and reject retired generations after recovery or reinstall.
- [x] Prototype [package v2](host/signatures.py) with mandatory Ed25519 and ML-DSA-65 signatures under a separate trust policy. Keep v1 compatible and [test consent in GTK](tests/browser_signing.py).
- [x] [Approve one signed local file](docs/packages.md#approve-one-local-file) from another publisher after fingerprint review. [Test](tests/test_local_sources.py) exact-file scope and [native consent](examples/pressure-lab/tests/browser_sources.py). Build Pressure Lab with both signatures.
- [ ] Review the v2 format independently. Design authority replacement, publisher-wide revocation and protection against reverting a complete profile before production use.
- [ ] Track [Windows x86-64 and macOS ARM64/x86-64](host/targets.py) separately. Each needs a working Rattle build path, OS adapter and native install, launch, denial and cancellation tests. WSL 2 counts as Linux.

## Native desktop migration

- [x] [Run the desktop preview](docs/desktop.md) with a Rattle event controller and a GTK/WebKit adapter. [Test](tests/desktop.cpp) clicks, CPU consent, launch, denial and exit without Python.
- [x] Share [UI kit v1](ui/v1/README.md) between both windows and WebKit. Build a standalone reference with `make ui`.
- [x] Replace the Python isolation bootstrap for bundled, CPU and GPU jobs. [Check real Linux enforcement](tests/test_linux_sandbox.py).
- [x] Build the native window layout and updates in the [Rattle view](desktop/src/view.rt). GTK renders its widget tree and WebKit renders app pages.
- [x] Move tab identity, job ownership, cancellation and scoped CPU grants into the [Rattle controller](desktop/src/main.rt). [Exercise duplicate tabs](tests/desktop.cpp), return after close, revocation, stop, retry and window shutdown without Python.
- [x] Show signature and CPU/GPU indicators from the [Rattle view](desktop/src/view.rt). [Remember access across restarts](tests/desktop.cpp), revoke across tabs and [clear it on update or recovery](tests/native_library.hpp).
- [x] Open [Task Manager](docs/desktop.md#task-manager) as a native tab. [Test](tests/native_lab.hpp) live progress, background return, Stop and retry from the table.
- [x] [Manage app storage](docs/desktop.md#storage-and-files) without Python. [Test](tests/native_files.hpp) moves, offline errors, cache clearing, export and confirmed schema-based import.
- [x] [Page through signed apps](tests/native_catalog.hpp), retain live tab ownership, remove and reinstall with a saved record or explicitly erase it. [Compare the full browser](examples/pressure-lab/tests/browser_tabs.py).
- [x] [Install and update one signed CPU app](docs/desktop.md#try-a-signed-app) per native profile. Exercise save, cache, recovery and [Rattle version checks](runtime/src/release.rt) with [two SDK releases](tests/native_library.hpp).
- [x] Run [apps from multiple pinned publishers](docs/desktop.md#add-pressure-lab) in the native host. [Test](tests/native_lab.hpp) both v2 signatures, isolated saves, selective consent, Pressure Lab field agreement, cancellation and CUDA.
- [ ] Extend native package management to HTTPS, publisher changes and schema migration. Replay the full browser's tests before switching defaults.
- [ ] Remove Python from the default browser launch. Track SDK tooling, tests and docs separately. Keep product work moving during migration.
