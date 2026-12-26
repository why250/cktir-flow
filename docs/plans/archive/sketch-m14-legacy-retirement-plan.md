# Milestone M14 Plan: Retire Legacy $20\mathbb{Z}^2$ `P1–P7` Stack, Drop Heavy Runtime Deps (`numpy`/`highspy`) & Raise Host Floor to `cktir>=6.0.0`

- **Status:** Proposed (Plan Gate PR — awaiting `PR #216` merge + maintainer Plan Gate approval)
- **Classification:** `Milestone` (Plan Gate — `0` `src/` LOC in this PR; the M14 implementation PR touches contract-bearing `pyproject.toml` and `.github/workflows/ci.yml`, triggering `full_matrix=true`)
- **Target Repository:** `why250/cktir-flow` (`src/cktir_flow/`, `pyproject.toml`, `.github/workflows/ci.yml`, `scripts/`, `tests/`, `README.md`, `docs/`)
- **Prerequisites:**
  - `why250/cktir-flow#216` (`feat/m13-single-kernel-cutover` @ `d39962334e24af7f66e33709f7313d114f21d3f5`, CI green across `3.11`/`3.12`/`3.13` + `wheel-install-check` + `triptych-visual-diff`, awaiting merge)
  - Maintainer Decision: **Scheme A (`cktir>=6.0.0`)** approved `2026-12-26`
- **Pinned Ecosystem Baselines (verified `2026-12-26`):**
  - `why250/cktir`: `fa1df71a198c23778a6436e23d64d57280898265` (`main`); released floor target **`v6.0.0` = `071eb0d81aa0b09317db7b3db35f7254ba161707`** (`API_VERSION = 2`)
  - `why250/cktir-flow`: `47cefb28a9421e2fd3295e7df5e95216719c96b5` (`origin/main`), prerequisite `PR #216` (`d39962334e24af7f66e33709f7313d114f21d3f5`)
  - `why250/cktir-eda`: `15cbb036da0448a8610e5439869373aeb48ae100` (`v0.5.0` + `#35` Xschem `2.0x` $10\mathbb{Z}^2 \to 20\mathbb{Z}^2$ lattice scaling)
- **License & Hygiene Guardrails:** Apache-2.0 clean-room; **zero** new dependencies (and **removes** `numpy>=1.26` and `highspy>=1.7` heavy runtime dependencies); preserves all 5 `pyproject.toml` entry points (`cktir-flow` script, `flow` schematic compiler, `sa` and `milp` placement solver shims); zero blind-set (`heldout=49`) leakage; English-only repo files, commits, and PR descriptions.

---

## 1. Code-Audited Post-M13 Baseline & Key Findings

### 1.1 Scheme A Requires Zero New `cktir` Releases (`cktir>=6.0.0`)
Direct inspection of `why250/cktir` tag `v6.0.0` (`071eb0d81aa0b09317db7b3db35f7254ba161707`, already released on PyPI) confirms:
- `src/cktir/schematic/_audit.py` at `v6.0.0` **already contains** both `_vis_label` / recursive `<tspan>` text / theme-neutral SVG class auditing (PR `#156`) and unmarked ground-flag / ground-rail binding (PR `#157`).
- Only the obsolete `host-4.1.0-api-v2` CI leg lacked `<tspan>` SVG auditing, which forced PR `#216` to add the temporary `_host_supports_sketch_svg_audit()` fallback to legacy `P1–P7` inside `src/cktir_flow/compiler.py`.
- Raising `pyproject.toml` from `cktir>=4.1.0` to **`cktir>=6.0.0`** therefore requires **zero new releases in `why250/cktir`**, eliminates `_host_supports_sketch_svg_audit()` completely, and unblocks full retirement of `layer_b/` and `layer_c/`.

