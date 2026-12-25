# Milestone M5 Plan: Orphan-Module Slimming, Corridor/Label/MCP Convergence & Sidecar-First Default Engine

- **Status:** `Completed (Archived — Option A on PR-M5-1; PRs #178, #179, #180, PR-M5-3)`
- **PR Classification:** `Milestone` (Plan Gate — plan-only PR)
- **Target Repository & Compatibility:** `why250/cktir-flow` (`v0.28.0`, `cktir>=4.1.0`, `API_VERSION == 2`; zero changes required in `why250/cktir`, `why250/cktir-eda`, or `pyproject.toml`)
- **Pinned Baselines (verified `2026-12-25`):**
  - `why250/cktir-flow`: `origin/main@8b70860eb08e` (`v0.28.0`, post-PRs `#162`–`#177`; `100` modules in `src/cktir_flow/`, `26,068 / 26,250` raw LOC [`182` LOC headroom]; `sketch/` = `2,356` raw LOC across `13` modules; max `sketch/` module `labels.py` at `299 / 400` LOC).
  - `why250/cktir`: `origin/main@fa1df71a198c` (post-`v6.0.0`, `API_VERSION == 2`).
- **Workflow Revision:** `why250/cktir@fa1df71a198c` (`docs/development-workflow.md`, `docs/improvement-plan-template.md`)
- **Related Docs:** [`README.md`](../../../README.md), [`docs/architecture.md`](../../architecture.md), [`docs/cli-and-exports.md`](../../cli-and-exports.md), [`docs/sketch-synthesis-prompt.md`](../../sketch-synthesis-prompt.md), [`archive/post-m3-docs-boundary-and-sketch-validation-plan.md`](post-m3-docs-boundary-and-sketch-validation-plan.md), [`archive/sketch-m3-hierarchy-retirement-and-mcp-plan.md`](sketch-m3-hierarchy-retirement-and-mcp-plan.md), [`archive/sketch-m4-visual-polish-and-port-coverage-plan.md`](sketch-m4-visual-polish-and-port-coverage-plan.md).

> **Objective:** Reclaim `415` raw LOC by retiring two zero-caller orphan modules (`layer_a/palette.py` and `layer_c/milp_align.py`) and tightening `MAX_SRC_RAW_LOC` from `26,250` to `26,000`; converge `sketch/` corridor routing, residual label clearance, `cktir-flow mcp` label overrides/port guards, and CLI parity; and ship **Sidecar-First default engine dispatch** (`--engine {auto,sketch,p1p7}`, default `auto`) with a `SketchGeometryLock -> ModuleGeometryPlan` bridge — yielding a net **negative** source delta (`~ -230` raw LOC) and `0` crossings, `0` label-label overlaps, `0` label-wire/keepout hits, and `0` missing port terminals across all `12` touchstones and `8` live benchmark fixtures.

---

## 1. Code-Audited Gaps, Confirmed Policy Decisions, and Non-Goals

### 1.1 Code-Audited Gaps (Verified on `origin/main@8b70860eb08e`)

