# Changelog

All notable changes to **cktir-flow** are documented in this file.

## [Unreleased]

## [0.29.0] - 2026-12-25

### Added
- **Relational Sketch Micro-Kernel (`cktir_flow.sketch`, M1–M5, `#148`–`#181`):** Deterministic relational schematic micro-kernel on $\Lambda = 10\mathbb{Z}^2$ with immutable `SketchGeometryLock` (`*.geom.json`), unit-lattice negotiated corridor router (`sketch/corridor.py`), unified cohort label solver (`sketch/labels.py`), and textbook-v1 monochrome SVG renderer (`sketch/render_svg.py`).
- **CLI Sketch & Lockfile Workflow (`cktir-flow render`):** Added `--sketch PATH`, `--save-lock PATH`, `--geom PATH` fast lockfile replay, and Sidecar-First `--engine {auto,sketch,p1p7}` default engine dispatch (`auto` dispatches sibling `.geom.json`/`.sketch.json` sidecars to `sketch/` and falls back to `P1–P7`).
- **Stdio MCP Server (`cktir-flow mcp`, M3):** Zero-dependency JSON-RPC 2.0 stdio server (`protocolVersion: "2024-11-05"`) exposing 6 stateful schematic-canvas tools (`load_circuit`, `compile_and_guard`, `move_labels`, `render_svg`, `save_lockfile`, `get_prompt_contract`).
- **Hierarchical Instances, Folded Arrays & `ModuleGeometryPlan` v2 Bridge (`sketch/geom_table.py`, `sketch/geom_export.py`):** Support for `module.instances`, folded `DeviceArray`/`InstanceArray`/`PortBus` vector-bus leads on $10\mathbb{Z}^2$, `MISSING_PORT_TERMINAL` guard, and `ModuleGeometryPlan(geometry_plan_version=2, grid_step=10.0)` EDA handoff.
- **Synthesis & Evaluation Tooling (`scripts/`):** Added `scripts/synthesize_sketch.py`, the 12-circuit touchstone evaluator (`scripts/eval_sketch_touchstones.py`), and the 8-circuit live/fixture triptych benchmark (`scripts/eval_sketch_live_benchmark.py`).

### Changed
- **Zero-Coordinate `Module.semantics` Bridge (`layer_b/semantics_bridge.py`):** `use_cktir_semantics` now populates zero-coordinate `SemanticHints` directly (rail, symmetry, stage-band, and signal-flow hints) instead of generating an intermediate ordinal layout plan.
- **Unified Source LOC Ceiling (`tests/test_packaging_hygiene.py`):** Consolidated the raw LOC gate to `MAX_SRC_RAW_LOC = 26,250` with per-module caps (`<= 600` for `src/cktir_flow/*.py`, `<= 400` for `sketch/*.py`).
- **Lockfile Replay Fast Path (`sketch/render_svg.py`, `#183`):** Skips redundant `solve_cohort_labels` execution when `lock.labels` covers the required owner set (reducing 24-device replay latency from `55.8 ms` to `6.42 ms` and 12-touchstone median from `1.43 ms` to `0.71 ms`).
- **Host-Path & AST Module Hygiene (`tests/conftest.py`, `tests/test_packaging_hygiene.py`, `#184`):** Replaced hard-coded sibling `../cktir` paths with import-based host resolution and added an AST import-graph guard for unreferenced `src/cktir_flow/` modules.

### Removed (Breaking, Pre-1.0)
- **Retired Ordinal Semantic Layout Plan Stack (`M3`):** Removed `semantic-layout-plan-v1..v3`, `SemanticLayoutPlan`, `parse_semantic_plan`, CLI flags `--plan`, `--export-plan`, `--strict-plan`, `--plan-dir`, `--no-auto-plan`, `semantic_plan`/`strict_semantic_plan` kwargs on `FlowSchematicCompiler.compile_geometry`, and the associated legacy plan-v2/v3 evaluation scripts.
- **Dead-Code Pruning (`PR-M5-1`, `#180`):** Removed unreferenced `src/cktir_flow/layer_a/palette.py`.

## [0.28.0] - 2026-12-17

### Added
- **Level 2 Placement Legalizer & Grid Override Schema (`layer_b/legalizer.py`, `layer_b/plan_overrides.py`, `layer_b/semantic_plan.py`, `layer_b/p4_semantic.py`, G1):** Adds optional `grid_dx`/`grid_dy` and `grid_xy` per-device overrides for `semantic-layout-plan-v2` and `semantic-layout-plan-v3` with minimal-L1-displacement overlap legalization (`legalize_override_placements`), bounding-box scatter guard, and `GRID_UNIT` alignment.
- **Level 2 Soft Routing Corridors (`layer_c/corridor_guide.py`, `layer_c/astar.py`, `layer_c/ortho_router.py`, `layer_b/p6_closure.py`, G2):** Adds `net_hints.waypoints` soft A* attractors (admissible cost discount capped at `0.45`, obstacle keepouts stay hard-blocked) and consecutive `net_hints.diff_pairs` mirrored corridor guidance.
- **Level 2 Explicit Port Sides & Anchors (`layer_b/p6_ports.py`, `layer_b/p6_closure.py`, G3):** Honors `port_sides` (`left`/`right`/`top`/`bottom` with declared ordering) and `port_anchors` (`[gx, gy]`) in P6 port badge placement with verified `ModuleGeometryPlan` roundtrip fidelity.
- **Level 3 VLM-in-the-Loop Visual Self-Reflection CLI (`scripts/vlm_refine_plan.py`, G4):** Stdlib-only multimodal critique loop with optional PNG rasterization, bounded JSON delta patch contract (`set_placements`, `add_stub_nets`, `add_groups`, `set_waypoints`, `set_port_sides`), and monotonic Layer D SVS acceptance gating (`--max-iters 2`).

## [0.26.0] - 2026-12-16

