# Square Lab

Square a number on the Web or in a native Rattle CPU process. Save the number, update the app and see it return.

**Linux x86-64 · Signed demo · Optional CPU · No GPU required**

[Continue to Strata](http://localhost:8791/square-lab){ .md-button .md-button--primary }

This link opens the local handoff page on your own computer. It only works while the demo window is running. The page offers **Install in Strata** or **Open in Strata**. Visiting this site alone cannot install an app.

## Start the demo

Use a Strata checkout with [setup](../../runtime.md#setup) complete. Start the isolated demo library from the repository root.

```sh
make release-demo
```

1. Choose **Continue to Strata**, then **Install in Strata**. Verify the version, publisher and network details in the native window. Installation grants no CPU access.
2. Enter `23` and choose **Save input**. **Run Web** gives `529`. Native CPU asks for a separate grant.
3. Choose **Check for updates**, approve the download, then **Review update**. Confirm the replacement. Reopen Square Lab to see **Restored 23** and the new **Try 42** button. Previous native grants no longer apply.

## Direct installation links

If the local handoff is unavailable, copy a link into **App library → Install from link** in the demo window. A regular profile without the demo publisher will reject these packages.

| Signed package | What to try |
| --- | --- |
| [Square Lab 0.1.0](square-lab-0.1.0.strata) | Save a number and check for updates |
| [Square Lab 0.2.0](latest.strata) | Restore a saved input and try 42 |

The demo verifies packages against a public key pinned in the [demo launcher](../../../scripts/release_demo.py). Its SHA-256 fingerprint is `1f7f0f4fc76a83d0ce55eaa8f7ee4cdd89a9daf0170518ffa194fbb3edf2d117`. Trust only reviewed releases. Closing the demo window stops the local handoff. The demo library persists separately.