| ID | Gap Area | Current Code Evidence (`file:symbol:line`) | Target Production Standard |
| :--- | :--- | :--- | :--- |
| **G1** | Tight `182`-LOC headroom & 2 zero-caller orphan modules | `src/cktir_flow/` sits at `26,068 / 26,250` raw LOC (`182` LOC headroom). Cross-repo reference audit (`src/`, `scripts/`, and `why250/cktir`) finds 2 orphan modules with `0` production callers: `src/cktir_flow/layer_a/palette.py` (`87` LOC; referenced only by `tests/test_symbol_palette.py`) and `src/cktir_flow/layer_c/milp_align.py` (`324` LOC; superseded by `layer_c/joint_milp_2d.py` and `solvers.py`, re-exported only in `layer_c/__init__.py` and tested by `tests/test_layer_c_solvers.py`). | Delete both orphan modules (and obsolete re-exports/tests, migrating `test_layer_c_solvers.py` fallback assertions to live `solve_joint_2d_milp` / `FlowSchematicCompiler`), reclaiming `-415` raw LOC (`26,068 -> 25,653`) and tightening `tests/test_packaging_hygiene.py:MAX_SRC_RAW_LOC` from `26,250` to `26,000`. |
| **G2** | `corridor` crossing/obstacle blindness & residual label-wire/keepout grazing | `src/cktir_flow/sketch/corridor.py:route_bounded_corridor` (L143) uses `cross_pen = 15` (`1.5` grids), cheaper than a 2-grid + 2-bend detour (`20 + 10 = 30`), causing an avoidable crossing in `ahuja_ota` (`n_g1 (210,80..160) x vout (180,100..240,100)`), and lacks a `10px` adjacent foreign-track spacing bias. `src/cktir_flow/sketch/compiler.py:compile_sketch` (L247–L251) omits placed `stubs` and `markers` from `FrozenObstacles.existing_wires`. `src/cktir_flow/sketch/labels.py:_FALLBACK_NUDGES` (L19–L23) caps offsets at `+/-18px`, leaving `lw_hit = 1` on `ahuja_ota_24dev` (`stub:2 'vbp'` vs `CBB` keepout `(110,102,150,118)`) and `lw_hit = 1` on `miller_ota_rz` (`Cc` vs `(100,100,250,100)`). | Raise `cross_pen` from `15` to `80` (`> 4`-grid + `2`-bend detour) and add a soft `10px` parallel foreign-wire spacing bias in `corridor.py`; include compiled `stubs` and `markers` in `FrozenObstacles.existing_wires`; extend `_FALLBACK_NUDGES` with a bounded outer clearance ring (`+/-24..28px`, triggered strictly on `best_cost >= 10`) so `crossings == 0`, `ll_ov == 0`, and `lw_hit == 0` across all `12` touchstones and `8` benchmark fixtures. |
| **G3** | `cktir-flow mcp` silent label-override drop, missing port guard & 12-touchstone ratchet drift | `src/cktir_flow/sketch/mcp_server.py:SketchMCPServer.call_tool` (`compile_and_guard`, L118–L121) never calls `solve_cohort_labels` and passes default `check_port_terminals=False`. Consequently `sess.lock.labels == ()`, `move_labels` iterates an empty tuple and silently discards 100% of overrides, `save_lockfile` persists `"labels": []`, and `label_collisions` is never reported. `src/cktir_flow/sketch/pipeline.py:apply_label_overrides` (L156–L184) accepts absolute `x`/`y` only and ignores relative `dx`/`dy` dicts (`{"dx": 10, "dy": -10}` in `tests/test_sketch_mcp_server.py:L116` passed vacuously on empty `labels`). `scripts/eval_sketch_touchstones.py:evaluate_touchstones` runs without `check_port_terminals=True`, leaving `5/12` touchstones missing signal port stubs (`current_mirror`, `ahuja_ota`, `miller_ota_rz`, `sky130_ctle_5g`, `sar_subblock`). | Call `solve_cohort_labels(..., device_values=..., port_nets=...)` and `audit_sketch_lock(..., check_port_terminals=True)` in `compile_and_guard`, and return `label_collisions: [ll_ov, lw_hit]`. Extend `apply_label_overrides` to accept relative `dx`/`dy` (snapped cleanly to integer pixels) alongside absolute `x`/`y` and `(x, y)`. Fix the 5 touchstones and enforce `check_port_terminals=True`, `cross == 0`, `ll_ov == 0`, and `lw_hit == 0` across all `12` touchstones and `8` benchmark fixtures. |
| **G4** | No Sidecar-First default engine dispatch or `SketchGeometryLock -> ModuleGeometryPlan` bridge | `src/cktir_flow/cli.py:_cmd_render` (L164–L198) and `src/cktir_flow/compiler.py:FlowSchematicCompiler.{compile,compile_geometry}` (L298–L343) ignore sibling `<stem>.geom.json` / `<stem>.sketch.json` sidecars unless `--geom`/`--sketch` is explicitly passed on the CLI, preventing `cktir render --compiler flow` and `cktir-eda` exports from consuming signed-off $10\mathbb{Z}^2$ lockfiles automatically. `_cmd_render_sketch` (L124–L133) also omits `device_values` in `solve_cohort_labels` and skips `check_port_terminals=args.strict`. | Add `discover_sketch_sidecar` + `lock_to_geometry_plan(module, lock) -> ModuleGeometryPlan` (`grid_step=10.0`, `geometry_plan_version=2`). Wire `--engine {auto,sketch,p1p7}` (default `auto`) into `FlowConfig`, `FlowSchematicCompiler.{compile,compile_with_snapshot,compile_geometry}`, and `cli.py`, adding `"sketch"` to `SUPPORTED_SOLVERS`, passing `device_values` & `check_port_terminals=args.strict` in `_cmd_render_sketch`, and keeping zero-hint circuits seamlessly on `P1–P7`. |

### 1.2 Confirmed Maintainer Policy Decisions (Approved `2026-12-25`)

