# Contributing to Strata

A small test, a clearer setup step or a reproducible bug report is a good first contribution. Read the [code of conduct](CODE_OF_CONDUCT.md) and [project guidelines](AGENTS.md). Use [private reporting](SECURITY.md) for security concerns.

## Try a first change

1. Check [existing issues](https://github.com/bigunmd/strata/issues). For a larger change, describe the user problem in a [feature request](https://github.com/bigunmd/strata/issues/new?template=feature.yml) first.
2. Fork the repository and clone your fork into `~/github/strata` in Linux. Use Git with SHA-256 support. The tested environment is Ubuntu 24.04 on x86-64 with WSL 2 and WSLg. Check the [build prerequisites](docs/runtime.md#setup), including uv and rustup.
3. From the checkout, create a focused branch and run the bundled example. The first setup downloads the pinned toolchains.

```sh
git switch -c chore/runtime-input-tests
make setup
make demo
```

Expect `2058` from Pore Volume. This path exercises the [Rattle launch checks](runtime/src/main.rt) and a [Rattle app](examples/pore-volume/src/main.rt) without a GPU or a signing key.

## Ideas for a small patch

- Add a case to the [selection tests](tests/test_runtime_frame.py) with two mode names that differ only in their final byte. Check that both return the correct row ID.
- Check keyboard navigation in the [app library](browser/library.py) and improve a missing focus cue.
- Follow [the local link walkthrough](docs/packages.md#try-local-links) from a clean checkout and clarify a confusing step.

Keep app-specific inputs, UI and limits in the app. Keep the launch protocol in Rattle and platform code in adapters. Use uv with the pinned interpreter and locked dependencies. The Make targets set this up for you.

## Test and submit

Run `make test` and, for UI changes, `make test-browser` with Xvfb. For GPU results, include the device, grid, steps and field comparison. State which checks you skipped and why. Keep generated binaries, keys, profiles and private logs out of Git.

Use English, Conventional Branch names such as `feat/app-library` or `fix/tab-focus`, and [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/) such as `test(runtime): cover oversized GPU requests`. Do not add co-author credits or trailers.

Push to your fork and open a pull request against `bigunmd/strata` on `main`. Describe the change, how to reproduce it and what you tested.
