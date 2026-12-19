# cktir-flow v0.30 Improvement Plan: Semantic Plan Contract Integrity, Override Fidelity, Partial Anchors & Baseline Export

**Target Repository:** `why250/cktir-flow`
**Baseline Commit:** `main@4169e4c` (`91` modules under `src/cktir_flow/`, `25,073` raw LOC, `0 > 560` LOC)
**Pinned Host Baseline:** `why250/cktir@2694afefdfd2` (`cktir==5.4.1`, `API_VERSION == 2`; **zero changes required in `why250/cktir`**)
**PR Classification:** `Milestone`
**Target Milestone:** `v0.30.0`

## 1. Problem Statement & Motivation

`cktir-flow` is positioned as a deterministic **Analog Schematic Layout Engine** where an LLM or VLM supplies high-level circuit intent (and optional geometric/routing overrides) via `plan.json` while the compiler guarantees integer-grid legalization, orthogonal routing, Layer D SVS equivalence, and multi-EDA export (`ModuleGeometryPlan`).

A code audit of `main@4169e4c` reveals five concrete contract gaps where `plan.json` currently throttles or silently drops LLM output:

| # | Gap | Exact Code Evidence (`file:symbol`) | Impact on LLM / VLM Output |
| :--- | :--- | :--- | :--- |
| 1 | `align_x` is parsed and validated but never enforced during placement or post-MILP refinement | `layer_b/semantic_plan.py:_parse_v2_extensions` (parsed); `layer_b/p4_semantic.py:place_from_semantic_plan` & `layer_b/p4_placement.py:run_p4_placement` (unreferenced) | LLM-declared coaxial cascode stacks can drift off-axis after placement/MILP |
| 2 | `net_hints.corridors` is parsed and serialized but never wired to the router | `layer_b/semantic_plan.py:_parse_v2_extensions` (parsed); `layer_b/p6_closure.py:run_p6_closure` (unreferenced) | Perimeter corridor preferences (`top`/`bottom`/`left`/`right`) are silently ignored |
| 3 | No negative stub control (`must_route_nets`) and no explicit lock protecting Level 2 overrides from post-P4 auto-refiners | `layer_b/p4_semantic.py:place_from_semantic_plan` L265–289; `layer_b/p4_placement.py:run_p4_placement` L136–175; `layer_b/p6_closure.py:run_p6_closure` | Post-placement MILP and auto-orient passes can overwrite explicit `grid_xy`/`grid_dx`/`horizontal` overrides; critical feedback nets cannot opt out of auto-stubbing |
| 4 | Strict all-or-nothing placement requirement rejects partial anchor plans | `layer_b/semantic_plan.py:parse_semantic_plan` L457–465 (`missing_refs`) | On larger circuits, LLMs must invent `(col, tier)` slots for every peripheral/bias device instead of pinning key stages and letting the compiler complete the rest |
| 5 | No compiler-to-plan baseline export (`--export-plan`) and Level 2/3 override fields are absent from the generated prompt contract | `cli.py:_cmd_render`; `data/semantic_rules.json` & `layer_b/rulebook.py:render_prompt_markdown` | Forces cold-start full-plan generation instead of fast compiler-first baseline + minimal LLM/VLM delta overrides |

## 2. Execution Matrix

| Phase | Scope | Dependencies | Parallelizable | Est. `+LOC` | Risk | CI Impact |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **P1** | Wire `align_x`, `net_hints.corridors`, `net_hints.must_route_nets`, and add `lock` / Level 2 override protection | Baseline `4169e4c` | Yes (with P2/P3) | `~180` | Low | `< 0.5s` |
| **P2** | Opt-in Partial Plan support (`"partial": true`) via `layer_b/plan_complete.py` (deterministic baseline completion around LLM anchors) | P1 | No | `~140` | Medium | `< 0.6s` |
| **P3** | Compiler baseline `plan.json` export (`layer_b/plan_export.py` + `cktir-flow render --export-plan <PATH>`) | P1 | Yes (with P2) | `~155` | Low | `< 0.5s` |
| **P4** | Sync `semantic-layout-plan-v3` progressive-override prompt contract in `data/semantic_rules.json`, `rulebook.py`, and `docs/semantic-layout-plan-prompt.md` + comprehensive unit/integration tests | P1–P3 | No | `~260` | Low | `< 1.0s` |

## 3. Explicit Interface, Schema & CLI Contracts

### 3.1 Schema Extensions (`semantic-layout-plan-v2` / `v3`, 100% Backward Compatible)
- Top-level optional field:
  - `partial: bool = False` — when `true`, `placements` may contain a non-empty anchor subset (`>= 1` valid refs); omitted elements are completed deterministically around the anchors. When `false` (default), strict `missing_refs` validation is preserved unchanged.
