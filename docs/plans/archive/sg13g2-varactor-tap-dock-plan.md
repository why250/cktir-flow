# SG13G2 Varactor, Folded-Net Closure & Topological Tap-Dock Plan

- **Baseline:** `why250/cktir-flow@d7d640a` (`0.28.0`), verified 2026-12-19
- **Workflow revision:** `why250/cktir@2694afefdfd28e463b7cda227fc514af21cad99b` (`docs/development-workflow.md`)
- **Target constraints:** `cktir>=4.1.0`, `API_VERSION == 2`, zero benchmark/circuit special-casing (`tests/test_packaging_hygiene.py`), raw module size `<= 560` LOC, Apache-2.0 clean repository.

## 1. Problem and Evidence

Auditing `why250/SG13G2_2.4GHz_LC_VCO_FPLL@dd4be9d` alongside the 37-benchmark `cktir` suite identified three generic rendering gaps:

1. **Dropped 3/4-terminal varactor control pin (`CTRL`)**: `layer_a/box.py:build_device_box` (L276–290) and `layer_a/primitives.py:render_device_symbol` (L427–434) mapped `cap` devices with `CTRL` (`sg13_hv_svaricap`) to 2-pin `P`/`N` symbols, dropping `VCTRL` and failing `missing_visible_pins`.
2. **Parallel-folded single-pin net opens**: `layer_b/p4_parallel_fold.py:apply_parallel_fold_postprocess` (L287–297) expanded folded peers onto a net that only appeared on one visible pin in the reduced folded module (so `ortho_router` emitted `0` wire/stub segments), producing `connectivity_opens` and Tier-0 `score=0.0` (e.g., `CHARGE_PUMP`, `LC_VCO`, `LC_VCO_NOIND`).
3. **Substrate/well tap clutter & wire-text collisions**: Rail-to-well tap resistors (`R_tap` between `VDD`/`GND` and implicit `B`/`SUB` bias nodes) cluttered analog cores, and `reflow_collided_device_labels` ignored `<g class="wires">` segments.

## 2. Approach and Slice Commits

| Slice commit | Scope | Estimated change | Risk |
|---|---|---:|---|
| 1. Varactor symbol & D4 box IR | `layer_a/symbols_rf.py`, `box.py`, `symbols.py`, `primitives.py`, `layer_b/p4_orient.py`, `p5_shunts.py` | ~140 LOC | Low |
| 2. Folded single-pin closure & wire-aware label reflow | `layer_b/p4_parallel_fold.py` | ~155 LOC | Low |
| 3. Topological substrate/well tap dock | `config.py`, `layer_b/p4_tap_dock.py`, `layer_b/__init__.py` | ~315 LOC | Medium (strictly guarded by polarity, zero non-tap visible pins, and bulk/port evidence) |
| 4. Regression tests | `tests/test_varactor_and_tap_dock.py` | ~110 LOC | Low |

## 3. Acceptance Criteria & Verification

- `ruff check src tests scripts` passes with zero errors.
- `python scripts/build_semantic_prompt.py --check` passes.
- Full `pytest -n 2 -q -rs` (with `CKTIR_BENCHMARKS_DIR`), `CKTIR_REQUIRE_FLOW_BRIDGES=1 pytest -q -rs test_flow_bridge_integration.py`, `cktir bench --suite all --compiler flow`, and `audit_sar12_top.py --compiler flow --strict` all pass with zero regressions (`37/37` hard-gate pass).
- All required GitHub Actions CI jobs pass green on the pushed PR head before review/merge.
