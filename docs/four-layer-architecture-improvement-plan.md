# Four-Layer Architecture Improvement Plan (`v0.32+`)

## 1. Code-Grounded Baseline (`main@de8d6d9`, `v0.31`)

All metrics below were measured directly on `why250/cktir-flow` at commit `de8d6d9` (`feat(plan,routing): declarative density preset, topology-aware gate-bus stubbing & v3 showcase plans (v0.31) (#101)`):

| Layer | Package | Modules | Total LOC | Hot Files (Near 560-LOC Soft Cap / Guarded Caps) |
| :--- | :--- | :---: | :---: | :--- |
| **Layer A** | `cktir_flow.layer_a` | 12 | 2,268 | `subckt_symbol.py` (540), `primitives.py` (461) |
| **Layer B** | `cktir_flow.layer_b` | 30 | 8,566 | `semantic_plan.py` (557), `p4_orient.py` (556), `p4_placement.py` (523), `p6_ports.py` (506), `p6_closure.py` (467 / test cap 470) |
| **Layer C** | `cktir_flow.layer_c` | 30 | 9,271 | `ortho_router.py` (560), `route_polish.py` (557), `router.py` (552), `bus_corridor.py` (420 / test cap 450) |
| **Layer D** | `cktir_flow.layer_d` | 10 | 3,076 | `semantic_audit.py` (504), `scorer.py` (481), `defects.py` (469) |
| **Total** | `src/cktir_flow/layer_*` | **82** | **23,181** | **6 files >= 520 LOC; 2 files within <= 30 LOC of hard test caps** |

**Baseline Verification (`main@de8d6d9`)**:
- **Unit & Showcase Suite**: `280 passed` (`tests/test_showcase_ratchet.py`: `4/4` pass when `_golden_corpus` is present; `tests/test_packaging_hygiene.py` passes in clean CI install).
- **Calibration Corpus (`N=115` parseable circuits from `why250/cktir-golden-schematics`, `split == "calibration"`)**:
  - Hard gates passed: `114/115` (`99.1%`)
  - Mean layout score: `87.21`
  - Virtual stubbed nets: `214`
  - Total wire bends: `5,289`
  - Routing aesthetic defects (`layer_d.routing_aesthetics.audit_routing_aesthetics`):
    - `parallel_double_lines`: **`594`**
    - `short_jog_stubs`: **`345`**

---

## 2. Exact Code Evidence of Architectural Gaps

1. **Layer D -> Layer C Aesthetic Feedback Disconnect (P0 — Addressed in This PR)**:
   - `src/cktir_flow/layer_d/routing_aesthetics.py:detect_parallel_double_lines` flags parallel signal wire segments with perpendicular gap `0.5 < gap <= 10.0` (overlap `>= 20.0`), and `detect_short_jog_stubs` flags off-grid micro-jogs in `[2.0, 18.0]`.
   - Prior to this PR, `src/cktir_flow/layer_c/astar.py:_astar_pair_orthogonal` pre-rasterized `prior_h_segs` and `prior_v_segs` solely for hard-blocking and perpendicular crossing counts (`cross_h_edges` / `cross_v_edges`), with **zero** soft proximity penalty for parallel double-lines and **zero** snap-stub preference against off-grid micro-jogs. As a result, Layer D only audited these defects post-hoc (594 parallel double-lines and 345 short-jog stubs across the calibration set).
2. **Stale Four-Layer Documentation in `README.md` (P0 — Addressed in This PR)**:
   - `README.md` (`## Four-Layer Architecture` and `## Benchmarks & Golden Calibration`) still referenced `v0.23.0` and omitted `v0.25`–`v0.31` capabilities (`semantic-layout-plan-v3`, `density` presets, `layer_d/routing_aesthetics.py`, `layer_d/micro_geometry_audit.py`, `layer_c/trunk_bus.py`, and the 4-layer anti-regression ratchet).
