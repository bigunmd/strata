# Strata

Strata Browser opens trusted local apps in WebKitGTK. Strata Runtime checks native launches in Rattle. [Pressure Lab](examples/pressure-lab/README.md) compares a Web Worker, single-threaded CPU, parallel CPU and CUDA on one pressure field.

```sh
cd ~/github/strata
make setup          # first time, includes uv and AnTT
make browser        # strata://pressure-lab
make test           # runtime, native solvers and sample apps
make test-browser   # WebKit and tab lifecycle in Xvfb
```

Web runs without grants. Enable **Native CPU** and **Native GPU**, then **Compare available modes**. Close the tab during a native run and select **Reopen Pressure Lab** to resume viewing it. Find [Pore Volume](examples/pore-volume/README.md) under **Local apps**.

| Target | Status |
| --- | --- |
| `linux-x86_64` | Tested on Ubuntu 24.04, WSL 2 and WSLg |
| `windows-x86_64`, `macos-aarch64`, `macos-x86_64` | Selection only |

[Setup and limits](docs/runtime.md) · [Contributing](AGENTS.md) · [MIT License](LICENSE)

Trusted code only. Rattle stage 0 runs without program proofs. The launch gate provides no OS sandbox.