- Per-placement optional field:
  - `lock: bool = False` — explicitly locks a placement's coordinates and orientation against MILP and post-P4 auto-orient/align passes. Any slot with `grid_xy`, non-zero `grid_dx`/`grid_dy`, or `lock=True` is treated as override-locked (`SemanticDeviceSlot.is_override_locked()`).
- `net_hints` optional fields:
  - `corridors: [{"net": str, "side": "top" | "bottom" | "left" | "right"}]` — softly biases A* routing along the requested perimeter corridor (`<= 0.35` step-cost discount; obstacles/keepouts remain hard invariants).
  - `must_route_nets: [str, ...]` — prevents automatic long-span stubbing for listed nets; conflicts with `stub_nets` raise `SemanticPlanError("conflicting_net_hint", ...)`.

### 3.2 Python & CLI Contracts
- `cktir_flow.layer_b.plan_overrides.enforce_plan_align_x(placed_devs, placed_insts, align_groups, module, *, grid_unit=GRID_UNIT) -> int`
- `cktir_flow.layer_b.plan_complete.complete_partial_semantic_plan(module, plan, baseline_devs, baseline_insts, *, col_pitch, row_pitch, grid_unit=GRID_UNIT) -> SemanticLayoutPlan`
- `cktir_flow.layer_b.plan_export.export_semantic_plan(module, snapshot, *, schema=SEMANTIC_PLAN_V3_SCHEMA, circuit_role="") -> dict[str, Any]`
- `cktir_flow.layer_c.corridor_guide.build_corridor_side_bonus(side, all_bboxes, net_pts, *, grid_unit=GRID_UNIT) -> dict[tuple[int, int], float]`
- CLI flag on `cktir-flow render`:
  - `--export-plan <PATH>`: writes the compiled schematic's round-trippable `semantic-layout-plan-v3` JSON sidecar.

## 4. Non-Goals & Compatibility Guardrails

- **No raw LLM SVG ingestion:** All schematics continue compiling through Layers A–D with 100% SVS verification and `ModuleGeometryPlan` fidelity.
- **100% backward compatibility:** Existing `v1`, `v2`, and `v3` plans without `partial`, `lock`, or `must_route_nets` behave identically (and `partial=False` preserves strict `missing_refs` rejection).
- **Zero new core runtime dependencies:** `src/cktir_flow/` remains strictly stdlib + existing core dependencies (`cktir>=4.1.0`, `numpy`, `scipy`, `highspy`).
- **Strict LOC & Anti-Patch hygiene:** Every `src/cktir_flow/**/*.py` remains `<= 560` raw LOC (`600` hard cap), with zero circuit-name hardcoding.

## 5. Risk & Mitigation

| Phase | Primary Failure Mode | Mitigation |
| :--- | :--- | :--- |
| **P1** | Enforcing `align_x` shifts a device into an adjacent symbol's bounding box | Snapshot-and-revert per `align_x` group whenever `count_overlaps(...) > 0` |
| **P1** | `corridors` attractor pulls a wire into a congested obstacle or causes a short | Strictly soft A* cost discount (`<= 0.35` on `1.0` step cost); keepouts and foreign-wire clearance remain hard constraints |
| **P2** | Partial-plan completion collides with anchor `(col, tier)` slots or distorts aspect ratio | Compute relative `(col, tier)` mapping from deterministic baseline placement and nudge colliding non-anchor slots deterministically before legalizing |
| **P3** | Exported `plan.json` fails strict round-trip validation on edge-case modules | Filter `stub_nets` through `_is_eligible_stub_net`, normalize slot coordinates, and enforce strict round-trip tests in CI |

## 6. Verification Commands & Acceptance Dashboard

```bash
# 1. Lint, prompt contract sync, and packaging/LOC hygiene
ruff check src tests scripts
python3 scripts/build_semantic_prompt.py --check
pytest -q tests/test_packaging_hygiene.py

# 2. Semantic plan v1/v2/v3 & v0.30 contract integrity suite
pytest -q tests/test_v022_semantic_plan.py tests/test_v026_rulebook_and_plan_v2.py tests/test_v027_progressive_override.py tests/test_v030_semantic_plan_bandwidth.py

# 3. Full unit test suite
pytest -n 2 -q -rs
```

| Metric | Baseline (`4169e4c`) | Target (`v0.30.0`) |
| :--- | :--- | :--- |
| `ruff check src tests scripts` | `0` errors | `0` errors |
| `build_semantic_prompt.py --check` | Pass (`v1`/`v2`) | Pass (`v1`/`v2`/`v3`) |
| `src/cktir_flow/**/*.py > 560 LOC` | `0` | `0` (`<= 560` raw LOC/file) |
| Silently ignored `plan.json` fields (`align_x`, `corridors`) | `2` | `0` |
| Opt-in Partial Plan (`partial: true`) & `--export-plan` round-trip | Not supported | Verified 100% SVS & `0` overlaps |