3. **Layer C Multi-Pass Routing Sprawl & Global Channel Track Assignment (P1)**:
   - `src/cktir_flow/layer_c/ortho_router.py` (560 LOC), `route_polish.py` (557 LOC), and `router.py` (552 LOC) are all at or within 8 LOC of the 560-LOC soft cap.
   - `src/cktir_flow/layer_c/bus_corridor.py` (420 LOC / 450 cap) and `trunk_bus.py` handle bus trunks locally, but inter-stage channels lack a unified Left-Edge interval track allocator before A* fallback, forcing `route_polish.py` to clean up avoidable parallel runs post-hoc.
4. **Layer B One-Way P4 -> P6 Waterfall & Hot-File Modularization (P1)**:
   - `src/cktir_flow/layer_b/p6_closure.py` (467 LOC / 470 test cap), `semantic_plan.py` (557 LOC), and `p4_orient.py` (556 LOC) have minimal headroom for new features.
   - When P6 encounters localized channel saturation (`corridor_expand.py`), P6 can only stretch corridors or emit virtual stubs; there is no bounded, deterministic congestion-to-placement tension pass that feeds channel demand back to P4/VPSC legalization.
5. **Layer A Unified Label-Keepout & Generalized $D_4$ Rotation Geometry (P2)**:
   - `src/cktir_flow/layer_a/box.py` and `primitives.py` model device body keepouts and `axis_anchor`, while text/label collision avoidance is split across `layer_b/p6_svg_emit.py` and `layer_d/defects.py`. Unifying label bounding boxes into Layer A's `Box` geometry contract eliminates duplicate box-margin logic across P6 and Layer D.
   - `layer_a/subckt_symbol.py` (540 LOC) and `layer_a/primitives.py` (461 LOC) still have asymmetric handling for 90°/270° rotated passives vs. active devices; consolidating exact $D_4$ pin-normal transforms simplifies P4 orientation and P5 shunt attachment.

---

## 3. Execution Matrix (Phased PR Roadmap)

| Phase / PR | Scope | Depends On | Parallelizable | Est. Delta LOC | Risk | CI Impact |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| **PR-1 (P0, This PR)** | Layer D -> Layer C routing-aesthetics cost feedback in `layer_c/astar.py` (`parallel_proximity_penalty` + short-jog snap preference), `README.md` Four-Layer sync, this plan doc, unit tests | `main@de8d6d9` | No (baseline) | `+120` src/tests | Low (soft cost only) | All 6 CI jobs + showcase ratchet |
| **PR-2 (P1)** | Hot-file modularization & headroom relief: split `layer_c/ortho_router.py` (560) & `route_polish.py` (557), extract helper from `layer_b/p6_closure.py` (467) & `semantic_plan.py` (557) | PR-1 | Yes (B & C independent) | `0` net (refactor) | Low (pure refactor) | Module LOC guard tests |
| **PR-3 (P1)** | Unified channel Left-Edge track allocator in `layer_c/channel_tracks.py` invoked before A* for multi-net horizontal/vertical inter-stage bundles | PR-2 | No | `+240` | Medium | Calibration + blind heldout gate |
| **PR-4 (P1)** | Bounded 1-iteration congestion-to-placement tension loop (`P6 congestion map -> P4/VPSC channel spacing`) with strict determinism & zero extra stubs | PR-2 | Yes (with PR-3) | `+180` | Medium | Calibration + blind heldout gate |
| **PR-5 (P2)** | Layer A unified label-keepout geometry & consolidated $D_4$ pin-normal transforms across `layer_a/box.py`, `primitives.py`, and `layer_b/p6_svg_emit.py` | PR-2 | Yes | `+140` / `-90` | Medium | Full suite + visual audit |

---

## 4. Explicit Interface, Schema & Guardrail Contracts

