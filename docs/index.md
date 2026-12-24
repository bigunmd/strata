# Develop for Strata

Build a local app with a web interface and a native [Rattle](https://github.com/anthropics/rattle) calculation. With SDK v1, the same signed package contains the page, its resources and a Linux x86-64 CPU executable.

| Start here | What you will get |
| --- | --- |
| [Build your first app](sdk/quickstart.md) | Square Lab in a disposable Strata window. Compare Web and CPU, then change the app. |
| [Install and update Square Lab](apps/square-lab/index.md) | Try two signed releases in an isolated demo library. |
| [Work with an LLM agent](sdk/agents.md) | Structured commands, permission boundaries and a repeatable acceptance test. |
| [Dual signatures](sdk/signing.md) | Create an independent authority, rotate release keys and review a transition. |
| [Desktop and UI kit](desktop.md) | Run Pore Volume without Python and reuse Strata colors and controls. |
| [SDK v1 reference](sdk/reference.md) | Manifest, JavaScript bridge, process I/O, error codes and limits. |
| [Machine-readable contract](../sdk/v1/contract.json) | Version numbers, supported commands, byte limits and an input/output example. |

For tools that read plain text, use the [agent index](https://bigunmd.github.io/strata/llms.txt) or the [complete SDK context](https://bigunmd.github.io/strata/llms-full.txt).

## What runs where

1. The page renders locally in WebKit. JavaScript can compute without native access.
2. A user action requests a named mode and input. Strata owns the permission dialog. [Rattle checks the launch](runtime.md#launch-protocol).
3. The [Linux sandbox](linux-sandbox.md) starts a separate process. The page receives its output or an error. Users can stop it in Task Manager.

Use only trusted source code and packages from a locally trusted publisher. Stage 0 builds are unproved. The SDK targets one CPU mode. See [Pressure Lab](../examples/pressure-lab/README.md) for the existing multi-mode package and its separately reviewed CUDA module.

[Installation and storage](packages.md) · [Documentation publishing](publishing.md) · [Contributing](../CONTRIBUTING.md)