1. **Sidecar-First Default Engine Switch (`--engine auto`):** When a module's `source_path` has a sibling `<stem>.geom.json` (preferred) or `<stem>.sketch.json` sidecar, `cktir-flow render`, `FlowSchematicCompiler.compile()`, and `compile_geometry()` automatically dispatch to the $10\mathbb{Z}^2$ `sketch/` kernel (`<20ms`, zero LLM tokens). Explicit `--engine p1p7` (or `solver in {"milp", "fast"}` or `use_cktir_semantics=True` when `engine == "auto"`) stays on deterministic `P1–P7`. `pyproject.toml` entry points remain unchanged until the Release PR.
2. **Scoped Orphan Slimming:** `PR-M5-1` deletes only the two 100%-zero-caller modules (`layer_a/palette.py` and `layer_c/milp_align.py`, `-415` raw LOC) and tightens `MAX_SRC_RAW_LOC = 26_000`. All active Ring-2 `P1–P7` modules remain untouched to guarantee zero regression on the 20-module `cktir.semantics` ratchet and SAR12 host bridge.

### 1.3 Non-Goals

- Zero changes to `pyproject.toml` (version bump, `cktir` bound, and 5 entry points deferred to Release PR), `why250/cktir`, or `why250/cktir-eda`.
- Zero new third-party runtime dependencies.
- Zero Ring-2 `layer_b/p4_*.py` or Ring-3 `export/*.py` expansion.
- Zero mutation of `SketchGeometryLock` JSON schema (`geometry_plan_version == 2` lockfiles remain backward-compatible).
- Zero held-out blind-set leakage (`heldout=49` remains strictly aggregate-only).

---

## 2. Hard Invariants & Unified LOC Budget

1. **Order-Independent Wave 1 Safety:** `PR-M5-1` (`-415` LOC) and `PR-M5-2` (`<= +85` LOC) can merge in either order without breaching `MAX_SRC_RAW_LOC`:
   - If `PR-M5-2` merges first: `26,068 + 85 = 26,153 <= 26,250`.
   - If `PR-M5-1` merges first: `26,068 - 415 = 25,653 <= 26,000`, and `25,653 + 85 = 25,738 <= 26,000`.
2. **Per-Module Raw LOC Ceilings:** Every `src/cktir_flow/*.py` stays `<= 600` raw LOC (`<= 560` soft); every `src/cktir_flow/sketch/*.py` stays `<= 400` raw LOC (expected peak `<= 340`).
3. **Deterministic Zero-Trust Verification:** Zero RNG anywhere in `corridor.py` or `labels.py`; `audit_svg_connectivity` passes `12/12` touchstones and `8/8` live benchmark fixtures; `max_lockfile_rerender_ms < 20.0 ms`.
4. **English-Only & Anti-Patch Discipline:** All docs, code, comments, commit messages, and PR bodies are 100% English; zero circuit-ID or exact device-count special cases.

| Budget Phase / Track | Raw LOC Delta | Resulting `src/cktir_flow/` Raw LOC | Ceiling | Headroom |
| :--- | :---: | :---: | :---: | :---: |
| Baseline (`8b70860eb08e`) | — | `26,068` (`100` files) | `26,250` | `182` |
| **Wave 1A (`PR-M5-1`)** Retire `palette.py` + `milp_align.py` | **`-415`** | `25,653` (`98` files) | **`26,000`** | `347` |
| **Wave 1B (`PR-M5-2`)** Corridor, labels & MCP fix | `<= +85` | `~25,738` | `26,000` | `~262` |
| **Wave 2 (`PR-M5-3`)** Sidecar-first engine + `geom_export` + ratchets | `<= +100` | **`~25,838`** | **`26,000`** | **`>= 162`** |

> Net Milestone M5 change: **`~ -230` raw LOC** (tightening the repository ceiling by `-250` LOC while shipping routing, label, MCP, and default-engine convergence).

---

## 3. Parallel-First Wave DAG & Disjoint Write-Set Matrix

```mermaid
flowchart TD
    W1A["Wave 1A: PR-M5-1 (Slimming)<br/>Delete orphan palette.py + milp_align.py (-415 LOC)<br/>Tighten MAX_SRC_RAW_LOC 26,250 -> 26,000"]
    W1B["Wave 1B: PR-M5-2 (Routing, Labels & MCP)<br/>corridor cross_pen/spacing + stubs/markers obstacles<br/>labels outer ring + MCP compile_and_guard/move_labels fix"]
    W2["Wave 2: PR-M5-3 (Sidecar-First Engine & Ratchets)<br/>--engine auto|sketch|p1p7 + lock_to_geometry_plan bridge<br/>12/8 zero-defect ratchets · docs sync · archive M5 plan"]

    W1A --> W2
    W1B --> W2
```

