# Strata packages

## Install a trusted local app

Open **☰ → App library → Install app...**, choose a local `.strata` file, and select **Review**. Confirm the app name, version, local publisher fingerprint, target and possible native permissions. **Install** saves a copy. **Open** loads its web UI. Installation grants no native access. Only Strata’s native dialog can grant CPU or GPU execution.

**App library → Remove** asks for confirmation. Close all copies and finish native jobs first. The active save stays by default. Removing an installation also discards its [recovery copy](releases.md#restore-a-version) after confirmation. **Also delete saved data** requires a second confirmation. The original file and primary publisher trust record stay intact. Reinstall the same app ID from the same publisher to regain access to saved data with fresh permissions. To keep the installation in place, use [a signed HTTPS update](releases.md#updates).

## Approve one local file

A library may trust a different publisher than the one that built your file. For example, the Square Lab demo does not recognize the Pressure Lab developer key.

1. Choose **Install app...** and select the signed file. Strata checks the primary publisher first. For another publisher it looks beside the file for `<filename>.strata.pub` or offers **Choose public key…**. Only use a public key file.
2. Check the full publisher SHA-256 fingerprint against an independently authenticated source, such as your own build output. A matching signature alone cannot establish who supplied the key. Anyone who can replace both files could supply a different signed app. Cancel if you cannot confirm the source or do not trust the code.
3. Check **I trust this file and understand the risk**, choose **Continue**, then **Install**. Open the app separately. CPU and GPU still require explicit permission.

**Approved file only** covers the exact signed bytes in this profile until removal. Strata rechecks the digest, signatures and signing history on open and native launch. The public verification record stays in a separate library database. The primary key remains unchanged. Invalid signatures, unsigned files, retired keys and conflicting app IDs are rejected. HTTPS and loopback installs cannot use this approval. To change versions, export your save if needed, remove the installation and review the new file. Only a matching publisher and app ID can reuse saved data.

## Tabs and tasks

Choose **+** or **Ctrl+T**, then **Open**. Copies of one app get independent pages, unsaved settings, results and temporary permissions. They share the installed package, saved data and cache. Switch with **Ctrl+Tab** or **Ctrl+Shift+Tab**. Click **×** on any tab or press **Ctrl+W** for the selected one. Closing the last tab shows the library.

Open **☰ → Task Manager** from any tab. Each browser window runs one native task at a time. **View** brings back the original owner even if the tab was closed. Closing Task Manager leaves the process running. **Stop** [ends the native task](runtime.md#lifetime-and-isolation) and retires pending launches in that comparison. Web Workers belong to the page.

## Native permissions

Choose a calculation to review missing CPU or GPU access. The [Linux sandbox](linux-sandbox.md) is mandatory for native runs. GPU access additionally requires a reviewed binary and exposes the shared driver without VRAM quotas. Use only trusted packages.

- **Skip new access** skips modes that need a new grant. Without existing access, only Web runs.
- **Allow once** covers the approved launches for this action and input.
- **Until tab closes** lasts for this tab, including while switching tabs. Reloading or closing it clears temporary grants.
- **Remember for this app** explicitly stores selected capabilities for every tab and future sessions in this profile. Strata checks the publisher, app ID, exact signed bytes and installation instance. Replacement or reinstallation resets access. Grants from before sandbox v1 require fresh approval. Permissions stay outside exports and moved app data. The unsigned bundled example supports only temporary access.

Use **☰ → App library**, select the CPU or GPU indicator and choose **Revoke CPU** or **Revoke GPU** to remove that capability for future launches in all tabs, including pending comparison modes. A running process can finish. Switch back to the app tab to resume editing.

Older applications without action tickets, including Pressure Lab 1.0 and 1.1, need tab or remembered access. Open the app, select a locked CPU or GPU indicator and choose **Allow** for that device. These releases may display cancellation as an error.

## App storage

**App library → Storage and files** shows the archive, save, cache and total. The total excludes filesystem overhead, temporary files, browser resources and driver caches. **Clear cache** leaves saved data intact.

- Protocol 2 apps can use storage when the ready reply includes `storageAPI: 1`. Send `{"type":"storage","id":1,"op":"get","slot":"data"}` through the existing bridge. Use a positive 31-bit request ID, choose `data` (64 KiB) or `cache` (256 KiB), and use `put` with a string `value` to replace that record. The `storage` reply contains the same ID and a value (text or null for reads, byte count for writes) or an error.
- The [host](../desktop/packages.cpp) rechecks the installed package against the tab, then derives the location from the profile, full publisher key fingerprint and app ID. Versions share records. Apps cannot supply paths. Each successful write replaces one UTF-8 record atomically. Concurrent writers should expect the last replacement to win.
- [Rattle](runtime.md#storage-frame-4) checks the encoded length before each write. These quotas cover the API only. Separate [Linux restrictions](linux-sandbox.md) apply to native children.

### Manage files in the app library

- **Open data folder** opens the selectable path in Windows Explorer on WSL or the Linux file manager. The default is a dedicated folder inside the profile.
- **Change location…** selects a local parent folder, for example a mounted drive. Review the full source and destination, then confirm. Only this app's save and cache move into a dedicated `strata-<app id>-<uuid>` child. **Use default** moves them back. Package files, keys, permissions and other apps stay put. Reinstalling with the same publisher keeps the location. Wait for active jobs before using these controls.
- **Export save…** copies just the current UTF-8 data record to a new file outside managed storage. JSON records get a suggested `.json` name. Existing files are never overwritten.
- **Import save…** opens a native file chooser for apps with a signed `[save]` schema. Strata checks the data quota, UTF-8 JSON, exact fields, unique keys and integer values before review. Each field declares a list of choices or an inclusive range with a step. See [Pressure Lab](../examples/pressure-lab/app.toml). Close all copies before importing. Confirmation commits the reviewed record to the active data folder. Reopen to load the save. Cancellation or failure preserves both the old record and the live page. No paths or permissions come from the imported file.

Use a trusted local filesystem supporting hard links and atomic rename. The host holds the package lock, copies and verifies the records, switches a profile-local location record, then removes only matching old copies. A process interruption can leave extra copies. Check the active path before cleaning up. A conflicting folder blocks a move. Keep the records database and its path intact. If a drive is unavailable, reconnect it at the same path and reopen the panel. Strata will not silently start a new save elsewhere. This protects app API access within a trusted profile. Separate local software with access to the same profile can still change files.

## Build a local example

From the repository root, after `make setup`:

```sh
make publisher      # create or reuse the local developer key and trust its public key
make package        # build the example separately from the browser
make browser        # no example package is preinstalled
```

The output is `dist/pressure-lab-1.3.0.strata` and its `.pub` companion. An identical rebuild reuses the file. For changed contents, bump the app version or choose a new output directory. The general packing command for an already built app is:

```sh
STRATA_PACKAGE_DIR=dist sdk/strata package examples/pressure-lab
```

The browser does not call the packer. Building a package never installs it. The browser can be running throughout the build and install.

### Dual-signed Pressure Lab

With a dedicated [dual SDK publisher](sdk/signing.md), set `STRATA_SDK_HOME` to its signing home and run `make package-dual`. The release signer does not need the offline authority key. The build writes `dist/pressure-lab-1.3.0-dual.strata` and `dist/pressure-lab-1.3.0-dual.strata.pub` and prints the publisher fingerprint. Both signatures are required. The legacy package stays intact.

Try the file in a separate library with `STRATA_NATIVE_PROFILE="$(mktemp -d)" make browser`. The app ID is the same. A distinct publisher has separate storage. Use **Export save…** and **Import save…** for a deliberate transfer.

## Try local links

After building the signed package, run `make serve` in WSL with WSLg. Open either URL in a normal browser on the same machine. Use `localhost` exactly.

| URL | First use |
| --- | --- |
| [Library A](http://localhost:8787/pressure-lab) | **Open in Strata** opens an installed copy without a download. |
| [Library B](http://localhost:8788/pressure-lab) | **Install in Strata** downloads the signed package. Check the origin and publisher in the native dialog. Choose **Cancel** or **Install and open**. |

The optional Python server (`demo/server.py`) runs under uv with CPython 3.15.3 and no third-party Python packages. It opens two private native profiles under `~/.local/share/strata-native-links/`, seeding A on first creation. Set `STRATA_DEMO_ROOT` for a different demo directory. Stop the service with Ctrl+C or `make stop-server`. Closing a demo browser also ends the helper.

### Link boundaries

The demo binds to IPv4 loopback. GET requests are read-only. A body-free same-origin POST requires a token and a fixed action. Only the demo launcher supplies the pinned key, URL and package path. The [native handoff](../desktop/handoff.hpp) accepts only fixed actions on a private pipe, checks package bytes and asks for installation consent. No operating system URL handler is registered. Other software running as the same user can access loopback.

## Profile and keys

- `STRATA_NATIVE_PROFILE` selects the browser library. The default is `~/.local/share/strata-native-v1`. See [migration](desktop.md#import-an-older-profile) for earlier profiles.
- The default library offers Square Lab and loads an existing local developer pin from `$STRATA_PROFILE/trust/local.pub` (default root `~/.local/share/strata`). A separate profile does not inherit the developer pin. An explicit `STRATA_NATIVE_KEY` selects a dedicated trust record instead. Keep each [numbered publisher](desktop.md#add-pressure-lab) stable.
- `STRATA_SIGNING_KEY` defaults to `~/.local/share/strata-developer/publisher.key`. The local packer uses an owner-only Ed25519 private key. Never commit or distribute it. `make publisher` refuses to replace a different publisher.

## File and execution contract

The original v1 file contains an eight-byte marker (`STRATA`, zero, version 1), a 64-byte Ed25519 signature, and an uncompressed ZIP. The signature covers the marker followed by the exact ZIP bytes. The host uses OpenSSL to verify it before reading archive entries. A SHA-256 digest binds a tab to the reviewed package. Installed files are checked again on open and launch.

The archive contains `app.toml`, `index.html`, listed local JS/CSS resources, and `bin/<platform>/<executable>` for the declared modes. See the [example manifest](../examples/pressure-lab/app.toml). The current loader accepts app protocol 2, three-part versions, up to 64 regular files and 32 MiB. It rejects duplicate or unexpected entries, missing resources, unknown permissions and missing target variants. Linux binaries must have a matching x86-64 ELF header. Device availability and dynamic dependencies are checked by actual execution.

Installation commits the signed bytes into a private SQLite library. The browser reads UI bytes directly from the archive. After Rattle approval it writes only the selected executable to an owner-only temporary file and removes it after the job. The controller blocks removal while the app is in use.

Only applications from a locally trusted publisher are supported. Signatures authenticate the publisher and file contents. They cannot establish that code is safe. Linux limits the native child separately from the browser and its storage API. The [developer SDK](sdk/quickstart.md) builds single-mode CPU apps with a separate development publisher. See [HTTPS installation and updates](releases.md) for trusted distribution. The opt-in [package v2 policy](sdk/signing.md) requires both Ed25519 and ML-DSA-65 and supports release key rotation.