### Added
- **Layer D Mirror-Gate Orientation Audit (`layer_d/orientation_audit.py`):** Detects horizontally paired shared-gate MOSFETs whose gates face outward (`outward_mirror_gates`) and reports them in `SemanticReadabilityReport`.
- **Stdlib JSON Structured Rulebook (`data/semantic_rules.json`, `layer_b/rulebook.py`, `scripts/build_semantic_prompt.py`):** Single source of truth for LLM semantic layout rules with exact `flip_x` pin convention, motif filtering, `--disable-rules` ablation, and CI-validated embedded unit examples.
- **Backward-Compatible `semantic-layout-plan-v2` (`layer_b/semantic_plan.py`, `p4_semantic.py`, `p6_closure.py`, `layer_d/scorer.py`):** Adds optional `groups` inter-stage spacing, `align_x`, `net_hints.stub_nets` (restricted to bias/clock/control or high-fanout nets, wired to `force_stubs` and exempted from involuntary stub score penalty), and `port_sides`.
- **Golden-Driven Prompt Eval & Dynamic Few-Shot Casebook (`scripts/eval_semantic_prompt.py`, `scripts/generate_semantic_plan.py`):** Corpus-level evaluator (`pass_at_1`, `pass_at_2`, `mirror_orientation_agreement`, `col_order_kendall_tau`, `symmetry_pair_f1`, routing complexity) plus `detect_motifs`-indexed few-shot retrieval from external `cal` splits.

## [0.25.0] - 2026-12-16
### Added
- **Semantic–MILP Unification (`layer_b/p4_placement.py`, `config.py`)**: `semantic_plan_v1` placements now run symmetry-locked `solve_vertical_jog_milp` micro-refinement with zero-overlap and readability non-regression guards (`enable_semantic_plan_milp=True`).
- **Universal Layer D Circuit Aesthetic Audits (`layer_d/semantic_audit.py`)**: Added `audit_bridge_chord_spans` (with series 2-terminal passive chain collapsing via `find_passive_bridge_chains`), `audit_common_gate_bias_colinearity` (same-band rail-tied bias/mirror alignment), and `audit_switch_driver_adjacency`.
- **SPQR Passive Bridge Placement & 1-Round Bounded P6 Congestion Feedback (`layer_c/bridge_place.py`, `layer_c/congestion_feedback.py`)**: Automatically centers drifting interior passive bridge chains within `[x_u, x_v]` and performs a single bounded local column-widening pass when P6 detects routing congestion or defects.
- **Anti-Patch CI Guardrails (`tests/test_packaging_hygiene.py`)**: Automated static check forbidding held-out circuit IDs and narrow `len(module.devices) == N` special-case branches in `src/cktir_flow/`.

## [0.24.0] - 2026-12-16

### Added
- **Strict `semantic-layout-plan-v1` Schema Enforcement (`src/cktir_flow/layer_b/semantic_plan.py`)**: Rejects unknown top-level and per-placement keys (e.g., `"orient"`, `"mirror"`, `"x"`) with structured `SemanticPlanError(reason="unknown_field")` and actionable hints, and enforces strict boolean types on `flip_x` and `horizontal` so orientation intent is never silently dropped.
- **Layer D Semantic Readability Audits (`src/cktir_flow/layer_d/semantic_audit.py`, `layer_d/__init__.py`, `layer_b/__init__.py`)**: Added `audit_dc_flow_monotonicity` (detects VDD-to-VSS DC conduction inversions such as tail current sources placed below PMOS diff pairs or PMOS drains below VSS-tied NMOS active loads) and `audit_input_signal_intrusion` (detects non-input-stage devices placed strictly left of primary signal input devices), wired into `strict_semantic_plan=True` as `SemanticPlanError(reason="semantic_readability_failed")` for 1-turn LLM self-repair.
- **Updated LLM Prompt Priority Hierarchy & Strict Showcase Validation (`docs/semantic-layout-plan-prompt.md`, `scripts/build_pages_showcase.py`)**: Codified strict layout priority (Left-to-Right Signal Flow > Top-to-Bottom DC Monotonicity > Intra-Stage Bilateral Symmetry using `flip_x`), updated `CURATED_SEMANTIC_PLANS["ss2hsg8c7j"]` to the verified 2-stage textbook plan with valid `flip_x` flags, and enabled `strict_semantic_plan=True` during Pages showcase builds.

## [0.23.0] - 2026-12-16

### Added
- **E1 Sidecar Auto-Discovery & Recursive `--plan-dir` (`src/cktir_flow/cli.py`)**: `cktir-flow render` now auto-discovers sibling `<stem>.plan.json` sidecar files (keeping `.ckt.json` zero-bloat) with priority `--plan` > `<stem>.plan.json` > `module.hints["semantic_plan"]`, adds `--no-auto-plan` opt-out and `--plan-dir <DIR>` for recursive `--recursive --html` builds, and reports `"plan"` in `--json` output.
- **E2 Standalone LLM Plan-Verify-Repair CLI Script (`scripts/generate_semantic_plan.py`)**: Added stdlib-only end-to-end `netlist -> LLM -> plan.json -> cktir-flow render --strict-plan --strict --json -> 1-turn repair` script supporting OpenAI-compatible and Gemini REST endpoints with injectable `LlmTransport` for deterministic CI testing.
- **E3 Hierarchical & Mixed-Module `semantic-layout-plan-v1` (`src/cktir_flow/layer_b/semantic_plan.py`, `p4_semantic.py`, `p4_placement.py`, `__init__.py`)**: Extended `parse_semantic_plan` and `place_from_semantic_plan` to place hierarchical instances (`<inst_name>` or `inst:<inst_name>`) alongside leaf devices using column-directed port assignment, dynamic block-size pitch floors, and Layer D hard-gate diagnostics (`sar_adc_top.ckt.json` 7-instance top-level compiles cleanly with `hard_gates_passed == True`, `0` overlaps).
- **E4 README Modernization, 3-Way Golden Showcase & Beta Release Sync (`README.md`, `scripts/build_pages_showcase.py`, `pyproject.toml`)**: Added optional 3-way **Human Golden vs. Baseline Flow vs. Semantic Plan** comparison mode for `ss2hsg8c7j` (`-30%` wire length, `AR 1.35`, `91.2` internal score), modernized `README.md` with current `39/39` internal & `49`-circuit held-out golden metrics plus sidecar workflow docs, and bumped classifier to `Development Status :: 4 - Beta`.

## [0.22.0] - 2026-12-16

