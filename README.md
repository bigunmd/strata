# Strata

Strata Browser opens trusted local apps in a single WebKitGTK tab. Strata Runtime checks each launch in Rattle. A host adapter runs the selected native app in a separate process.

## Run in Linux or WSL 2

```sh
cd ~/github/strata
make setup          # first build only
make browser        # open strata://pore-volume
make demo           # CLI example, prints 2058
make test           # native programs and platform selection
make test-browser   # GUI smoke test in Xvfb
```

Enable **CPU access** in the toolbar and select **Calculate volume**. The [sample app](examples/pore-volume/README.md) owns its UI, input format, limits and calculation.

| Target | Status |
| --- | --- |
| `linux-x86_64` | Tested in Ubuntu 24.04 on WSL 2 with WSLg |
| `windows-x86_64` | Target selection only |
| `macos-aarch64` | Target selection only |
| `macos-x86_64` | Target selection only |

[Anthropic Rattle](https://github.com/anthropics/rattle) currently targets x86-64 Linux. This prototype uses stage 0 without program proofs. No sandbox, downloads or GPU execution. See [setup and launch protocol](docs/runtime.md).

Use Conventional Branch and Conventional Commits without co-authors. See [AGENTS.md](AGENTS.md).

[MIT License](LICENSE)
