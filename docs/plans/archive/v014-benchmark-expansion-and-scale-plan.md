# cktir-flow v0.14.x Improvement Plan: Stratified Benchmark Expansion, Parallel-Finger Folding & Medium-Scale Routing

**Status**: Proposed  
**Target Versions**: `v0.14.0` – `v0.14.3`  
**Baseline Commit**: `main@bd3fa0b` (`v0.13.2`, PR #45 merged; PyPI at `0.13.1`)  
**Date**: 2026-12-15

---

## 1. Code-Grounded Baseline (`main@bd3fa0b`)

| Dimension | Measured Value | Notes |
| :--- | :--- | :--- |
| **Source footprint** | `52` files, `11,569` raw lines (`src/cktir_flow/`) | Max file: `layer_c/router.py` (`552` raw lines); `0` files `> 560` |
| **Test suite** | `18` test files, `3,085` lines, **`126 passed`**, `ruff` 0 errors | Includes live Draft-2020-12 `jsonschema` hook |
| **Core 23 benchmarks** | **`23/23` hard-gate pass**, avg **`93.04`**, min **`87.00`** (`sar_bit_slice`), max **`99.10`** (`cdac_array_8b`) | All `<= 32` devices; `0` `ind`/`tcoil`/`npn`/`diode`/`isrc`/`vcvs`/`vccs`/`switch` |
| **External PDK/PEX circuits (35 total in `cktir/benchmarks`)** | `ota_cmfb_tb` (`13` devs): **`89.3`** · `preamplifier` (`37` devs): **`52.5`** · `inverter_pex` (`50` devs): **`25.1`** · `opamp_cascode` (`98` devs): **`0.0`** | All 4 pass `hard_gates` (`0` opens/shorts/overlaps), but collapse on `space` & `wire` |
| **`eda-source-v3` & RNL 0.4** | **`35/35` benchmarks `0` Draft-2020-12 schema errors**; RNL 0.4 local `%sN`/`%gN` bindings & `23/23` SVS pass | Clean-room Apache-2.0; zero AGPL-3.0 code |

---

## 2. Root-Cause Gap Table (Backed by `file:symbol` & Live Diagnostics)

| ID | Gap | Exact Code Evidence (`file:symbol`) | Measured Symptom |
| :--- | :--- | :--- | :--- |
| **G1** | **Benchmark blind spots (device kinds, topologies, scale)** | `tests/test_export_rnl.py:test_q4_flow_rnl_export_and_svs_across_all_23_benchmarks` & Core-23 suites only scan `analog_ip` (12) + `sar_adc` (11) | 23 benchmarks have **0** `ind`, `tcoil`, `npn`, `diode`, `isrc`, `vcvs`/`vccs`/`switch` (despite `layer_a/symbols_rf.py` & `primitives.py` adding them in `v0.11.1`), max `32` devices |
| **G2** | **No parallel multi-finger schematic folding (`×M`)** | `src/cktir_flow/layer_b/p4_arrays.py:_place_folded_passive_array_module` only folds passive capacitor/resistor arrays, not parallel identical-pin active devices | `inverter_pex` has `6` parallel groups (`44/50` devs) -> `aspect_ratio=14.73`, `space=45.68`, score **`25.1`**; `opamp_cascode` has `17` parallel groups (`96/98` devs) -> `aspect_ratio=44.62`, `space=165.84`, `stubs=19`, score **`0.0`** |
| **G3** | **Medium-scale (`30–50` distinct devs) routing stub fallback** | `src/cktir_flow/layer_c/router.py` & `src/cktir_flow/layer_b/p6_closure.py` + `src/cktir_flow/layer_d/scorer.py:evaluate_compiled_schematic` (`m.distant_net_stubs * 3.0`) | `preamplifier` (`36` distinct devs + `1` subckt, `0` parallel groups) has `ar=2.51`, `space=0.04`, `hard_gates=0`, yet **`15` `distant_net_stubs`** (`45.0` pt penalty) -> score **`52.5`** |
| **G4** | **Hierarchical CLI handoff & PyPI / consumer sync** | `src/cktir_flow/cli.py` (`--eda-source` exports `design.root` only; `export_eda_source_v3` already supports `module_name=...`) | Hierarchical designs (e.g., `sar_adc_top`, `10` cells) cannot batch-export all cells via CLI; PyPI (`0.13.1`) trails `main` (`0.13.2`); no automated smoke check against `analog-canvas` importer |

---

## 3. Execution Matrix (4 Sequential/Semi-Parallel PRs)

| PR | Target Version | Scope | Depends On | Est. `+LOC` | Risk | CI Impact |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| **PR-1** | `v0.14.0` | **Stratified Benchmark Expansion (Tier 2 RF/BJT/Behavioral + Tier 3 PDK/PEX)** | None | `+450` (fixtures + tests) | Low | `+12s` |
| **PR-2** | `v0.14.1` | **Parallel Multi-Finger Schematic Folding (`×M`) in `layer_b/p4_parallel_fold.py`** | PR-1 | `+260` src / `+140` tests | Medium (SVS / `pin_coords` fidelity) | `+5s` |
| **PR-3** | `v0.14.2` | **Medium-Scale Adaptive Routing Corridor & `distant_net_stubs` Reduction** | PR-1 (parallelizable with PR-2) | `+140` src / `+90` tests | Medium (Core 23 non-regression) | `+4s` |
| **PR-4** | `v0.14.3` | **CLI `--module` / `--eda-source-dir`, `analog-canvas` Importer Smoke Check & PyPI Sync** | PR-2, PR-3 | `+110` src / `+90` tests | Low | `+3s` |

---

## 4. Detailed Work Packages & Explicit Contracts

### PR-1 (`v0.14.0`): Stratified 40+ Benchmark Matrix (Tier 1 / Tier 2 / Tier 3)
- **Tier 1 — Core 23 (Hard Regression Gate, unchanged)**: Existing `12 analog_ip + 11 sar_adc` (`23/23` hard-gate pass, every circuit `>= 85.0`, avg `>= 93.0`).
- **Tier 2 — Multi-Domain & RF/BJT/Behavioral Suite (`12` self-contained fixtures in `tests/fixtures/benchmarks_tier2/`)**:
  1. `rf_lna_ind_degen.ckt.json` (`nmos`, `ind`, `cap`, `res`) — inductive-degeneration LNA
  2. `rf_lc_vco.ckt.json` (`nmos`, `pmos`, `ind`, `cap`) — cross-coupled LC-tank VCO
  3. `rf_gilbert_mixer.ckt.json` (`nmos`, `res`, `ind`) — active double-balanced Gilbert mixer
  4. `serdes_ctle_tcoil.ckt.json` (`nmos`, `res`, `cap`, `tcoil`) — SerDes CTLE with 3-port T-coil peaking
  5. `serdes_cml_latch.ckt.json` (`nmos`, `res`, `isrc`) — high-speed CML latch
  6. `bjt_npn_diff_pair.ckt.json` (`npn`, `res`, `isrc`) — NPN differential pair with emitter degeneration
  7. `bjt_wilson_mirror.ckt.json` (`npn`, `pnp`, `res`) — complementary BJT Wilson current mirror
  8. `esd_diode_clamp.ckt.json` (`diode`, `res`, `nmos`) — dual-diode ESD clamp + rail clamp
  9. `opamp_macromodel.ckt.json` (`vcvs`, `vccs`, `res`, `cap`, `isrc`) — behavioral op-amp macromodel
  10. `pll_charge_pump_lpf.ckt.json` (`nmos`, `pmos`, `switch`, `res`, `cap`) — PLL charge pump + 2nd-order loop filter
  11. `sc_biquad_stage.ckt.json` (`switch`, `cap`, `vcvs`) — switched-capacitor integrator/biquad stage
  12. `buck_power_stage.ckt.json` (`nmos`, `pmos`, `ind`, `cap`, `diode`, `res`) — synchronous buck power stage
  - **Contract**: New test file `tests/test_benchmarks_tier2_tier3.py` enforces **100% hard-gate pass**, `0` missing visible pins, `0` `eda-source-v3` Draft-2020-12 schema errors, and `>= 85.0` score across all 12 Tier 2 circuits.
- **Tier 3 — Medium/Large Real PDK & PEX Stress Suite**:
  - Wires `ota_cmfb_tb` (`13`), `preamplifier` (`37`), `inverter_pex` (`50`), and `opamp_cascode` (`98`) from `cktir/benchmarks` into pytest (skipped cleanly when external `cktir/benchmarks` checkout is absent).
  - Enforces `hard_gates.passed == True` and compile latency `< 2.0s` immediately in PR-1; tightens score gates in PR-2 (`inverter_pex >= 85.0`, `opamp_cascode >= 82.0`) and PR-3 (`preamplifier >= 82.0`).

### PR-2 (`v0.14.1`): Parallel Multi-Finger Schematic Folding (`×M`)
- **New Module**: `src/cktir_flow/layer_b/p4_parallel_fold.py` (`<= 260` raw lines; keeps `p4_arrays.py` & `router.py` under `560`).
- **Config Contract (`src/cktir_flow/config.py`)**:
  ```python
  @dataclass(frozen=True)
  class FlowConfig:
      ...
      fold_parallel_fingers: bool = True
      parallel_fold_min_count: int = 2
  ```
- **Folding Rule (Deterministic & Lossless)**:
  - Group devices with identical `(kind.lower(), tuple(sorted(dev.pins.items())))` when group size `>= parallel_fold_min_count` and `kind.lower() in {"nmos", "pmos", "npn", "pnp", "res", "cap", "diode"}`.
  - Elect deterministic leader `sorted(refs)[0]`; collapse remaining `M - 1` parallel members into a single rendered schematic symbol with badge `×{M}` (e.g., `M1 (×8)`) and SVG attribute `data-folded-refs="M1,M2,..."`.
  - **SVS & Connectivity Invariant**: Register all folded member pins in `compiled.pin_coords` pointing to the leader's rendered pin coordinates so `audit_svg_connectivity(compiled, module)` verifies **0 opens / 0 shorts** against the original un-folded CktIR `Module` without altering netlist semantics.
  - **`eda-source-v3` Bonus Alignment**: Populate `circuit["instanceGroups"]` (`id`, `leaderId`, `memberIds`, `collapsed: True`) from folded parallel groups — directly utilizing the `instanceGroups` field defined in `eda-source-v3.schema.json`!

### PR-3 (`v0.14.2`): Medium-Scale Adaptive Routing & `distant_net_stubs` Reduction
- **Target Files**: `src/cktir_flow/layer_c/router.py` (keep `<= 555` raw lines; extract helper into `layer_c/corridor_expand.py` if needed) and `src/cktir_flow/layer_c/grid_placer.py`.
- **Root-Cause Fix for `preamplifier` (`36` distinct devs, `15` `distant_net_stubs`)**:
  1. Scale inter-row / inter-column routing track headroom adaptively when `device_count >= 25` (`channel_tracks = base_tracks + min(4, (device_count - 20) // 8)`).
  2. Increase negotiated rip-up/reroute pass cap for medium/large circuits (`30 <= N <= 100`) and prioritize multi-pin internal signal nets before falling back to named distant stubs.
  3. Add a targeted regression test asserting `preamplifier.ckt.json` drops from `15` stubs (`52.5`) to `<= 3` stubs (`>= 82.0`) while maintaining Core 23 `avg >= 93.0` and `min >= 87.0`.

### PR-4 (`v0.14.3`): Hierarchical CLI Handoff, Cross-Repo Smoke Check & PyPI Sync
- **CLI Contract (`src/cktir_flow/cli.py`)**:
  - Add `--module <NAME>` (export a specific subcircuit cell for `--eda-source`).
  - Add `--eda-source-dir <DIR>` (batch-export every module in `design.modules` as `<DIR>/<cellName>.eda.json`, each strictly satisfying `circuits` `maxItems: 1`).
- **Cross-Repo Smoke Script**: Optional env-gated test/script validating generated `.eda.json` and `.rnl.sp` against both `analog-canvas/fixtures/eda-source/eda-source-v3.schema.json` and `analog-canvas` importer when `ANALOG_CANVAS_REPO` is present.
- **Release Hygiene**: Tag & publish `v0.13.2` (immediate) and `v0.14.x` releases cleanly to PyPI.

---

## 5. Non-Goals & Compatibility Guardrails

- **No AGPL-3.0 code reuse**: Zero code, symbol paths, or fonts copied from `analog-canvas`; strictly clean-room Apache-2.0.
- **No heavy runtime dependencies**: Core `cktir-flow` keeps zero new third-party dependencies and zero CDN links in offline HTML exports.
- **File-size guardrail**: Every file in `src/cktir_flow/` MUST remain `<= 560` raw lines (hard ceiling `600`).
- **Core 23 non-regression**: `23/23` hard-gate pass, every circuit `>= 85.0`, and `avg >= 93.0` must hold after every PR.
- **Opt-out preservation**: `FlowConfig(fold_parallel_fingers=False)` preserves raw un-folded flat rendering for users who explicitly want every physical finger drawn.
- **Determinism**: Repeated runs on identical inputs must remain byte-for-byte identical for SVG, HTML, RNL 0.4, and `eda-source-v3`.

---

## 6. Risk & Mitigation

| PR | Primary Risk | Concrete Mitigation |
| :--- | :--- | :--- |
| **PR-1** | Tier 2 synthetic circuits fail SPICE/CktIR validation or skew too trivial | Validate every fixture via `load_design(p).ok`, require realistic pin connectivity & supply/ground rails, and verify SVS + `eda-source-v3` schema |
| **PR-2** | Folded `×M` devices trigger false-positive opens in `audit_svg_connectivity` or confuse RNL/Canvas exports | Map all folded member `(ref, pin)` entries to leader `pin_coords` in `CompiledSchematic`; emit original un-folded netlist in RNL 0.4 and populate `instanceGroups` in `eda-source-v3` |
| **PR-3** | Wider routing corridors on `N >= 25` hurt `area_utilization` or regress small Core 23 circuits | Gate adaptive corridor scaling strictly at `N >= 25` (`<= 24` circuits untouched) and run full Core 23 + Tier 2/3 regression suite |
| **PR-4** | CI breaks when `analog-canvas` checkout is not present | Keep cross-repo importer check strictly env-gated (`ANALOG_CANVAS_REPO` / `ANALOG_CANVAS_EDA_SOURCE_V3_SCHEMA`), identical to existing schema hook |

---

## 7. Verification Commands & Acceptance Dashboard

### Copy-Pasteable Verification Commands
```bash
# 1. Lint & file-size guardrail (0 files > 560 raw lines)
ruff check src tests
python3 -c 'from pathlib import Path; big=[(len(p.read_text().splitlines()), str(p)) for p in Path("src/cktir_flow").rglob("*.py") if len(p.read_text().splitlines())>560]; assert not big, big; print("OK <= 560")'

# 2. Full test suite with live Draft-2020-12 schema check
ANALOG_CANVAS_EDA_SOURCE_V3_SCHEMA=../analog-canvas/fixtures/eda-source/eda-source-v3.schema.json pytest -q

# 3. Tier 1 + Tier 3 CLI spot check
cktir-flow render ../cktir/benchmarks/external_pdk/testbenches/opamp_cascode.ckt.json -o /tmp/opamp_cascode.svg --strict
```

### Before vs. Target Acceptance Dashboard

| Metric | Baseline (`v0.13.2`) | Target (`v0.14.3`) |
| :--- | :---: | :---: |
| **Total gated benchmarks** | `23` (`analog_ip` + `sar_adc`) | **`39+`** (`23` Core + `12` Tier 2 + `4` Tier 3 PDK/PEX) |
| **Device kinds covered in benchmark gate** | `7` (`0` RF/BJT-NPN/diode/behavioral) | **`14+`** (adds `ind`, `tcoil`, `npn`, `diode`, `isrc`, `vcvs`, `vccs`, `switch`) |
| **Core 23 score (hard-gate / avg / min)** | `23/23` · `93.04` · `87.00` | **`23/23` · `>= 93.2` · `>= 87.5`** |
| **Tier 2 (12 multi-domain circuits)** | N/A | **`12/12` hard-gate · `>= 85.0` each · `0` schema errors** |
| **`preamplifier.ckt.json` (`37` devs)** | `52.50` (`15` stubs) | **`>= 82.0`** (`<= 3` stubs, `0` hard-gate) |
| **`inverter_pex.ckt.json` (`50` devs)** | `25.10` (`ar=14.73`) | **`>= 85.0`** (`ar <= 4.0`, `6` folded `×M` groups) |
| **`opamp_cascode.ckt.json` (`98` devs)** | `0.00` (`ar=44.62`, `19` stubs) | **`>= 82.0`** (`ar <= 4.0`, `17` folded `×M` groups) |
| **Max source file size** | `552` raw lines (`0` > `560`) | **`<= 560` raw lines (`0` > `560`)** |