### Added
- **D1 Coordinate-Free Semantic Layout Plan Schema & Validator (`src/cktir_flow/layer_b/semantic_plan.py`)**: Added `SEMANTIC_PLAN_SCHEMA = "semantic-layout-plan-v1"`, `SemanticDeviceSlot`, `SemanticLayoutPlan`, `SemanticPlanError`, and `parse_semantic_plan` with strict schema, finite-coordinate, full device coverage, case-insensitive ref resolution, and logical slot-collision validation.
- **D2 P4 Semantic Compiler, Auto-Spacing Collision Stepping & Hard-Gate Fallback (`src/cktir_flow/layer_b/p4_semantic.py`, `layer_b/p4_placement.py`, `layer_b/__init__.py`, `config.py`)**: Added `place_from_semantic_plan` mapping `(col, tier, flip_x)` onto the `GRID_UNIT=20` lattice with deterministic pitch-stepping on overlap, Layer D hard-gate verification + widened-pitch retry, and zero-regression fallback to standard P4 (or structured `SemanticPlanError` under strict mode).
- **D3 CLI & Compiler API Integration (`src/cktir_flow/cli.py`, `compiler.py`, `__init__.py`)**: Added `--plan <JSON>` and `--strict-plan` flags to `cktir-flow render`, `semantic_plan` / `strict_semantic_plan` kwargs on `FlowSchematicCompiler.compile` / `compile_with_snapshot`, and automatic `module.hints["semantic_plan"]` discovery.
- **D4 LLM Prompt Contract & Regression Suite (`docs/semantic-layout-plan-prompt.md`, `docs/v022-semantic-layout-plan-and-hybrid-compiler-plan.md`, `tests/test_v022_semantic_plan.py`)**: Added copy-pasteable LLM System Prompt + 1-turn self-correction contract and full unit/CLI/determinism tests (15T OTA wire length `-20.1%`, Layout Score `89.7 -> 91.3`, 0 hard-gate errors).

## [0.21.3] - 2026-12-16

### Added
- **C1 Port-Badge Module Split & Post-Wrap MILP Alignment (`src/cktir_flow/layer_b/p6_ports.py`, `p6_closure.py`, `p4_placement.py`, `FlowConfig.enable_post_wrap_milp`)**: Extracted P6 port-badge placement and local direct wire emission into `p6_ports.py` (reducing `p6_closure.py` from `551` to `418` lines) and added post-wrap `solve_vertical_jog_milp` re-alignment after `compact_wide_grid_placement` / orientation swaps.
- **C2 Motif Signal-Flow & Connectivity Ordering (`src/cktir_flow/layer_c/motif_order.py`, `layer_c/grid_placer.py`)**: Deterministically orders multi-stage analog motif groups (`diff_pair`, `current_mirror`, `cascode`) by `(col_map stage, input-port adjacency, shared local signal nets)` with index-preserving tie-breaks and tighter stride for 3+ differential stages.
- **C3 Pure CMOS Combinational Gate-Column Placer (`src/cktir_flow/layer_b/p4_cmos_comb.py`, `p4_placement.py`, `FlowConfig.enable_cmos_combinational_placer`)**: Detects pure combinational CMOS gate networks (`>= 12` MOSFETs, zero diode-connected bias devices, `>= 75%` complementary gate sharing, `< 2` latches) and places complementary PMOS-over-NMOS gate-aligned columns with signal-flow ordering and min-cut multi-band wrapping, cutting wire length by **-30% to -38%** on 26T–35T held-out combinational cells.
- **C4 Multi-Band Inter-Band Cut Minimization (`src/cktir_flow/layer_c/corridor_expand.py:refine_inter_band_assignment`)**: Adds deterministic 1-move / 1-swap cross-band cluster refinement minimizing `HPWL_proxy + 120 * inter_band_cut_nets` while preserving band balance and zero-overlap invariants.
- **v0.21 Architecture Plan & Test Suite (`docs/v021-motif-order-cmos-comb-and-interband-plan.md`, `tests/test_v021_motif_order_and_cmos_comb.py`)**: Full coverage for C1–C4 invariants, opt-out toggles, analog non-interference, and determinism.

## [0.20.3] - 2026-12-16

### Fixed
- **Dummy-Dock SVS Pills & Local Port Badge Collisions (`src/cktir_flow/layer_b/p4_dummy_dock.py`, `p6_closure.py`)**: Shorted `D == S` dummy-dock loops now emit the stub pill required by `audit_svg_connectivity` with dynamic pitch, and `local_left`/`local_right` port badges check padded bbox collisions before placement, restoring 37/37 Hard Gate pass rate on `cktir bench --suite all --compiler flow`.

### Changed
- **Host Floor Raised to `cktir>=4.1.0` (API v2 only)**: Dropped API v1 (`3.8.x`) support after the pinned host-3.8.0 wheel job failed design validation in `export_eda_source_v3`; removed the host-3.8.0 CI matrix entry and updated the unsupported-host resolver check, README policy, and contract tests together.
- **Tier-3 Compile-Time Gate Headroom (`tests/test_benchmarks_tier2_tier3.py`)**: Raised the per-benchmark compile ceiling from 2.0s to 3.0s; `sar12/preamplifier` compiles in ~2.2-2.4s on shared runners, so the 2.0s gate flaked on runner speed.

## [0.20.2] - 2026-12-16

### Added
- **B1 Topology-Driven General Flow Backbone (`src/cktir_flow/layer_c/general_flow.py`, `FlowConfig.enable_general_flow_backbone`)**: Passes `col_map` and `QuotientBox` (`s3.quotient_boxes`) from `layer_b/p4_placement.py:run_p4_placement` through `GridSlotPlacementSolver.solve` into `layer_c/grid_cost.py:place_shunts_banks_and_remaining`, replacing dictionary-order row dumps on non-motif circuits with deterministic `FlowColumnSlot` QuotientBox grouping, coaxial vertical DC conduction stacks, recency-weighted connectivity ordering, and balanced 2D single-tier wrapping.
- **B2 Constrained 2D Discrete Slot Refinement (`src/cktir_flow/layer_c/slot_actions.py`, `layer_c/lbfgs_refine.py`)**: Upgrades `refine_slots_zero_regression` from V3-only flips to **V1** (`apply_v1_floating_row_shifts`), **V2** (`apply_v2_column_series_swaps`), and **V3** (`apply_v3_polarity_flips`) with crossing-aware HPWL scoring, `DiscreteActionStats` telemetry, `locked_refs` motif/box protection, and 4-terminal-safe `rerender_shifted_symbol`.
- **B3 Multi-Objective HiGHS MILP Upgrade (`src/cktir_flow/layer_c/milp_align.py`, `FlowConfig.milp_max_step_k`, `FlowConfig.milp_unlock_isolated_mosfets`)**: Adds selective MOSFET unlocking (locking motif & multi-fanout common-gate bias-bus MOSFETs while unlocking isolated switches/buffers), expanded `[-4, +4]` (`±80px`) grid shift window, 0-bend alignment preservation, `w_tee` 3-pin trunk centering (`tees_centered`), same-column vertical ordering constraints, and VDD-rail-safe shift clamping.
- **v0.20 Regression Suite (`tests/test_v020_general_flow_and_milp.py`)**: Covers B1 QuotientBox/coaxial stack grouping, permutation determinism, opt-out toggle, B2 V1/V2/V3 slot actions & 4-pin rerendering, and B3 selective MOSFET unlocking & multi-grid jog elimination.