| Wave | PR | Branch | Fixes | Depends On | Parallel With | Allowed Write-Set (Disjoint Within Wave) | `src/` LOC Quota | Risk | CI Impact |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| **Wave 1A** | **PR-M5-1** | `refactor/m5-retire-orphan-palette-and-milp1d` | `G1` | `origin/main@8b70860eb08e` | `PR-M5-2` | `src/cktir_flow/layer_a/palette.py` (del), `src/cktir_flow/layer_c/milp_align.py` (del), `src/cktir_flow/layer_c/__init__.py`, `tests/test_symbol_palette.py` (del), `tests/test_layer_c_solvers.py`, `tests/test_packaging_hygiene.py` | **`-415`** | Low | `-2s` |
| **Wave 1B** | **PR-M5-2** | `feat/sketch-m5-corridor-labels-and-mcp-fix` | `G2`, `G3` | `origin/main@8b70860eb08e` | `PR-M5-1` | `src/cktir_flow/sketch/{corridor.py,compiler.py,labels.py,pipeline.py,mcp_server.py}`, `tests/test_sketch_compiler_and_corridor.py`, `tests/test_sketch_symbols_and_svg.py`, `tests/test_sketch_mcp_server.py` | `<= +85` | Low | `<3s` |
| **Wave 2** | **PR-M5-3** | `feat/sketch-m5-sidecar-default-engine-and-ratchets` | `G3`, `G4` | `PR-M5-1`, `PR-M5-2` | None | `src/cktir_flow/{config.py,compiler.py,cli.py}`, `src/cktir_flow/sketch/{geom_export.py,__init__.py}`, `scripts/{eval_sketch_touchstones.py,eval_sketch_live_benchmark.py}`, `tests/{test_sketch_cli_and_lockfile.py,test_sketch_live_benchmark.py,test_sketch_end_to_end.py}`, `README.md`, `docs/{architecture.md,cli-and-exports.md}`, `docs/plans/sketch-m5-slimming-routing-and-sidecar-engine-plan.md` (archive to `docs/plans/archive/`) | `<= +100` | Medium | `<8s` |

- **Forbidden Cross-Writes in Wave 1:** `PR-M5-1` MUST NOT touch `src/cktir_flow/sketch/**`, `config.py`, `compiler.py`, `cli.py`, or `scripts/`; `PR-M5-2` MUST NOT touch `layer_a/**`, `layer_c/**`, `config.py`, `compiler.py`, `cli.py`, `tests/test_packaging_hygiene.py`, or `scripts/`.

---

## 4. Detailed Track Specifications & Explicit Interface Contracts

### PR-M5-1 (`Wave 1A`, parallel with `PR-M5-2`): Retire Orphan `palette.py` & `milp_align.py`
- **Fixes Gap:** `G1`
- **Concrete Steps:**
  1. Verify zero references across `src/`, `scripts/`, and `why250/cktir` before removing `src/cktir_flow/layer_a/palette.py` (`87` LOC) and `tests/test_symbol_palette.py`.
  2. Remove `src/cktir_flow/layer_c/milp_align.py` (`324` LOC) and its re-exports (`MilpAlignResult`, `is_highspy_available`, `solve_vertical_jog_milp`) from `src/cktir_flow/layer_c/__init__.py` (keep `joint_milp_2d.py` and `solvers.py:HighsMilpPlacementSolver` untouched).
  3. Update `tests/test_layer_c_solvers.py`: replace the 3 `milp_align`/`solve_vertical_jog_milp` tests with equivalent checks against `solve_joint_2d_milp` / `FlowSchematicCompiler(solver="milp"|"fast"|"flow")` (retaining determinism, `highspy` fallback/fail-fast, MOSFET lock, and L-BFGS/V3 passive-flip coverage).
  4. Tighten `MAX_SRC_RAW_LOC = 26_000` in `tests/test_packaging_hygiene.py` (updating its docstring to match `26,000`).

