# Dual signatures and key rotation

Strata's optional package v2 uses **Ed25519 and ML-DSA-65**. Both signatures must verify on the release history and on the package. The app SDK, WebKit protocol and app version have independent version numbers. The [existing public demo](../apps/square-lab/index.md) and legacy publishers continue to use package v1.

This experimental format uses the [cryptography library](https://cryptography.io/en/latest/hazmat/primitives/asymmetric/mldsa/) for the [NIST FIPS 204](https://csrc.nist.gov/pubs/fips/204/final) signature algorithm. The Strata format and trust policy have not been independently audited. [Hybrid TLS](../releases.md#transport-policy) is a separate choice for transport.

## Try it with disposable keys

Use the [normal SDK setup](quickstart.md#1-prepare-strata). Start in the checkout root. The following exercise creates a new authority and two signing homes in a private temporary directory. Never use these temporary keys for production.

```sh
SDK="$PWD/sdk/strata"
WORK=$(mktemp -d)
export STRATA_SDK_HOME="$WORK/one"
OLD="$WORK/app/dist/square-lab-0.1.0.strata"
NEW="$WORK/square-lab-rekeyed.strata"
"$SDK" publisher --authority "$WORK/offline/authority.key"
"$SDK" new "$WORK/app"
"$SDK" build "$WORK/app"
"$SDK" verify "$OLD"
```

The offline authority certifies a sequence of public release keys. The release signer only needs its own private pair and the signed public trust file for ordinary builds. Store the authority separately, restrict access to its backup and keep both kinds of private key out of Git. These local key files are owner-only and unencrypted. This walkthrough uses one machine for testing.

## Replace a lost release key

Rotate from the **latest authorized public history**. Retain the old public trust file and a verified copy of the exact package running on the device. The old release private keys are unnecessary.

```sh
"$SDK" rotate --authority "$WORK/offline/authority.key" --out "$WORK/two"
export STRATA_SDK_HOME="$WORK/two"
"$SDK" resign "$OLD" --from-home "$WORK/one" --output "$NEW"
"$SDK" verify "$NEW"
"$SDK" test "$NEW" --cases "$WORK/app/cases.json" --allow-cpu
```

Expect package format 2, generation 2 and five passing cases. Compare the verification results. The publisher ID and app version stay fixed. The release key fingerprint and package digest change. Re-sign each deployed version that needs a direct transition. Regular updates with changed code must follow in a separate release.

To test the native prompt in an isolated library, run the following command and choose **App library → Install package…**. Select the new file printed by the command. The first generation opens in a temporary SDK preview.

```sh
printf '%s\n' "$NEW"
STRATA_SDK_HOME="$WORK/one" "$SDK" preview "$OLD"
```

Compare both key fingerprints with the publisher's independently authenticated announcement. **Cancel** retains the old keys. **Approve new keys** closes that app's tabs and resets native grants. Reopen the app to choose any native access again. Preview discards the profile when the window closes.

## Device policy

- Bootstrap a dedicated profile with `publisher/trust/local.pub` from the SDK home through an independently authenticated channel. The profile's destination is `trust/local.pub`. Never replace a live profile's trust file to perform a rotation. The primary publisher accepts only its configured signature format. A [local file approval](../packages.md#approve-one-local-file) covers one installation by a different publisher and cannot lower the primary policy. There is no automatic conversion from a legacy publisher.
- The [host policy](../../host/key_policy.py) records the minimum accepted history per profile, authority and app ID. The initial trust file sets the minimum for a fresh profile. On first installation with newer keys the native install confirmation also approves the new generation.
- The authority signs the entire ordered release key history. Both components must be fresh. Only an extension of the accepted history can advance it. The same publisher ID, app ID and exact extracted files must match for a rotation. The signed replacement can arrive by file or [HTTPS](../releases.md). App code cannot approve it.
- Applying a transition preserves current data, cache and storage location. It **deletes the previous recovery copy and its save** because that copy was signed with retired keys. Export any needed old data before approval. A later update under the new keys can create a new recovery copy.
- A local journal binds approval to the two exact package digests. The next locked open finalizes an interrupted switch. The accepted history survives restart and uninstall. Old packages, conflicting histories and recovery copies signed by earlier generations are rejected.
- Retirement is local to the app and profile that accepted it. Other apps and devices require their own transition. There is no online revocation service or protection against restoring an older copy of the entire profile. Software with write access to the profile remains trusted.
- Keep one authoritative issuance history. Never issue concurrent successors from the same history. If the authority is lost or compromised, stop distribution. This prototype has no in-band replacement of that trust anchor.

## Format for implementers

The v2 envelope contains `STRATA`, a zero byte, byte `2`, the release certificate, both signatures and the original uncompressed ZIP. Both release signatures cover the v2 marker, certificate and exact ZIP bytes in order. The certificate contains `STRKEYS2`, a one-byte generation count from 1 to 32, the ordered public release pairs and both authority signatures over the preceding certificate fields. The final pair signs the package.

A pair contains Ed25519 first and ML-DSA-65 second. Public keys occupy 32 and 1,952 bytes. Signatures occupy 64 and 3,309 bytes. The local v2 trust file contains the public authority pair and its signed release certificate. The publisher ID is SHA-256 of the public authority pair. All package bytes including signatures count against the existing 32 MiB limit.

[Verifier](../../host/signatures.py) · [SDK key tools](../../scripts/signing.py) · [Lifecycle tests](../../tests/test_signing.py) · [GTK consent test](../../tests/browser_signing.py)
