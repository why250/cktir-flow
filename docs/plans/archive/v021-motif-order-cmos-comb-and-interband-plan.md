# cktir-flow v0.21 Architecture Improvement Plan: Motif Signal-Flow Ordering, Pure CMOS Combinational Placer & Inter-Band Cut Minimization

**Target Repository:** `why250/cktir-flow`
**Baseline Commit:** `main@12c3ab0` (`v0.20.3`)
**Branch:** `feat/v021-motif-order-cmos-comb-and-interband`

---

## 1. Verified Baseline (`main@12c3ab0`, `v0.20.3`)

- **Codebase Hygiene:** `63` Python files under `src/cktir_flow/`, `15,401` raw lines (`0 > 560`, `0 > 600`; largest file `layer_b/p6_closure.py` at `551` lines).
- **Static & Unit Checks:** `ruff check src tests scripts` = `0` errors; `pytest -q` = `165 passed, 2 skipped`.
- **Internal 39-Benchmark Hard Gate:**
  - Core 23: `23/23` pass, `min = 86.60` (`sar_bit_slice.ckt.json`), `avg = 93.21`
  - Tier 2 (12): `12/12` pass, `min = 87.00` (`esd_diode_clamp.ckt.json`), `avg = 91.34`
  - Tier 3 (4): `4/4` pass, `min = 85.30` (`preamplifier.ckt.json`), `avg = 87.70`
- **165-Circuit Golden Calibration (`cktir-golden-schematics@bda9585`, `cal=115`, `heldout=49`):**
  - Status: `HEALTHY` (`any_alert=false`, `164/165` compiled)
  - Held-Out (`n=49`): Pairwise Accuracy `89.8%`, Inversion Rate `18.4%`, Mean Gap `+18.83`
  - Held-Out Mean Feature Deltas (`F - G`):
    - `wire_len_per_net = +415.6792`
    - `wire_bends_per_net = +1.7244`
    - `wire_crossings_per_net = +0.9002`
    - `area_utilization = -0.0870`
    - `aspect_ratio = +0.0913`
    - `local_stub_ratio = +0.2747`

---

## 2. Root-Cause Diagnosis (`file:symbol` Evidence)

Analysis of the `n=49` Held-Out corpus and its Top 5 wire-length offenders (`9snpnsxfw5`, `849btky2jj`, `xbgk9x4qcy`, `es22ayzew3`, `gw67crty84`) identifies four structural bottlenecks:

1. **Post-wrap MILP invalidation (`layer_b/p4_placement.py:run_p4_placement`):**
   `solve_vertical_jog_milp` runs *before* `compact_wide_grid_placement`, `optimize_device_orientations`, and `refine_band_x_order`. On multi-band wrapped circuits, band repackaging and x-swaps invalidate the earlier MILP vertical alignments. Meanwhile `layer_b/p6_closure.py` is at `551` lines (9 lines under the `560` soft ceiling).
2. **Arbitrary motif placement order (`layer_c/grid_placer.py:GridSlotPlacementSolver.solve`):**
   `30 / 49` (`61.2%`) Held-Out circuits contain `>= 4` motifs. `diff_motifs`, `mirror_motifs`, and `cascode_motifs` are placed in raw list order rather than signal-flow / net-connectivity order, and multi-stage `diff_motifs` use a fixed `380.0` horizontal stride even on dense multi-stage circuits, causing long cross-canvas nets (e.g., `9snpnsxfw5` width `3118`, `net2 dx=3168`).
3. **Pure CMOS combinational circuits falling into analog motif placement (`layer_b/p4_placement.py:run_p4_placement`):**
   `cmos_digital` requires `len(devices) >= 24` and `cc_count >= 2`. Pure combinational CMOS cells (`849btky2jj` 26T Full Adder, `es22ayzew3` 35T Approx Sum, etc.) have `cc_count < 2` and fall into analog motif placement, fragmenting complementary PMOS/NMOS logic columns into scattered mirrors and producing excessive wire length and bends.