### 1.2 Zero Heavy Runtime Dependencies Left After Retirement
AST/regex import scan across all `102` modules in `src/cktir_flow/` (post-`#216`) verifies:
- **`numpy` importers (`1` file only):** `src/cktir_flow/layer_c/affine_kinematics.py`.
- **`highspy` importers (`3` files only):** `src/cktir_flow/layer_c/joint_milp_2d.py`, `src/cktir_flow/layer_c/milp_align.py`, `src/cktir_flow/solvers.py`.
- **`sketch/`, `compiler.py`, `cli.py`, `viewer.py`, `viewer_js.py`, `export/`, retained `layer_a/{bus,subckt_symbol,theme}.py`, and all retained `layer_d/` modules have ZERO `numpy` or `highspy` imports.**
- Retiring `layer_b/`, `layer_c/`, and legacy `solvers.py` makes `cktir-flow` a **pure-Python stdlib + `cktir>=6.0.0` package** (massive install speed and portability gain for MCP and CLI users).

### 1.3 Cross-Repo `cktir-eda` Contract Verification
Direct inspection of `why250/cktir-eda@15cbb036da04` confirms:
- `src/cktir_eda/backend_rnl.py:13` defines its own `GRID_UNIT = 20` (does not import `GRID_UNIT` from `cktir_flow`).
- `src/cktir_eda/backend_rnl.py:49,59` lazily imports only `cktir_flow.compiler.geometry_plan_from_snapshot` and `cktir_flow.compiler.FlowSchematicCompiler`.
- Preserving a minimal compatibility stub for `geometry_plan_from_snapshot` (passing through `ModuleGeometryPlan` or raising `ValueError` for retired `PassSnapshot`) guarantees zero breakage in `cktir-eda`.

### 1.4 Exact Post-M13 Footprint (`PR #216 @ d39962334e24`)
- Total `src/cktir_flow/`: **`26,770` raw LOC** (`3,373` `sketch/` + `23,397` non-`sketch/`).
  - `layer_c/`: `32` files, `8,698` LOC (`-8,698` deleted in M14)
  - `layer_b/`: `21` files, `6,801` LOC (`-6,801` deleted in M14)
  - `layer_a/`: `12` files, `2,557` LOC (`-1,829` deleted; retain `bus.py` `94` + `subckt_symbol.py` `409` + `theme.py` `225` + tiny `__init__.py` `~10` = `~738` LOC)
  - `layer_d/`: `12` files, `3,346` LOC (`-764` deleted; retain `9` pure-SVG audit/calibration modules `~2,560` LOC)
  - `(root)` + `export/`: `9` files, `1,972` LOC (post-`#216` `~1,995` LOC -> slimmed to `~1,280` LOC)
  - `sketch/`: `16` files, `3,373` LOC (`guard.py` currently at `400/400` -> split `metrics.py` `~95` LOC -> `guard.py` `~305` LOC, `~3,400` LOC total)

---

## 2. Exact `file:symbol` Retirement & Refactor Inventory (`G1`–`G6`)

