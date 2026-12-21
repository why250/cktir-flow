# cktir-flow Codebase Audit, Deduplication & Refactoring Plan

- **Target Repository & Baseline:** `why250/cktir-flow` (`main@8c1960a`, `v0.28.0`)
- **Host Compatibility Baseline:** `why250/cktir` (`cktir>=4.1.0`, `API_VERSION == 2`; pin the exact `why250/cktir@<SHA>` in each Milestone PR per `AGENTS.md`)
- **Status:** `Implemented (PR-0..PR-5 merged in #116..#121; post-refactor src/ at ~27.1k LOC after new scene/catalog/semantics_bridge modules; optional test-folder rename deferred)`
- **PR Classification (this doc):** `Docs` (does not modify `pyproject.toml`, `src/cktir_flow/data/*.json`, `docs/semantic-layout-plan-prompt.md`, or `.github/workflows/**`)
- **Scope:** Full repository (`src/cktir_flow/`, `scripts/`, `tests/`, `docs/`, `demo/`)

---

## 1. Code-Grounded Baseline (`main@8c1960a`)

`cktir-flow` has a strong four-layer foundation: Layer A (discrete lattice and geometric box IR), Layer B (monotonic `PassSnapshot` pipeline and progressive `v1`–`v3` semantic layout plans), Layer C (MILP alignment and negotiated orthogonal routing), and Layer D (zero-trust SVS connectivity and 8-dimensional defect scoring). However, rapid feature iteration under the `<= 560` soft / `600` hard raw-LOC module cap has accumulated **write-only/disconnected algorithm layers**, **mechanical file splits with circular runtime imports**, **widespread helper duplication**, and **heavy runtime and test redundancy**.

| Directory / Subsystem | Tracked Files | Raw LOC | Current State & Bloat Characteristics |
| :--- | ---: | ---: | :--- |
| `src/cktir_flow/` (top-level) | 6 | 1,332 | `cli.py` compiles the root module 3x on multi-format export; `config.py` has 7 unread fields |
| `src/cktir_flow/layer_a/` | 12 | 2,597 | Dual symbol dispatchers (`symbols.py` vs `primitives.py`), dual box IRs, `SymbolRender` lacks pose metadata |
| `src/cktir_flow/layer_b/` | 36 | 9,764 | **Hotspot #1:** 12 `p4_*` files; 1-WL / SPQR / P5 computed with 0 downstream readers; 600-LOC mechanical splits |
| `src/cktir_flow/layer_c/` | 35 | 10,013 | **Hotspot #2:** 3 orthogonal A\*/rip-up routers, 2 Left-Edge allocators, discarded L-BFGS-B pass, 4 segment-clearance engines |
| `src/cktir_flow/layer_d/` | 11 | 3,316 | **Hotspot #3:** No shared parsed SVG DOM; 13–15 full SVG parses per score call; 6 wire extractors; 5 text bbox estimators |
| `src/cktir_flow/export/` | 5 | 1,305 | 3 independent coordinate normalizers and re-compilation wrappers; inconsistent device/pin tables |
| `src/cktir_flow/data/` | 1 | 434 | Contract-bearing `semantic_rules.json` (synced with `docs/semantic-layout-plan-prompt.md`) |
| `scripts/` | 14 | 4,939 | Uncapped monoliths (`build_pages_showcase.py` 1,285 LOC; `golden_diff_critic.py` 762 LOC); 3 REST clients; 5 netlist loaders |
| `tests/` (`.py`) | 62 | 10,600 | 22 version/PR-named files; 0 session/module compiled fixtures; 23-benchmark suite compiled 5+ times |
| `tests/fixtures/` (`.json`) | 14 | 462 | Tier-2 and unseen synthetic `.ckt.json` fixtures |
| `docs/` | 33 | 3,947 | 31 historical milestone plans mixed with 1 living contract doc (`docs/semantic-layout-plan-prompt.md`) |
| `demo/` | 7 | 3,247 | ~773 KB of pre-rendered static HTML disconnected from `.github/workflows/pages.yml` |
| `.github/` | 5 | 572 | CI, pages, publish, calibration loop workflows, and PR template |
| Root files (`LICENSE`, `pyproject.toml`, `README.md`, `CHANGELOG.md`, `AGENTS.md`, `.gitignore`) | 6 | — | Total tracked repository: **247 files** (`~52,528` non-root tracked raw LOC; `src/cktir_flow/**/*.py` = **28,327** raw LOC) |

```mermaid
flowchart TD
    subgraph MainPath["Active Main Compilation Path"]
        CLI["cli.py / compiler.py"] --> P13["Layer B: P1..P3 Topology & Folding"]
        P13 --> P4["Layer B: P4 8-Way Placement + MILP"]
        P4 --> P6["Layer B/C: P6 ortho_router + astar"]
        P6 --> P7["Layer B/D: P7 Double _build_svg + scorer"]
    end

    subgraph Disconnected["Write-Only / Production-Unreachable (~2,500+ LOC)"]
        W1["compiler.build_layer_a_boxes() -> discarded"]
        W2["lbfgs_refine: scipy L-BFGS-B -> _ = discarded"]
        W3["wl_symmetry (1-WL) -> merge=False, orbits unread"]
        W4["spqr_decomp (3-pole SPQR) -> components unread"]
        W5["p5_shunts (P5 stage) -> outputs unread"]
        W6["pathfinder.py + router.py state-A* + channel_tracks Left-Edge (test-only)"]
    end

    subgraph Duplication["High-Frequency Cross-Module Duplication"]
        D1["SymbolRender lacks pose -> 7 orient + 10+ center inferrers (+23px drift)"]
        D2["Layer D lacks shared DOM -> 13-15 SVG parses / 6 wire / 5 text extractors"]
        D3["Layer C 4 clearance engines / 8 bboxes_overlap / 15+ net-pin loops"]
    end

    CLI -.->|"wasted work"| W1
    P13 -.->|"wasted work"| W3
    P13 -.->|"wasted work"| W4
    P4 -.->|"wasted work"| W2
    P6 -.->|"no-op stage"| W5
```

