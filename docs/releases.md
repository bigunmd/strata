# Install and update over HTTPS

Use a trusted publisher whose public key the profile already has. The installer never enrolls a key from a website or a package. For a ready-to-run example, use the [Square Lab demo](apps/square-lab/index.md). It has its own profile and verification key.

## From a link

Choose **App library → Install from link** or enter a direct HTTPS package URL in the Strata address bar. Choose **Download for review**. Check the source, negotiated transport, app ID, version, size, publisher fingerprint, update channel and declared capabilities before confirming. Installation grants no CPU or GPU access.

The [host downloader](../host/transport.py) accepts an ASCII HTTPS URL up to 1,024 characters with a lowercase DNS hostname and a simple path ending in `.strata`. It checks public DNS results and connects to those addresses on port 443 with certificate and hostname verification. Credentials, query strings, fragments, redirects, private addresses and HTTP proxies are unsupported. Serve uncompressed bytes with one Content-Length header, HTTP 200 and no transfer encoding. The package limit is 32 MiB.

## Updates

A publisher can add one optional top-level field to the signed `app.toml`, before any mode tables. Use the same channel in subsequent versions.

```toml
updates = "https://downloads.example.org/apps/square/latest.strata"
```

Select **Check for updates** in the installed app card. The host asks before making a request. There is no background polling. The [SDK](sdk/reference.md#updates) can request the same interaction from the active tab. An older app without a channel can be updated by providing a direct link to its newer release in the library.

The complete package downloads for each check. Strata verifies the signature, inventory, platform and identity before comparing the three numeric version components. An identical file is current. A lower version or different bytes at the same version are refused for ordinary updates. A [signing key transition](sdk/signing.md#device-policy) is a separate action on unchanged app files. A higher version requires a separate confirmation. The dialog lists the future channel so the user can review a publisher's change of source.

- Finish running jobs and saves first. Save unsaved edits in all copies of this app. The current window closes its affected tabs after a successful replacement.
- The [store](../host/packages.py) rechecks the reviewed bytes and original installation under an exclusive lock. It stages and syncs the new file before atomic replacement. Cancellation, validation failure or failed staging leaves the old installation in place.
- Compatible data, cache and moved data locations stay with the publisher and app ID. A new file instance invalidates remembered grants. Older tabs in other windows must reopen before new launches or saves.
- Publishers own data compatibility. Version records, validate them before changing anything and retain a recovery path for incompatible formats. Strata does not run migration scripts. Removing the installation also removes its version baseline.

## Restore a version

**App library → Restore version…** switches to the last installed signed package and its saved data without downloading anything. Check the version and save size, then confirm. Older code can lack fixes. Open the app again to use the restored save. A second restore switches back, including any data saved in the newer version.

- Before every successful update the host keeps one local recovery copy. The copy contains the outgoing signed package and the exact saved text. Missing and empty saves remain distinct. The library includes its size in **Total**.
- When the incoming manifest declares a [save schema](packages.md#app-storage), Strata checks the active save against those rules. On mismatch the user can cancel or choose **Update and start empty**. The old save stays in the recovery copy. Without a schema Strata preserves the active record and cannot predict compatibility.
- An ordinary update replaces the previous recovery copy. If a newer version is already in that copy, use **Restore version…** to return to its saved state. Downloading that release again starts a new update instead. Export important records before switching versions.
- Finish active native jobs and writes first. Restoring closes this app's tabs, drops their unsaved edits and clears the cache. The current version and its save become the next recovery copy. CPU and GPU grants reset. Web content cannot request a rollback.
- Recovery files live under `recovery/<publisher>/` in the local profile, even when the active data directory is on another drive. Keep that drive connected. The copy has no separate encryption. It is excluded from app storage, save export and cache. Removing an app also deletes its recovery copy after confirmation. Choosing to keep data on removal keeps only the active record.

The [host](../host/recovery.py) checks the profile, app, publisher, current package digest, stored checksum and package signature. The checksum detects accidental damage. It cannot authenticate data against someone with write access to the profile. The installer journals the outgoing version before changing data. If the process stops, the next locked open uses the installed package digest to finish the switch or recover the old save. An unavailable drive or invalid journal can block access until repaired. This is local recovery for process interruptions, with no guarantee against filesystem failure or power loss across devices.

[Recovery tests](../tests/test_recovery.py) · [Incompatible save demo test](../tests/browser_releases.py)

## Transport policy

The pinned Python host uses [OpenSSL 3.5 hybrid groups](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/) through [Python's TLS API](https://docs.python.org/3.15/library/ssl.html). Release downloads require TLS 1.3. The client offers `X25519MLKEM768` first, combining X25519 and ML-KEM-768 for key agreement. A server can select a classical group such as X25519. The review reports the actual negotiated group. Set the following environment variable before launch to allow only the hybrid group.

```sh
STRATA_REQUIRE_HYBRID=1 make release-demo
```

This applies to Strata's package downloader. A conventional browser opening a landing page uses its own TLS stack. Loopback handoff remains local HTTP. Certificate authentication can still use RSA. Package v1 and the public demo use Ed25519. [Package v2](sdk/signing.md) requires both Ed25519 and ML-DSA-65. There is no end-to-end post-quantum authentication guarantee.

## Demo boundary

The public page links to `http://localhost:8791/square-lab`. The opt-in helper binds to IPv4 loopback only. A second explicit click uses a same-origin token. The helper can open the installed app or fetch only the pinned first release over HTTPS. It checks the exact first-release digest against the checkout. Local software running as your user can still contact the helper. No operating system URL handler is registered.

The [launcher](../scripts/release_demo.py) pins only the demo public key. Its default library is `~/.local/share/strata-release-demo/square-lab`. Close the window to stop the helper. For a fresh run set `STRATA_DEMO_ROOT` to a new private directory. Existing installations in the regular Strata library are untouched.

[Transport and store tests](../tests/test_releases.py) · [Browser tests](../tests/browser_releases.py) · [Demo builder](../examples/square-lab/releases.sh)
