# Strata

Strata combines a web UI with optional native computation. Strata Browser displays the app. Strata Runtime checks native launch requests in Rattle.

![Pressure Lab opens in Strata. After CPU and GPU access is granted, Web Worker, single-threaded CPU, parallel CPU and CUDA produce matching pressure fields.](docs/pressure-lab.gif)

*One recorded run on a 384 × 192 grid over 8,192 steps. Only the blank opening pause was trimmed. The final results stay on screen for 4.5 seconds.*

## Distribution and launch roadmap

Opening a link only displays a page. The prototype supports local links and separate native grants. Public distribution and OS isolation are planned.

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

Use only trusted apps. Native programs run with your Linux user permissions. Rattle stage 0 runs without program proofs.

```sh
cd ~/github/strata
make setup          # first time
make browser        # open the app library
make test
make test-browser
```

Build [Pressure Lab](examples/pressure-lab/README.md) with `make publisher` once and `make package`. Run `make serve` for two [demo libraries](docs/packages.md#try-local-links) on localhost. Try [Open](http://localhost:8787/pressure-lab) or [Install](http://localhost:8788/pressure-lab). Stop with `make stop-server`.

For the regular library, choose **Install package…** in `make browser` and select `dist/pressure-lab-1.0.0.strata`. [Pore Volume](examples/pore-volume/README.md) remains bundled.

| Target | Status |
| --- | --- |
| `linux-x86_64` | Tested on Ubuntu 24.04, WSL 2 and WSLg |
| `windows-x86_64`, `macos-aarch64`, `macos-x86_64` | Selection only |

[Setup and limits](docs/runtime.md) · [Contributing](AGENTS.md) · [MIT License](LICENSE)
