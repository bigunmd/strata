# Strata

Strata combines a web UI with optional native computation. Strata Browser displays the app. Strata Runtime checks native launch requests in Rattle.

## Planned distribution and launch

Opening a link never runs native code. Installation and native access are separate user decisions.

```mermaid
flowchart LR
    subgraph Install["1 · Distribution"]
        direction TB
        Package["Developer builds and signs<br/>one package with a web UI,<br/>manifest and native variants"]
        Package -->|Publishes a link| User["User chooses Install"]
        User --> Check["Strata downloads the app<br/>and checks its signature,<br/>integrity and platform<br/>compatibility"]
        Check -->|Fail| Reject["Reject package"]
        Check -->|Pass| Local["Install locally"]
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

Strata currently opens trusted local apps in WebKitGTK and checks native launch permissions. It has no package installer, signature verification or OS sandbox. Rattle stage 0 runs without program proofs.

```sh
cd ~/github/strata
make setup          # first time, includes uv and AnTT
make browser        # strata://pressure-lab
make test           # runtime, native solvers and sample apps
make test-browser   # WebKit and tab lifecycle in Xvfb
```

[Pressure Lab](examples/pressure-lab/README.md) compares a Web Worker, single-threaded CPU, parallel CPU and CUDA. Enable **Native CPU** and **Native GPU**, then **Compare available modes**. Close the tab during a native run and select **Reopen Pressure Lab** to resume viewing it. Find [Pore Volume](examples/pore-volume/README.md) under **Local apps**.

| Target | Status |
| --- | --- |
| `linux-x86_64` | Tested on Ubuntu 24.04, WSL 2 and WSLg |
| `windows-x86_64`, `macos-aarch64`, `macos-x86_64` | Selection only |

[Setup and limits](docs/runtime.md) · [Contributing](AGENTS.md) · [MIT License](LICENSE)
