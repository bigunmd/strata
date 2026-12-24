# Security policy

Strata is an experimental prototype. Please report security problems affecting the current `main` branch. There is no maintained release series.

## Report privately

Sign in to GitHub and [report a vulnerability privately](https://github.com/bigunmd/strata/security/advisories/new) to the repository maintainers. You can also open **Security** on the repository page and select **Report a vulnerability**.

Include the commit, platform, affected component, observed behavior and potential impact. Use a minimal example with dummy data. Remove personal information, tokens and signing keys. Keep sensitive details out of public issues and pull requests.

## Trust boundaries

- Run only trusted applications. A package signature authenticates its publisher and contents. It does not establish that the code is safe.
- The [Rattle runtime](runtime/src/main.rt) checks native launch requests. The stage 0 build skips program proofs. The [Linux sandbox](docs/linux-sandbox.md) restricts native app files, system calls, network and resource use. Launch fails if required controls are unavailable. The browser, installer and admission code remain trusted host components.
- The GPU profile additionally requires a reviewed executable digest. It exposes the shared WSL driver and lacks GPU memory and compute quotas. Keep untrusted native code disabled.
- The [local link demo](docs/packages.md#link-boundaries) is for single-user development. Other local processes can contact its loopback endpoints.
- [Package downloads](docs/releases.md#transport-policy) require authenticated TLS 1.3 and an independently trusted Ed25519 publisher. The optional strict hybrid policy covers key exchange only. Publisher keys and TLS certificates still use classical authentication.
