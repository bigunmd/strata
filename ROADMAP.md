# Strata roadmap

Prefer Rattle for platform decisions. Move one decision at a time and keep shipping user features in parallel. Check off each item with a link to its test or a reproducible demo.

## Starting point

On Linux x86-64, the [Rattle runtime](runtime/src/main.rt) selects the module and checks protocol, grants and input length. [Stage 0](scripts/build.sh) uses `--unproved`. The [Linux sandbox](docs/linux-sandbox.md) applies after admission. There is no formal verification.

The [native adapter](desktop/bridge.hpp) verifies the package. All native jobs use the [native isolation adapter](platform/linux-x86_64/isolate.cpp). [GTK and WebKit](desktop/gtk.cpp) display JavaScript apps. [Pressure Lab](examples/pressure-lab/README.md) compares a Web Worker with C++/OpenMP and CUDA. [Signed packages](docs/packages.md) support trusted apps installed from files or HTTPS.

## Launch decisions in Rattle

- [x] Capture allowed and denied requests for both app protocols, including grant mismatches and size boundaries. [Baseline tests](tests/native_core.cpp)
- [x] Specify the [bounded selection frame](docs/runtime.md#selection-frame-3) and test malformed requests, missing builds and unsupported adapters. [Wire tests](tests/native_core.cpp)
- [x] Return a single variant ID or denial reason from [Rattle](runtime/src/selection.rt). The [host](desktop/runner.hpp) keeps paths private and rejects invalid replies.
- [x] Compare the old and new selectors before removing Python selection. All 128 comparisons agreed. Keep the [native frame tests](tests/native_core.cpp) for future changes.

## First user priority: storage and permissions

- [x] Show package, saved data, cache, limits and exact total bytes per installed app in the [library](desktop/src/view.rt). [Clear cache without losing saves](tests/native_files.hpp).
- [x] Scope the [storage API](docs/packages.md#app-storage) by profile, publisher and app. [Test](tests/native_files.hpp) quota enforcement and failed replacements.
- [x] [Restart Pressure Lab](tests/native_files.hpp) with saved grid, steps and well pressures. Keep native grants off and measurements empty.
- [x] Preview removal sizes and keep saved data by default. [Test cancellation, deletion and recovery](tests/native_files.hpp) after reinstall by the same publisher.
- [x] Show the data path, open the folder and [move one app's records](tests/native_files.hpp) between volumes with a return to default. Keep the location across restarts.
- [x] [Export a save](tests/native_files.hpp) to a user-selected new file without cache, keys or permissions.
- [x] [Import a selected JSON save](tests/native_lab.hpp) after schema checks and confirmation. Keep current settings on cancellation and write failures.
- [x] Show grants on the app card and [revoke remaining launches](tests/native_files.hpp) without losing the tab.
- [x] Explain native modes at install time. [Ask once per action or tab](tests/native_lab.hpp), support independent CPU and GPU choices in a single comparison prompt, keep Web available and reset grants on replacement.
- [x] [Remember CPU and GPU separately](tests/native_lab.hpp) for a verified installation, revoke across tabs and reset on reinstall.

## Tabs, jobs and isolation

- [x] [Keep independent app tabs](tests/native_lab.hpp), open the library and Task Manager tab from the menu and reconnect a closed owner without overwriting a sibling tab.

- [x] [Monitor and stop native tasks](tests/native_lab.hpp). Reopen the same job, stop the process group, release the package and run again. [Test startup and completion races](tests/native_lab.hpp).
- [x] [Apply Linux isolation](tests/native_core.cpp) to native processes. Deny filesystem writes, restrict reads, block sockets and limit CPU, memory, tasks, elapsed time and output. Refuse launch without enforcement.
- [x] Limit [WSL GPU access](docs/linux-sandbox.md#shared-gpu-exception) to a reviewed binary with a separate grant. Keep the shared-driver limitation visible.
- [ ] Keep untrusted code disabled pending independent review of the host and sandbox. Require GPU isolation, device quotas and verifiable cleanup before expanding GPU support.

## Delivery and portability

- [x] Define [SDK v1](sdk/v1/contract.json). A standalone [Rattle app](sdk/starter/README.md) builds and runs without browser edits. Unknown SDK versions fail before installation.
- [x] Build searchable [developer docs](docs/index.md), an [agent workflow](docs/sdk/agents.md) and machine-readable context from one source.
- [x] Enable [GitHub Pages](https://bigunmd.github.io/strata/). Verify the [first deployment](https://github.com/bigunmd/strata/actions/runs/51593721439), [agent index](https://bigunmd.github.io/strata/llms.txt) and [published contract](https://bigunmd.github.io/strata/sdk/v1/contract.json).
- [x] [Install and update from HTTPS](docs/releases.md). Verify the publisher and platform, confirm the replacement and [preserve data on failure](tests/native_release.hpp).
- [x] Offer hybrid TLS 1.3 key exchange on release downloads with a strict option. [Test classic and hybrid negotiation](tests/native_release.hpp).
- [x] [Recover incompatible saves](docs/releases.md#restore-a-version). Confirm a clean start, keep one signed release and restore both versions with their own saves. [Exercise interruptions and disk errors](tests/native_core.cpp).
- [x] [Rotate release keys](docs/sdk/signing.md) per app and profile with native consent. [Recover from unavailable signing keys](tests/native_core.cpp), reset grants and reject retired generations after recovery or reinstall.
- [x] Prototype [package v2](desktop/packages.cpp) with mandatory Ed25519 and ML-DSA-65 signatures under a separate trust policy. Keep v1 compatible and [test consent in GTK](tests/native_signing.hpp).
- [x] [Approve one signed local file](docs/packages.md#approve-one-local-file) from another publisher after fingerprint review. [Test](tests/native_core.cpp) exact-file scope and [native consent](tests/native_lab.hpp). Build Pressure Lab with both signatures.
- [ ] Review the v2 format independently. Design authority replacement, publisher-wide revocation and protection against reverting a complete profile before production use.
- [ ] Track [Windows x86-64 and macOS ARM64/x86-64](docs/runtime.md#selection-frame-3) separately. Each needs a working Rattle build path, OS adapter and native install, launch, denial and cancellation tests. WSL 2 counts as Linux.

## Native desktop migration

- [x] [Run the desktop](docs/desktop.md) with a Rattle event controller and a GTK/WebKit adapter. [Test](tests/desktop.cpp) clicks, CPU consent, launch, denial and exit without Python.
- [x] Share [UI kit v1](ui/v1/README.md) between both windows and WebKit. Build a standalone reference with `make ui`.
- [x] Replace the Python isolation bootstrap for bundled, CPU and GPU jobs. [Check real Linux enforcement](tests/native_core.cpp).
- [x] Build the native window layout and updates in the [Rattle view](desktop/src/view.rt). GTK renders its widget tree and WebKit renders app pages.
- [x] Move tab identity, job ownership, cancellation and scoped CPU grants into the [Rattle controller](desktop/src/main.rt). [Exercise duplicate tabs](tests/desktop.cpp), return after close, revocation, stop, retry and window shutdown without Python.
- [x] Show signature and CPU/GPU indicators from the [Rattle view](desktop/src/view.rt). [Remember access across restarts](tests/desktop.cpp), revoke across tabs and [clear it on update or recovery](tests/native_library.hpp).
- [x] Open [Task Manager](docs/desktop.md#task-manager) as a native tab. [Test](tests/native_lab.hpp) live progress, background return, Stop and retry from the table.
- [x] [Manage app storage](docs/desktop.md#storage-and-files) without Python. [Test](tests/native_files.hpp) moves, offline errors, cache clearing, export and confirmed schema-based import.
- [x] [Page through signed apps](tests/native_catalog.hpp), retain live tab ownership, remove and reinstall with a saved record or explicitly erase it. [Exercise both installed apps](tests/native_lab.hpp).
- [x] [Install and update one signed CPU app](docs/desktop.md#try-a-signed-app) per native profile. Exercise save, cache, recovery and [Rattle version checks](runtime/src/release.rt) with [two SDK releases](tests/native_library.hpp).
- [x] Run [apps from multiple pinned publishers](docs/desktop.md#add-pressure-lab) in the native host. [Test](tests/native_lab.hpp) both v2 signatures, isolated saves, selective consent, Pressure Lab field agreement, cancellation and CUDA.
- [x] [Review HTTPS releases](tests/native_release.hpp) in the library and SDK. Require TLS 1.3 and offer strict hybrid key exchange.
- [x] [Rotate release keys](tests/native_signing.hpp) separately from content changes. Check save compatibility and preserve one recovery slot.
- [x] [Import installed apps](desktop/migrate.cpp) into a fresh native profile without modifying legacy files. Reset grants.
- [x] Make the Rattle desktop the default. Retire the Python shell, port [SDK and signing](sdk/cli.cpp), [tests](tests/run.sh), icons and [Pages](tools/docs/build.sh). Only the optional loopback server uses Python.
- [ ] Extend migration to uninstalled saves and unfinished legacy journals. Keep imports non-destructive.
