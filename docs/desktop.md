# Native desktop and UI kit

The [Rattle desktop](../desktop/src/main.rt) runs locally signed apps, Pore Volume and the UI kit without Python or uv. It supports five independent app tabs plus a pinned library, a Task Manager tab and one native CPU or GPU job per window. This is the default browser. Use only trusted applications. The optional demo server runs separately.

## Run on Linux x86-64

Use the [Rattle toolchain](runtime.md#setup), C++20, OpenSSL, SQLite 3 and JsonCpp development headers, GTK 3, WebKitGTK 4.1 and GIO Unix development files, a display and the [Linux sandbox prerequisites](linux-sandbox.md#requirements). Tests need Xvfb and xauth. WSLg works on Ubuntu 24.04. Build from the repository root. The [dependency script](../scripts/native-deps.sh) checks Ubuntu packages against the local APT index and extracts libzip and toml++ under `.toolchain/native`. The [crypto build](../scripts/native-crypto.sh) needs Perl and compiles a private static libcrypto and libssl from the pinned [OpenSSL release](https://github.com/openssl/openssl/releases/tag/openssl-3.5.10). Its symbols stay local to the executable. The first build needs network access or cached packages.

```sh
make setup-native    # prepare AnTT, seccomp headers and package dependencies
make native          # build Rattle executables, GTK adapter, Linux bootstrap and theme
make test-native     # exercise the real desktop in a disposable display
make browser
```

1. Open **UI kit**. Select a color to see its CSS property. Apply and reset a sample app name.
2. Open **Pore Volume**. Calculate the default 4 × 3 grid and cancel. The result reports denied CPU access.
3. Try again and choose **Allow once**. Expect **2058 L**. Run again to see a fresh prompt. Choose **Until tab closes** to reuse CPU access in that tab. Select the CPU check mark and **Revoke CPU** to clear it for future runs.
4. Press **+** or **Ctrl+T** and open another copy. A 65 × 64 grid exceeds the app limit. The first copy keeps its own inputs, result and access. Use **Ctrl+Tab** and **Ctrl+Shift+Tab** to cycle. Use the tab's close button or **Ctrl+W** to close a copy.

Closing a running tab clears its tab grant but keeps its original view reserved. **Task Manager → View** brings it back, even after completion. Return before starting another task. **Stop** cancels the job. Closing the window cancels and reaps active work. Pore Volume usually finishes too quickly to click Stop. The [desktop test](../tests/desktop.cpp) covers the race and separately stops a longer child process.

## Task Manager

Choose **☰ → Task Manager** or press **Ctrl+Shift+Esc**. This tab has its own slot. Closing it leaves the worker running. Select **Running** in the toolbar to reopen it. Use **☰ → App library** to switch back.

Each row shows an app and tab number, mode, state, progress and elapsed wall time. The newest native launch appears first. **View** returns to the original tab while it is available. **Stop** cancels the current calculation and the rest of its queue. Strata shows a pulse until the app reports a valid fraction. A completed run shows 100%. The last ten launches stay in memory until the window closes. Web Workers do not appear here.

## Try a signed app

1. Run `make browser`. **Install app...** suggests the local Square Lab 0.1.0 file. Choose **Review**, check the publisher and confirm. Open the app, enter **23** and choose **Save input**. Both **Run Web** and **Run Native CPU** give **529**. Only the latter prompts for CPU access.
2. Close all copies of the app, then select the circular arrow for **Update**. Review the suggested 0.2.0 file. Cancelling leaves the old copy intact. Accept and reopen. The saved number survives, the cache starts empty and CPU needs fresh approval.
3. Choose **Try 42**, save and restart with the same profile. Close the tab and use the curved arrow for **Restore** to switch back to 0.1.0 with **23**. Restore again to get **42**. Each successful update replaces the previous recovery point.

The demo uses the repository's [public key](../examples/square-lab/publisher.b64) and [published files](apps/square-lab/index.md) offline. The private default profile is `~/.local/share/strata-native-v1` with standard XDG settings. Use a private directory per profile and one window per directory. Existing profiles keep the original databases. Additional apps from the same publisher get separate directories under the profile. To try your own compatible SDK package, supply an independently verified raw 32-byte Ed25519 key and choose the package in the file dialog.

```sh
STRATA_NATIVE_PROFILE="$HOME/.local/share/strata-native-example" \
STRATA_NATIVE_KEY="$HOME/trusted-sdk.pub" make browser
```

## Import an older profile

Existing native profiles with `native.sqlite` open directly. For profiles from the former Python browser, quit the old browser and choose a **new** directory. The importer reads installed apps only, validates existing signatures, exact-file approvals, release history and any recovery point. It copies active records, including records on a connected external drive, into the new profile. It leaves the source and external files untouched. Grants and task history are not imported.

```sh
OLD="$HOME/.local/share/strata"
NEW="$HOME/.local/share/strata-import"
make migrate OLD="$OLD" NEW="$NEW"
STRATA_NATIVE_PROFILE="$NEW" make browser
```

Use the same launch command on subsequent starts. Choose another destination for a second import. Do not set a different publisher key for this profile. A pending journal, missing volume, incompatible archive or existing destination blocks import. Resolve incomplete transactions in the original version first. Saves retained after uninstall stay in the source. Reinstall those apps there before importing if you need their records. Review moved records under **Storage and files** and choose a new location if desired.

## Manage installed apps

Choose **Install app...** and select a signed file. Strata checks the file against configured keys. Use **Previous** and **Next** to browse three signed apps per page. Switching pages keeps tabs and jobs alive. The [catalog test](../tests/native_catalog.hpp) uses nine apps from one publisher with five tabs open.

Close every copy before using the trash icon. Return to any background job and finish or stop it first. Removal clears the package, cache, recovery copy and permissions. The current save stays by default. To erase it, select **Also delete saved data** and confirm separately. Deleting an existing recovery copy also requires confirmation.

Reinstall from the original publisher with the same app ID and save schema to recover retained data. Native access requires fresh approval. Keep the data drive connected. Each ID can have one active installation per profile.

## Check and manage access

Hover over the shield or focus it and press Enter to see which signatures Strata verified. A signature identifies the signed package. It does not guarantee safe code. Bundled pages have no shield.

| CPU or GPU symbol | Meaning |
| --- | --- |
| Red lock | No access. A native action needs approval. |
| Clock | Only the current action can run. |
| Green check | Access lasts until the tab closes. A card summarizes open tabs. |
| Green star | **Remember for this app** was selected explicitly for a signed installation. |

Select CPU or GPU to see details. Use **Revoke CPU** or **Revoke GPU** on the library card to clear that capability across tabs. The toolbar clears a tab grant in the active tab or a remembered grant across tabs. Revocation prevents future launches. Use **Stop** to interrupt a running process.

To try persistence, grant Square Lab CPU access with **Remember for this app** and restart with the same profile. A new tab can run without asking again. The private consent record binds the publisher, app ID, exact signed bytes and Linux policy to this installation. Updates and restores clear it in the same transaction. Recovery never restores permissions. Bundled apps only offer one action or one tab.

## Add Pressure Lab

Use a previously built, trusted v2 package and an independently authenticated publisher record. The default first entry still offers Square Lab. Supply the second entry's key and optional file chooser suggestion in the same shell.

```sh
export STRATA_NATIVE_PROFILE="$HOME/.local/share/strata-native-lab"
export STRATA_NATIVE_KEY_2="$STRATA_SDK_HOME/publisher/trust/local.pub"
export STRATA_NATIVE_FIRST_2="$PWD/dist/pressure-lab-1.3.0-dual.strata"
make test-native-lab    # optional, requires working CUDA and the reviewed GPU binary
make browser
```

Use **Install app...** for each package. Review the version, signing method, fingerprint and capabilities. Configure additional publishers with numbered variables such as `STRATA_NATIVE_KEY_3`. One key can cover multiple apps. Keep each number bound to the original key. A suggested path never confers trust. If a configured entry fails verification, correct the key or profile before adding more apps.

In Pressure Lab choose **Compare available modes**. Skip new access for Web alone when no permissions are active. Select CPU for both native CPU solvers. Select GPU separately to include CUDA. Choose an access duration for the selected devices. Existing grants still apply if you skip new access. The shared NVIDIA driver has [additional limits](linux-sandbox.md) including no per-task VRAM quota. The [integration test](../tests/native_lab.hpp) exercises independent saves, invalid signatures, partial grants, field comparison, closing a tab during a job, stopping the queue and retrying on CUDA.

## Storage and files

In **App library** select the folder icon on a signed app. The panel shows logical bytes for the active package, save and cache. Hover for exact counts. The total excludes SQLite overhead and the recovery copy. **Open folder** uses Explorer on WSL when available. **Export save** writes just the current record to a new file. Existing files are never overwritten.

Close all copies of that app before these operations. Return to any background job first.

- **Clear cache** keeps the save. The app may regenerate previews.
- **Import save** is available for apps with a signed [save schema](packages.md). Review an exported JSON file before replacing the save. Pressure Lab supports this. Square Lab exports plain text and does not declare an import schema.
- **Change location** creates a private subfolder on the chosen local drive. **Use default** moves the two active records back under the profile. Package, recovery copy, trust and permissions remain in the profile. Keep the drive available. Reconnect it if reads fail. Strata does not silently create an empty replacement.

The [storage adapter](../desktop/records.hpp) moves legacy inline records on first use and checks the app ID, publisher and per-location token on access. It uses SQLite rollback journals and attached databases for moves and version changes. Use a trusted Linux filesystem with private directories, working locks and durable writes. Windows mounts without Linux permissions may be refused. A crash can leave an unused folder. Storage API limits apply to the two records, not physical disk use.

## Compatibility and trust

The [package adapter](../desktop/packages.cpp) accepts protocol 2, optional actions 1 and SDK 1, up to eight CPU/GPU modes with one Linux x86-64 module each, an ASCII title up to 60 characters and embedded resources. Web Workers can use local blobs. A raw Ed25519 key only accepts v1. A v2 record pins the authority and an approved release history. Both Ed25519 and [ML-DSA-65](https://docs.openssl.org/3.5/man7/EVP_SIGNATURE-ML-DSA/) must verify the certificate and the package. Review [HTTPS releases](releases.md), [key changes](sdk/signing.md) and incompatible saves in native dialogs. Apps validate their own records.

The [bridge](../desktop/bridge.hpp) binds each action to a tab, input and ordered list of modes. The [controller](../desktop/src/main.rt) checks access before each launch and closes the ticket on completion, cancellation or revocation. Rattle checks storage sizes and compares versions. SQLite commits the verified archive, data, cache and recovery point together. Keep the profile and checkout private and trusted.

[Native tests](../tests/native_library.hpp) cover tampering, publisher and version mismatches, rollback on write failure, quota failures and both recovery directions. [The restart check](../tests/desktop.cpp) opens the saved app in a fresh process.

## Decision

Continue migrating browser behavior to Rattle in small steps. The [stage 0 compiler](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/reference/stage0) produces standalone executables. Its current build command has no external GTK link step. The [full compiler](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle) documents C callbacks and a substantially larger bootstrap. The desktop uses a process boundary. Stage 0 uses `--unproved`.

- The [Rattle view](../desktop/src/view.rt) builds the tab strip, toolbar, library cards, task controls and consent prompt. The [GTK adapter](../desktop/display.hpp) creates widgets and applies patches. GTK paints the window and WebKit paints each local page. Tab switches preserve the existing WebViews.
- The [event adapter](../desktop/gtk.cpp) sends an action and slot over a private pipe. A library refresh also sends a fixed 163-byte record for the title, app ID, signature format, capability mask and remembered grants. The controller waits for a successful storage acknowledgement before applying a persistent change. The controller owns the active tab, job owner, pending request and grants. It rejects invalid transitions and replies with a zero-terminated display list limited to 8 KiB. Slots cannot be recycled while their worker still has a pending completion.
- The [Linux runner](../desktop/runner.hpp) submits every declared mode in [frame 3](runtime.md#selection-frame-3) to the runtime. The returned row resolves to a verified temporary executable and the corresponding CPU or GPU profile. The WebKit page supplies bounded input. The GTK prompt supplies consent. No WebKit message supplies a grant, path or executable. The reference page has no native bridge.
- Native runs use the [Linux sandbox](../platform/linux-x86_64/isolate.cpp). Only the release downloader can request HTTPS packages. Runtime decisions and Pore Volume get five seconds and 64 bytes of output. Packaged jobs get 120 seconds, 4 MiB of output, 1 MiB of diagnostics and up to 128 progress events.
- The native path adds a C++ build and a controller process, and avoids the CPython environment, GI bindings and interpreter startup for each sandbox. GTK widgets, signals, subprocess I/O and lifetime handling still need an adapter. The previous Python shell has been removed.

## Style source

[UI kit v1](../ui/v1/README.md) defines semantic colors and typography for GTK and WebKit. Run `make ui-bundle` to export it. Choose **Storage and files** for saved data, cache, location, export and import. The shared kit leaves installed signed packages unchanged.
