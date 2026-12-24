# Pressure Lab

Build independently with `make publisher` once and `make package`. In `make browser`, [install the signed package](../../docs/packages.md) from `dist/pressure-lab-1.3.0.strata`. Open it in the app library or use `strata://pressure-lab` after installation. With no save, the initial simulation runs in a JavaScript Web Worker without using native permissions. Adjust either well, the grid or the step count. Choose **Run** on one row or **Compare available modes**. In the Strata dialog select CPU, GPU or both, then choose **Allow once**, **Allow until tab closes** or **Remember for this app**. **Web only** keeps the comparison local to the worker. Review or revoke access through **☰ → App library**. Each comparison runs sequentially, starting with Web. Changing an input clears measurements.

Hover over the map for pressure in bar. The timeline replays sixteen measured snapshots. The initial frame is illustrative. Intermediate images are quantized to 160 × 80, the final field uses every computed cell. Playback does not delay the solver.

## Stop or resume a native task

1. Select 1024 × 512 and 32,768 steps. Choose **Run** on **CPU · 1 thread** and allow once.
2. Open **☰ → Task Manager**. Close the app tab with **×**. The same task continues. Choose **Return to app** to reattach. Temporary permissions expire when the tab closes. Restored jobs show host time marked with an asterisk and no speed ratio.
3. Reopen **Task Manager** and choose **Stop** while the task runs. Wait for **Stopped**, then try a smaller grid. The cancelled run has no final field or timing. For a comparison, Stop during a native mode also skips remaining modes. The Web Worker belongs to the page and does not appear as a native task.

## Save a scenario

Choose **Save scenario** to replace the single save with the current grid, step count and well pressures. Wait for **Saved**. Change a slider and choose **Load** to restore it, or quit Strata, restart with the same profile and open Pressure Lab. A valid save restores automatically without starting a calculation or granting permissions. A fresh tab loads the shared save. Returning to a task restores that task’s inputs instead.

A completed run caches one 160 × 80 preview. Only matching settings show **Cached preview**. Run again for measurements and a full field. [Clear cache](../../docs/packages.md#app-storage) in the library keeps the scenario. Invalid saves leave controls unchanged.

**App library → Export save…** writes the scenario as JSON. For example, `{"version":1,"width":256,"steps":4096,"high":355,"low":135}` describes a 256 × 128 grid with well pressures in bar. [Change location](../../docs/packages.md#manage-files-in-the-app-library) moves both the scenario and preview.

Choose **Import save…** on the app card and select an exported JSON file, including version 1 saves from Pressure Lab 1.1. Confirm the values before replacing your save. All Pressure Lab tabs close on success. Choose **Open** to review the imported settings without starting a calculation. Invalid files, cancellation and failed writes leave the current inputs and stored data intact.

## Model

Each cell starts at 250 bar. The outer boundary is held at 250 bar. Two circular wells have fixed user-selected pressures, centered at 11/32 and 21/32 of the width, at mid-height. The well radius is 1/32 of the width. Every free cell updates from the previous field using the explicit diffusion stencil below.

```text
next = 0.5 * center + 0.125 * ((north + south) + (west + east))
```

The nonnegative weights sum to one. Each step is a convex combination of existing pressures. This is a dimensionless educational model without geological calibration. Changing the grid changes the cell spacing, so compare only identical inputs. The plot fits the available screen area.

## Measurement

- **Elapsed** runs from dispatch to the complete float32 field in JavaScript. It includes worker or process startup, Rattle admission and Linux sandbox setup for native runs, progress transport and final result decoding. CUDA also includes driver setup, PTX compilation with the disk cache disabled, host-to-device initialization, sixteen device-to-host field copies and synchronization. The permission decision finishes before timing starts. Presentation and subsequent replay are outside the timing.
- **Steps/s** divides the number of whole-grid updates by elapsed seconds. **UI gap** measures the longest observed interval between animation frames during the run, including the last delivery. This measures responsiveness of the page, not input latency. Hidden or restored runs lack a reliable gap.
- **Max Δ bar** compares every final cell against the Web result for the same inputs. All solvers use binary32, the same sum order and exact power-of-two weights. The 0.001 bar acceptance threshold allows about 33 float32 spacings near 400 bar and is far below the 5 bar control increment. A separate test compares a small asymmetric case to a double-precision implementation. Ratios are Web elapsed divided by mode elapsed and appear only for matching fields.
- The Linux sandbox limits parallel CPU to eight logical CPUs and clears inherited OpenMP settings. The [reviewed CUDA helper](../../docs/linux-sandbox.md#shared-gpu-exception) uses the shared WSL driver on the first visible NVIDIA device. Driver errors appear in the page. There is no CPU fallback in GPU mode.

## Historical measurements before sandbox v1

Three consecutive comparisons in WSLg on an Intel Core i5-14600KF and GeForce RTX 4080 SUPER, with CPython 3.15.3 and WebKitGTK 2.52.6. The grid was 384 × 192, with 8,192 steps and wells at 380 and 120 bar. The table gives median values per column. All three native fields matched Web exactly in all runs.

| Mode | Elapsed, ms | Steps/s | Longest UI gap, ms | Web time / mode time |
| --- | ---: | ---: | ---: | ---: |
| Web Worker | 1573 | 5208 | 44 | 1.00 |
| CPU, 1 thread | 459 | 17847 | 38 | 3.43 |
| CPU, 12 threads | 120 | 68267 | 59 | 12.89 |
| CUDA | 298 | 27490 | 61 | 5.32 |

These results include transfer overhead and vary with workload, caching, scheduling and display. They do not imply that GPU or parallel execution always wins.