## [0.19.3] - 2026-12-16

### Added
- **PR-2 Post-Wrap Pin-Facing Orientation & Intra-Band Swap Refinement (`src/cktir_flow/layer_c/pin_orientation.py`, `FlowConfig.optimize_pin_orientation`)**: Adds deterministic `optimize_device_orientations` (horizontal `flip_x` toward connected non-rail pin centroids) and `refine_band_x_order` (intra-band adjacent swaps minimizing HPWL + horizontal span overlap) while strictly locking motif/symmetry devices and preserving zero-overlap invariants.
- **PR-3 Direct-Shot 0/1-Bend Routing Polish & Low-Fanout Stub Restraint (`src/cktir_flow/layer_c/route_polish.py`)**: Adds `try_direct_or_l_route` (independent 0-bend and 1-bend L-elbow evaluation for 2-pin nets without diagonal false-rejection, plus 3-pin collinear spine routing) and `should_promote_signal_stub` (restraining short low-fanout nets from turning into floating stub pills), wired into `layer_c/ortho_router.py` and `layer_b/p6_svg_emit.py`.
- **PR-4 Offline Hyperparameter Auto-Tuner & Deterministic Multi-Candidate Selection (`scripts/tune_layout_hyperparams.py`, `src/cktir_flow/layer_b/candidate_select.py`, `FlowConfig.candidate_search_k`, CLI `--candidates`)**: Adds stdlib coordinate-descent tuning on the 70% calibration split (`crossing_penalty_weight`, `signal_stub_span_threshold`, `local_rail_span_threshold`) and optional compile-time multi-candidate selection (`candidate_search_k=1..4`, default `1` = zero-overhead single pass) ranked by a 50/50 blend of internal Layer D and golden-calibrated scores.
- **v0.19 Test Suite (`tests/test_v019_golden_driven_optimization.py`)**: Covers PR-1 telemetry/dashboard fixes, PR-2 orientation/swap determinism & lock invariance, PR-3 direct/L-route & stub restraint, and PR-4 multi-candidate determinism/monotonicity, CLI `--candidates`, and offline tuner smoke tests.

### Fixed
- **PR-1 Calibration Telemetry & Dashboard Observability (`scripts/publish_calibration_loop.py`)**: Fixed `bt_weights` extraction to read `cal_json.get("weights", {})` (restoring all 10 fitted Bradley-Terry weights in `metrics_history.jsonl`), decoupled `top_k=max(5, render_top_k)` from `--render-top-k 0`, and added a `"Top Held-Out Wire-Length Offenders"` table to `dashboard.md`.

## [0.18.3] - 2026-12-16

### Added
- **PR-2 Continuous Calibration Loop Publisher (`scripts/publish_calibration_loop.py`)**: Runs both `calibration` (`70%`) and `heldout` (`30%`) golden corpus splits, appends structured trend records to `metrics_history.jsonl`, emits `dashboard.md` + `trigger_status.json` (`corpus_growth`, `inversion_alert`, `regression_alert`), and optionally renders Top-K side-by-side PNG visual diffs.
- **PR-3 Bidirectional GitHub Actions Loop**: Added `.github/workflows/golden-calibration-loop.yml` (triggered on `release: [published]` & `workflow_dispatch`, shallow-cloning `why250/cktir-golden-schematics`, writing `dashboard.md` to `$GITHUB_STEP_SUMMARY`, uploading PNG diffs strictly as ephemeral Artifacts, and flagging held-out regressions) paired with upgraded weekly sync & calibration automation in `why250/cktir-golden-schematics`.
- **v0.18 Test Suite (`tests/test_v018_continuous_calibration_loop.py`)**: End-to-end coverage for relative manifest resolution, transformed classless SVG geometry extraction, trend ledger/alert triggers, workflow contracts, and multi-band analog compaction.

### Changed
- **PR-1 Portable Manifest Paths & Classless Golden SVG Metric Accuracy (`scripts/calibrate_scorer.py`, `src/cktir_flow/layer_d/golden_metrics.py`)**: Resolves relative `svg_path`/`netlist_path` against `manifest_path.parent` (`164/165` compile rate from any CWD); propagates 2D SVG affine `transform`s, computes exact X-sweep rectangle-union `area_utilization` (`150/165` = `90.9%` in `[0.15, 0.65]`), deduplicates `conductor-ink` paths when `data-net-id` polylines are present, and excludes symbol subtrees from wire departure counts.
- **PR-4 Closed-Loop Multi-Band Layout Compaction (`src/cktir_flow/layer_c/corridor_expand.py`, `src/cktir_flow/layer_b/p4_placement.py`, `src/cktir_flow/layer_d/golden_calibration.py`)**: Enables connectivity-ordered multi-band row wrapping (`N >= 10, AR > 1.85`), tighter intra-band spacing, stale `box_internal_svg` invalidation on wrap, and a zero-overlap guard, cutting 49-circuit Held-Out `aspect_ratio` delta by **-93.7%** (`+3.02 -> +0.19`), `wire_len_per_net` delta by **-36.4%** (`+749.7 -> +476.7`), and lifting Held-Out pairwise accuracy to **91.8%** with **16.3%** inversion rate while maintaining **39/39** internal benchmark passes.

## [0.17.3] - 2026-12-15

