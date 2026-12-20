# Layer D Scorer Tightening & Aesthetic Honesty Plan

- **PR Classification**: `Milestone` (Scoring Honesty & Readability Calibration)
- **Pinned Host SHA**: `why250/cktir@2694afefdfd28e463b7cda227fc514af21cad99b` (`v5.4.1`)
- **Baseline Flow SHA**: `why250/cktir-flow@9bf2fab6d29591fb6e8b98d774ef0560c744654b` (`v0.28.0`)

## 1. Code-Grounded Baseline

Measured directly on `9bf2fab6` against the 35 `cktir` benchmarks and the 115 calibration circuits (`split == "calibration"`, 114 hard-gate passed) in `why250/cktir-golden-schematics`:

| Corpus | HG Passed | Min | P10 | P25 | Median | P75 | Max | `>= 85.0` | `>= 90.0` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `cal=115` (v1 scorer) | 114 / 115 | 60.5 | 81.4 | 85.1 | 88.7 | 92.0 | 98.9 | 89 (78.1%) | 45 (39.5%) |
| `cktir` benchmarks (35) | 35 / 35 | 85.3 | — | — | 93.6 | — | 99.3 | 35 (100%) | 27 (77.1%) |

Concrete score-inflation examples on `9bf2fab6`:
- `sar_adc/sar_seq_stage.ckt.json`: **86.0** despite 70 wire-wire crossings, 39 terminal departures, 13 parallel double lines, 6 wire-through-text crossings, 2 short jog stubs, and 2 semantic warnings.
- `sar_adc/sar_bit_slice.ckt.json`: **85.3** despite 26 crossings, 20 terminal departures, 8 semantic failures (DC inversions / input intrusions), 5 parallel double lines, and 0.18 area utilization.
- `sar_adc/sar_adc_top.ckt.json`: **88.4** despite 48 crossings, 54 parallel double lines, and 5 short jog stubs.
- Calibration `27wrqmkjd8`: **91.5** despite 52 semantic failures, 30 semantic warnings, 10 terminal departures, and 8 short jog stubs.
- Calibration `pkkee9vv99`: **89.9** despite 12 wire-through-text crossings, 10 parallel double lines, and 20 terminal departures.

## 2. Exact Code Evidence & Root-Cause Gap Table

| # | Gap / Failure Mode | Exact Code Location | Root Cause |
| :-: | :--- | :--- | :--- |
| G1 | Existing aesthetic & semantic audits disconnected from `layout_score` | `layer_d/routing_aesthetics.py:audit_routing_aesthetics`, `layer_d/semantic_audit.py:audit_semantic_readability`, `layer_d/micro_geometry_audit.py:audit_micro_geometry`, `layer_d/defects.py:audit_text_crossings` | Computed only in standalone scripts or ratchet tests; zero contribution to `DefectVector`. |
| G2 | Computed `terminal_departures` ignored in score | `layer_d/scorer.py:evaluate_compiled_schematic` (lines 382, 404) | `audit_terminal_departures(...)` is evaluated and written to `geom_diag`, never added to `wire_defect`. |
| G3 | Crossing penalty capped at 6.5 with wide free zone | `layer_d/scorer.py:evaluate_compiled_schematic` (line 390) | `min(6.5, max(0.0, (wire_crossings / routed_nets) - 0.65) * 1.1)` lets spaghetti meshes with 50–70 crossings lose at most 6.5 points. |
| G4 | Global per-net averages dilute local spaghetti nets | `layer_d/scorer.py:evaluate_compiled_schematic` (lines 387–388) | Dividing total bends/length by `routed_nets` hides 2–3 severely detoured nets inside 30+ net schematics. |
| G5 | Structural/semantic defect multipliers too small + `pin_coords` lookup bug | `layer_d/scorer.py:_compute_geometry_defects` (lines 240, 256, 270, 295, 312, 326) | `flow` capped at 1.0 pt, `align` capped at ~0.78 pt (and drops `dx >= 28px`), `power` capped at 4.0 pt, `space` sparsity multiplier only 5.0; line 256 queries string `f"{ref}.{pin_name}"` instead of `(ref, pin_name)` tuple keys. |