| Gap ID | Files / Symbols | Action in M14 | Est. `src/` LOC Delta |
| :--- | :--- | :--- | :---: |
| **G1** | `pyproject.toml`, `.github/workflows/ci.yml`, `README.md`, `docs/architecture.md`, `docs/plans/sketch-m13-single-kernel-cutover-plan.md` | Raise `dependencies` to `["cktir>=6.0.0"]` (dropping `numpy>=1.26` and `highspy>=1.7`; keeping all 5 entry points). In `.github/workflows/ci.yml`, remove the `host-4.1.0-api-v2` leg from `wheel-install-check` (keeping `host-6.0.0-current-pair` at `071eb0d81aa0b09317db7b3db35f7254ba161707` as both floor and current pair) and update the negative unsupported-host resolver test from `cktir==4.0.0` / `cktir>=4.1.0` to `cktir==5.6.0` / `cktir>=6.0.0` (preserving `tests/test_ci_workflow.py` assertions). Update `README.md` (`## Host Compatibility Policy` -> `cktir>=6.0.0`) and `docs/architecture.md`; `git mv` the M13 plan to `docs/plans/archive/`. | `0` |
| **G2** | `src/cktir_flow/layer_b/**` (`21` files), `src/cktir_flow/layer_c/**` (`32` files), new `src/cktir_flow/semantics.py` | Delete entire `layer_b/` and `layer_c/` directories. Extract lightweight public `SemanticHints` dataclass and `seed_hints_from_semantics(module)` (`~65` LOC, re-exported in `cktir_flow/__init__.py`) into `src/cktir_flow/semantics.py` with zero `layer_b` dependency. | **`-15,434`** |
| **G3** | `src/cktir_flow/layer_a/{box,boxes,device_catalog,grid,primitives,symbols,symbols_rf,symmetry}.py`, `src/cktir_flow/layer_d/{scorer,scorer_penalties,orientation_audit}.py`, `layer_d/{micro_geometry_audit,semantic_audit}.py`, `scripts/{golden_diff_critic,triage_golden_clusters}.py` | Delete 8 legacy $20\mathbb{Z}^2$ `layer_a/` files (retaining `bus.py`, `subckt_symbol.py`, `theme.py`, and minimal `__init__.py` `~10` LOC). Delete `PassSnapshot`/`SymbolRender`-only `layer_d/{scorer,scorer_penalties,orientation_audit}.py`. Decouple `layer_d/micro_geometry_audit.py` and `layer_d/semantic_audit.py` from `SymbolRender`/`symbol_center_xy` (keeping pure-SVG scene/audit/calibration functions powering `scripts/visual_diff_check.py`, `pr-visual-diff.yml`, `build_pages_showcase.py`, and `golden-calibration-loop.yml`). Remove dead `PassSnapshot` import in `scripts/golden_diff_critic.py`; update `scripts/triage_golden_clusters.py` default allowed dir from `layer_c/` to `sketch/`. | **`-2,600`** |
| **G4** | `src/cktir_flow/{compiler,config,cli,solvers}.py`, `src/cktir_flow/sketch/{guard,metrics,__init__}.py` | **`compiler.py` (`~386 -> ~160` LOC):** delete `_host_supports_sketch_svg_audit()`, `compile_with_snapshot()`, `build_layer_a_boxes()`, and legacy `P1–P7` dispatch; keep `FlowSchematicCompiler` strictly on $10\mathbb{Z}^2$ `sketch/` (`sidecar -> auto_sketch`); keep minimal `geometry_plan_from_snapshot()` stub for `cktir-eda` lazy import safety.<br/>**`config.py` (`99 -> ~45` LOC):** keep `GRID_UNIT`, `MILP_NODE_LIMIT`, `CrossingStyle`, and `FlowConfig` active fields (`theme`, `minimal_frame`, `label_style`, `engine`, `sketch_dir`, `grid_unit=10`, `candidate_search_k=1`) while dropping unread legacy `P1–P7` knobs.<br/>**`cli.py`:** remove `--engine p1p7` and `--solver milp/fast` legacy execution paths (keeping `--solver flow/sketch/default/grid` accepted as aliases for the $10\mathbb{Z}^2$ kernel).<br/>**`solvers.py` (`231 -> ~45` LOC):** replace `highspy`/`GridSlotPlacementSolver` internals with stdlib-only compatibility shims for `SimulatedAnnealingPlacementSolver` and `HighsMilpPlacementSolver` so `pyproject.toml`'s `[project.entry-points."cktir.placement_solvers"]` (`sa`, `milp`) stay registered.<br/>**`sketch/metrics.py` (new `~95` LOC):** move `compute_sketch_layout_metrics` & `SKETCH_AUDITED_METRICS` out of `sketch/guard.py` (`400 -> ~305` LOC, re-exporting from `guard.py` & `sketch/__init__.py`) to reclaim headroom for M15. | **`-700`** |
| **G5** | Legacy `tests/**`, `tests/conftest.py`, `tests/test_packaging_hygiene.py` | Delete legacy `P1–P7` / `layer_b` / `layer_c` / `PassSnapshot`-only test files (`~36–40` files, listed in §2.1 below). Update `tests/conftest.py` and shared contract tests (`test_benchmarks_23.py`, `test_compile_geometry.py`, `test_plugin_contract.py`, `test_solvers.py`, `test_themes_and_minimal_frame.py`, `test_pages_showcase.py`, `test_semantics_bridge.py`, `test_sketch_auto_fallback_and_cutover.py`) to test strictly the $10\mathbb{Z}^2$ single kernel. In `tests/test_packaging_hygiene.py`, collapse the dual-bucket ratchet to **`MAX_SRC_RAW_LOC = 10_000`**, raise `MAX_SKETCH_MODULE_RAW_LOC` from `400` to **`500`** (keeping `<= 600` hard / `560` soft across all `src/`), and replace `test_layer_b_p4_module_allowlist` with `test_legacy_layer_b_and_layer_c_retired()`. | `0` |
| **G6** | Full Verification (`L1`–`L5` + `pr-visual-diff.yml`) | Verify `0 / N` circuits changed in `pr-visual-diff.yml` (bit-identical $10\mathbb{Z}^2$ output vs. post-`#216` base). Verify clean isolated wheel install with **only `cktir>=6.0.0`** (zero `numpy`, zero `highspy`) passes unit tests, `test_flow_bridge_integration.py` (5/5), 37/37 host benchmarks, `audit_sar12_top.py --strict`, and rejects `cktir==5.6.0`. | `0` |

