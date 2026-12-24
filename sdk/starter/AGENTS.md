# Working on this Strata app

- Read app.toml, cases.json, src/main.rt and app.js together. The app owns its input grammar, validation, output and UI. Keep strata.js identical to the SDK v1 bridge.
- Use the Strata checkout's sdk/strata executable. Read the current contract with `"$SDK" --json contract`. Run `"$SDK" --json check .` before building.
- Maintain Web behavior without a native grant. A user gesture starts a CPU request. Handle refusal, cancellation and restoration. Never supply an executable path or command from the page.
- Use a dedicated SDK publisher outside the project. Request consent before creating a persistent publisher, granting native access or publishing. Keep keys, profiles and dist out of source control.
- Build with `"$SDK" --json build .`, then verify the returned package path. With permission to run this trusted app, use `"$SDK" --json test "$PACKAGE" --cases cases.json --allow-cpu`.
- Test a normal input, boundaries, bad input, Web operation and a declined prompt. Report actual results and skipped checks. Change the app version for changed releases.
