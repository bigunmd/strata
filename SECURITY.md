# Security policy

Strata is an experimental prototype. Please report security problems affecting the current `main` branch. There is no maintained release series.

## Report privately

Sign in to GitHub and [report a vulnerability privately](https://github.com/bigunmd/strata/security/advisories/new) to the repository maintainers. You can also open **Security** on the repository page and select **Report a vulnerability**.

Include the commit, platform, affected component, observed behavior and potential impact. Use a minimal example with dummy data. Remove personal information, tokens and signing keys. Keep sensitive details out of public issues and pull requests.

## Trust boundaries

- Run only trusted applications. A package signature authenticates its publisher and contents. It does not establish that the code is safe.
- The [Rattle runtime](runtime/src/main.rt) checks native launch requests. The stage 0 build skips program proofs. There is no OS sandbox. Native programs run with your Linux account's permissions.
- The [local link demo](docs/packages.md#link-boundaries) is for single-user development. Other local processes can contact its loopback endpoints.