### 4.1 Layer D -> Layer C Aesthetic Cost Contract (`PR-1`, Implemented Now)
- **Function**: `cktir_flow.layer_c.astar._astar_pair_orthogonal(..., parallel_proximity_penalty: float | None = None)`
  - `_PARALLEL_GAP_MIN = 0.5`, `_PARALLEL_GAP_MAX = 10.0` (exact mirror of `layer_d.routing_aesthetics.detect_parallel_double_lines`).
  - `_ASTAR_PARALLEL_PROXIMITY_COST = 1.5` (soft per-edge cost on prior segments `>= GRID_UNIT`, gated automatically to non-congested first passes with `len(obstacles) <= 25` so dense digital blocks and rip-up retries prioritize zero-stub physical closure and zero label collisions).
  - Passing `parallel_proximity_penalty=0.0` restores exact legacy A* edge costs for ablation testing.
- **Determinism**: Pre-rasterized `near_parallel_h_edges` and `near_parallel_v_edges` depend strictly on sorted `prior_segs` coordinates; zero randomness or wall-clock dependencies.

### 4.2 Planned Contracts (`PR-3` to `PR-5`)
- **`channel_tracks.py` (`PR-3`)**: Pure function `assign_channel_tracks(bundles, obstacles, grid_unit=20.0) -> dict[str, float]` returning deterministic Y/X track coordinates via Left-Edge interval graph coloring, respecting `>= GRID_UNIT` spacing.
- **Tension Loop (`PR-4`)**: Capped at `MAX_TENSION_PASSES = 1` with monotonic acceptance rule: accept the re-placed snapshot iff `hard_gates_passed` is preserved and `(stub_count, parallel_double_lines, total_wire_length)` strictly improves.
- **Label Keepout (`PR-5`)**: Extend Layer A `PlacedBox` with read-only `label_keepout: BBox | None` consumed identically by P6 label placement and Layer D overlap auditing.

---

## 5. Non-Goals & Compatibility Guardrails

- **Zero New Runtime Dependencies**: Retain strict dependency set (`cktir>=4.1.0`, `numpy`, `scipy`, `highspy` only). No C++ extensions or external SAT/ILP binaries.
- **Zero Public API / Schema Breakage**: Preserve `FlowSchematicCompiler`, `FlowConfig`, `semantic-layout-plan-v1/v2/v3`, `flow-rnl`, and `flow-canvas` JSON schemas with 100% backward compatibility.
- **Strict Module Size Discipline**: Keep every `src/cktir_flow/**/*.py` `<= 560` raw LOC (hard cap `600`), `bus_corridor.py <= 450`, and `p6_closure.py <= 470`.
- **Zero Virtual-Stub Regression Policy**: Never trade physical wire routing for extra virtual stubs (`stubbed_nets`) to artificially improve wire length or aesthetics.
- **Blind Held-Out Isolation**: Never inspect, log, or tune on individual circuits in the `heldout` (`N=49`) split of `why250/cktir-golden-schematics`; validate solely via aggregate pass/fail in `scripts/run_autonomous_gate.py`.

---

## 6. Risks & Mitigations

| Risk | Likelihood | Impact | Mitigation |
| :--- | :---: | :---: | :--- |
| High parallel proximity penalty inflates A* expansions or perturbs dense digital/SAR rip-up passes | Medium | High | Calibrated empirically at `1.5` gated to non-congested passes with `len(obstacles) <= 25`; verified `37/37` CLI benchmarks (`100%`), `SAR12` strict audit, `23/23` core benchmarks, and `stubs: 214 -> 210` on `N=115` calibration. |
| Hot-file refactoring (`PR-2`) breaks internal private imports in tests | Low | Medium | Re-export moved helpers from original module or update internal imports atomically under full `pytest` + `ruff` check. |
| Channel track allocator (`PR-3`) conflicts with `semantic-layout-plan-v3` explicit bus hints | Medium | Medium | Honor `semantic_plan` `bus_groups` / `net_hints` as highest-priority fixed intervals before Left-Edge assignment. |
| Tension loop (`PR-4`) increases compile latency | Medium | Low | Hard-cap at 1 tension iteration triggered only when `stub_count > 0` or channel overflow is detected; deterministic acceptance check. |

