# cktir-flow v0.27+ Strategic Roadmap: The Analog Schematic Layout Engine & 3-Level Progressive Override

**Target Repository:** `why250/cktir-flow`
**Baseline Commit:** `main@c2609c2` (`v0.25.0` + `v0.26` plan PR #66; implementation in PR #68)
**Host Compatibility:** `cktir>=4.1.0` (`API_VERSION == 2`; **zero changes required in `why250/cktir`**)
**Target Milestones:** `v0.27.0` (Level 2 Legalizer + Completer Overrides) & `v0.28.0` (Level 3 VLM-in-the-Loop Visual Refinement)

---

## 1. Strategic Positioning (Why Not "LLM Directly Draws SVG"?)

As foundation models rapidly improve in spatial reasoning and multimodal visual critique, any narrow, rigid prompt-form interface risks becoming an information bottleneck (the *Bitter Lesson*). Yet even with much stronger future LLMs/VLMs, **direct raw SVG generation remains structurally unsuitable for real IC engineering**:

1. **Zero-Tolerance Electrical Equivalence (SVS):** A single missed bulk tie, accidental T-junction short, or 5 px disconnected pin invalidates an engineering schematic. Deterministic pin snapping, orthogonal routing, and Layer D SVS auditing remain non-negotiable.
2. **Multi-EDA Materialization:** Raw SVG is a dead picture. `cktir-flow`'s `ModuleGeometryPlan` (`PlacedSymbolPlan` + orthogonal `wire_segments` on `GRID_UNIT = 20`) compiles cleanly into KiCad, Xschem, LTspice, and RNL via `cktir-eda`.
3. **Incremental Stability & Latency:** Editing one sizing parameter or adding a compensation cap re-compiles deterministically in `< 50 ms` without redraw drift.

Therefore, `cktir-flow` adopts a clear long-term identity: **the LaTeX / browser layout engine for analog & mixed-signal schematics**—keep the control interface **upward-open** so stronger models can steer finer layout decisions without ever sacrificing deterministic grid legalization, orthogonal routing, SVS guarantees, or EDA export fidelity.

---

## 2. Three-Level Progressive Override Architecture

Instead of forcing every model into one fixed abstraction level, `cktir-flow` supports **3 progressive levels of control**—the engine carries more weight for small/fast models and yields finer control to frontier models:

| Level | Target Milestone | What the LLM / VLM Provides | Role of `cktir-flow` | Best Fit |
| :--- | :--- | :--- | :--- | :--- |
| **Level 1: Macro Semantics** | `v0.22–v0.26` (Done / PR #68) | Coordinate-free `semantic-layout-plan-v1/v2` (`col`, `tier`, `flip_x`, `groups`, `align_x`, `net_hints.stub_nets`, `port_sides`) | Full lattice compiler, MILP aligner, orthogonal router, SVS auditor | Fast batch generation, small/mid LLMs, low token cost |
| **Level 2: Optional Geometric & Routing Overrides** | `v0.27.0` | Optional escape hatches in `v2/v3` plans: per-device `grid_dx` / `grid_dy` (or `grid_xy`), critical-net `waypoints` corridors, explicit `port_anchors` | **Legalizer & Completer**: honors LLM overrides, snaps to `GRID_UNIT`, resolves overlaps minimally, auto-routes remaining nets, enforces 100% SVS | Frontier LLMs on hard RF/analog topologies where macro slots alone lose nuance |
| **Level 3: VLM-in-the-Loop Visual Self-Reflection** | `v0.28.0` | Multimodal VLM inspects rendered SVG/PNG (`50 ms` compile) and emits bounded JSON delta patches (e.g., move compensation cap, widen congested gap, stub noisy bias net) | Fast deterministic renderer + diff applier + Layer D SVS & aesthetic gatekeeper | Publication-grade schematics combining frontier visual aesthetics with 100% electrical soundness |

---

## 3. Verified Baseline & Code Anchors (`main@c2609c2`)

- **Codebase Footprint (`main@c2609c2`):** `71` Python files under `src/cktir_flow/`, `17,682` raw LOC (`0 > 560`; largest `layer_c/router.py` at `548` LOC; `v0.26` PR #68 adds `rulebook.py` & `orientation_audit.py` at `73` files, `0 > 560`).
- **Existing Foundation Ready for Progressive Override:**
  - `src/cktir_flow/layer_b/semantic_plan.py:parse_semantic_plan` — strict schema validation & structured JSON error contract (`SemanticPlanError`).
  - `src/cktir_flow/layer_b/p4_semantic.py:place_from_semantic_plan` — integer-grid snapping (`_snap_to_grid`) and deterministic pitch-stepping.
  - `src/cktir_flow/layer_b/p6_closure.py:run_p6_closure` & `layer_c/ortho_router.py` — negotiated orthogonal A* routing with `force_stubs` and bus corridors.
  - `src/cktir_flow/layer_d/semantic_audit.py:audit_semantic_readability` & `layer_d/scorer.py:evaluate_compiled_schematic` — zero-trust SVS + 8D defect scoring.
  - `src/cktir_flow/compiler.py:FlowSchematicCompiler.compile_geometry` — `ModuleGeometryPlan` handoff to external EDA backends.

---

## 4. Execution Matrix (`G1 – G4`)

| Phase | Target | PR / Scope | Dependencies | Parallelizable | Est. `+LOC` | Risk | CI Impact |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **G1** | `v0.27.0` | PR 1: Level 2 Placement Legalizer (`grid_dx`/`grid_dy` & `grid_xy` overrides + minimal-displacement overlap legalization) | `v0.26.0` (PR #68) | Yes (with G2) | `~220` | Medium | `< 0.8s` |
| **G2** | `v0.27.0` | PR 2: Level 2 Soft Routing Corridors (`net_hints.waypoints` & `diff_pairs` symmetric guidance in P6/Layer C) | `v0.26.0` (PR #68) | Yes (with G1) | `~240` | Medium | `< 1.0s` |
| **G3** | `v0.27.1` | PR 3: Explicit `port_sides` / `port_anchors` honor in `layer_b/p6_ports.py` + `ModuleGeometryPlan` roundtrip verification | G1 | No | `~140` | Low | `< 0.5s` |
| **G4** | `v0.28.0` | PR 4: Level 3 VLM-in-the-Loop visual critique & bounded JSON-patch loop (`scripts/vlm_refine_plan.py`, stdlib + optional PNG rasterizer) | G1–G3 | No | `~260` | Low (mocked in CI) | `< 0.8s` |

---

## 5. Explicit Interface & Schema Contracts

### G1 — Level 2 Placement Legalizer (`layer_b/legalizer.py`, `< 180` LOC)
- **Optional per-placement fields (`semantic-layout-plan-v2` / `v3`):**
  - `grid_dx: int = 0`, `grid_dy: int = 0` (fine integer `GRID_UNIT` nudges relative to the logical `(col, tier)` slot), OR
  - `grid_xy: [int, int]` (explicit coarse grid coordinates in `GRID_UNIT` multiples).
- **Legalizer contract:**
  ```python
  def legalize_override_placements(
      placed_devs: Mapping[str, SymbolRender],
      *,
      grid_unit: int = GRID_UNIT,
      min_clearance: int = 20,
  ) -> tuple[dict[str, SymbolRender], int]:
      ...
  ```
  - Minimizes L1 displacement from LLM-requested positions while guaranteeing `count_overlaps(...) == 0` and preserving `GRID_UNIT` alignment.

### G2 — Level 2 Soft Routing Corridors (`net_hints.waypoints` & `diff_pairs`)
- **Schema addition under `net_hints`:**
  - `waypoints: [{"net": str, "points": [[int, int], ...]}]` (soft guidance points in logical grid units; router biases A* path through waypoints and falls back cleanly if blocked by keepout/obstacles without ever causing a short or open).
  - `diff_pairs`: routes paired nets (`["FL", "FR"]`) consecutively with mirrored corridor preference.

### G3 — Explicit Port-Side Placement (`layer_b/p6_ports.py`)
- Extend `place_port_badges(..., preferred_port_sides: Mapping[str, tuple[str, ...]] = ())` so `port_sides` (`left`/`right`/`top`/`bottom`) from `.plan.json` directly pins primary I/O badge placement and ordering, verified by `compile_geometry` roundtrip SVS.

### G4 — Level 3 VLM-in-the-Loop Visual Critique (`scripts/vlm_refine_plan.py`)
- **CLI:**
  ```bash
  python scripts/vlm_refine_plan.py dut.ckt.json --plan dut.plan.json -o dut.refined.plan.json --render-svg dut.svg --max-iters 2
  ```
- **Bounded Critique Contract:** VLM receives the rendered schematic image + current `.plan.json` + Layer D metrics and outputs ONLY a small structured JSON patch (`set_placements`, `add_stub_nets`, `add_groups`, `set_waypoints`). Every candidate patch must pass `--strict-plan --strict` (zero hard-gate regressions) before being accepted; otherwise the previous valid plan is retained.

---

## 6. Non-Goals & Guardrails

- **Never accept raw unverified SVG from LLMs:** All visual outputs must pass through Layer A–D and produce valid `ModuleGeometryPlan` geometry.
- **100% backward compatibility:** `v1` and `v2` plans remain fully supported; all Level 2 override fields are strictly optional.
- **Zero new heavy core runtime dependencies:** `src/cktir_flow/` stays limited to `cktir`, `numpy`, `scipy`, `highspy`; VLM HTTP transport in `scripts/` uses stdlib `urllib.request`.
- **Strict LOC & Anti-Patch hygiene:** Every `src/cktir_flow/**/*.py` remains `<= 560` raw LOC (`600` hard cap), with zero circuit-name hardcoding (enforced by `tests/test_packaging_hygiene.py`).

---

## 7. Risk & Mitigation

| Phase | Primary Failure Mode | Mitigation |
| :--- | :--- | :--- |
| **G1** | Overlapping or wildly scattered `grid_xy` overrides from an LLM | Deterministic minimal-displacement legalizer + bounding-box aspect-ratio guard; fallback to pitch-stepped slots if unlegalizable |
| **G2** | Waypoint lies inside a device keepout box, blocking A* routing | Treat `waypoints` strictly as soft cost-reduction attractors (never hard forced vertices), guaranteeing zero opens/shorts |
| **G3** | User/LLM puts conflicting port on wrong edge causing long crossing | Honor `port_sides` cleanly while letting Layer D hard gates reject any floating port or wire-device crossing |
| **G4** | VLM visual refinement loops oscillate or degrade electrical readability | Monotonic acceptance gate (`hard_gates_passed == True` AND `score_new >= score_old` or defect reduction) capped at `--max-iters 2` |

---

## 8. Copy-Pasteable Verification Commands & Quantitative DoD

```bash
# 1. Lint, packaging, LOC & Anti-Patch guardrails
ruff check src tests scripts
pytest -q tests/test_packaging_hygiene.py

# 2. Level 2 legalizer, corridor & port-side tests (target G1–G3)
pytest -q tests/test_v027_progressive_override.py

# 3. Level 3 VLM critique loop mocked regression (target G4)
pytest -q tests/test_v028_vlm_refine_loop.py
```

### Acceptance Dashboard (Before vs. Target)

| Metric | Baseline (`v0.26.0`) | Target (`v0.27.0 – v0.28.0`) |
| :--- | :--- | :--- |
| `ruff check src tests scripts` | `0` errors | `0` errors |
| `src/cktir_flow/**/*.py > 560 LOC` | `0` | `0` (`<= 560` raw LOC/file) |
| Control levels supported | Level 1 (`v1/v2` semantics) | Level 1 + Level 2 (Legalizer/Corridors/Ports) + Level 3 (VLM-in-the-loop) |
| Override SVS & zero-overlap guarantee | `100%` on Level 1 | `100%` across Levels 1–3 (`0` opens, `0` shorts, `0` overlaps) |
| `ModuleGeometryPlan` EDA handoff fidelity | Verified on Level 1 | Verified across Level 1 & Level 2 overrides |