### Added
- **Classless Golden SVG Parity & Real-Gallery Pipeline Hardening (`v0.17.0`)**: Extended `src/cktir_flow/layer_d/golden_metrics.py` with `<polyline>` / `<polygon>` orthogonal segment parsing, leaf-`<g>` symbol bounding-box inference (`[400, 40_000]` px²), and orthogonal crossing counting so classless external Golden SVGs report true non-zero `area_utilization`, `wire_bends_per_net`, `wire_len_per_net`, and `wire_crossings_per_net`; hardened `scripts/golden_corpus_ingest.py` (nested `rights["contributions"][*]["license"]`, `circuits/<id>/schematic.svg` + `source.sp` / `netlists/saved.sp`, `--fetch-missing`) and `scripts/calibrate_scorer.py` (crash-resilient per-circuit `try/except` with `failed_compile` reporting).
- **Aspect-Ratio & Wire-Length Compaction (`v0.17.1`)**: Tightened medium/large analog horizontal pitches in `src/cktir_flow/layer_c/grid_placer.py`, added ceiling-snapped dead-space compaction (`ar > 2.2`, `has_box_wires` guard) in `src/cktir_flow/layer_c/corridor_expand.py` and `src/cktir_flow/layer_b/p4_placement.py`, and placed untyped SPICE `inout` output ports (`OUT`, `VOUT`, `VO*`, `Q`, `QB`, `Y`) on the right schematic edge via `is_output_port_name` in `layer_b/p6_svg_emit.py` and `layer_b/p6_closure.py`.
- **Bias-Pill Deduplication, Dummy Dock Relief & Digital-Bus Crossing Elimination (`v0.17.2`)**: Added `deduplicate_adjacent_stub_pills` (`48px` radius) and `select_crossing_stub_candidates` in `layer_b/p6_svg_emit.py` (shrinking `p6_closure.py` to `541` lines), increased Dummy Dock horizontal pitch `+20px` (`104 -> 124px`) with bottom-wire clearance and active-pill deduplication in `layer_b/p4_dummy_dock.py` (`opamp_cascode`: `0` duplicate pills, `xing=9 <= 10`, `0` text overlaps), added local broadcast control/reference stubs in `layer_b/p4_arrays.py` (`sar_logic_8b`: `143 -> 0` crossings, `score=93.3`), and added river-routing lane ordering in `layer_c/bus_corridor.py` (`sar_adc_top`: `168 -> 60` crossings, `score=92.8`), cutting total 39-benchmark crossings by **45.2%** (`661 -> 362`) and text overlaps to `2` (`0` clips).
- **True-Metric Bradley-Terry Recalibration & v0.17 Regression Suite (`v0.17.3`)**: Updated `DEFAULT_CALIBRATION_WEIGHTS` in `layer_d/golden_calibration.py` within `±20%` of `v0.16.3` priors, added `max_rel_delta: float | None = 0.30` cap to `fit_bradley_terry_weights`, and added `tests/test_v017_classless_and_compaction.py`.

## [0.16.3] - 2026-12-15

### Added
- **Rights-Filtered Golden Corpus Ingestion & Unified Geometry Feature Extractor (`v0.16.0`)**: Added `src/cktir_flow/layer_d/golden_metrics.py` (`LayoutFeatureVector`, `extract_layout_features`) parsing standard SVG geometric primitives identically across Golden (`G`) and Flow (`F`) schematics, added external CLI `scripts/golden_corpus_ingest.py` enforcing strict `CC0-1.0` / whitelisted open-license verification with deterministic SHA-256 70/30 `calibration`/`heldout` manifest splitting, and guarded `export_eda_source_v3` behind `if design.ok:` in `tests/test_benchmarks_tier4_external.py`.
- **Pairwise Ranking Calibration & Side-by-Side Visual-Diff Engine (`v0.16.1`)**: Added `src/cktir_flow/layer_d/golden_calibration.py` (`CorpusPriors`, `extract_corpus_priors`, `score_feature_vector`, `evaluate_calibration_pairs`, pure-stdlib Bradley-Terry / logistic sensitivity `fit_bradley_terry_weights`, optional `cairosvg` + `Pillow` `render_visual_diff_png`, and `write_calibration_reports`) plus external CLI `scripts/calibrate_scorer.py`.
- **Golden-Derived Structural Priors -> Placement, Routing & Textbook Label Upgrades (`v0.16.2`)**: Added `FlowConfig.signal_stub_span_threshold: float = 520.0` (`0.0` disables) with exact post-pass global-crossing bias/control net local stub promotion in `layer_c/ortho_router.py` and `layer_b/p6_closure.py`, in-place horizontal dead-space compression in `layer_c/corridor_expand.py`, tighter dummy dock packing in `layer_b/p4_dummy_dock.py`, header title/meta collision prevention in `layer_b/p7_annotate.py`, restored `(×M)` suffixes on compact folded dummy labels in `layer_b/p4_parallel_fold.py`, and suppressed `?/?` and redundant `m=1` placeholders in `layer_a/primitives.py` (`27 -> 0` `?/?` across 39 benchmarks, text overlaps `7 -> 2`, `opamp_cascode` crossings `28 -> 11`).
- **Layer D Weight Recalibration & 30% Held-Out Generalization Gate (`v0.16.3`)**: Projected calibrated crossing-sensitivity and piecewise intentional-stub weights into `layer_d/scorer.py` and `layer_d/golden_calibration.py`, raising `opamp_cascode` to `89.1` (`util=0.23`, `xing=11`, `0` overlaps, `0` `?/?`), Tier 3 avg to `87.15` (`preamplifier=83.1`), and Core 23 avg/min to `92.75 / 86.5`; added `tests/test_v016_golden_calibration.py`.

## [0.15.3] - 2026-12-15