## 3. Execution Matrix

| Step | Scope | Files | Est. `+LOC` | Risk | CI Impact |
| :---: | :--- | :--- | :---: | :---: | :--- |
| 1 | Cohesive penalty helper module | `src/cktir_flow/layer_d/scorer_penalties.py` | +165 | Low | Pure stdlib, <2 ms/circuit |
| 2 | Wire penalties, uncap crossings, tighten weights & fix tuple pin lookup | `src/cktir_flow/layer_d/scorer.py`, `layer_d/__init__.py` | +55 | Medium | Recalibrates `layout_score` |
| 3 | Unit tests for every newly wired penalty & clean-vs-ugly separation | `tests/test_layer_d_scoring.py` | +130 | Low | +1s pytest |
| 4 | Recalibrate legacy v1-inflated score floors in benchmark/ratchet tests | `tests/test_benchmarks_*.py`, `tests/test_showcase_ratchet.py`, etc. | ~20 lines | Low | Preserves all hard-gate/aesthetic ratchets |
| 5 | Plan doc & full L1–L4 verification | `docs/layer-d-scorer-tightening-plan.md` | +95 | Low | Zero runtime impact |

## 4. Interface & Scoring Contracts

- **Zero breaking schema changes**: `HardGateViolations` (9 fields), `DefectVector` (8 non-negative fields: `wire`, `align`, `flow`, `power`, `struct`, `space`, `text`, `conv`), `TieredScoreReport`, `compute_tiered_score`, `evaluate_compiled_schematic`, `apply_score_to_metrics`, and `AUDITED_METRICS` retain identical signatures and invariants (`DefectVector()` == `100.0`, any hard-gate violation == `0.0`).
- **New pure helper module (`src/cktir_flow/layer_d/scorer_penalties.py`)**:
  - `count_net_tail_bends(svg: str, *, bend_threshold: int = 4) -> tuple[int, int]`
  - `compute_aesthetic_wire_penalties(svg: str, *, routed_nets: int, terminal_departures: int, bend_threshold: int = 4) -> tuple[float, dict[str, float]]`
  - `compute_text_crossing_penalty(svg: str) -> tuple[float, dict[str, float]]`
  - `compute_semantic_and_micro_penalties(compiled: CompiledSchematic, module: Module, snapshot: PassSnapshot | None) -> tuple[float, float, float, float, dict[str, float]]` returning `(align_extra, flow_extra, power_extra, struct_extra, diag)`.
- **New `TieredScoreReport.diagnostics` keys**:
  `tail_bend_excess`, `max_net_bends`, `short_jog_stubs`, `parallel_double_lines`, `floating_mutual_boxes`, `text_crossings`, `semantic_dc_inversions`, `semantic_input_intrusions`, `semantic_aesthetic_warnings`, `micro_geometry_defects`.
- **Tightened 8-dimensional penalty formulas**:
  - `wire`: `(bends/nets)*2.4 + (len/nets)*0.008 + stub_pen(1.0/3.0) + max(0, xings/nets - 0.25)*3.5 + min(15.0, (term_dep/nets)*4.5) + min(12.0, jogs*0.7) + min(14.0, doubles*0.6) + floating_mutual*4.0 + min(12.0, tail_bends*0.45)`.
  - `text`: `(near_misses/n)*1.2 + min(20.0, text_crossings*2.2)`.
  - `flow`: `(backward/directed)*6.0 + min(14.0, input_intrusions*1.8) + min(8.0, port_immediate_bends*1.5)`.
  - `power`: `(pn_inversions/pn_pairs)*8.0 + min(16.0, dc_inversions*3.0)`.
  - `struct`: `(sym_err/sym_checked)*5.0 + min(10.0, outward_mirror*2.5) + min(8.0, bridge_span*2.0) + min(8.0, bias_colin*2.0) + min(6.0, switch_drv*2.0) + min(8.0, unbridged_mirror*2.0) + min(6.0, off_span_shunt*1.5)`.
  - `align`: `(stacked_misaligned/stacked_pairs)*3.5 + min(10.0, misaligned_vertical_stacks*1.2)`.
  - `space`: `max(0, (AR - 3.5)*4.5)` + `(0.26 - util)*18.0` (when `device_count + instance_count >= 2` and `util < 0.26`) + `(util - 0.65)*20.0` (when `util > 0.65`).
  - `conv`: unchanged.