### PR-M5-2 (`Wave 1B`, parallel with `PR-M5-1`): `corridor` Aesthetics, Outer Label Fallback & `mcp_server.py` Fix
- **Fixes Gaps:** `G2`, `G3`
- **Explicit Interface Contracts:**
  1. `src/cktir_flow/sketch/corridor.py:route_bounded_corridor`:
     - Raise orthogonal foreign-wire crossing penalty from `cross_pen = 15` to `cross_pen = 80` per crossed foreign segment (`> 4`-grid + `2`-bend detour) so A\* strongly prefers clean perimeter detours around foreign conductors (e.g., `ahuja_ota` `vout` vs `n_g1`).
     - Add a soft adjacency penalty (`adj_pen = 4`) when a step runs colinear at distance `10px` (`1` grid) alongside a foreign wire segment (never blocks routing; breaks ties cleanly toward `>= 20px` breathing room).
     - Keep `max_expanded_nodes = 4000`, `pad_grids`, and `max_bends` semantics strictly deterministic and backward-compatible.
  2. `src/cktir_flow/sketch/compiler.py:compile_sketch`:
     - Populate `FrozenObstacles.existing_wires` with compiled `stubs` (`(snet, (ax, ay, tx, ty))`) and `markers` (`(m.net, (m.anchor[0], m.anchor[1], m.tip[0], m.tip[1]))`) alongside `wires`, preventing `corridor` from routing across already-placed foreign stubs or power/ground marker leads.
  3. `src/cktir_flow/sketch/labels.py`:
     - Extend `_FALLBACK_NUDGES` with a bounded outer clearance ring (`(0, -24), (0, 24), (-24, 0), (24, 0), (-24, -14), (24, -14), (-24, 14), (24, 14), (0, -28), (0, 28)`) triggered strictly when primary + inner ring yield `best_cost >= 10` — leaving all already-clean labels completely unchanged while resolving `miller_ota_rz` `Cc` wire-grazing and `ahuja_ota_24dev` `stub:2 'vbp'` keepout-grazing (`lw_hit: 1 -> 0`).
     - Ensure `labels.py` stays `<= 330 / 400` raw LOC.
  4. `src/cktir_flow/sketch/pipeline.py:apply_label_overrides`:
     - Support relative `{"dx": int, "dy": int}` dicts (optionally with `"anchor"`) in addition to absolute `{"x": int, "y": int}` dicts and `[x, y]` pairs; preserve bit-identical non-label geometry and reject malformed override dicts with `ValueError`.
  5. `src/cktir_flow/sketch/mcp_server.py:SketchMCPServer.call_tool`:
     - In `compile_and_guard`: compute `passive_vals` (`_passive_value_text`), run `solve_cohort_labels(lock, device_values=passive_vals, port_nets=frozenset(sess.module.ports))`, store `lock = replace(lock, labels=labels)` on `sess.lock`, audit with `audit_sketch_lock(sess.module, lock, check_port_terminals=True)` (optionally accepting `check_port_terminals: bool = True` in tool schema), and include `"label_collisions": list(count_label_collisions(lock, lock.labels, port_nets=frozenset(sess.module.ports)))` in the response payload.
     - In `move_labels`: validate non-empty override effect and return updated `label_count`, `label_collisions`, and `violations`.
     - Update `tests/test_sketch_mcp_server.py` to assert that `compile_and_guard` populates non-empty `labels`, `move_labels({"MP1": {"dx": 10, "dy": -10}})` actually shifts `MP1`'s `(x, y)` by `(+10, -10)` while keeping wire segments bit-identical, and `save_lockfile` persists non-empty `"labels"`.

