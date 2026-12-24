# Strata Package v1

## Install a trusted local app

Open **App library → Install package…**, choose a local `.strata` file, and select **Review package**. Confirm the app name, version, local publisher fingerprint, target and possible native permissions. **Install** saves a copy. **Open** loads its web UI without native grants. Only the native toolbar can grant CPU or GPU execution.

**App library → Remove** asks for confirmation. Wait for any native job to finish first. Removal deletes this profile's installed copy and clears the last result in this window. It leaves the original file and the publisher trust record intact. Reinstall from that file without restarting the browser. There is no in-place update or automatic replacement.

## Build a local example

From the repository root, after `make setup`:

```sh
make publisher      # create or reuse the local developer key and trust its public key
make package        # build the example separately from the browser
make browser        # no example package is preinstalled
```

The output is `dist/pressure-lab-1.0.0.strata`. An identical rebuild reuses the file. For changed contents, bump the app version or choose a new output directory. The general packing command for an already built app is:

```sh
.toolchain/uv-dist/bin/uv run --locked --offline python -m scripts.package \
  examples/pressure-lab --binaries build --output dist
```

The browser does not call the packer. Building a package never installs it. The browser can be running throughout the build and install.

## Try local links

After building the signed package, run `make serve` in WSL with WSLg. Open either URL in a normal browser on the same machine. Use `localhost` exactly.

| URL | First use |
| --- | --- |
| [Library A](http://localhost:8787/pressure-lab) | **Open in Strata** opens an installed copy without a download. |
| [Library B](http://localhost:8788/pressure-lab) | **Install in Strata** downloads the signed package. Check the origin and publisher in the native dialog. Choose **Cancel** or **Install and open**. |

The demo reads the regular profile's trusted public key and checks the local release at startup. On first creation it copies the public key into two independent libraries under `~/.local/share/strata-link-demo/{8787,8788}` and seeds only A with the verified release. Both libraries persist across restarts. To repeat an installation, use **App library → Remove** in that demo window and refresh the page. Closing a window leaves the service running. Use Ctrl+C or `make stop-server` from another WSL terminal to end the demo and close its windows.

### Link boundaries

- The HTTP server binds to IPv4 loopback and serves a fixed page, assets, status and one signed release per listener. GET requests never ask Strata to act. Each button sends a body-free POST to its own origin. Strata checks the exact Host, Origin, session token, action and profile state. It accepts no web-supplied paths, URLs, keys, permissions or commands.
- Installation downloads from the listener's fixed loopback address without redirects or proxies. The selected profile verifies the signature, contents, platform and expected release digest before showing the native confirmation. Opening rechecks the installed copy. Native grants remain in the Strata toolbar.
- This is a single-user development service. Same-origin checks protect the browser flow. Local processes can also contact loopback and read the demo page. There is no public server, system URL handler or protection against other software running as your user.

## Profile and keys

- `STRATA_PROFILE` defaults to `~/.local/share/strata`. It holds `apps/<id>.strata` and a single trusted public key in `trust/local.pub`. A new profile starts without trust. Tests create separate profiles and disposable developer keys.
- `STRATA_SIGNING_KEY` defaults to `~/.local/share/strata-developer/publisher.key`. The signing tool creates this unencrypted Ed25519 private key with owner-only permissions. Keep it private and outside Git. Neither key is bundled in the package.
- `make publisher` is an explicit developer trust step. It refuses to overwrite an unrelated key. A recipient needs the matching public key through a separate trusted channel. Generating a new key will not validate an existing package.

## File and execution contract

The file contains an eight-byte marker (`STRATA`, zero, version 1), a 64-byte Ed25519 signature, and an uncompressed ZIP. The signature covers the marker followed by the exact ZIP bytes. The host uses the Python cryptography library to verify it before reading archive entries. A SHA-256 digest binds a tab to the reviewed package. Installed files are checked again on open and launch.

The archive contains `app.toml`, `index.html`, listed local JS/CSS resources, and `bin/<platform>/<executable>` for the declared modes. See the [example manifest](../examples/pressure-lab/app.toml). The current loader accepts app protocol 2, three-part versions, up to 64 regular files and 32 MiB. It rejects duplicate or unexpected entries, missing resources, unknown permissions and missing target variants. Linux binaries must have a matching x86-64 ELF header. Device availability and dynamic dependencies are checked by actual execution.

Installation links a fully written temporary file into the app directory without replacing existing files. The browser reads UI bytes directly from the archive. After Rattle approval it writes only the selected executable to a private temporary directory under a fixed name and removes it after the job. A shared lock on the installed copy prevents removal during native execution.

Only trusted local apps are supported. Signatures authenticate the publisher and file contents. They cannot establish that code is safe. Native programs have the user's filesystem and process permissions, including potential access to developer files. No OS sandbox, arbitrary remote installation, key rotation service or public SDK is provided.