### 2.1 Detailed Test Retirement & Retention Classification (`81` test files post-`#216`)

- **Retire (legacy `layer_b`/`layer_c`/`PassSnapshot`/`P1–P7`-only — delete in M14 Slice 4):**
  - `test_algorithm_deepening.py`, `test_channel_tracks.py`, `test_cmos_digital_multiband.py`, `test_cycle4_spine_port_passive.py`, `test_cycle5_keep_mirror_bias_routed.py`, `test_external_routing.py`, `test_folded_arrays.py`, `test_four_layer_aesthetics_feedback.py`, `test_layer_a_geometry.py`, `test_layer_b_pipeline.py`, `test_layer_c_routing.py`, `test_layer_c_solvers.py`, `test_layer_d_scoring.py`, `test_mirror_spine_and_channel_align.py`, `test_mutual_and_passive_collinearity.py`, `test_p3_semantics_generic_fixes.py`, `test_p6_power_and_label_clearance.py`, `test_p6_tension_loop.py`, `test_power_rail_drop.py`, `test_pr0_compliance_and_fixes.py`, `test_pr2_pose_bugfixes_and_catalog.py`, `test_pr3_primitives_and_consolidation.py`, `test_pr4_scene_and_single_pass_p7.py`, `test_pr4_visibility_compaction_and_audit.py`, `test_pr5_steiner_tap_and_port_guard.py`, `test_tier3_visual_nets.py`, `test_v015_visual_fidelity.py`, `test_v016_golden_calibration.py`, `test_v017_classless_and_compaction.py`, `test_v018_continuous_calibration_loop.py`, `test_v019_golden_driven_optimization.py`, `test_v020_general_flow_and_milp.py`, `test_v020_hard_gate_regression.py`, `test_v021_motif_order_and_cmos_comb.py`, `test_varactor_and_tap_dock.py`, `test_vlm_compiler_loop.py`.
- **Keep & Migrate onto $10\mathbb{Z}^2$ Single Kernel (update any `engine="p1p7"` / `layer_b` / `layer_a.primitives` imports):**
  - `conftest.py`, `test_benchmarks_23.py`, `test_benchmarks_tier2_tier3.py`, `test_benchmarks_tier4_external.py`, `test_compile_geometry.py`, `test_golden_diff_critic.py`, `test_golden_diff_critic_plan_mode.py`, `test_micro_geometry_audit.py`, `test_packaging_hygiene.py`, `test_pages_showcase.py`, `test_plugin_contract.py`, `test_semantics_bridge.py`, `test_showcase_ratchet.py`, `test_sketch_auto_fallback_and_cutover.py`, `test_sketch_cli_and_lockfile.py`, `test_sketch_m7_geom_and_labels.py`, `test_solvers.py`, `test_subckt_symbol.py`, `test_themes_and_minimal_frame.py`.
- **Keep Untouched (`26` clean files):**
  - All remaining `test_sketch_*.py`, `test_ci_workflow.py`, `test_cli_standalone.py`, `test_export_*.py`, `test_migrated_layout_quality.py`, `test_pr5_tooling_and_docs_hygiene.py`, `test_real_world_semantics_eval.py`, `test_run_autonomous_gate.py`, `test_static_html_export.py`, `test_synthesize_sketch.py`, `test_visual_diff_check.py`. *(Check `test_layer_a_keepout_and_d4.py`: retire if it imports deleted `layer_a.box` / `layer_a.primitives`.)*

