# cktir-flow v0.31 Improvement Plan: Complex-Circuit Compactness, Declarative Density & Topology-Aware Smart Stubbing

**Target Repository:** `why250/cktir-flow`
**Baseline Commit:** `main@b1752c6` (`94` modules under `src/cktir_flow/`, `25,747` raw LOC, `0 > 560` LOC)
**Pinned Host Baseline:** `why250/cktir@2694afefdfd2` (`cktir==5.4.1`, `API_VERSION == 2`; **zero changes required in `why250/cktir`**)
**PR Classification:** `Milestone`
**Target Milestone:** `v0.31.0`

## 1. Problem Statement & Architectural North Star

`cktir-flow` follows the **HTML + CSS + Browser Layout Engine** architecture:
- **`cktir` (Semantic DOM / HTML):** EDA-agnostic circuit structure, hierarchy, ports, and electrical contracts.
- **`plan.json` (Declarative Stylesheet / CSS):** Coordinate-free topology intent supplied by humans or LLMs (stages, symmetry pairs, `align_x`, `density`, `net_hints.stub_nets` / `must_route_nets` / `corridors`).
- **`cktir-flow` (Deterministic Browser Layout Engine):** Integer-grid legalization, MILP jog elimination, negotiated orthogonal routing, Layer D SVS equivalence, and multi-EDA geometry handoff (`ModuleGeometryPlan`).

An audit of `main@b1752c6` across the 6 curated calibration showcase circuits and the 49-circuit blind held-out corpus shows that while 5–10 device analog blocks already match textbook quality (5T OTA `90.8`, Cascode LNA `92.5`), 15–24 device circuits lose 16–34 points vs. Human Golden (StrongARM Comparator `60.1` vs `94.4`; Folded-Cascode Op-Amp `70.4` vs `86.5`; Feedforward Two-Stage OTA `76.5` vs `94.1`) due to three concrete code gaps:

| # | Gap | Exact Code Evidence (`file:symbol`) | Measured Impact on `main@b1752c6` |
| :--- | :--- | :--- | :--- |
| 1 | Curated showcase plans remain on `semantic-layout-plan-v2` and leave v0.30 bandwidth (`align_x`, `stub_nets`, `must_route_nets`) unused | `scripts/build_pages_showcase.py:CURATED_CALIBRATION_PLANS` (`jpqq8zh7r4` L122–155, `e2gfbh8ef6` L156–190, `9gywtcdpjz` L214–254) | Global `CLK`, `Vlp/Vln`, `VB1–VB4`, and `vbp/vcp/vcn/iref` route as full-canvas wires (`7,912–10,111 px`, `24–37 bends`, `1.07–2.10 crossings/net`) |
| 2 | No declarative `density` pitch preset in `semantic-layout-plan-v3`; global `140 px` pitch inflates 15–24 device canvases | `layer_b/semantic_plan.py:_ALLOWED_V2_TOP_KEYS`, `layer_b/p4_semantic.py:place_from_semantic_plan` L148–149, `config.py:FlowConfig.semantic_plan_col_pitch` | StrongARM (`1411×691` vs Golden `855×393`) and Folded-Cascode (`1781×700` vs `1280×383`) inflate canvas area `2.5–2.9×` (`util` `10%–12%`, `-4.8` to `-5.7` pts `util_deficit`) |
| 3 | Post-route auto-stubbing relies solely on regex net-name matching (`_is_bias_or_control_net`) and requires `>= 4` crossings | `layer_c/ortho_router.py:_route_net_orthogonal` L506–514; `layer_b/p6_closure.py:run_p6_closure` L332 | Non-standard gate buses (e.g. `g1`) or 4+ gate bias nets with 2–3 crossings bypass local stubbing in 0-plan mode |

## 2. Execution Matrix

| Phase | Scope | Dependencies | Parallelizable | Est. `+LOC` | Risk | CI Impact |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **P1** | Add declarative `"density": "compact" \| "normal" \| "spacious"` to `semantic-layout-plan-v2/v3` (`plan_overrides.py`, `semantic_plan.py`, `p4_semantic.py`, `plan_complete.py`, `semantic_rules.json`) | Baseline `b1752c6` | Yes (with P2) | `~45` | Low | `< 0.3s` |
| **P2** | Add pure-topology `is_high_fanout_gate_bus` (`layer_c/stubs.py`) and wire `signal_stub_min_crossings=2` + `stub_eligible_topology` (`layer_b/p6_closure.py`, `layer_c/ortho_router.py`) | Baseline `b1752c6` | Yes (with P1) | `~35` | Low | `< 0.3s` |
| **P3** | Upgrade showcase plans (`jpqq8zh7r4`, `e2gfbh8ef6`, `9gywtcdpjz`) to `semantic-layout-plan-v3` + tighten `tests/test_showcase_ratchet.py` + add `tests/test_v031_compactness_and_smart_stub.py` | P1, P2 | No | `~140` | Low | `< 0.8s` |
| **P4** | Sync `docs/semantic-layout-plan-prompt.md`, run 49-circuit blind held-out gate (`scripts/run_autonomous_gate.py`), and publish updated Pages showcase | P1–P3 | No | `~10` | Low | `< 1.0s` |

