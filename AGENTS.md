# Strata

- Work only in Linux under WSL 2 in `~/github/strata`. Do not create a Windows checkout.
- Use English throughout the repository, including source, comments, UI, tests, documentation, instructions and commit messages. Keep the README short.
- Keep `make native`, `make test-native` and the native launch path independent of Python. Exercise the GTK/WebKit browser after native or UI changes. Maintain common desktop styles in `ui/v1`.
- Keep Python confined to the optional loopback server under demo/. Run it through uv with the interpreter pinned in Makefile. The browser, SDK, packer, regression tests, icons and documentation build must run without Python or uv. Keep browser state and permissions in Rattle and OS bindings in native adapters.
- Use Conventional Branch names such as `feat/runtime-bootstrap`, `fix/input-limit` and `chore/toolchain`. The primary branch is `main`.
- Use Conventional Commits, for example `feat(runtime): check launch permissions`. Do not credit co-authors or add co-author trailers. Keep Git local unless explicitly asked to publish.
- Write the runtime and native apps in Rattle. Keep app-specific logic, UI and limits outside the generic runtime and browser. Keep platform dependencies in adapters.
- Only run trusted local apps. Do not expose a command runner to web content. Never describe a launch check as a sandbox.
- Run `make test` for changes and `make test-browser` for the GUI. Report any unverified steps. Keep build products and tools out of Git.
- For app work, start with [the agent workflow](docs/sdk/agents.md) and [the SDK contract](sdk/v1/contract.json). Keep generated apps independent of the host. Run `make docs` for documentation or SDK changes.