### Added
- **Visual Honesty Audit & Text-Aware ViewBox (`v0.15.0`)**: Added `src/cktir_flow/layer_d/visual_audit.py` (`audit_wire_wire_crossings`, `audit_svg_text_clipping`, `audit_svg_text_overlaps`, `audit_terminal_departures`), integrated `<text>` viewBox clipping into `audit_svg_viewbox_clipping`, extended `compute_full_extrema_viewbox` and post-fold label reflow + viewBox expansion, and added a calibrated soft wire-crossing penalty in `layer_d/scorer.py`. Eliminated all text viewBox clipping (`2 -> 0`) and reduced SVG text overlaps across 39 benchmarks by `74%` (`27 -> 7`, `0` on `opamp_cascode`).
- **Dummy-Device Isolation Dock (`v0.15.1`)**: Added `src/cktir_flow/layer_b/p4_dummy_dock.py` and `FlowConfig.isolate_dummy_devices: bool = True`. Deterministically isolates layout-matching `D == S` shorted dummy MOS devices (excluding diode-connected `G == D` loads and rail-tied MOS decoupling caps) into a labeled bottom **"Dummy Devices"** dock with SVS-verified local named stub pills and rail flags (`0` opens / `0` shorts, full `isolate_dummy_devices=False` opt-out preserved).
- **Crossing-Aware Orthogonal Trunk Router & Local Rail Flag Promotion (`v0.15.2`)**: Added `FlowConfig.crossing_penalty_weight: float = 12.0` and `FlowConfig.local_rail_span_threshold: float = 420.0`. Upgraded `layer_c/ortho_router.py`, `layer_c/astar.py`, and `layer_c/router.py` with crossing-aware trunk Y selection, lowest-crossing 1-bend L-elbow selection, and bend-bounded crossing-aware A* routing; upgraded `layer_b/p6_svg_emit.py:render_vdd_safe_power_rails` to promote isolated wide-span rail taps to local power flags.
- **Compact Textbook Labels, Density Tuning & Env-Gated Tier 4 Stress Suite (`v0.15.3`)**: Added `FlowConfig.label_style: str = "compact"` (`"compact"` | `"verbose"`) and CLI `--label-style`, shortening verbose dummy/folded prefixes in display text while preserving exact `data-ref` / `data-folded-refs` attributes; tuned `layer_c/corridor_expand.py` & `layer_c/grid_cost.py` compaction and raised `scorer.py` graduated soft utilization floor to `0.26`; added `tests/test_v015_visual_fidelity.py` and env-gated `tests/test_benchmarks_tier4_external.py`.

## [0.14.3] - 2026-12-15

### Added
- **Stratified Benchmark Expansion (`v0.14.0`)**: Added 12 self-contained Tier 2 multi-domain RF/BJT/Behavioral/Mixed-Signal benchmarks (`tests/fixtures/benchmarks_tier2/`) covering `ind`, `tcoil`, `npn`, `diode`, `isrc`, `vcvs`, `vccs`, `switch` (14+ total gated device kinds with Core 23), plus 4 Tier 3 PDK/PEX scale benchmarks (`ota_cmfb_tb`, `inverter_pex`, `opamp_cascode`, `preamplifier`) in `tests/test_benchmarks_tier2_tier3.py`.
- **4-Terminal Behavioral & Switch Symbol Support (`v0.14.0`)**: Added `draw_four_terminal` (`CP`, `CN`, `P`, `N`) in `layer_a/symbols_rf.py` and dispatched 4-pin `vcvs`/`vccs`/`ccvs`/`cccs`/`vswitch`/`switch` devices in `layer_a/primitives.py` for zero missing visible pins.
- **Parallel Multi-Finger Schematic Folding (`v0.14.1`)**: Added `layer_b/p4_parallel_fold.py`, `FlowConfig.fold_parallel_fingers: bool = True`, and `parallel_fold_min_count: int = 2`. Renders a single leader symbol with `(×M)` badge and `data-folded-refs="..."`, expands `compiled.pin_coords` for zero-open/zero-short connectivity audits against the original un-folded netlist, preserves raw netlist in RNL 0.4, and populates `instanceGroups` in `eda-source-v3`.
- **Medium-Scale Adaptive Multi-Band Compaction & Routing (`v0.14.2`)**: Added `layer_c/corridor_expand.py` (`compact_wide_grid_placement` for `N >= 16`, `AR > 4.0`), fixed `p4_placement.py` `single_dut_tb` testbench misclassification for multi-port active circuits, widened `p6_closure.py` single-page analog closure (`<= 45` devices) and multi-pass rip-up/reroute, and added PDK passive/BJT `SUB` pins to `_IMPLICIT_BULK_PINS` in `layer_d/scorer.py`.
- **CLI Batch Single-Cell Export & Cross-Repo Smoke (`v0.14.3`)**: Added `--module <NAME>` (target specific cell for `--eda-source`) and `--eda-source-dir <DIR>` (batch-export every module in `design.modules` to `<DIR>/<cellName>.eda.json`, strictly `maxItems: 1` per file) to `cktir-flow render`, plus env-gated `ANALOG_CANVAS_REPO` smoke validation.

## [0.13.2] - 2026-12-15
- **Zero-Error Draft-2020-12 `analog-canvas-eda-source-v3` Compliance (`src/cktir_flow/export/eda_source_v3.py`)**: Aligned `export_eda_source_v3` to pass Draft-2020-12 JSON Schema validation with 0 errors across all benchmarks: enforced single-cell `circuits` (`minItems: 1, maxItems: 1`, exporting `design.root` by default with optional `module_name=...` for subcircuit export), renamed `instances[*].pins` to `nodes` and added required `sourceParameters`/`sourceLengthUnit`/`sourceReviewedBinding`, normalized `deviceClass` to the 7-value enum (`mos` + `kind: nmos|pmos`, `voltage-source`, `current-source`, etc.), mapped `sourceTransform.mirror` to `none`/`horizontal`/`vertical`/`both`, normalized `ports[*].sourceDirection` to the 5-value enum, and emitted full `sourceGeometry` (`coordinateSystem`, `bounds`, `portOccurrences`, `internalNetMarkers`, `junctions`, `routes`, `contacts`, `unrouted`, `omittedDrawing`) in y-down source coordinates.
- **RNL 0.4 Local Supply/Ground Symbol Bindings (`src/cktir_flow/export/rnl.py`)**: Updated `_emit_rnl04_cell` to emit standard RNL 0.4 local `$SUPPLY` / `$GROUND` symbol bindings (`%sN = $SUPPLY @ATTACH #ref:pin::net => @PLACE(x, y); #ref:pin::net @WIRE {#ref:pin %sN:p};` and `$GROUND` equivalent) with collision-free grid coordinates.

