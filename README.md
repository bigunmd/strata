# Strata

[![Launch checks in Rattle](https://img.shields.io/badge/Launch_checks-Rattle-08796f)](https://github.com/anthropics/rattle) [![Platform Linux x86-64](https://img.shields.io/badge/Platform-Linux_x86--64-20455d)](docs/runtime.md#setup) [![MIT License](https://img.shields.io/badge/License-MIT-516476)](LICENSE)

Strata is an experimental browser for signed apps that combine a web UI with native CPU and GPU computing. The [Strata Runtime](runtime/src/main.rt) uses [Anthropic Rattle](https://github.com/anthropics/rattle) to check each native launch request against the user's CPU or GPU grant and the input size limit.

![Pressure Lab opens in Strata. After CPU and GPU access is granted, Web Worker, single-threaded CPU, parallel CPU and CUDA produce matching pressure fields.](docs/pressure-lab.gif)

*[Pressure Lab](examples/pressure-lab/README.md) compares a JavaScript Web Worker, C++ on one or more CPU threads (OpenMP), and NVIDIA CUDA. This earlier recording shows the former permission switches. Only the opening pause was trimmed.*

**[Developer SDK v1](https://bigunmd.github.io/strata/)** · [Build your first app](docs/sdk/quickstart.md) · [Agent workflow](docs/sdk/agents.md) · [API and CLI](docs/sdk/reference.md) · [llms.txt](https://bigunmd.github.io/strata/llms.txt)

## Distribution and launch roadmap

Try [Square Lab](https://bigunmd.github.io/strata/apps/square-lab/) with `make release-demo`. Strata supports [HTTPS installs and updates](docs/releases.md) from locally trusted publishers. Opening a link alone grants no access.

```mermaid
flowchart LR
    subgraph Install["1 · Distribution"]
        direction TB
        Package["Developer builds and signs<br/>one package with a web UI,<br/>manifest and native variants"]
        Package -->|Publishes a link| User["User chooses Install"]
        User --> Check["Strata downloads the app<br/>and checks its signature,<br/>integrity and platform<br/>compatibility"]
        Check -->|Fail| Reject["Reject package"]
        Check -->|Pass| Local["Confirm installation<br/>in Strata"]
    end
    subgraph Run["2 · Execution"]
        direction TB
        UI["Open the local UI<br/>Web runs without<br/>native permissions"]
        UI -->|Explicit native request| Grant{"Required CPU or GPU<br/>access granted?"}
        Grant -->|No| Deny["Deny launch"]
        Grant -->|Yes| Native["Runtime starts an<br/>isolated native process"]
        Native -->|Result| UI
    end
    Install -->|On success| Run
    style Install fill:transparent,stroke:#8996a3
    style Run fill:transparent,stroke:#8996a3
    classDef accent stroke:#0d9488,stroke-width:2px
    class Package,UI,Native accent
```

## Run the current prototype

Use trusted apps only. The [Linux sandbox](docs/linux-sandbox.md) requires Bubblewrap, seccomp and a systemd user manager with cgroup v2. Only approved GPU binaries can use the shared WSL driver. The [Rattle stage 0 build](scripts/build.sh) uses `--unproved` and provides no formal verification.

```sh
cd ~/github/strata
make setup          # first time
make browser        # open the app library
make test
make test-browser
```

The [Rattle desktop](docs/desktop.md) is the default. Browser, SDK, packaging, tests and docs run without Python. [Import an older profile](docs/desktop.md#import-an-older-profile) into a new directory. Only the optional loopback demos use Python.

Build Pressure Lab with `make publisher` once and `make package`. For a different profile or dual signatures, see [local file approval](docs/packages.md#approve-one-local-file). Run `make serve` for two [demo libraries](docs/packages.md#try-local-links) on localhost. Try [Open](http://localhost:8787/pressure-lab) or [Install](http://localhost:8788/pressure-lab). Stop with `make stop-server`.

For the regular library, choose **Install app...** in `make browser` and select `dist/pressure-lab-1.3.0.strata`. Choose **Compare available modes** to review [native access](docs/packages.md#native-permissions). Use **+** for another tab and **☰** for App library and Task Manager. [Pore Volume](examples/pore-volume/README.md) remains bundled.

| Target | Status |
| --- | --- |
| `linux-x86_64` | Tested on Ubuntu 24.04, WSL 2 and WSLg |
| `windows-x86_64`, `macos-aarch64`, `macos-x86_64` | Selection only |

[Setup and limits](docs/runtime.md) | [Contributing](CONTRIBUTING.md) | [Code of conduct](CODE_OF_CONDUCT.md) | [Security](SECURITY.md)