---

## 2. Root-Cause Redundancy Audit (Exact Code Evidence)

### 2.1 Write-Only & Production-Unreachable Algorithms (`~2,500+` raw LOC + `scipy` dependency)

1. **Discarded `scipy` L-BFGS-B Continuous Prior (Sole `scipy` Dependency)**
   - `src/cktir_flow/layer_c/lbfgs_refine.py:124-125` runs up to 60 iterations of `scipy.optimize.minimize(..., method="L-BFGS-B")` on every general-flow module with `<= 32` devices and immediately discards the result:
     `_ = compute_lbfgs_continuous_prior(module, cur_devs, all_rails, locked_refs=locked_active)`.
   - Line `156` also executes `_ = snap_to_grid(0.0, cfg.grid_unit)` solely to silence unused-import warnings.
   - `lbfgs_refine.py:9` is the **only `scipy` import in the entire repository**. `scipy>=1.11` in `pyproject.toml:29` currently contributes **zero** layout effect while violating the minimal runtime dependency guardrail in `AGENTS.md`.
2. **Five Write-Only / No-Op Main-Pipeline Stages**
   - **Dual Box IRs discarded:** `src/cktir_flow/compiler.py:168` calls `self.build_layer_a_boxes(module)` (`GeometricBox`) and discards the return dict. `src/cktir_flow/layer_b/p2_symmetry.py:29` then builds a second IR (`SchematicBox` via `layer_a/boxes.py`) and passes `boxes` into `GridSlotPlacementSolver.solve` (`layer_c/grid_placer.py:33`) and `solvers.py:61,142`, where `boxes` is **never read**.
   - **P5 is a no-op stage:** `src/cktir_flow/layer_b/p5_shunts.py:9-49` computes `PassSnapshot.shunt_attachments` and `PassSnapshot.substrate_ties` (`snapshot.py:110-111`), both of which have **zero readers in `src/`** (real shunt alignment occurs in `p4_orient.py` and `grid_cost.py`).
   - **1-WL symmetry refinement is unread:** `src/cktir_flow/layer_b/p2_symmetry.py:25-72` ignores `FlowConfig.enable_wl_symmetry` (`config.py:64`), unconditionally runs `wl_symmetry.py:run_bipartite_1wl_refinement` with default `merge_wl_pairs=False` (never enabled by callers), drops `wl_res.symmetry_pairs`, and stores `snap.wl_mirror_orbits` (`snapshot.py:88`), which has **zero readers in `src/`**.
   - **3-pole SPQR decomposition is unread:** `src/cktir_flow/layer_b/p3_boxing.py:140-151` ignores `FlowConfig.enable_spqr_decomp` (`config.py:65`), unconditionally runs `spqr_decomp.py:run_3pole_spqr_decomposition`, and stores `snap.spqr_components` (`snapshot.py:93`), which has **zero readers in `src/`** (`layer_c/bridge_place.py:55` instead imports `layer_d/semantic_audit.py:find_passive_bridge_chains`).
   - **Signal islands BFS is unread:** `src/cktir_flow/layer_b/p1_topology.py:134-176` computes `signal_islands`, which has **zero readers in `src/`**.
3. **Parallel Unwired / Superseded Routers & Track Allocators (Test-Only)**
   - **Three orthogonal A\* / rip-up stacks in `layer_c/`:**
     1. Active production stack: `ortho_router.py:48-299` + `astar.py:27-368` + `p6_closure_ops.py:11-67`.
     2. Unwired PathFinder stack: `layer_c/pathfinder.py` (339 LOC) + `layer_c/congestion_feedback.py:260-337` (`run_congestion_tension_loop`, 78 LOC) — **0 production callers**.
     3. Superseded state-A\* stack: `layer_c/router.py:12-275` (`route_point_to_point_state_astar`, `negotiate_ripup_reroute`, 264 LOC) — **0 production callers**. Only `try_direct_orthogonal_route` (`router.py:357`) is called in production (`p6_closure.py:310`), immediately before `ortho_router.py:118` repeats 0/1-bend L-routing via `route_polish.py:try_direct_or_l_route`.
   - **Two Left-Edge track allocators:** `layer_c/left_edge.py:53-157` (used by `bus_corridor.py`) vs `layer_c/channel_tracks.py:18-188` (`assign_channel_tracks`, `build_channel_preferred_cells`, 170 LOC, **0 production callers**).
   - **Unread config & snapshot fields:**
     - 7 unread `FlowConfig` fields (`src/cktir_flow/config.py:64,65,69,73,75,80,81`): `enable_wl_symmetry`, `enable_spqr_decomp`, `enable_pathfinder_routing`, `enable_trunk_bus_routing`, `tension_loop_max_rounds`, `w_rail`, `w_center`.
     - 9 unread `PassSnapshot` fields (`src/cktir_flow/layer_b/snapshot.py:72,74,81,88,93,110,111,129,131`): `stage`, `history`, `signal_islands`, `wl_mirror_orbits`, `spqr_components`, `shunt_attachments`, `substrate_ties`, `annotations_svg`, `score_report`.
   - **Orphaned leaf functions (0 callers anywhere):** `layer_a/primitives.py:211-246` (`draw_bjt` — even `primitives.py:401` imports `symbols_rf.draw_bjt`), `layer_b/p4_digital.py:17-34` (`build_cross_coupled_x_svg`), `layer_b/p6_svg_emit.py:325-358` (`deduplicate_adjacent_stub_pills`), `layer_c/left_edge.py:160-173` (`intervals_from_net_pins`), `layer_a/symbols_rf.py:207-289` (`draw_four_terminal`, `draw_mutual_badge` — unreferenced outside `primitives.py` check), `layer_c/stubs.py:284-305` (`is_high_fanout_gate_bus`, test-only).
   - **Unreachable solver fallback:** `SimulatedAnnealingPlacementSolver` (`solvers.py:20-129`) is excluded from `SUPPORTED_SOLVERS` (`compiler.py:18`), and its fallback in `HighsMilpPlacementSolver.solve` (`solvers.py:162-165`) is unreachable via `FlowSchematicCompiler` because `compiler.py:164-165` raises `RuntimeError` first when `highspy` is missing.