## [0.13.1] - 2026-12-15
- **Strict `analog-canvas-eda-source-v3` Schema Compliance (`src/cktir_flow/export/eda_source_v3.py`, `src/cktir_flow/export/canvas_json.py`)**: Extracted clean-room Apache-2.0 `export_eda_source_v3` into `eda_source_v3.py` (re-exported from `canvas_json.py` and `export/__init__.py`), emitting strict top-level `{"schema", "circuits"}`, all 8 required circuit keys (`cellName`, `sourceDocumentId`, `nets`, `ports`, `instances`, `instanceGroups`, `sourceGeometry`, `extractionDiagnostics`), `sourceTransform.mirror` (`none`/`x`/`y`), structured `pins` arrays with `netId`/`sourcePoint`, and verified `netId` referential integrity.
- **Strict RNL 0.4 Grammar Alignment (`src/cktir_flow/export/rnl.py`)**: Updated `export_snapshot_rnl` (`dialect="rnl04"`, `grid_scale=GRID_UNIT`) to emit quoted `@ORIENT("...")`, logical grid coordinates (`round(px / grid_scale)` with deterministic collision resolution), SPICE positional pin indices (`#M1:1`/`#M1:2`/`#M1:3`), and `$SUPPLY_NET_SET` / `$SUPPLY` / `$GROUND` rail attachments while maintaining 23/23 SVS round-trip equivalence and `dialect="legacy"`.
- **`bus_corridor.py` Headroom Refactor (`src/cktir_flow/layer_c/bus_corridor.py`, `src/cktir_flow/layer_c/port_bundles.py`)**: Extracted `route_port_bundles` into `port_bundles.py` (re-exported from `bus_corridor.py` for zero caller churn), reducing `bus_corridor.py` from 593 to 406 raw lines and max file size repo-wide to 552 raw lines (`<= 555`).

## [0.13.0] - 2026-12-15
- **Standard RNL 0.4 & `analog-canvas-eda-source-v3` Interop (`src/cktir_flow/export/rnl.py`, `src/cktir_flow/export/canvas_json.py`, `src/cktir_flow/cli.py`)**: Aligned `export_snapshot_rnl` (`dialect="rnl04"` default, `"legacy"` opt-in) to standard RNL 0.4 block syntax (`* @RNL(type="header") { @USE-PACKAGE(name="rnl-std-all", version="0.4"); @VERSION("0.4") }`, `#ref @PLACE(gx, gy) => @ORIENT(...)`, `&net @WIRE { ... }`) verified with 23/23 SVS round-trips; added clean-room Apache-2.0 `export_eda_source_v3` (`"schema": "analog-canvas-eda-source-v3"`) and CLI `--rnl` / `--eda-source` flags.

## [0.12.0] - 2026-12-15
- **Read-Only Hierarchical Offline HTML Viewer & `viewer.py` Alignment (`src/cktir_flow/export/static_html.py`, `src/cktir_flow/viewer.py`, `src/cktir_flow/cli.py`, `demo/sar_adc_top.html`)**: Extended `build_static_html` with deduplicated `submodules` for click-to-drill-down hierarchy and breadcrumb navigation, whole-net `data-net` click highlighting, light/dark canvas toggle, and client-side SVG download (0 CDN, 0 editor state); added `--recursive` to `cktir-flow render`; aligned `viewer.py` with cursor-anchored wheel zoom, drag-pan, and net highlight; regenerated `demo/sar_adc_top.html` recursively.

## [0.11.2] - 2026-12-15
- **Semantic Wire Attributes, `CrossingStyle.BRIDGE` & 600-Line Headroom Refactor (`src/cktir_flow/layer_b/p6_closure.py`, `src/cktir_flow/layer_b/p6_svg_emit.py`, `src/cktir_flow/layer_c/grid_placer.py`, `src/cktir_flow/layer_c/grid_cost.py`)**: Emitted `data-net` and `data-net-class` (`power`/`ground`/`clock`/`bus`/`signal`) on every routed wire `<path>`, wired `CrossingStyle.BRIDGE` M/L micro-bridge hops (default remains `PLAIN`), and split `p6_closure.py` / `grid_placer.py` so every file in `src/cktir_flow/` stays `<= 600` raw lines.

## [0.11.1] - 2026-12-15
- **Analog/RF Vector Symbols & Palette Regression (`src/cktir_flow/layer_a/primitives.py`, `src/cktir_flow/layer_a/symbols_rf.py`, `src/cktir_flow/layer_a/palette.py`, `tests/test_symbol_palette.py`)**: Completed horizontal vector glyphs for `ind`, `diode`, `vsrc`, and `isrc`, added `symbols_rf.py` (`draw_bjt`, `draw_tcoil`) and `palette.py` (`render_symbol_palette`), and added integer-lattice pin/bbox and end-to-end BJT/T-Coil connectivity regression tests.

## [0.11.0] - 2026-12-15
- **CSS Theme Skins & Publication-Grade `--no-header` Mode (`src/cktir_flow/layer_a/theme.py`, `src/cktir_flow/config.py`, `src/cktir_flow/layer_b/p7_annotate.py`, `src/cktir_flow/layer_d/defects.py`, `src/cktir_flow/cli.py`)**: Added `SchematicTheme` with 4 built-in skins (`classic`, `paper`, `dark`, `xschem`), `FlowConfig.theme` & `FlowConfig.minimal_frame`, CLI `--theme` / `--no-header` flags, and theme-aware power-rail defect audits.

## [0.10.2] - 2026-12-15
- **SKY130 SerDes 5G Live GitHub Pages Demo Upgrade (`M3`, `demo/cross_eda_migration.html`, `demo/index.html`, `tests/test_static_html_export.py`)**: Upgraded the 4th zero-CDN showcase card from `FIVE_T_OTA` to flagship **`SERDES_TCOIL_CTLE_TOP`** (`14 devs · K/S/Hierarchy · <0.1 dB`), embedding interactive Top (`90.3`) / `CTLE_STAGE` (`92.2`) Flow schematics, live `ngspice` CTLE + T-Coil AC peaking Bode parity (`+3.74 dB @ 1.97 GHz`, `max |ΔGain| = 0.000 dB`), and the 16/16 4×4 SerDes migration scoreboard (`cktir-eda v0.4.0`).

## [0.10.1] - 2026-12-15
- **Live GitHub Pages Cross-EDA Demo Upgrade (`demo/cross_eda_migration.html`, `demo/index.html`, `tests/test_static_html_export.py`)**: Added a 4th zero-CDN showcase card (`Cross-EDA Migration: Xschem ↔ KiCad ↔ LTspice`) combining the compiled `FIVE_T_OTA` schematic, overlaid live `ngspice` DC OP & AC Bode parity SVG, verified 4×4 bidirectional compatibility matrix (`16/16` SVS), and 1-click CLI copy bar.

