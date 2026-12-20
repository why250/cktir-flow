# cktir-flow v0.17.x Improvement Plan: Classless Golden SVG Parity, Aspect/Wire Compaction & Digital-Bus Stubbing

**Status**: Implemented (`v0.17.3`)  
**Target Versions**: `v0.17.0` – `v0.17.3`  
**Baseline Commit**: `main@6a84d6d` (`v0.16.3`, live on PyPI)  
**Date**: 2026-12-15

---

## 1. Live Calibration & Code-Grounded Baseline (`main@6a84d6d`)

First live end-to-end run against **50 human-verified, netlistable circuits** from `https://analog-canvas.tokenzhang.com/` (`--verified 1 --netlistable 1 --max 50`, stored strictly outside this repository):
- **Rights gate**: `27/50` passed explicit `CC0-1.0` (`open-circuit-v1`) receipts; `23/50` legacy entries without receipts were rejected.
- **SPICE compilation**: **`26/27` (`96.3%`)** compiled cleanly through `cktir` + `FlowSchematicCompiler` (`1` failed on SPICE stimulus syntax `V1 net3 net5 DC 0 sin=0 1.2 100meg` in `Rectifier_CCP`).
- **Live Pairwise Metrics (`n = 26` CC0 circuits)**:
  - Pairwise Accuracy (`Score(G) > Score(F)`): **`88.5%`** (`23/26`)
  - Inversion Rate (`Score(F) >= Score(G) - 8.0`): **`34.6%`** (`9/26`)
  - Mean Gap (`Score(G) - Score(F)`): **`+16.54`**
  - **Mean Feature Deltas (`feat(F) - feat(G)`)**: `aspect_ratio: +1.50` (`Golden median = 1.44`, `p25–p75 = 1.24–1.68`), `wire_bends_per_net: +1.33` (`Golden median = 0.50`), `wire_crossings_per_net: +1.19`, `wire_len_per_net: +562.9` (`Golden median = 66.1`), `terminal_departures: +0.31`, `symmetry_alignment: -0.06`.
- **Internal 39 benchmarks + codebase**: `58` src files (`13,592` raw lines, max `layer_b/p6_closure.py` `555` lines), `ruff` `0` errors, `39/39` hard-gate pass, Tier 4 external suite `100%` green, `0` text clips, `5` text overlaps (`-81.5%` vs `v0.14.3`), `661` total crossings (`opamp_cascode`: `score=89.1`, `util=0.23`, `xing=11`).

---

## 2. Root-Cause Gap Table (Backed by Live Run & `file:symbol`)

| ID | Gap | Exact Code Evidence (`file:symbol`) | Measured Live Symptom |
| :--- | :--- | :--- | :--- |
| **G1** | **Classless Golden SVG blind spot (`G_util = 0.00`, `G_xing = 0.00`)** | `src/cktir_flow/layer_d/golden_metrics.py:_is_symbol_group`, `_collect_group_bboxes`, `_collect_wire_stats` expect `class="device"` / `<path>` wires | Real `analog-canvas` SVGs have `classes: []`, `73` `<polyline>` wires, `52` classless `<g>` groups, and `<text><tspan>` labels -> all 26 Golden SVGs reported `area_utilization=0.00`, penalizing every Golden circuit `-10` pts and creating false inversions (`CMBGR`: `G=88.1` vs `F=97.9`) |
| **G2** | **Ingestion & batch-calibration fragility on real Gallery outputs** | `scripts/golden_corpus_ingest.py:_extract_license` (misses nested `rights["contributions"][*]["license"]`) & `_resolve_asset` (misses `circuits/<id>/schematic.svg` + `source.sp` and `entries/<id>.json`); `scripts/calibrate_scorer.py:64` (no `try/except` around `_compile_spice_to_svg`) | Unpatched `golden_corpus_ingest.py` accepted `0/50` on raw `gallery-download.mjs` output; 1 unparseable stimulus line (`sin=0 1.2 100meg`) aborted the entire 27-circuit calibration batch |
| **G3** | **Excess aspect ratio (`+1.50`) and wire length (`+563px/net`) vs. human Golden schematics** | `src/cktir_flow/layer_b/p4_placement.py:run_p4_placement` & `layer_c/grid_placer.py` | On 26 real CC0 circuits, `cktir-flow` layouts are `1.50` flatter/wider than Golden (`median AR 1.44`) with `3.6×` more bends (`+1.33/net`) and `~10×` longer wires (`+562.9/net`) |
| **G4** | **Duplicate adjacent bias pills, tight Dummy Dock spacing, and digital-bus crossings** | `src/cktir_flow/layer_b/p6_closure.py`, `layer_b/p4_dummy_dock.py:attach_dummy_dock`, `layer_c/ortho_router.py:_route_net_orthogonal` | Visual inspection of `opamp_cascode` shows duplicate adjacent pills (`VB_B`/`VB_B` on `M11`, `IB`/`IB` on `XM100_1`, `VB_A`/`VB_A` on `M10`) and tight `M100d1`/`M2d1` spacing; digital buses (`sar_adc_top=168`, `sar_logic_8b=143`) keep 39-benchmark total crossings at `661` (vs `<= 460` target) |