### PR-M5-3 (`Wave 2`, after `PR-M5-1` + `PR-M5-2`): Sidecar-First Default Engine, `ModuleGeometryPlan` Bridge & 12/8 Zero-Defect Ratchets
- **Fixes Gaps:** `G3`, `G4`
- **Explicit Interface Contracts:**
  1. `src/cktir_flow/sketch/geom_export.py` (new slim module, `<= 90` raw LOC, exported via `sketch/__init__.py`):
     - `discover_sketch_sidecar(source_path: Path | None) -> tuple[Literal["geom", "sketch"], Path] | None`:
       - Strip compound suffix `.ckt.json`, `.ckt.jsonc`, `.ckt.yaml`, or generic suffix to obtain `<dir>/<stem>`.
       - Return `("geom", <dir>/<stem>.geom.json)` if present; else `("sketch", <dir>/<stem>.sketch.json)` if present; else `None`.
     - `lock_to_geometry_plan(module: Module, lock: SketchGeometryLock) -> ModuleGeometryPlan`:
       - Convert every non-port `PlacedSketchElement` into `PlacedSymbolPlan(ref, float(x), float(y), orient, role=("instance" if is_instance else "general"), bbox=tuple(float(v) for v in keepout), pins=...)`.
       - Populate `wires` by grouping `lock.wires`, `lock.rails` bus segments, and `lock.stubs` as `tuple[tuple[float, float, float, float], ...]`.
       - Set `grid_step=float(lock.grid_step)` (`10.0`), `geometry_plan_version=2`, `viewbox`, `power_rails`, `ground_rails` (via `classify_rails(module)`), keeping `ModuleGeometryPlan` 100% compatible with `cktir-eda` consumers.
  2. `src/cktir_flow/config.py`:
     - Add `SUPPORTED_ENGINES: frozenset[str] = frozenset({"auto", "sketch", "p1p7"})` and `engine: str = "auto"` field on `FlowConfig` (validated in `__post_init__`).
  3. `src/cktir_flow/compiler.py`:
     - Add `"sketch"` to `SUPPORTED_SOLVERS`.
     - Add helper `_try_compile_sketch_sidecar(module, dc_op=...) -> tuple[SketchGeometryLock, CompiledSchematic] | None` invoked when:
       - `self.config.engine == "sketch"` or `solver == "sketch"` (raises `FileNotFoundError` / `ValueError` if no sidecar exists or audit fails); or
       - `self.config.engine == "auto"` AND `not use_cktir_semantics` AND `s_key not in {"milp", "fast"}` AND `discover_sketch_sidecar(getattr(module, "source_path", None))` returns a sidecar.
     - Wait: keep `compile_with_snapshot(...)` behavior explicit for `P1–P7` callers (returning `(None, compiled)` only when not invoked with snapshot-consuming callers, or dispatching in `compile()` and `compile_geometry()` cleanly while raising `ValueError` if `compile_with_snapshot` is asked explicitly for `engine="sketch"` without a `PassSnapshot`). This guarantees zero breakage for callers expecting a `PassSnapshot` from `compile_with_snapshot`.
     - In `compile_geometry()`: return `lock_to_geometry_plan(module, lock)` when a sidecar is selected in `auto` or `sketch` mode; otherwise keep `geometry_plan_from_snapshot(...)` unchanged.
  4. `src/cktir_flow/cli.py`:
     - Add `--engine` (`default="auto"`, `choices=["auto", "sketch", "p1p7"]`) to `cktir-flow render`.
     - In `_cmd_render`: when `--geom`/`--sketch`/`--save-lock` are omitted and `args.engine != "p1p7"`, check `discover_sketch_sidecar(input_path)` (only when `args.engine == "sketch"` or (`args.engine == "auto"` and not `args.use_cktir_semantics` and `args.solver not in {"milp", "fast"}` and no `--rnl`/`--eda-source`/`--eda-source-dir` snapshot-only export flags are requested)). Dispatch to `_cmd_render_sketch` with the discovered sidecar (auto-setting `geom` or `sketch`).
     - In `_cmd_render_sketch`: pass `device_values` (via `_passive_value_text`) to `solve_cohort_labels`, and pass `check_port_terminals=bool(args.strict)` to `audit_sketch_lock`.
  5. `scripts/eval_sketch_touchstones.py` & `scripts/eval_sketch_live_benchmark.py`:
     - Add the 5 missing signal port `StubSpec` entries in `eval_sketch_touchstones.py` (`current_mirror`: `iref`/`iout`; `ahuja_ota`: `vout`; `miller_ota_rz`: `vout`; `sky130_ctle_5g`: `vop`/`von`; `sar_subblock`: `vtop`).
     - Enable `check_port_terminals=True` in `evaluate_touchstones`, compute `crossings` and `count_label_collisions` in both `eval_sketch_touchstones.py` and `eval_sketch_live_benchmark.py`, and tighten `tests/test_sketch_live_benchmark.py` to assert `crossings == 0`, `total_label_label_overlaps == 0`, and `total_label_wire_hits == 0` across all `8` benchmark circuits (and `tests/test_sketch_end_to_end.py` / touchstone check for all `12` touchstones).
  6. Update `README.md`, `docs/architecture.md`, and `docs/cli-and-exports.md` with the Sidecar-First `--engine {auto,sketch,p1p7}` policy, tightened `26,000` LOC budget, and verified M5 metrics; visually inspect regenerated triptychs (largest improvement, worst regression/smallest gain, and seeded random non-blind circuit per `AGENTS.md`); `git mv` this plan to `docs/plans/archive/`.

---