### 2.2 Missing Shared Domain IRs & Helper Duplication

- **`SymbolRender` lacks anchor & pose `(cx, cy, flip_x, horizontal, swap_pn)` (`layer_a/primitives.py:11-16`):**
  - Orientation inference is duplicated **7 times** (`p4_orient.py:31`, `slot_actions.py:29`, `corridor_expand.py:18`, `visibility_compact.py:13`, `congestion_feedback.py:104`, `plan_overrides.py:275`, `solvers.py:102` / `compiler.py:241`).
  - Center extraction is duplicated **10+ times** (`slot_actions.py`, `milp_align.py`, `joint_milp_2d.py`, `affine_kinematics.py`, `sugiyama_sweep.py`, `vpsc_legalize.py`, `p6_tension.py`, `plan_overrides.py`, `corridor_expand.py`, `congestion_feedback.py`, `pin_orientation.py`, `visibility_compact.py`). Because vertical 2-terminal symbols use an asymmetric X bbox `(cx - 22, cy - 36, cx + 68, cy + 36)` (`primitives.py:208`), `0.5 * (bbox[0] + bbox[2]) == cx + 23.0`, shifting re-rendered vertical passives **+23 px right**.
- **Fragmented geometry & netlist utilities:**
  - **4 orthogonal segment-clearance / collinear / T-tap engines** with divergent tolerances: `ortho_geom.py:17-158` (`inset=10.0, tol=3.0`), `router.py:278-354` (`inset=4.0, tol=1.5`), `bus_corridor.py:28-89` (`inset=4.0, tol=1.6`), `trunk_bus.py:17-69` (plus verbatim `_segs_clear` / `_normalize_other_pins` copies in `route_polish.py:17-39` and `spine_polish.py:15-37`).
  - **8 `bboxes_overlap` copies**, **6 grid-snap helpers**, **5 inline Union-Finds**, **5 collinear polyline compressors**.
  - **15+ net-to-pin coordinate loops**, **6+ HPWL calculators**, **4 common-gate bias-row groupers**, **4 global-net (`deg >= 4`) cluster ordering loops**, and **2 verbatim conducting-terminal helpers** (`grid_cost.py:21-45` vs `general_flow.py:30-54`).
  - **Dual symbol dispatchers & 4 disjoint device/pin metadata tables:** `layer_a/symbols.py:23-70` (`render_device_box`) vs `layer_a/primitives.py:387-448` (`render_device_symbol`, divergent subtitles and missing 4-terminal/`mutual` support in `box.py`/`symbols.py`), plus `export/canvas_json.py:16-34`, `export/eda_source_v3.py:15-25`, `export/rnl.py:16-35` (e.g., T-coil `"TAP"` vs `layer_a`'s `"CT"`), and `layer_d/scorer.py:36-44`.
  - **Repeated dummy SVG probing for subcircuit size:** `p4_semantic.py`, `p4_arrays.py`, `p4_hierarchical.py` (probes twice per instance), `p4_testbench.py`, and `grid_cost.py` call `draw_subckt_block(0.0, 0.0, ...)` instead of `layer_a/subckt_symbol.py:compute_subckt_geometry`.

### 2.3 Mechanical `560 / 600` LOC Splitting & Circular Imports

| Split Cluster (Raw LOC) | Combined | Coupling & Boundary Defect |
| :--- | ---: | :--- |
| `layer_b/semantic_plan.py` (532) + `semantic_plan_io.py` (62) + `plan_overrides.py` (343) + `plan_flows.py` (110) | 1,047 | Mid-file re-import; 9 parsers inject `err_cls: type[Exception]`; `semantic_plan_io.py:36-61` forgot v2/v3 fields (`density`, `rails`, `signal_paths`, `feedback_nets`); `plan_overrides.py` mixes JSON parsing with placement shifting |
| `layer_b/p6_closure.py` (467) + `p6_closure_ops.py` (67) | 534 | Single extracted function taking **14 kwargs**, local closures, and untyped 7-tuples; duplicates `_max_bias_stubs` |
| `layer_b/p4_orient.py` (446) + `p4_orient_passives.py` (143) | 589 | EOF `# noqa: E402, F401` re-export; incomplete `__all__`; duplicated `_PASSIVE_KINDS` |
| `layer_c/ortho_router.py` (323) + `ortho_geom.py` (259) + `stubs.py` (305) + `astar.py` (370) | 1,257 | Triangle runtime circular imports (`ortho_router` <-> `stubs` and `ortho_router` <-> `astar`) passing 18 `_`-prefixed symbols |
| `layer_c/route_polish.py` (380) + `spine_polish.py` (218) | 598 | Mid-file re-export; verbatim copy-paste of `_segs_clear` and `_normalize_other_pins` |
| `layer_c/router.py` (426) + `router_detour.py` (133) | 559 | Circular EOF import forced only because `router.py:12-275` holds dead state-A\* code |
| `layer_c/bus_corridor.py` (420) + `port_bundles.py` (206) | 626 | Circular EOF import back into `bus_corridor` private helpers |
| `layer_c/grid_placer.py` (436) + `grid_cost.py` (372) | 808 | Explicit headroom split (`grid_cost.py:1`) containing zero cost functions; mutates solver state via injected `commit_dev` closure |
| `layer_b/p4_digital.py` (513) + `p4_cmos_comb.py` (343) | 856 | Parallel module duplicating gate-column pairing, global-net cluster ordering, and band folding |
| `layer_b/candidates.py` (55) vs `candidate_select.py` (67) | 122 | Two incompatible multi-candidate rankers at separate layers |
| `layer_b/p4_parallel_fold.py` (479) + `p4_dummy_dock.py` (367) + `p4_tap_dock.py` (335) | 1,181 | Misnamed `p4_*` (actually pre-P1 netlist reduction + post-P7 SVG regex surgery); duplicate identical 6-regex `viewBox`/header rewrite blocks |

### 2.4 Layer D 13–15× SVG Re-Parsing, P7 Double Build & Double-Counted Penalties

- `layer_d/scorer.py:evaluate_compiled_schematic` (`L352-L443`) lacks a shared parsed DOM and re-parses `compiled.svg` **13–15 times** independently via `ET.fromstring` and regex scans (including double parses inside `visual_audit.py:audit_svg_text_clipping` and `routing_aesthetics.py:audit_routing_aesthetics`). `golden_metrics.py:extract_layout_features` re-parses 5 times.
- `layer_b/p7_annotate.py:317-333` runs `_build_svg` (including `ET.fromstring`-based `reflow_collided_device_labels` and `expand_viewbox_for_texts`) **twice** solely to update the header score string (even when `minimal_frame=True`).
- **6 divergent SVG wire extractors** (`defects.py`, `scorer.py`, `micro_geometry_audit.py` [misses multi-line `<path>`], `routing_aesthetics.py` [hardcoded hex rail filter], `visual_audit.py`, `golden_metrics.py`) and **5 divergent text bbox estimators** (width multipliers `0.55`, `0.56`, `0.58`, `0.62`, and fixed `3.8`).
- **Double-counted penalties:** vertical stack misalignment (`scorer.py:222` + `micro_geometry_audit.py:209` summed into `DefectVector.align`); PMOS/NMOS polarity inversion (`scorer.py:279` + `semantic_audit.py:101` summed into `DefectVector.power`); wire-wire crossings computed twice and `max()`'d in `golden_metrics.py:350`.

### 2.5 CLI Triple Compilation & Three Inline HTML/CSS/JS Viewers

- `src/cktir_flow/cli.py:207-270`: running `cktir-flow render dut.ckt.json -o out.svg --rnl out.rnl.sp --eda-source out.eda.json` compiles the root module **3 separate times** because `export_snapshot_rnl` and `export_eda_source_v3` instantiate fresh `FlowSchematicCompiler` objects — and **silently drop `--plan` / `--plan-dir`**, causing exported RNL/EDA coordinates to diverge from the rendered SVG.
- Three separate inline pan/zoom/highlight HTML templates exist in `viewer.py:13-233`, `export/static_html.py:38-362`, and `scripts/build_pages_showcase.py:811-1193`.

### 2.6 Peripheral Bloat (`scripts/`, `tests/`, `docs/`, `demo/`)

- **`scripts/` (14 files, 4,939 raw LOC):** `build_pages_showcase.py` (1,285 LOC, including 346 LOC of dead hardcoded held-out plans at `L269-L614` and duplicate writes to `index.html` and `golden_vs_flow.html` at `L1264-L1267`); `golden_diff_critic.py` (762 LOC); 3 duplicated Gemini/OpenAI `urllib` REST clients + verbatim `extract_json_object`; 5 netlist loaders; 4 golden `manifest.json` loops; 3 `git rev-parse` helpers; 7 `sys.path` / `spec_from_file_location` cross-script import hacks.
- **`tests/` (62 `.py` files, 10,600 raw LOC):** 22 version/PR-named files (`test_v015_*` .. `test_v031_*`, `test_pr4_*`, `test_pr5_*`, `test_cycle4_*`, `test_cycle5_*`); **0 session/module-scoped compiled fixtures**; the 23-benchmark suite is re-compiled **5+ times** across `test_benchmarks_23.py`, `test_layer_d_scoring.py`, `test_export_canvas_json.py` (2x per benchmark plus a subsumed 6-circuit 3x subset loop), and `test_export_rnl.py` (plus a subsumed 6-circuit subset loop); `sar_adc_top` is compiled in **15 sites** across 9 files; `test_benchmarks_tier2_tier3.py` compiles Tier-2/3 circuits and immediately re-compiles them via `export_eda_source_v3`.
- **`docs/` (33 files, 3,947 raw LOC):** 31 historical milestone plans sit flat next to 1 living contract doc (`docs/semantic-layout-plan-prompt.md`), with 0 living reference docs for CLI, exporters, or Layer A–D APIs.
- **`demo/` (7 files, 3,247 raw LOC / ~773 KB):** disconnected from `.github/workflows/pages.yml` (which does not pass `--copy-demo-dir demo`); `demo/index.html:126` contains an unreplaced `__CKTIR_FLOW_VERSION__` placeholder.

---

## 3. Inventory of 8 Latent Bugs & Guardrail Compliance Risks

| # | Severity | Exact Location | Defect Description | Target PR |
| :-: | :--- | :--- | :--- | :---: |
| 1 | **Compliance** | `scripts/build_pages_showcase.py:269-614`, `scripts/publish_calibration_loop.py:121-136`, `README.md:144` | Violates `AGENTS.md` blind-set isolation: hardcoded held-out plans/IDs in script (referenced by `tests/test_v023_*` & `test_v024_*`), individual held-out rows printed in calibration dashboard, and single held-out result cited in `README.md`. *(Do not copy IDs into PRs or docs.)* | **PR-0** |
| 2 | **Geometry** | `layer_a/primitives.py:208` + 12 Layer B/C re-render sites + `solvers.py:102-105` | Vertical 2-terminal symbols have asymmetric X bbox `(cx - 22, cx + 68)`; re-rendering from `0.5 * (bbox[0] + bbox[2])` drifts `+23 px` right, and `solvers.py` (`w > h`) misclassifies vertical 2-terminal devices as horizontal. | **PR-2** |
| 3 | **Geometry** | `layer_c/congestion_feedback.py:104-106` | `_infer_flip_x` checks non-existent SVG strings (`'data-flip-x="1"'` / `'scale(-1'`), silently resetting `flip_x=False` and `swap_pn=False` during congestion column widening. | **PR-2** |
| 4 | **Topology** | `layer_b/p1_topology.py:124`, `layer_b/p2_symmetry.py:35` | Checks motif kind `"cross_coupled"` instead of canonical `"cross_coupled_pair"`; cross-coupled latch motifs bypass P1 feedback-cut protection and P2 `symmetry_pairs`. | **PR-2** |
| 5 | **Hierarchy** | `layer_c/pin_orientation.py:37` | Reads `getattr(inst, "connections", None)` instead of `inst.pin_bindings`; mixed modules ignore all submodule pins during orientation and band-X refinement. | **PR-0** |
| 6 | **Serialization** | `layer_b/semantic_plan_io.py:36-61` | Mechanical split missed v2/v3 fields; passing a `SemanticLayoutPlan` object silently drops `density`, `rails`, `signal_paths`, and `net_hints.feedback_nets`. | **PR-0** |
| 7 | **Crash / UI** | `scripts/visual_diff_check.py:59-65`, `src/cktir_flow/viewer.py:154-181` | `visual_diff_check.py` passes removed kwargs `left_label`/`right_label` to `render_visual_diff_png` (`TypeError`); `viewer.py` toggles `.net-hl`/`.net-dim` classes absent from `<style>`. | **PR-0** |
| 8 | **Determinism** | `src/cktir_flow/solvers.py:202` | `HighsMilpPlacementSolver` caps search by wall-clock `time_limit` rather than deterministic `mip_max_nodes = MILP_NODE_LIMIT`. | **PR-0** |

---

## 4. Detailed Phased Execution Plan (`PR-0` through `PR-5`)

Execute in order across small, reviewable PRs. Every PR must stay within `<= 560` soft / `600` hard raw LOC for all `src/cktir_flow/**/*.py`, follow English-only repo conventions, and pass its required verification gates before merging.

### Execution & Dependency Matrix

| PR ID | Classification | Scope | Depends On | Est. Net Delta LOC (`src/`) | Drawing Behavior Change? | Required Gates |
| :--- | :---: | :--- | :---: | :---: | :---: | :--- |
| **PR-0** | `Patch` | Blind-set isolation compliance, non-visual bug fixes (#1, #5, #6, #7, #8), single-compile CLI export with `--plan` preservation | `main@8c1960a` | `~+20 / -40` (+scripts) | No (except bug #5 on mixed modules — verify) | L1 + targeted regression tests |
| **PR-1** | `Milestone` | Remove discarded `scipy` L-BFGS-B pass & `scipy` dep; prune dead/superseded routers, allocators, leaf functions, and unread `FlowConfig`/`PassSnapshot` fields; wire-or-retire `wl_symmetry` & `spqr_decomp` | PR-0 | **`~-1,400 to -1,900`** | No (verify bit-identical SVG on 23 benchmarks) | L1 + L2/L3 + `pyproject.toml` wheel test |
| **PR-2** | `Milestone` | Upgrade `SymbolRender` with pose metadata; fix bugs #2, #3, #4; introduce `device_catalog.py` & unify `symbols.py` + `primitives.py` | PR-1 | `~-350` | **Yes** (bug fixes) | L1 + L2/L3 + L4 blind + paired visual sign-off |
| **PR-3** | `Milestone` | Extract `netlist_query.py` & unified `layer_c/ortho_geom.py`; eliminate circular imports; merge mechanically split files (`p6_closure_ops`, `p4_orient_passives`, `spine_polish`, `router_detour`, `candidates`, `p4_cmos_comb` helpers, dock SVG header helper) | PR-2 | **`~-900 to -1,200`** | No (refactor; verify identical or improved metrics) | L1 + L2/L3 + L4 aggregate check |
| **PR-4** | `Milestone` | Introduce single-parse `ParsedSchematicScene` in `layer_d`; eliminate P7 double `_build_svg`; unify wire/text extractors; deduplicate `align`/`power`/`crossings` scoring | PR-3 | **`~-450`** | Minor (header reflow / scoring calibration) | L1 + L2/L3 + **L4 2×2 matrix (A/B/C/D)** + visual sign-off |
| **PR-5** | `Patch` / `Docs` | Consolidate `scripts/_common/`, share viewer JS core, add session-scoped `tests/` compiled fixtures & drop subsumed loops, archive `docs/plans/archive/`, remove orphaned `demo/*.html` | PR-1 (can overlap PR-3/4) | `~0` (`scripts`/`tests` **`~-2,500`**) | No | L1 + Pages build dry-run + packaging hygiene |

### Per-PR Work Breakdown & Key Decisions

- **`PR-0` — Compliance & Zero-Risk Defect Fixes:**
  1. Remove `CURATED_HELDOUT` / `CURATED_SEMANTIC_PLANS` from `scripts/build_pages_showcase.py:269-614` and update `tests/test_v023_sidecar_llm_and_hierarchy.py` & `tests/test_v024_semantic_contract_and_audit.py` to use synthetic/calibration fixtures; make `scripts/publish_calibration_loop.py:121-136` held-out output aggregate-only; remove the single held-out result line from `README.md:144`.
  2. Update `layer_b/semantic_plan_io.py:36-61` to serialize `density`, `rails`, `signal_paths`, and `net_hints.feedback_nets` (add round-trip test for `SemanticLayoutPlan -> parse_semantic_plan`).
  3. Fix `layer_c/pin_orientation.py:37` (`inst.pin_bindings`), `scripts/visual_diff_check.py:59-65` (align kwargs with `render_visual_diff_png`), `src/cktir_flow/viewer.py` (add `.net-hl`, `.net-dim`, `.dragging` CSS rules), and `src/cktir_flow/solvers.py:202` (switch `time_limit` to `mip_max_nodes`).
  4. Extend `export_snapshot_rnl` and `export_eda_source_v3` to accept pre-compiled `(module, PassSnapshot)` mappings so `cli.py:_cmd_render` compiles each module **once** and preserves `--plan` / `--plan-dir` across SVG, HTML, RNL, and EDA outputs.

- **`PR-1` — Dead-Code Pruning & `scipy` Removal:**
  1. Delete `compute_lbfgs_continuous_prior` (`layer_c/lbfgs_refine.py:40-125`), merge `refine_slots_zero_regression` into `layer_c/slot_actions.py`, and remove `scipy>=1.11` from `pyproject.toml` (check `affine_kinematics.py` continues cleanly with `numpy`).
  2. Remove dead/superseded code: `compiler.py:168` unused `build_layer_a_boxes` call (keep method if public API tests expect it), unused `boxes` plumbing inside `grid_placer.py`/`solvers.py`, `primitives.py:211-246` (`draw_bjt`), `p4_digital.py:17-34` (`build_cross_coupled_x_svg`), `p6_svg_emit.py:325-358` (`deduplicate_adjacent_stub_pills`), `left_edge.py:160-173` (`intervals_from_net_pins`), `router.py:12-275` (dead state-A\* + rip-up), `pathfinder.py` + `congestion_feedback.py:260-337` (`run_congestion_tension_loop`), and `channel_tracks.py:18-188` (duplicate Left-Edge allocator).
  3. **Explicit decision gate before editing `PR-1`:** For `wl_symmetry.py`, `spqr_decomp.py`, and `p5_shunts.py`, choose **one** per module — either (a) gate by `FlowConfig.enable_*` and actually consume outputs downstream (`merge_wl_pairs=True`, replace `semantic_audit.find_passive_bridge_chains` with `spqr_components`, consume `shunt_attachments` in P6), or (b) remove/archive them and drop their dead config/snapshot fields. Never leave them unconditionally executed with unread outputs.
  4. Drop remaining unread fields from `FlowConfig` (`config.py:64,65,69,73,75,80,81`) and `PassSnapshot` (`snapshot.py:72,74,81,88,93,110,111,129,131`).
  5. *Acceptance:* SVG output on all 23 core benchmarks is unchanged (`0` regressions); clean `pip install .` succeeds without `scipy`.

- **`PR-2` — `SymbolRender` Pose Contract, Bug Fixes #2–#4 & `device_catalog.py`:**
  1. Add `cx: float = 0.0`, `cy: float = 0.0`, `flip_x: bool = False`, `horizontal: bool = False`, `swap_pn: bool = False` to `SymbolRender` (`layer_a/primitives.py:11-16`) plus a single canonical helper `rerender_symbol(dev, sym, *, cx=..., cy=..., flip_x=..., horizontal=..., swap_pn=...)` to replace all 7 orientation inferrers and 10+ bbox-midpoint center inferrers.
  2. Fix `p1_topology.py:124` and `p2_symmetry.py:35` (`"cross_coupled_pair"`), `congestion_feedback.py:104-106` (read `sym.flip_x`/`sym.swap_pn`), and `solvers.py:102-105` (read `sym.horizontal`).
  3. Unify `symbols.py:render_device_box` into `primitives.py:render_device_symbol` (consistent subtitle style and 4-terminal/`mutual` support across `box.py` and rendering) and create `layer_a/device_catalog.py` as the single source of truth for active/passive kinds, conducting pins, `axis_anchor`, and export symbol/SPICE pin-order maps (`canvas_json.py`, `eda_source_v3.py`, `rnl.py`, `scorer.py`).
  4. *Acceptance:* Full L1/L2/L3/L4 blind gate + paired visual sign-off (largest improvement, worst regression, 1 seeded non-blind circuit).

- **`PR-3` — Shared Netlist/Geometry Primitives & Mechanical Split Consolidation:**
  1. Add `layer_b/netlist_query.py` (or `layer_a/geometry_utils.py`) consolidating net-to-pin coordinate indexing, HPWL, common-gate bias-row grouping, global-net cluster ordering, `bboxes_overlap`, grid snapping, and Union-Find. Replace all `draw_subckt_block(0, 0, ...)` probes with `compute_subckt_geometry`.
  2. Consolidate all 4 segment-clearance engines and polyline compression into `layer_c/ortho_geom.py` with explicit `obstacle_inset` and `wire_tol` parameters; merge `try_direct_orthogonal_route` with `route_polish.py:try_direct_or_l_route` so 2-pin nets are not tried twice.
  3. Eliminate circular imports (`ortho_router` <-> `stubs` <-> `astar`, `bus_corridor` <-> `port_bundles`, `router` <-> `router_detour`) and merge artificially split modules that now fit comfortably under `<= 560` LOC: `p6_closure` + `p6_closure_ops`, `p4_orient` + `p4_orient_passives`, `route_polish` + `spine_polish`, `candidates` + `candidate_select`, shared `p4_cmos_comb`/`p4_digital` cluster/band helpers, and `p4_parallel_fold`/`p4_dummy_dock`/`p4_tap_dock` renamed out of `p4_*` sharing one SVG `viewBox`/header update helper.

- **`PR-4` — Layer D `ParsedSchematicScene`, Single-Pass P7 & Orthogonal Scoring:**
  1. Add `layer_d/scene.py:parse_schematic_svg_once(svg) -> ParsedSchematicScene` parsing `<svg>` once (with `<tspan>` support, affine group transforms, unified text width formula, and structured `data-net`/class wire segments). Migrate `defects.py`, `visual_audit.py`, `routing_aesthetics.py`, `micro_geometry_audit.py`, `scorer.py`, and `golden_metrics.py` onto it.
  2. Refactor `layer_b/p7_annotate.py:317-333` to run `_build_svg` and label reflow **once**, then patch the header score text in place (skip when `minimal_frame=True`).
  3. Remove duplicate penalty accumulation in `DefectVector.align`, `DefectVector.power`, and `golden_metrics.py:350`.
  4. *Acceptance:* Full **2×2 L4 matrix (A/B/C/D)** comparing old/new layout vs old/new scorer per `AGENTS.md`, ensuring pairwise accuracy against the frozen calibration/held-out split does not regress.

- **`PR-5` — Tooling, Test Speed, Docs & Demo Hygiene:**
  1. Create `scripts/_common/` (netlist loader, unified Gemini/OpenAI `urllib` client + `extract_json_object`, golden `manifest.json` runner, `git_sha` helper), delete all 7 `sys.path` / `spec_from_file_location` hacks, and decompose `build_pages_showcase.py` (data config + shared viewer JS/CSS template + build CLI). Deduplicate shared pan/zoom/highlight JS across `viewer.py`, `export/static_html.py`, and showcase HTML.
  2. Add `session`-scoped compiled benchmark fixtures in `tests/conftest.py` (`compiled_benchmarks_23`, `compiled_sar_adc_top`), remove the subsumed 6-circuit subset loops in `test_export_canvas_json.py` & `test_export_rnl.py`, avoid double-compiling in `test_benchmarks_tier2_tier3.py`, and optionally reorganize the 22 version/PR-named test files into subsystem folders (`tests/layer_a/`, ..., `tests/semantic_plan/`).
  3. Archive the 31 historical milestone plans into `docs/plans/archive/` (keeping `docs/semantic-layout-plan-prompt.md` at its exact contract path), add concise living docs (`docs/architecture.md`, `docs/cli-and-exports.md`), and remove orphaned `demo/*.html` snapshots (or wire `pages.yml` to build them dynamically in CI).

---

## 5. Quantitative Completion Metrics & Definition of Done (DoD)

| Category | Metric | Baseline (`main@8c1960a`) | Target (Post `PR-5`) | Verification Method |
| :--- | :--- | :---: | :---: | :--- |
| **Core Size** | `src/cktir_flow/**/*.py` raw LOC | `28,327` | **`<= 24,500`** (`-13%` to `-18%`) | File line-count script (§6) |
| **Module Cap** | Files `> 560` soft / `> 600` hard raw LOC | `0` (`5+` near cap via splits) | **`0`** (`0` mechanical EOF `# noqa: E402` re-exports) | LOC guard + AST check (§6) |
| **Dependencies** | Core runtime dependencies (`pyproject.toml`) | `cktir`, `numpy`, `scipy`, `highspy` | **`scipy` removed** (only `cktir`, `numpy`, `highspy`) | `pyproject.toml` + clean venv install |
| **Dead Code** | Write-only / test-only algorithm LOC in `src/` | `~2,500+` | **`0`** | AST caller scan + review |
| **Dead Fields** | Unread `FlowConfig` / `PassSnapshot` fields | `7` / `9` | **`0` / `0`** | Field-usage audit script (§6) |
| **Coupling** | Circular runtime imports in `layer_b/` + `layer_c/` | `>= 5` | **`0`** | Import graph check |
| **Layer D Perf** | SVG XML/regex parses per `evaluate_compiled_schematic()` | `13–15` | **`1`** | Mocked/counted `ET.fromstring` test |
| **P7 Perf** | `_build_svg()` + label-reflow passes per `run_p7_annotate()` | `2` | **`1`** | Unit test spy on `_build_svg` |
| **CLI Perf** | Root compilations per `render -o --rnl --eda-source` | `3` (drops `--plan`) | **`1`** (`--plan` preserved) | CLI test asserting compile count == 1 |
| **Bug / Guardrail** | Latent bugs & compliance risks (§3) | `8` open | **`0` open (`8/8` fixed w/ regression tests)** | Unit tests + `test_packaging_hygiene.py` |
| **Blind-Set Hygiene** | Hardcoded held-out IDs in `src/`, `scripts/`, `tests/`, `README.md` | Present in 4+ files | **`0`** | Automated ID-scan guardrail |
| **Scripts Hygiene** | REST clients / netlist loaders / `sys.path` hacks / `build_pages_showcase.py` LOC | `3` / `5` / `7` / `1,285` | **`1` / `1` / `0` / `<= 450`** | Code inspection + script smoke tests |
| **Test Speed** | `pytest -n 2` wall-clock runtime (L1) | Measure baseline at `PR-0` | **`>= 35%` faster** | Compare `pytest -n 2 --durations=15` |
| **Docs & Demo** | Historical plans in `docs/` root / orphaned `demo/*.html` | `31` / `7` (~773 KB) | **`0`** (archived) / **`0`** (CI-built or removed) | Directory check + `pages.yml` dry-run |
| **Quality Gate** | Core benchmarks (`23/23`) + Tier 2/3 (`16/16`) + SAR12 strict | PASS | **100% PASS (0 regressions)** | L1 + L2/L3 |
| **Blind Eval (L4)** | Held-out pairwise accuracy (`n=49`, aggregate-only) | Baseline recorded before `PR-2` | **`>=` baseline (no regression)** | L4 summary-only / 2×2 matrix (`PR-4`) |

---

## 6. Copy-Pasteable Verification & Audit Gate Commands

```bash
# L1: Lint, prompt-contract sync, and unit/benchmark suite
ruff check src tests scripts
python scripts/build_semantic_prompt.py --check
pytest -n 2 -q -rs --durations=15

# L2 / L3: Host bridge & SAR12 strict audit (when _cktir_host is checked out)
CKTIR_REQUIRE_FLOW_BRIDGES=1 pytest -q -rs ./_cktir_host/tests/test_flow_bridge_integration.py
python ./_cktir_host/benchmarks/external_pdk/audit_sar12_top.py --compiler flow --strict --out /tmp/sar12_top_flow

# Deterministic LOC, dependency & dead-field audit gate
python -c "
import ast, pathlib

src_files = sorted(pathlib.Path('src/cktir_flow').rglob('*.py'))
total_loc = sum(len(p.read_text(encoding='utf-8').splitlines()) for p in src_files)
over_560 = [(str(p), len(p.read_text(encoding='utf-8').splitlines())) for p in src_files if len(p.read_text(encoding='utf-8').splitlines()) > 560]
scipy_refs = [str(p) for p in src_files if 'import scipy' in p.read_text(encoding='utf-8') or 'from scipy' in p.read_text(encoding='utf-8')]
print(f'src total raw LOC: {total_loc} ({len(src_files)} files)')
print(f'files > 560 LOC: {over_560}')
print(f'scipy importers: {scipy_refs}')

def check_unread_fields(path_str, cls_name):
    p = pathlib.Path(path_str)
    tree = ast.parse(p.read_text(encoding='utf-8'))
    other_txt = '\n'.join(f.read_text(encoding='utf-8') for f in src_files if f != p)
    unread = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == cls_name:
            for stmt in node.body:
                if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                    if other_txt.count(stmt.target.id) == 0:
                        unread.append(stmt.target.id)
    print(f'unread {cls_name} fields ({len(unread)}): {unread}')

check_unread_fields('src/cktir_flow/config.py', 'FlowConfig')
check_unread_fields('src/cktir_flow/layer_b/snapshot.py', 'PassSnapshot')
"
```

---

## 7. Quick-Start Checklist for Future Refactoring Conversations

1. Start from the lowest unmerged PR (`PR-0` -> `PR-5`) and declare its PR class (`Docs` / `Patch` / `Milestone`) before editing.
2. Pin the exact `why250/cktir@<SHA>` in every `Milestone` PR description.
3. For `PR-1`, confirm the wire-vs-retire decision for `wl_symmetry.py`, `spqr_decomp.py`, and `p5_shunts.py` before deleting or rewiring them.
4. For `PR-2` and `PR-4`, capture baseline L4 aggregate metrics **before** making edits and attach paired visual sign-off (largest improvement, worst regression / smallest gain, 1 seeded non-blind circuit with metric and seed) plus the 2×2 matrix for `PR-4`.
5. Never paste held-out circuit IDs, individual results, or images from `cktir-golden-schematics` into PRs, docs, or implementation chats.
