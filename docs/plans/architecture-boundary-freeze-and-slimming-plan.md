# Three-Ring Architecture Boundary Freeze & Codebase Slimming Plan

* **Target Repository:** `why250/cktir-flow`

* **Pinned Host Baseline:** `why250/cktir@26cfdc1fdeff` (`v5.6.0`)

* **Pinned Plugin Baseline:** `why250/cktir-flow@e8fd4a5ff62c` (`main`, post-PR #124)

* **PR Classification:** Milestone (4-PR series: `PR-1` through `PR-4`)

* **Proposed Path:** `docs/plans/architecture-boundary-freeze-and-slimming-plan.md`

## 1. Code-Grounded Baseline (`main@e8fd4a5`)

All metrics below were measured directly from `why250/cktir-flow@e8fd4a5` on `2026-12-21`:

| Package | Modules | Raw LOC | Code LOC (non-blank/comment) | Hot / Notable Files (`>= 520` Raw LOC) | 
| ----- | ----- | ----- | ----- | ----- | 
| `cktir_flow` (root) | 7 | 1,493 | 1,334 | `cli.py` (414, 24 optional `render` flags) | 
| `cktir_flow.layer_a` | 13 | 2,734 | 2,428 | `subckt_symbol.py` (540) | 
| `cktir_flow.layer_b` | 32 | 9,466 | 8,433 | `p4_orient.py` (559), `p4_placement.py` (553), `semantic_plan.py` (551), `p6_closure.py` (525), `__init__.py` (522) | 
| `cktir_flow.layer_c` | 32 | 8,770 | 7,685 | `slot_actions.py` (448), `grid_placer.py` (436), `ortho_geom.py` (424) | 
| `cktir_flow.layer_d` | 12 | 3,549 | 3,149 | `semantic_audit.py` (536), `scorer.py` (492), `scene.py` (476) | 
| `cktir_flow.export` | 5 | 1,226 | 1,083 | `eda_source_v3.py` (314), `static_html.py` (302), `canvas_json.py` (297), `rnl.py` (289) | 
| **Total (`src/cktir_flow/`)** | **101** | **27,238** | **24,112** | **5 files within 40 raw LOC of the 560-LOC soft cap** | 

Auxiliary repository footprint:

* `tests/`: `68` files / `11,678` raw LOC

* `scripts/`: `20` files / `4,465` raw LOC

* Current automated size guardrail (`tests/test_packaging_hygiene.py:test_src_modules_raw_line_ceiling`): enforces `<= 600` raw LOC per module only; **no aggregate repository LOC cap** and **no module-expansion allowlist** exist.

## 2. Exact Code Evidence of Architectural Drift

1. **Horizontal File Proliferation in `layer_b/p4_*` (`11` files, `4,045` raw LOC):**

   * `src/cktir_flow/layer_b/p4_placement.py:run_p4_placement` (`553` raw LOC) dispatches across 8 separate placement branches (`p4_semantic`, `p4_arrays`, `p4_testbench`, `p4_hierarchical`, `p4_digital`, `p4_cmos_comb`, plus general DAG flow).

   * `src/cktir_flow/layer_b/p4_testbench.py` (`195` raw LOC, 0 external references outside `p4_placement.py`) is a small hierarchical helper separated from `p4_hierarchical.py` (`229` raw LOC). Combined, both total only `424` raw LOC.

   * `src/cktir_flow/layer_b/p4_dummy_dock.py` (`352` raw LOC) and `src/cktir_flow/layer_b/p4_tap_dock.py` (`320` raw LOC) implement the same 3-step side-dock lifecycle (`detect_*` -> `build_core_without_*` -> `attach_*_dock`), and `p4_tap_dock.py` already imports helpers from `p4_dummy_dock.py`.

   * `src/cktir_flow/layer_b/p4_cmos_comb.py` (`343` raw LOC) and `src/cktir_flow/layer_b/p4_digital.py` (`493` raw LOC) duplicate gate-column cluster ordering and multi-band folding (`_order_clusters_signal_flow` / `_split_into_bands` vs. `_order_digital_clusters` / `_fold_digital_bands`).

2. **Cross-Repository Boundary Overlap in `src/cktir_flow/export/` (`5` files, `1,226` raw LOC):**

   * `pyproject.toml` registers `flow-rnl = "cktir_flow.export.rnl:FlowRnlBackend"` and `flow-canvas = "cktir_flow.export.canvas_json:FlowCanvasJsonBackend"` under `cktir.backends`, while `src/cktir_flow/export/eda_source_v3.py` (`314` raw LOC) is exposed through `cli.py` (`--eda-source`, `--eda-source-dir`).

   * Unlike `export/static_html.py` (`302` raw LOC, self-contained offline preview), these three exporters (`900` raw LOC combined) are third-party interactive editor bridges (`analog-canvas`) that belong conceptually alongside KiCad, Xschem, and LTspice backends in `why250/cktir-eda`.

   * Today `export/rnl.py` and `export/canvas_json.py` read internal `PassSnapshot` fields directly rather than consuming the public `ModuleGeometryPlan` contract returned by `FlowSchematicCompiler.compile_geometry()`.

3. **Documentation & Metadata Drift Post-Refactor (`PR #116`–`#124`):**

   * `docs/architecture.md` references 5 stale module paths: `themes.py` (actual: `layer_a/theme.py`), `subckt.py` (actual: `layer_a/subckt_symbol.py`), `p4_hierarchy.py` (actual: `layer_b/p4_hierarchical.py`), `p5_shunts.py` (removed; no `layer_b/p5*` module exists), and `vpsc.py` (actual: `layer_c/vpsc_legalize.py`).

   * `README.md` line 7 and `src/cktir_flow/cli.py:393` (`--plan` help text) still state `semantic-layout-plan-v1` instead of `semantic-layout-plan-v1..v3`, and `README.md` benchmarks remain pinned to `v0.23.0`.

   * `pyproject.toml` remains at `0.28.0` while `CHANGELOG.md` `[Unreleased]` accumulates `PR #110`–`#124`.

## 3. Three-Ring In-Repo Boundary (Aligned with `why250/cktir` Section 1.4)

While `src/cktir_flow/` remains a single Apache-2.0 package within the three-repository ecosystem (`why250/cktir`, `why250/cktir-flow`, `why250/cktir-eda`), internal modules are governed in three concentric rings:

### Ring 1 — Core Layout Engine, Semantic Protocol & Zero-Trust Verification

* **Scope:** Deterministic Box IR (`layer_a/*`), compiler facade and solver plugins (`compiler.py`, `config.py`, `solvers.py`), offline SVG/HTML preview (`viewer.py`, `viewer_js.py`, `export/static_html.py`), core immutable pipeline (`layer_b/{__init__,snapshot,netlist_query,p1_topology,p2_symmetry,p3_boxing,p4_placement,p4_semantic,p4_orient,p4_hierarchical,p4_parallel_fold,p6_*,p7_annotate,semantic_plan*,semantics_bridge,plan_*,rulebook,legalizer,candidates}`), core discrete optimization and routing (`layer_c/*`), and single-parse scene/defect verification (`layer_d/{__init__,scene,scorer*,defects,visual_audit,routing_aesthetics,micro_geometry_audit,semantic_audit,orientation_audit}`).

* **Policy:** Primary investment zone. New capabilities must strengthen the **`cktir.semantics` / `plan.json` -> deterministic legalization & routing -> `SVG` / `ModuleGeometryPlan`** backbone rather than adding ad-hoc topology recognizers.

### Ring 2 — Zero-Hint Topology Auto-Placer Stdlib (Scope-Frozen)

* **Scope:** `layer_b/p4_cmos_comb.py`, `layer_b/p4_digital.py`, `layer_b/p4_arrays.py`, `layer_b/p4_dummy_dock.py`, `layer_b/p4_tap_dock.py` (and `p4_testbench.py` prior to merge into `p4_hierarchical.py`).

* **Policy:** **Vertical domain-expansion freeze.** `src/cktir_flow/layer_b/` accepts **zero** new topology-specific `p4_*.py` files. Ring-2 modules remain maintained solely for hard-gate correctness bugs (`0` opens / `0` shorts / `0` overlaps / SVS parity). Complex or non-standard layout intents must be expressed declaratively via `cktir.semantics` or `semantic-layout-plan-v3`.

### Ring 3 — External Editor Format Bridges & Corpus Calibration Tooling

* **Scope:** `export/rnl.py`, `export/canvas_json.py`, `export/eda_source_v3.py`, `layer_d/golden_calibration.py`, `layer_d/golden_metrics.py`, and `scripts/*`.

* **Policy:** **Format-expansion freeze & staged migration.** `src/cktir_flow/export/` accepts **zero** new external editor or third-party EDA exporters. `rnl.py`, `canvas_json.py`, and `eda_source_v3.py` are decoupled to consume `ModuleGeometryPlan` exclusively and slated for migration into `why250/cktir-eda` (retaining thin lazy forwarding shims during the transition window, matching `cktir`'s `interop_vlsir.py` precedent).

## 4. Module-by-Module Disposition (`layer_b/p4_*` and `export/*`)

### 4.1 `src/cktir_flow/layer_b/p4_*.py` (`11` -> `<= 9` Modules)

| Module | Current LOC (raw/code) | Ring | Disposition | Target Action | 
| ----- | ----- | ----- | ----- | ----- | 
| `p4_semantic.py` | 366 / 331 | Ring 1 | **Keep (Active)** | Primary investment target for `v3` & `cktir.semantics` | 
| `p4_placement.py` | 553 / 519 | Ring 1 | **Keep + Slim** | Extract Ring-2 fallback dispatch helper; reduce to `<= 480` raw LOC | 
| `p4_orient.py` | 559 / 500 | Ring 1 | **Keep (Hard Cap)** | Freeze feature growth; hold strictly `<= 560` raw LOC | 
| `p4_parallel_fold.py` | 495 / 440 | Ring 1 | **Keep (Soft Freeze)** | Universal PDK/PEX `×M` primitive; bugfix-only | 
| `p4_hierarchical.py` | 229 / 197 | Ring 1 | **Keep + Absorb** | Absorb `p4_testbench.py` (`~400` combined raw LOC) | 
| `p4_testbench.py` | 195 / 169 | Ring 2 -> 1 | **Merge & Delete** | Merge `_place_single_dut_testbench` & `_place_hierarchical_top_chip` into `p4_hierarchical.py` | 
| `p4_dummy_dock.py` | 352 / 303 | Ring 2 | **Freeze + Consolidate** | Unify shared dock extraction/anchor/compaction mechanics with `p4_tap_dock.py` | 
| `p4_tap_dock.py` | 320 / 282 | Ring 2 | **Freeze + Consolidate** | Consolidate with `p4_dummy_dock.py` into `p4_side_dock.py` (`<= 520` raw LOC, net `-150` to `-200` LOC) | 
| `p4_cmos_comb.py` | 343 / 299 | Ring 2 | **Freeze** | Hard-gate bugfixes only; zero new combinational patterns | 
| `p4_digital.py` | 493 / 443 | Ring 2 | **Freeze** | Hard-gate bugfixes only; zero new flat-digital cell patterns | 
| `p4_arrays.py` | 340 / 305 | Ring 2 | **Freeze** | Hard-gate bugfixes only; zero new array archetypes | 

### 4.2 `src/cktir_flow/export/*.py` (`5` -> `2` Modules)

| Module | Current LOC (raw/code) | Ring | Disposition | Target Action | 
| ----- | ----- | ----- | ----- | ----- | 
| `export/static_html.py` | 302 / 271 | Ring 1 | **Keep** | Core offline interactive viewer output (`--html`) | 
| `export/__init__.py` | 24 / 22 | Ring 1 | **Keep + Slim** | Export `static_html` plus transitional lazy forwarding shims | 
| `export/rnl.py` | 289 / 249 | Ring 3 | **Decouple -> Migrate** | Phase 1: consume `ModuleGeometryPlan` only; Phase 2: move `flow-rnl` to `why250/cktir-eda` | 
| `export/canvas_json.py` | 297 / 261 | Ring 3 | **Decouple -> Migrate** | Phase 1: consume `ModuleGeometryPlan` only; Phase 2: move `flow-canvas` to `why250/cktir-eda` | 
| `export/eda_source_v3.py` | 314 / 280 | Ring 3 | **Decouple -> Migrate** | Move with `canvas_json.py` to `why250/cktir-eda`; deprecate `--rnl`, `--eda-source`, `--eda-source-dir` in `cktir-flow` CLI | 

## 5. Multi-PR Execution Matrix

| PR | Scope & Deliverables | Depends On | Est. LOC Delta | Risk | CI Impact | 
| ----- | ----- | ----- | ----- | ----- | ----- | 
| **PR-1** | **Boundary Freeze, Guardrails & Doc Sync:** Add Section 1.4 Three-Ring policy to `docs/architecture.md`; fix all 5 stale filenames in `docs/architecture.md`; align `README.md` & `cli.py` `--plan` help to `v1..v3`; add aggregate LOC cap (`<= 27,500` raw LOC) and `p4_*` / `export/*` allowlist tests to `tests/test_packaging_hygiene.py`. | None | `+60 / -20` | Low | Negligible | 
| **PR-2** | **Layer B `p4_*` Consolidation:** Merge `p4_testbench.py` into `p4_hierarchical.py`; consolidate `p4_dummy_dock.py` + `p4_tap_dock.py` into `p4_side_dock.py` (`<= 520` raw LOC); slim `p4_placement.py` to `<= 480` raw LOC; tighten allowlist (`9` `p4_*` files) and LOC ratchet (`<= 27,000` raw LOC). | PR-1 | `-220` to `-300` (`-2` files) | Medium | Full L1 + L2 + L4 blind gate | 
| **PR-3** | **Ring-3 Export Decoupling:** Refactor `export/{rnl,canvas_json,eda_source_v3}.py` to consume `FlowSchematicCompiler.compile_geometry()` (`ModuleGeometryPlan`) exclusively, removing direct `PassSnapshot` attribute reads. | PR-1 (parallel with PR-2) | `-40` to `+40` | Medium | L1 + export contract tests | 
| **PR-4** | **Migrate `flow-rnl` / `flow-canvas` / `eda_source_v3` to `why250/cktir-eda`:** Land backend ownership in `why250/cktir-eda`; replace in-repo modules with thin lazy forwarding shims emitting `DeprecationWarning` (or remove at next minor/major boundary); tighten LOC ratchet to `<= 25,800` raw LOC and `export/*` allowlist to `{"__init__", "static_html"}`. | PR-3 + `cktir-eda` PR | `-850` to `-900` (`-3` files) | Medium | Cross-repo L2 host bridge CI | 

## 6. Explicit Contracts, Non-Goals & Risk Mitigations

### 6.1 Automated Guardrail Contracts (`tests/test_packaging_hygiene.py`)

Add three deterministic tests alongside `test_src_modules_raw_line_ceiling`:

```
MAX_SRC_RAW_LOC = 27_500  # Tightened to 27_000 in PR-2, 25_800 in PR-4

ALLOWED_P4_MODULES = frozenset({
    "p4_arrays",
    "p4_cmos_comb",
    "p4_digital",
    "p4_dummy_dock",
    "p4_hierarchical",
    "p4_orient",
    "p4_parallel_fold",
    "p4_placement",
    "p4_semantic",
    "p4_tap_dock",
    "p4_testbench",
})  # Reduced to 9 entries in PR-2 (remove p4_testbench; replace dummy/tap dock with p4_side_dock)

ALLOWED_EXPORT_MODULES = frozenset({
    "__init__",
    "static_html",
    "rnl",
    "canvas_json",
    "eda_source_v3",
})  # Reduced to {"__init__", "static_html"} in PR-4

```

* `test_src_total_raw_loc_budget()`: Asserts total raw LOC across `src/cktir_flow/**/*.py` is `<= MAX_SRC_RAW_LOC`.

* `test_layer_b_p4_module_allowlist()`: Asserts `{p.stem for p in (src_root / "layer_b").glob("p4_*.py")} <= ALLOWED_P4_MODULES`.

* `test_export_module_allowlist()`: Asserts `{p.stem for p in (src_root / "export").glob("*.py")} <= ALLOWED_EXPORT_MODULES`.

### 6.2 Autonomous Micro-Geometry Loop Stopping Rule

To prevent unbounded heuristic accumulation during scheduled weekly micro-geometry runs:

* A weekly run may open a compiler PR **only** when triggered by a hard-gate failure (`hard_gates_passed == False`), an SVS defect, or a cross-circuit readability regression (`min_support >= 3` calibration circuits) surfaced by real end-to-end designs or `cktir.semantics` workflows.

* Runs that find zero qualifying regressions must exit cleanly as a no-op report rather than tuning heuristic weights for fractional score gains.

### 6.3 Non-Goals & Compatibility Guardrails

* **No `API_VERSION` break:** Keep `cktir>=4.1.0` and `API_VERSION == 2` untouched.

* **No core algorithm or scorer churn:** Do not modify `layer_c` routing heuristics or `layer_d` penalty weights inside PR-1 through PR-4 so regressions remain cleanly attributable.

* **Zero-breakage transition for `cktir materialize -b flow-rnl|flow-canvas`:** Existing CLI invocations documented in `why250/cktir/docs/architecture.md` Section 4 continue working via lazy forwarding shims during the PR-4 transition window.

### 6.4 Risks & Mitigations

* **Risk (PR-2):** Merging `p4_dummy_dock.py` and `p4_tap_dock.py` subtly alters dock coordinates or stub anchoring.

  * **Mitigation:** Run `scripts/visual_diff_check.py`, `tests/test_showcase_ratchet.py`, and `scripts/run_autonomous_gate.py` (`heldout=49`); require zero visual regressions and `VERDICT: PASS`.

* **Risk (PR-3 / PR-4):** `ModuleGeometryPlan` omits a metadata field currently read by `export/rnl.py` or `export/canvas_json.py`.

  * **Mitigation:** Audit all `PassSnapshot` fields consumed in `export/` during PR-3; keep `geometry_plan_version=1` backward-compatible and verify full parity on `tests/test_export_rnl.py` and `tests/test_export_canvas_json.py` before opening PR-4.

## 7. Verification Commands & Acceptance Dashboard

### Copy-Pasteable Verification Commands

```
# L1: lint, prompt sync, hygiene guardrails & full unit suite
ruff check src tests scripts
python scripts/build_semantic_prompt.py --check
pytest -q tests/test_packaging_hygiene.py tests/test_showcase_ratchet.py
pytest -n 2 -q -rs

# L2: host bridge & export compatibility (with sibling why250/cktir checkout)
CKTIR_REQUIRE_FLOW_BRIDGES=1 pytest -q -rs ./_cktir_host/tests/test_flow_bridge_integration.py

# L4: aggregate-only blind held-out gate (mandatory for PR-2)
python scripts/run_autonomous_gate.py

```

### Before vs. Target Acceptance Dashboard

| Metric | Baseline (`e8fd4a5`) | After PR-1 | After PR-2 | Steady-State Target (PR-4) | 
| ----- | ----- | ----- | ----- | ----- | 
| `src/cktir_flow/` total raw LOC | 27,238 | `<= 27,500` | `<= 27,000` | `<= 25,800` | 
| `src/cktir_flow/` total modules | 101 | 101 | `<= 99` | `<= 96` | 
| `layer_b/p4_*.py` modules | 11 | 11 (locked) | `<= 9` | `<= 9` | 
| `export/*.py` modules | 5 | 5 (locked) | 5 | `2` (`__init__`, `static_html`) | 
| `docs/architecture.md` stale paths | 5 | 0 | 0 | 0 | 
| Single-module raw LOC ceiling | `<= 600` | `<= 600` | `<= 600` | `<= 600` (`<= 560` soft) | 
| Blind held-out gate (`heldout=49`) | PASS | PASS | PASS (`0` reg.) | PASS (`0` reg.) | 