---

## 3. Execution Matrix (4 Sequential/Semi-Parallel PRs)

| PR | Target Version | Scope | Depends On | Est. `+LOC` | Risk | CI Impact |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| **PR-1** | `v0.17.0` | **Classless SVG Support in `golden_metrics.py` + `ingest`/`calibrate` Real-Gallery Hardening** | None | `+180` src/scripts / `+120` tests | Low | `+2s` |
| **PR-2** | `v0.17.1` | **Aspect-Ratio (`~1.4–2.0`) & Wire-Length Compaction in `p4_placement` / `grid_placer`** | PR-1 | `+160` src / `+90` tests | Medium (Core 23 non-regression) | `+2s` |
| **PR-3** | `v0.17.2` | **Bias-Pill Deduplication, Dummy Dock Pitch Relief & Digital-Bus Stubbing** | PR-1 (parallelizable with PR-2) | `+130` src / `+90` tests | Medium (SVS 0-open invariant) | `+2s` |
| **PR-4** | `v0.17.3` | **True-Metric Bradley-Terry Recalibration on 50+ Live CC0 Circuits (70/30 Split)** | PR-1, PR-2, PR-3 | `+70` src / `+70` tests | Low | `+1s` |

---

## 4. Detailed Work Packages & Explicit Contracts

### PR-1 (`v0.17.0`): Real-World Golden Pipeline Hardening
- **`src/cktir_flow/layer_d/golden_metrics.py`** (keep `<= 320` raw lines):
  - Parse `<polyline points="...">` orthogonal segments alongside `<path d="...">` and `<line>` in `_collect_wire_stats` so classless SVGs report true `wire_bends_per_net`, `wire_len_per_net`, and `wire_crossings_per_net`.
  - Infer symbol bounding boxes on classless SVGs from leaf `<g>` subtrees containing `>= 2` geometric primitives (`<line>`, `<path>`, `<circle>`, `<polygon>`, `<polyline>`) whose area lies within `[400, 40_000]` px² (excluding full-canvas background rects).
  - Extract `<text>` strings recursively via `"".join(elem.itertext()).strip()` to support `<text><tspan>...</tspan></text>` hierarchies.
- **`scripts/golden_corpus_ingest.py`**:
  - Extend `_extract_license` to inspect both top-level `rights["license"]` and nested `rights["contributions"][*]["license"]` (requiring explicit `CC0-1.0` or whitelisted SPDX ID).
  - Extend `_resolve_asset` to recognize `circuits/<id>/schematic.svg` + `source.sp` / `netlists/saved.sp` and add optional `--fetch-missing` to fetch `/api/gallery/<id>/preview.svg` + `/api/gallery/<id>?summary=1&netlist=spice` directly from `gallery-download.mjs` `entries/<id>.json` outputs.
- **`scripts/calibrate_scorer.py`**:
  - Wrap `_compile_spice_to_svg` in `try/except`, record skipped/failed circuits in `calibration_report.json["failed_compile"]`, and keep batch execution alive.

### PR-2 (`v0.17.1`): Aspect-Ratio & Wire-Length Compaction
- **Target Modules**: `src/cktir_flow/layer_b/p4_placement.py`, `src/cktir_flow/layer_c/grid_placer.py`.
- **Compaction Strategy**:
  - Introduce adaptive multi-band row wrapping when estimated single-band `aspect_ratio > 2.2` on medium circuits (`12 <= N <= 45`), pulling `cktir-flow`'s live CC0 `aspect_ratio` delta down from `+1.50` toward `<= +0.60`.
  - Tighten inter-column/row whitespace post-routing to cut mean `wire_len_per_net` delta by `>= 30%` and push `opamp_cascode` `util` from `0.23` to `>= 0.28` and `preamplifier` from `0.14` to `>= 0.22`.