## 5. Verification Commands, Acceptance Dashboard, Risks & Stop Conditions

```bash
# L1: lint & targeted hygiene/sketch/solver suites
ruff check src tests scripts
pytest -q tests/test_packaging_hygiene.py tests/test_pr5_tooling_and_docs_hygiene.py tests/test_layer_c_solvers.py tests/test_sketch*.py

# L2: 12-touchstone & 8-circuit live benchmark ratchets
python3 scripts/eval_sketch_touchstones.py --out-dir /tmp/m5_touchstones
python3 scripts/eval_sketch_live_benchmark.py --mode fixture --out-dir /tmp/m5_bench

# L3: unified LOC & module-size gate
python3 - << 'EOF'
from pathlib import Path
files = sorted(Path("src/cktir_flow").rglob("*.py"))
total = sum(len(f.read_text(encoding="utf-8").splitlines()) for f in files)
assert total <= 26000, f"LOC cap exceeded: {total} > 26000"
for f in sorted(Path("src/cktir_flow/sketch").glob("*.py")):
    n = len(f.read_text(encoding="utf-8").splitlines())
    assert n <= 400, f"sketch module cap exceeded: {f} has {n} LOC"
print(f"LOC OK: {len(files)} files, {total}/26000 raw LOC (headroom {26000 - total})")
EOF
```

### Before vs. Target Quantitative Acceptance Dashboard

| Metric | Baseline (`8b70860eb08e`) | Milestone M5 Target |
| :--- | :---: | :---: |
| Unified `src/cktir_flow/` raw LOC | `26,068 / 26,250` (`182` headroom) | **`<= 25,850 / 26,000`** (`>= 150` headroom) |
| Orphan zero-caller modules (`palette.py`, `milp_align.py`) | `2` (`411` LOC) | **`0`** |
| `ahuja_ota` foreign wire crossings (`12` touchstones) | `1` | **`0`** (`12/12` at `0`) |
| `label_label_overlaps` (`12` touchstones / `8` bench) | `0` / `0` | **`0` / `0`** |
| `label_wire_hits` (`12` touchstones / `8` bench) | `1` / `1` | **`0` / `0`** (`12/12` & `8/8` at `0`) |
| `MISSING_PORT_TERMINAL` (`12` touchstones / `8` bench) | `5/12` / `0/8` | **`0/12` / `0/8`** |
| `cktir-flow mcp` `move_labels` & saved `labels` | Broken (silent no-op, empty `[]`) | **`100%` working** (`dx`/`dy` & `x`/`y`, non-empty lockfile) |
| Sidecar-first default dispatch (`--engine auto`) | Manual `--geom`/`--sketch` only | **Auto-dispatches** for sidecar circuits; `P1–P7` unchanged otherwise |
| `max_lockfile_rerender_ms` | `11.95 ms` | **`< 20.0 ms`** |

- **Risks & Mitigations:**
  - *Risk 1 (`cross_pen = 80` causes `CORRIDOR_UNROUTABLE` if `max_bends` is tight):* **Mitigation:** `cross_pen` is a soft cost bias (never a hard block), so a crossing path remains selectable if no detour fits within `max_bends` / `pad_grids`. Verified on all `12` touchstones and `8` benchmarks.
  - *Risk 2 (Extended label nudges increase viewbox area utilization drift):* **Mitigation:** Outer ring triggers strictly when `best_cost >= 10` (0 movement for clean labels); assert `area_utilization` stays within `+/-5%` on `ota_5t` and `ahuja_ota_24dev`.
  - *Risk 3 (Auto-dispatch surprises callers requesting `P1–P7` snapshot exports or `use_cktir_semantics=True`):* **Mitigation:** Auto-dispatch triggers only when `engine == "auto"`, `not use_cktir_semantics`, `solver not in {"milp", "fast"}`, and no snapshot-only export flags (`--rnl`, `--eda-source`, `--eda-source-dir`) are set; `--engine p1p7` always bypasses sidecars.
- **Rollback Order:** Reverse DAG revert (`PR-M5-3` → `{PR-M5-2, PR-M5-1}`).
- **Stop Conditions (Return to Plan Gate):** Any `src/cktir_flow/` total exceeds `26,000` after `PR-M5-1`; any `sketch/*.py` exceeds `400` raw LOC; any existing `cktir` host bridge or `20/20` semantics test regresses; or any `CORRIDOR_UNROUTABLE` violation appears on the `12` touchstones / `8` benchmarks.

---

## 6. Independent Per-Track Handoff Packets

