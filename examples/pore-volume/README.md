# Pore Volume

Build independently with `make pore-volume` from the repository root. Run through Strata with an explicit grant.

```sh
printf '4 3\n' | .toolchain/uv-dist/bin/uv run --locked --offline python -m host pore-volume --allow-cpu
bash examples/pore-volume/tests/run.sh
```

Input is one ASCII line `WIDTH HEIGHT\n` followed by EOF. Each number has 1–4 decimal digits, no leading zeroes, and the separator is one space. The app rejects grids above 4,096 cells before computation.

Each synthetic cell occupies 1 m³. Its porosity in parts per thousand is `150 + (7*x + 11*y) % 51`, with zero-based coordinates. The same number gives the pore volume in litres. A 4 × 3 grid returns `2058\n`. The preview shows up to 12 × 12 cells. The native app sums the complete grid.

Exit status 0 means success, 2 invalid input, 3 too many cells and 4 an I/O error. The 21 tests check the exact output and exit status, including the size boundary and a failed write.