*(Note: verify each retained test file's imports mechanically during Slice 4 before deleting — never delete a test covering unique `sketch/`, `export/`, or `cktir-eda` behavior without migrating that assertion first.)*

---

## 3. Atomic Slice Execution Order (Single Milestone PR `refactor/m14-retire-legacy-p1p7`)

```text
Slice 1 (Prep):    git mv M13 plan -> archive/
                   Extract sketch/metrics.py (guard.py 400 -> ~305 LOC)
                   Extract cktir_flow/semantics.py (SemanticHints + seed_hints_from_semantics)
                   Decouple layer_d/{micro_geometry_audit,semantic_audit}.py & scripts/golden_diff_critic.py
        │
        ▼
Slice 2 (Delete):  rm -r layer_b/ layer_c/
                   Delete 8 legacy layer_a/ files + layer_d/{scorer,scorer_penalties,orientation_audit}.py
                   Slim compiler.py, config.py, cli.py, solvers.py, __init__.py
        │
        ▼
Slice 3 (Contract): pyproject.toml -> dependencies = ["cktir>=6.0.0"] (drop numpy & highspy)
                    .github/workflows/ci.yml -> drop host-4.1.0 leg; negative check cktir==5.6.0
                    Update README.md, docs/architecture.md, docs/cli-and-exports.md
        │
        ▼
Slice 4 (Tests):   Retire legacy-only tests, migrate shared contract tests to 10*Z^2
                   Collapse test_packaging_hygiene.py -> MAX_SRC_RAW_LOC = 10_000, MAX_SKETCH_MODULE_RAW_LOC = 500
                   Run L1-L5 verification + confirm 0 visual drift in pr-visual-diff.yml
```

### Before-vs-After `src/cktir_flow/` Raw LOC Budget

| Subsystem | Post-M13 (`PR #216`) | Post-M14 Target | Delta |
| :--- | ---: | ---: | ---: |
| `sketch/` (active single kernel) | `3,373` (`16` files) | `~3,400` (`17` files, `<= 500`/file) | `+27` |
| `layer_a/` (shared `bus`, `subckt_symbol`, `theme`) | `2,557` (`12` files) | `~740` (`4` files) | **`-1,817`** |
| `layer_b/` (`P1–P7` pipeline) | `6,801` (`21` files) | **`0` (deleted)** | **`-6,801`** |
| `layer_c/` (MILP, VPSC, negotiated A*) | `8,698` (`32` files) | **`0` (deleted)** | **`-8,698`** |
| `layer_d/` (pure-SVG audit & Golden calibration) | `3,346` (`12` files) | `~2,560` (`9` files) | **`-786`** |
| `(root)` + `export/` + `semantics.py` | `~1,995` (`9` files) | `~1,360` (`10` files) | **`-635`** |
| **TOTAL `src/cktir_flow/`** | **`26,770` (`102` files)** | **`~8,060` (`40` files)** | **`~-18,710` (`-70%`)** |
| **Unified Ceiling (`MAX_SRC_RAW_LOC`)** | `23,400 + 5,000` (dual) | **`10,000` (unified, `~1,940` headroom)** | Single kernel |
| **Runtime Dependencies (`pyproject.toml`)** | `cktir>=4.1.0`, `numpy`, `highspy` | **`cktir>=6.0.0` ONLY** | **`-2` heavy deps** |

---

## 4. Non-Goals (Deferred to M15–M17)

- **No drawing-behavior changes in M14** (`pr-visual-diff.yml` must show `0` changed circuits vs. post-`#216` base).
- **No `TIER1_SIGNAL_STUB_ABUSE`, `TERMINAL_DEPARTURE_VIOLATION`, power-rail dot removal, or new analog macro symbols** (scheduled in **M15**).
- **No `virtual_fold.py`, `inspect_pins` MCP tool, or structural VLM `patch_sketch` loop** (scheduled in **M16**).
- **No re-synthesis of the 12 SKY130 SerDes / 8 SG13G2 lockfiles or live LLM scorecard runs** (scheduled in **M17**).

---

## 5. Risks, Mitigations & Rollback

| Risk | Likelihood | Impact | Mitigation |
| :--- | :--- | :--- | :--- |
| An external script or `cktir-eda` lazy import hits a deleted `layer_b`/`layer_c` symbol | Low | Medium | Keep `geometry_plan_from_snapshot()` stub in `compiler.py`, `SemanticHints`/`seed_hints_from_semantics` in `semantics.py`, and `sa`/`milp` entry-point shims in `solvers.py`; verify `CKTIR_REQUIRE_FLOW_BRIDGES=1` + `wheel-install-check` |
| Removing `layer_d/{scorer,scorer_penalties,orientation_audit}.py` breaks `scripts/golden_diff_critic.py` or `scripts/build_pages_showcase.py` | Medium | Medium | Audit `layer_d/__init__.py` exports and grep all `scripts/` callers in Slice 1 before deleting; run `pytest tests/test_golden_diff_critic.py tests/test_pages_showcase.py tests/test_visual_diff_check.py` |
| Raising `cktir>=6.0.0` breaks users pinned to `cktir 4.x/5.x` | Low | Low | Maintainer explicitly approved Scheme A (`2026-12-26`); CI negative wheel test explicitly verifies `cktir==5.6.0` is rejected with a clear `cktir>=6.0.0` constraint message; publish as next minor/major bump when releasing |
| `layer_d/micro_geometry_audit.py` or `semantic_audit.py` still expects `SymbolRender` attribute names | Low | Low | Define a tiny local `_SymbolLike(Protocol)` (`.bbox`, `.pins`) or optional SVG-only fallback inside `layer_d/`; keep existing public function signatures intact |

**Rollback:** M14 is a single self-contained Milestone PR touching zero external repo state and zero lockfile schemas; reverting the merge commit restores `layer_b/`, `layer_c/`, `numpy`/`highspy`, and `cktir>=4.1.0` cleanly.

---

## 6. Verification Commands & Acceptance Dashboard

```bash
# L1: Lint, packaging/docs hygiene, and clean single-kernel test suite
ruff check src tests scripts
pytest -n 2 -q -rs

# L2: Cross-repo bridges (zero numpy/highspy installed!)
CKTIR_REQUIRE_FLOW_BRIDGES=1 pytest -q -rs ../cktir/tests/test_flow_bridge_integration.py

# L3: 37-benchmark sweep & SAR12 strict audit
python ../cktir/benchmarks/run_bench.py --suite all --compiler flow --benchmarks-root ../cktir/benchmarks
python ../cktir/benchmarks/external_pdk/audit_sar12_top.py --compiler flow --strict --out /tmp/m14_sar12_flow

# L5: Full CI matrix (triggered by pyproject.toml & .github/workflows/ci.yml)
# - test (3.11, 3.12, 3.13)
# - wheel-install-check (host-6.0.0-current-pair + negative cktir==5.6.0 rejection check)
# - pr-visual-diff (expect 0 / N circuits changed vs. post-#216 base)
```

| Metric | Post-M13 Baseline (`PR #216`) | M14 Target |
| :--- | :---: | :---: |
| `src/cktir_flow/` raw LOC | `26,770` (`102` files) | **`~8,060` (`<= 10,000` unified ceiling, `-70%`)** |
| `layer_b/` & `layer_c/` directories | `53` files (`15,499` LOC) | **Deleted (`0` files)** |
| Runtime dependencies (`pyproject.toml`) | `cktir>=4.1.0`, `numpy>=1.26`, `highspy>=1.7` | **`cktir>=6.0.0` ONLY** |
| `_host_supports_sketch_svg_audit()` shim | Present | **Removed** |
| `sketch/guard.py` LOC / module cap | `400 / 400` (`0` headroom) | **`~305 / 500` (`~195` headroom for M15)** |
| `pyproject.toml` entry points (`cktir-flow`, `flow`, `sa`, `milp`) | 5 registered | **5 registered (100% preserved)** |
| `pr-visual-diff.yml` changed circuits vs. `#216` | Baseline | **`0 / N` (bit-identical $10\mathbb{Z}^2$ output)** |
| Negative resolver check in CI | Rejects `cktir==4.0.0` | **Rejects `cktir==5.6.0` due to `cktir>=6.0.0`** |