```text
Track / Wave: PR-M5-1 (Wave 1A — parallel with PR-M5-2)
Repository & branch: why250/cktir-flow, refactor/m5-retire-orphan-palette-and-milp1d, base origin/main@8b70860eb08e
Plan path: docs/plans/sketch-m5-slimming-routing-and-sidecar-engine-plan.md
Allowed write-set: delete src/cktir_flow/layer_a/palette.py, src/cktir_flow/layer_c/milp_align.py, tests/test_symbol_palette.py; edit src/cktir_flow/layer_c/__init__.py, tests/test_layer_c_solvers.py, tests/test_packaging_hygiene.py
Forbidden shared files: src/cktir_flow/sketch/**, config.py, compiler.py, cli.py, scripts/**
LOC target & stop conditions: -415 raw LOC; tighten MAX_SRC_RAW_LOC to 26_000; stop if any caller outside deleted tests fails to import
Verification commands: ruff check src tests scripts && pytest -q tests/test_packaging_hygiene.py tests/test_layer_c_solvers.py
```

```text
Track / Wave: PR-M5-2 (Wave 1B — parallel with PR-M5-1)
Repository & branch: why250/cktir-flow, feat/sketch-m5-corridor-labels-and-mcp-fix, base origin/main@8b70860eb08e
Plan path: docs/plans/sketch-m5-slimming-routing-and-sidecar-engine-plan.md
Allowed write-set: src/cktir_flow/sketch/{corridor.py,compiler.py,labels.py,pipeline.py,mcp_server.py}, tests/{test_sketch_compiler_and_corridor.py,test_sketch_symbols_and_svg.py,test_sketch_mcp_server.py}
Forbidden shared files: layer_a/**, layer_c/**, config.py, compiler.py, cli.py, tests/test_packaging_hygiene.py, scripts/**
+LOC quota & stop conditions: <= +85 raw LOC (every sketch module <= 400); stop if any corridor becomes unroutable or MCP move_labels fails to shift coordinates
Verification commands: ruff check src tests scripts && pytest -q tests/test_sketch*.py
```

```text
Track / Wave: PR-M5-3 (Wave 2 — after PR-M5-1 & PR-M5-2)
Repository & branch: why250/cktir-flow, feat/sketch-m5-sidecar-default-engine-and-ratchets, base origin/main@<post_wave1_sha>
Plan path: docs/plans/sketch-m5-slimming-routing-and-sidecar-engine-plan.md
Allowed write-set: src/cktir_flow/{config.py,compiler.py,cli.py}, src/cktir_flow/sketch/{geom_export.py,__init__.py}, scripts/{eval_sketch_touchstones.py,eval_sketch_live_benchmark.py}, tests/{test_sketch_cli_and_lockfile.py,test_sketch_live_benchmark.py,test_sketch_end_to_end.py}, README.md, docs/{architecture.md,cli-and-exports.md}, docs/plans/sketch-m5-slimming-routing-and-sidecar-engine-plan.md (git mv to archive/)
Forbidden shared files: layer_a/**, layer_b/**, layer_c/**, layer_d/**, pyproject.toml
+LOC quota & stop conditions: <= +100 raw LOC (unified <= 26,000); stop if any of 12 touchstones / 8 benchmarks reports crossing > 0, ll_ov > 0, lw_hit > 0, or MISSING_PORT_TERMINAL
Verification commands: ruff check src tests scripts && pytest -q tests/test_packaging_hygiene.py tests/test_pr5_tooling_and_docs_hygiene.py tests/test_sketch*.py && python3 scripts/eval_sketch_touchstones.py --out-dir /tmp/m5_touchstones && python3 scripts/eval_sketch_live_benchmark.py --mode fixture --out-dir /tmp/m5_bench
```

---

## Erratum (Verified in Milestone M6)

- **Section 1 (`G1`) dead-code audit correction:** `src/cktir_flow/layer_c/milp_align.py` was **not** an orphan module. The module-name grep used when drafting M5 missed its package re-export import (`from ..layer_c import solve_vertical_jog_milp`), which is actively called by `src/cktir_flow/layer_b/p4_placement.py:10,335,369`. `PR-M5-1` (`#180`) correctly retired only `src/cktir_flow/layer_a/palette.py` and kept `layer_c/milp_align.py` and `MAX_SRC_RAW_LOC = 26,250`. Milestone M6 (`PR-M6-2`) adds an AST-based import-graph guard (`test_every_src_module_is_imported_somewhere`) so future orphan-module claims are evidence-based.