### PR-3 (`v0.17.2`): Bias-Pill Deduplication, Dummy Dock Relief & Digital-Bus Stubbing
- **Target Modules**: `src/cktir_flow/layer_b/p6_closure.py` (split pill helper into `layer_b/p6_svg_emit.py` to keep `p6_closure.py <= 555` raw lines!), `layer_b/p4_dummy_dock.py`, `layer_c/ortho_router.py`.
- **Fixes**:
  1. Deduplicate adjacent same-net pill labels within `48px` Euclidean distance (`VB_B`/`VB_B`, `IB`/`IB`, `VB_A`/`VB_A`).
  2. Increase Dummy Dock horizontal inter-device pitch by `+20px` so `(×M)` labels (`M100d1 (×10)`) never crowd adjacent drain stubs.
  3. Extend `FlowConfig.signal_stub_span_threshold` eligibility to high-fanout digital control/bus nets (`fanout >= 4`, non-differential, adding `>= 4` crossings) so `sar_adc_top` and `sar_logic_8b` drop total 39-benchmark crossings from `661` to `<= 460`.

### PR-4 (`v0.17.3`): True-Metric Bradley-Terry Recalibration on 50+ Live CC0 Circuits
- Re-run `golden_corpus_ingest.py --cc0-only --fetch-missing` + `calibrate_scorer.py --fit-weights` on 50+ live CC0 circuits using the fixed classless SVG extractor (true `G_util` and `G_xing`).
- Apply rounded deterministic weights to `layer_d/scorer.py` and verify on the untouched 30% Held-Out Split + all 39 internal benchmarks.

---

## 5. Non-Goals & Compatibility Guardrails

- **Strict Clean-Room Apache-2.0**: Zero Gallery SVG/JSON/SPICE files vendored into `cktir-flow`; `--cc0-only` remains the default rights gate.
- **File-size & LOC guardrails**: Every file in `src/cktir_flow/` MUST remain `<= 560` raw lines (hard ceiling `600`, noting `p6_closure.py` is currently `555` and must stay `<= 555`); steady-state total source `<= 14,150` raw lines.
- **Zero regressions**: `39/39` internal hard-gate pass, `0` text clips, Core 23 `min >= 85.0`, Tier 4 external suite `100%` green.

---

## 6. Risk & Mitigation

| PR | Primary Risk | Concrete Mitigation |
| :--- | :--- | :--- |
| **PR-1** | Classless `<g>` heuristic over-counts decorative shapes as device bboxes | Bound candidate symbol bbox area (`[400, 40_000]` px²), exclude root/canvas rects, and unit-test against sanitized classless `<polyline>`/`<tspan>` fixtures |
| **PR-2** | Multi-band wrapping introduces extra bends or regresses Core 23 | Gate wrapping strictly at `est_ar > 2.2` and `12 <= N <= 45`; verify Core 23 `min >= 85.0` and `avg >= 92.0` |
| **PR-3** | Digital-bus stubbing creates false opens or breaks `p6_closure.py` 560-line cap | Move pill dedup helper into `p6_svg_emit.py` (currently `325` lines) and assert `0` opens/shorts via `audit_svg_connectivity` |
| **PR-4** | Weight changes from live CC0 fit shift Core 23 baseline unevenly | Cap per-weight delta to `±30%` of `v0.16.3` defaults and validate on both 30% Held-Out CC0 split and 39 internal benchmarks |

---

## 7. Verification Commands & Acceptance Dashboard

```bash
ruff check src tests
ANALOG_CANVAS_EDA_SOURCE_V3_SCHEMA=../analog-canvas/fixtures/eda-source/eda-source-v3.schema.json \
  ANALOG_CANVAS_REPO=../analog-canvas pytest -q
find src/cktir_flow -name '*.py' -exec wc -l {} + | sort -n | tail -n 10
```

| Metric | Baseline (`v0.16.3` @ `6a84d6d`) | Target (`v0.17.3`) |
| :--- | :---: | :---: |
| **Live CC0 Golden `util` extraction** | `0.00` (classless SVG blind spot) | **True non-zero median (`~0.25–0.45`)** |
| **Live CC0 `ingest` -> `calibrate` zero-crash rate** | Crashed on `sin=` stimulus; `0` accepted on raw `entries/` | **`100%` batch completion (auto-skip failed SPICE, direct `entries/` support)** |
| **Live CC0 Held-Out Pairwise Accuracy / Inversion Rate** | `88.5%` / `34.6%` (skewed by `G_u=0`) | **`>= 90%` / `<= 15%`** (on true metrics) |
| **Live CC0 `aspect_ratio` / `wire_len_per_net` delta** | `+1.50` / `+562.9` | **`<= +0.75` / `<= +350`** |
| **Internal 39 benchmarks crossings / text overlaps** | `661` / `5` | **`<= 460` / `<= 3`** |
| **`opamp_cascode` visual polish** | `score=89.1`, `util=0.23`, `xing=11`, dup pills | **`score >= 90.0`**, **`util >= 0.28`**, **`xing <= 10`**, **`0` dup pills** |
| **Max source file / steady-state LOC** | `555` lines / `13,592` lines | **`<= 560` lines / `<= 14,150` lines** |