---

## 7. Verification Commands & Quantitative Definition of Done (DoD)

### Copy-Pasteable Verification Commands

```bash
# 1. Lint & prompt-sync checks
ruff check src tests scripts
python3 scripts/build_semantic_prompt.py --check

# 2. Module LOC cap guard
python3 -c '
from pathlib import Path
bad = [(str(p), len(p.read_text().splitlines())) for p in Path("src/cktir_flow").rglob("*.py") if len(p.read_text().splitlines()) > 560]
assert not bad, f"LOC cap exceeded: {bad}"
print("All modules <= 560 LOC")
'

# 3. Full unit, benchmark & showcase ratchet suite
PYTHONPATH=src CKTIR_BENCHMARKS_DIR=/tmp/_cktir_bench/benchmarks pytest -q

# 4. Aggregate-only blind heldout gate (never prints individual heldout IDs)
PYTHONPATH=src python3 scripts/run_autonomous_gate.py --corpus /tmp/_golden_corpus
```

### Before vs. Target Dashboard

| Metric | Baseline (`main@de8d6d9`) | P0 Actual (This PR) | P1 Target (`PR-2..4`) | P2 Target (`PR-5`) |
| :--- | :---: | :---: | :---: | :---: |
| **Calibration Hard Gates (`N=115`)** | `114/115` (`99.1%`) | `114/115` (`99.1%`) | `>= 114/115` | `115/115` (`100%`) |
| **Calibration `parallel_double_lines`** | `594` | **`590` (`-4`, zero regressions)** | `<= 320` (`-46%`) | `<= 250` (`-58%`) |
| **Calibration `short_jog_stubs`** | `345` | **`343` (`-2`)** | `<= 240` (`-30%`) | `<= 200` (`-42%`) |
| **Calibration Virtual Stubs** | `214` | **`210` (`-4`)** | `<= 195` | `<= 180` |
| **Calibration Mean Score** | `87.21` | `87.16` (neutral) | `>= 88.0` | `>= 88.5` |
| **Hot Files `>= 550` LOC** | `5` | `5` (`astar.py`: `370`) | **`0`** | **`0`** |
| **Showcase Ratchet (`test_showcase_ratchet.py`)** | `4/4` pass | **`4/4` pass** | `4/4` pass | `4/4` pass |
| **Blind Held-Out Gate (`regression_alert`)** | `false` | **`false`** | `false` | `false` |

---

## 8. Execution Completion Log (`PR-1` -> `PR-5`)

All 5 planned PRs in this roadmap have been implemented, verified under `ruff`, `pytest`, `37/37` CLI benchmarks, `SAR12` strict audit, and 6/6 GitHub Actions CI checks:

| Phase | PR | Merged SHA | Key Deliverable |
| :--- | :---: | :---: | :--- |
| **PR-1 (P0)** | `#105` | `818a256` | Layer D -> Layer C parallel-double-line cost feedback in `layer_c/astar.py`, `README.md` sync, improvement plan |
| **PR-2 (P1)** | `#106` | `ffabd5d` | Modularized 6 hot files (`0` files `>= 550` LOC; `p6_closure.py` reduced to `449` LOC) |
| **PR-3 (P1)** | `#107` | `9bf2fab` | Unified obstacle- & hint-aware Left-Edge channel track allocator (`layer_c/channel_tracks.py`) |
| **PR-4 (P1)** | `#108` | `3bec871` | Bounded 1-iteration P6 -> P4 congestion tension loop with monotonic acceptance (`layer_b/p6_tension.py`) |
| **PR-5 (P2)** | This PR | — | Layer A unified `compute_label_keepout`, `GeometricBox.world_label_keepout`, `world_pin_normals`, and `transform_pin_normals_d4` |