## [0.10.0] - 2026-12-14
- **Complete Geometry Handoff (`src/cktir_flow/compiler.py`, `tests/test_compile_geometry.py`)**: Upgraded `FlowSchematicCompiler.compile_geometry` to return typed `ModuleGeometryPlan` / `PlacedSymbolPlan` (`geometry_plan_version=1`) covering both leaf devices (`snap.placed_devs`) and hierarchical instances (`snap.placed_insts`), serializing per-net orthogonal wire segments (including stub segments) from `PassSnapshot.wire_segments`, and reading `grid_step` from `FlowConfig.grid_unit`. Verified flat OTA (`5/5` devices, 6 wire nets), hierarchical `SAR_ADC_8B_TOP` (`7/7` instances, 38 wire nets, 123 segments), and mixed device+instance modules with deterministic output.
- **Version-Compat & Current-Pair Wheel CI (`.github/workflows/ci.yml`)**: Fixed the unsupported-host (`<3.8.0`) check to derive the current `cktir-flow` version from `pyproject.toml` and assert that pip fails specifically due to `cktir>=3.8.0`. Added a pinned current-pair wheel job (`cktir@5.3.0` + `cktir-eda@0.3.0` + `cktir-flow`) with `pip check`, entry-point verification, hierarchical `SAR_ADC_8B_TOP` `compile_geometry` probe (`7/7` placements), and zero-skip bridge tests.
- **Host Compatibility Policy & Drift Guard (`README.md`, `tests/test_packaging_hygiene.py`)**: Documented the `cktir>=3.8.0` floor, API v1+v2 support, intentional upper-bound policy paired with runtime `API_VERSION` gating, and floor-bump trigger; added a packaging hygiene test preventing `pyproject.toml` and `README.md` from drifting.

## [0.9.1] - 2026-12-14
- **EDA Geometry Handoff (`compile_geometry`)**: Added lightweight `compile_geometry` handoff on `FlowSchematicCompiler` so external EDA backends (`cktir-eda`) can reuse deterministic Flow placement and routing.
- **Hierarchical Static HTML Fix (`src/cktir_flow/export/static_html.py`)**: Fixed `AttributeError` on hierarchical modules (`SAR_ADC_8B_TOP`) by reading `Instance.pin_bindings` with regression coverage in `tests/test_static_html_export.py`.
- **Live Interactive GitHub Pages Demo (`demo/`, `.github/workflows/pages.yml`)**: Published zero-CDN interactive schematics (`STRONGARM_COMP`, `RRIO_OPAMP`, `SAR_ADC_8B_TOP`) at `https://why250.github.io/cktir-flow/`.

## [0.9.0] - 2026-12-13
- **Standalone `cktir-flow` CLI (`src/cktir_flow/cli.py`, `pyproject.toml`)**: Added `[project.scripts] cktir-flow = "cktir_flow.cli:main"` with `cktir-flow render <input> [-o out.svg] [--html out.html] [--subckt NAME] [--pdk ...] [--solver flow|milp|fast] [--dc-op FILE] [--instance PATH] [--strict] [--json]`, auto-detecting `.sp`/`.spice`/`.cir`/`.net`/`.cdl` SPICE netlists (delegating to `cktir.import_spice:import_spice_file`) as well as `.ckt.json`/`.ckt.jsonc`/`.ckt.yaml` files.
- **Offline Single-File HTML Exporter (`src/cktir_flow/export/static_html.py`)**: Added `build_static_html(module, page, *, title=None, source_label=None)` emitting a 100% offline, zero-CDN, zero-`fetch` interactive HTML viewer with inline SVG, pan/zoom/Reset controls, layout score & hard-gate badges, and client-side device/net highlight search.
- **Contract & Release Gate (`tests/test_cli_standalone.py`, `tests/test_static_html_export.py`, `tests/test_plugin_contract.py`, `.github/workflows/publish.yml`)**: Added standalone CLI and HTML exporter regression tests, allowlisted public `cktir.import_spice:import_spice_file` in the AST boundary test, and added a `cktir-flow render` SPICE-to-SVG/HTML smoke check to the wheel publish workflow.

## [0.8.2] - 2026-12-13
- **Release Pipeline Wheel Smoke Test (`.github/workflows/publish.yml`)**: Added an isolated clean-venv wheel installation check (`pip check`, all 5 registered entry points `flow`, `flow-rnl`, `flow-canvas`, `sa`, `milp`, and `cktir info | grep -q flow`) prior to PyPI Trusted Publishing.
- **Docs & Packaging Hygiene (`README.md`, `CHANGELOG.md`, `tests/test_packaging_hygiene.py`)**: Synchronized `README.md` to reflect completed `v0.8.1` API v1/v2 compatibility and `pip install "cktir[schematic]"` / `pip install cktir-flow` installation, added `CHANGELOG.md`, and added packaging/link hygiene tests.

## [0.8.1] - 2026-12-13
- **API v2 Test Migration (`tests/`)**: Migrated test imports from removed `cktir` core internals to `cktir.schematic.api` and replaced builtin compiler comparison with deterministic `flow` regression assertions (`68 passed, 0 skipped`).
- **Paired Host CI Matrix (`.github/workflows/ci.yml`)**: Added pinned API v1 (`cktir==3.8.0`) and API v2 (`cktir==4.1.0`) wheel jobs alongside host `main` verification.

## [0.8.0] - 2026-12-13
- **Self-Contained Renderer & Web Viewer (`src/cktir_flow/render/`, `src/cktir_flow/viewer/`)**: Adopted SVG symbol/rendering primitives, interactive Web Workbench (`build_viewer_html`, `serve_web_viewer`), and `sa`/`milp` placement solver entry points (`cktir.placement_solvers`) to decouple from `cktir` core.
- **Modular Layer B & Guardrails**: Split monolithic `p4_placement` into focused strategy modules with an enforced `<= 600` LOC per-file guardrail and AST import boundary (`cktir.schematic.api` only).

## [0.7.0] - 2026-12-12
- **SAR12 Top-Level Routing & Instance DC Overlays**: Improved multi-instance top-level placement/routing for `SAR_ADC_12bit` (`0` opens/shorts/floating ports) and added hierarchical instance-scoped DC operating-point overlay filtering (`--instance`).

## [0.5.0] - 2026-12-11
- **Geometry Bridge Exporters (`flow-rnl`, `flow-canvas`)**: Added `cktir.backends` entry points exporting `RNL 0.4` (`@PLACE`/`@WIRE`) and clean-room Portable Canvas JSON (`export_design_canvas_json`, `export_snapshot_canvas_json`, `export_snapshot_rnl`) for out-of-process interoperability with `analog-canvas`.