4. **Sequential band-fill cuts (`layer_c/corridor_expand.py:compact_wide_grid_placement`):**
   Multi-band wrapping partitions connectivity-ordered clusters greedily by width (`band_w + cl_w > target_w * 1.08`) without optimizing inter-band net cuts, leaving tightly coupled clusters split across bands.

---

## 3. Execution Matrix (C1 – C4)

| Phase | Target | Files | Core Mechanism |
|---|---|---|---|
| **C1** (`v0.21.0`) | `p6_closure.py` split + Post-wrap MILP | `layer_b/p6_ports.py` (new), `layer_b/p6_closure.py`, `config.py`, `layer_b/p4_placement.py` | Extract port-badge placement to `p6_ports.py` (`p6_closure.py <= 470` lines); add `FlowConfig.enable_post_wrap_milp` & `enable_cmos_combinational_placer`; run post-wrap `solve_vertical_jog_milp` when compaction or orientation/x-swap modifies coordinates. |
| **C2** (`v0.21.1`) | Motif Signal-Flow Ordering | `layer_c/motif_order.py` (new), `layer_c/grid_placer.py`, `layer_c/__init__.py` | Order `diff_motifs`, `mirror_motifs`, and `cascode_motifs` by `(min col_map, input-port adjacency, shared non-rail nets with recently placed motifs)` when `len(motifs) >= 3`; tighten multi-stage `diff_motifs` stride when `len(diff_motifs) >= 2`. |
| **C3** (`v0.21.2`) | Pure CMOS Combinational Placer | `layer_b/p4_cmos_comb.py` (new), `layer_b/p4_placement.py` | Detect pure combinational CMOS (`not instances`, all `nmos`/`pmos`, `>= 12` devs, `cc_count < 2`, no `diff_pair`, `>= 50%` complementary shared-gate polarity pairs); pair PMOS-over-NMOS gate columns, order by signal flow/connectivity, wrap into balanced bands when `> 6` columns. |
| **C4** (`v0.21.3`) | Inter-Band Cut Minimization | `layer_c/corridor_expand.py` | Deterministic 1-move / 1-swap refinement across multi-band partitions minimizing `HPWL_proxy + 120.0 * inter_band_cut_nets` subject to balanced band width and zero overlap. |

---

## 4. Guardrails & Non-Goals

- **Zero new third-party dependencies**; pure Apache-2.0 clean-room implementation (no CC0 gallery files vendored).
- **100% deterministic output** (canonical sorting and tie-breaking, no randomness or wall-clock heuristics).
- **File-size cap:** Every `src/cktir_flow/**/*.py` file `<= 560` raw lines (hard CI cap `600`).
- **Zero regression on internal benchmarks:** `39/39` pass (`Core 23 min >= 86.0`, Tier 2 `12/12`, Tier 3 `4/4`).
- **Non-goals:** No changes to `layer_d` scoring weights, no external solver dependencies, no breaking changes to public CLI/API signatures.

---

## 5. Verification Commands & DoD

```bash
ruff check src tests scripts
PYTHONPATH="src:../cktir/src" pytest -q
PYTHONPATH="src:../cktir/src" python3 scripts/publish_calibration_loop.py \
  --corpus ../cktir-golden-schematics \
  --output /tmp/v021_cal_report.json
```

**Definition of Done:**
1. `ruff check src tests scripts` exits `0`.
2. Max raw line count across `src/cktir_flow/**/*.py` is `<= 560`.
3. `pytest -q` passes with `0` failures (including new `tests/test_v021_motif_order_and_cmos_comb.py` and all 39 internal benchmarks).
4. Golden calibration loop remains `HEALTHY` (`any_alert=false`) with measurable reduction in Held-Out `wire_len_per_net` and `wire_bends_per_net` without degrading Pairwise Accuracy or Core 23 minimum score.