## 3. Explicit Interface & Schema Contracts

### 3.1 Schema Extension (`semantic-layout-plan-v2` / `v3`, 100% Backward Compatible)
- Top-level optional field:
  - `density: "compact" | "normal" | "spacious"` (default `"normal"`).
  - Pitch mapping (`DENSITY_PITCH_PRESETS`): `"compact"` → `(100, 100)`, `"normal"` → `FlowConfig` defaults `(140, 140)`, `"spacious"` → `(160, 160)`.
  - Invalid values raise `SemanticPlanError("invalid_density", ...)`.

### 3.2 Python Contracts
- `cktir_flow.layer_b.plan_overrides.DENSITY_PITCH_PRESETS: dict[str, tuple[int, int]]`
- `cktir_flow.layer_b.plan_overrides.parse_density(raw_val: Any, error_cls: type[Exception]) -> str`
- `cktir_flow.layer_b.plan_overrides.resolve_density_pitches(density: str, default_col_pitch: int, default_row_pitch: int) -> tuple[int, int]`
- `cktir_flow.layer_c.stubs.is_high_fanout_gate_bus(net: str, module: object, *, min_gates: int = 3) -> bool`

## 4. Non-Goals & Compatibility Guardrails

- **Zero circuit-specific patches:** No net-name or circuit-ID hardcoding in `src/cktir_flow/`.
- **100% backward compatibility:** Existing `v1`/`v2`/`v3` plans without `density` compile identically (`"normal"` default).
- **Zero new core runtime dependencies:** Only stdlib + existing `cktir`, `numpy`, `scipy`, `highspy`.
- **Strict module LOC cap:** Every `src/cktir_flow/**/*.py` remains `<= 560` raw LOC (`600` hard cap).
- **Blind held-out isolation:** Evaluate `heldout` (`n=49`) strictly on aggregate metrics (`hard_gates_passed == true`, `regression_alert == false`).

## 5. Risk & Mitigation

| Phase | Primary Failure Mode | Mitigation |
| :--- | :--- | :--- |
| **P1** | `"compact"` (`100 px`) introduces symbol overlaps on dense cascode stacks | Existing overlap-stepping loop in `p4_semantic.py` automatically steps pitch by `+GRID_UNIT` until `overlaps == 0` |
| **P2** | `is_high_fanout_gate_bus` stubs a differential input port | Explicitly exclude primary input prefixes (`vin*`, `in_*`, `inp*`, `inn*`), require `>= 3` MOSFET gate pins, and honor `net_hints.must_route_nets` |
| **P3** | Showcase ratchet test fails on intentional `stub_nets` | Ratchet asserts zero *unplanned* stubs (`set(snap.stubbed_nets) <= set(plan["net_hints"]["stub_nets"])`) while tightening `wire_bends` and `layout_score` floors |

## 6. Verification Commands & Acceptance Dashboard

```bash
# 1. Lint, prompt contract sync, and LOC hygiene
ruff check src tests scripts
python3 scripts/build_semantic_prompt.py --check
pytest -q tests/test_packaging_hygiene.py

# 2. v0.31 unit tests & showcase ratchet
pytest -q tests/test_v031_compactness_and_smart_stub.py tests/test_showcase_ratchet.py

# 3. Full test suite (with cktir benchmarks)
CKTIR_BENCHMARKS_DIR=<path_to_cktir>/benchmarks pytest -q

# 4. Stage 4 Blind Held-Out Gate (n=49, aggregate-only)
python3 scripts/run_autonomous_gate.py \
  --manifest <golden>/manifest.json \
  --base-report <base>/calibration_report.json \
  --head-out <head> \
  --min-wire-improvement-pct 0.0 \
  --verdict-json <verdict.json>
```

| Metric | Baseline (`b1752c6`) | Verified (`v0.31.0`) |
| :--- | :--- | :--- |
| StrongARM (`jpqq8zh7r4`) Flow Cal / Internal / Wire / Bends | `60.1` / `88.7` / `7912 px` / `24` | **`87.9`** / **`96.7`** / **`2906 px`** / **`8`** |
| Folded-Cascode (`9gywtcdpjz`) Flow Cal / Internal / Wire / Bends | `70.4` / `89.4` / `10111 px` / `37` | **`83.3`** / **`94.7`** / **`5128 px`** / **`16`** |
| Feedforward OTA (`e2gfbh8ef6`) Flow Cal / Internal / Wire / Bends | `76.5` / `92.8` / `8130 px` / `24` | **`83.3`** / **`95.4`** / **`4928 px`** / **`18`** |
| Blind Held-Out (`n=49`) SVS / `regression_alert` | `49/49` / `false` | `49/49` / `false` (`VERDICT: PASS`) |
| `src/cktir_flow/**/*.py > 560 LOC` | `0` | `0` (`<= 560` raw LOC/file) |