## 5. Non-Goals & Compatibility Guardrails

- **Non-Goals**: Do not alter placement or routing coordinates in this PR (scoring honesty must be decoupled from layout changes so before/after deltas are unambiguous). Do not add new runtime dependencies or alter `golden_calibration.py` pairwise weights.
- **Guardrails**:
  - All `src/cktir_flow/**/*.py` stay `<= 560` soft / `600` hard LOC.
  - Zero hard-gate regressions across all 35 `cktir` benchmarks, `cal=115`, and `heldout=49`.
  - Zero circuit-specific patches or ID special-casing.
  - Host integration (`test_flow_bridge_integration.py`) and `audit_sar12_top.py --strict` remain 100% green.

## 6. Risks & Mitigations

- **Risk 1 (Legacy test score floors)**: Existing tests with `assert m.layout_score >= 85.0` on circuits that actually have 30–70 crossings or 50+ parallel double lines (e.g., `sar_seq_stage`, `sar_bit_slice`, `sar_adc_top`) will fail under honest scoring.
  - *Mitigation*: Update only the numeric score floors on those known-ugly circuits to match honest calibrated ranges while keeping all hard-gate, zero-overlap, stub, bend, and aesthetic ratchets intact, and add explicit separation assertions proving clean circuits stay `>= 90.0` while ugly circuits drop `< 70.0`.
- **Risk 2 (`snapshot=None` callers)**: Callers passing `snapshot=None` to `evaluate_compiled_schematic` must not crash in semantic/micro-geometry sub-audits.
  - *Mitigation*: Guard snapshot-dependent audits cleanly when `snapshot is None`, while still running SVG-only audits (`routing_aesthetics`, `text_crossings`, `tail_bends`, `terminal_departures`).
- **Risk 3 (Empty/1-device wrapper modules)**: Wrapper modules with `device_count + instance_count < 2` have `area_utilization == 0.0`.
  - *Mitigation*: Apply the sparsity penalty only when `device_count + instance_count >= 2`.

## 7. Verification Commands & Quantitative DoD

```bash
ruff check src tests scripts
python3 scripts/build_semantic_prompt.py --check
CKTIR_BENCHMARKS_DIR=/tmp/cktir/benchmarks pytest -q -rs
CKTIR_REQUIRE_FLOW_BRIDGES=1 pytest -q -rs /tmp/cktir/tests/test_flow_bridge_integration.py
python3 /tmp/cktir/benchmarks/external_pdk/audit_sar12_top.py --compiler flow --strict --out /tmp/sar12_audit_v2
```

### Before vs. Target Acceptance Dashboard

| Metric | Baseline (`9bf2fab6`) | Target (Scorer v2) |
| :--- | :---: | :---: |
| `cal=114` HG-passed median score | 88.7 | 58.0 – 68.0 |
| `cal=114` circuits scoring `>= 85.0` | 89 / 114 (78.1%) | <= 25 / 114 (<= 22%) |
| Clean textbook analog IP (`01_five_t_ota`, `02_two_stage_miller_ota`, `09_high_psrr_ldo`, `cdac_array_8b`) | 96.6 – 99.3 | >= 93.0 |
| Severely flawed benchmarks (`sar_seq_stage`, `sar_bit_slice`, `sar12/preamplifier`, `sar_adc_top`) | 85.3 – 88.4 | <= 65.0 |
| `src/cktir_flow/layer_d/scorer.py` LOC | 482 | <= 540 (soft cap 560) |
| `ruff` + `pytest` + host bridge + `audit_sar12_top --strict` | Green | 100% Green |
