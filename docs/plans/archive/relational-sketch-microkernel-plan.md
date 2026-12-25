# Relational Schematic Sketch & Deterministic Micro-Kernel Implementation Plan

- **Status:** `Draft (Plan Gate)`
- **Target Repositories & Compatibility:** `why250/cktir` (`>= 4.1.0`, `API_VERSION == 2`) + `why250/cktir-flow` (`v0.28.0+`)
- **Pinned Baselines (verified `2026-12-24`):**
  - `why250/cktir-flow`: `origin/main@440697ae5c1f` (`v0.28.0`, post-PR `#148`; `96` Python modules in `src/cktir_flow/`, `25,902 / 26,250` raw LOC [`348` LOC headroom], `74` test files, `0` open PRs).
  - `why250/cktir`: `origin/main@e74e2d008fbc` (`v6.0.0`; `48` Python modules in `src/cktir/`, `Ring-1 = 9,207 / 9,240` non-blank LOC [`33` LOC headroom], `Ring-2 = 2,230 / 2,260`, `src/cktir/schematic/_audit.py = 288 / 600` non-blank LOC, `0` open PRs).
- **Workflow Revision:** `why250/cktir@e74e2d008fbc` (`docs/development-workflow.md`, `docs/improvement-plan-template.md`)
- **Companion Charter:** [`docs/papers/relational-schematic-sketch-and-microkernel-charter.md`](../papers/relational-schematic-sketch-and-microkernel-charter.md)

> **Objective:** Unlock theme-neutral, `<tspan>`-aware zero-trust SVG connectivity auditing in `why250/cktir` (**Wave 0A**), establish a dual-bucket transitional LOC ratchet and typed `10*Z^2` contracts in `why250/cktir-flow` (**Wave 0B**), implement the isolated clean-room `src/cktir_flow/sketch/` deterministic micro-kernel (including single-net bounded read-only `corridor` routing) in three disjoint parallel tracks (**Waves 1A–1C**), and evaluate headless synthesis plus `< 20 ms` bidirectional `*.geom.json` lockfile re-rendering across 12 non-blind canonical analog/RF touchstones (**Wave 2**).

---

## 1. Problem, Code-Audited Gaps, Goals, and Non-Goals

### 1.1 Code-Audited Gaps (Verified on `origin/main`)

| ID | Gap Area | Current Code Evidence (`file:symbol`) | Target Production Standard |
| :--- | :--- | :--- | :--- |
| **G1** | Theme-coupled host SVG audit & `<tspan>` truncation | `why250/cktir`: `src/cktir/schematic/_audit.py:audit_svg_connectivity` (L88–125, L242–255) matches only `fill == "#ecfeff"` pills, `stroke == "#dc2626"` rails, `port-badge` polygons, and flat `child.text`. | Recursive `"".join(el.itertext()).strip()` with anti-spoofing attribute checks, plus semantic `net-stub`, `power-rail`, `rail power/ground`, and `port` recognition alongside 100% legacy compatibility. |
| **G2** | Insufficient raw LOC headroom for dual-stack coexistence | `tests/test_packaging_hygiene.py:MAX_SRC_RAW_LOC` (L16) enforces a single `26,250` cap; current `src/cktir_flow/` is `25,902` (`348` LOC headroom), whereas retiring the `1,623`-LOC `semantic_plan` stack requires parity first. | Dual-bucket transitional ratchet: `MAX_LEGACY_SRC_RAW_LOC = 26_250` (excluding `sketch/`) + `MAX_SKETCH_RAW_LOC = 2_000` (`<= 400` raw LOC/module) until `semantic_plan` retires. |
| **G3** | Off-lattice Layer A pins & unconditional clutter | `src/cktir_flow/layer_a/primitives.py:draw_mosfet` (L46–53, L78–87, L100–104), `draw_two_terminal` (L124–125, L175–176), and `src/cktir_flow/config.py:GRID_UNIT` (L8) place terminals at `±16`/`±34` on `GRID_UNIT = 20`, always draw dashed bulk lines, and emit flat non-subscript text. | Clean-room $\Lambda = 10\mathbb{Z}^2$ exact-on-lattice symbol table (`sketch/symbols.py`), implicit default bulk rendering, monochrome stroke hierarchy, and role-based `<tspan>` mathematical typography. |
| **G4** | Narrow ordinal `plan.json` bottleneck & manual-only cross-stage routing | `src/cktir_flow/layer_b/semantic_plan.py:SemanticDeviceSlot` & `p4_semantic.py:place_from_semantic_plan` expose only `(col, tier, flip_x)`; manual-only `via` routes on cross-stage feedback loops trigger avoidable retry turns on `FOREIGN_BODY_OR_PIN_CROSSING`. | Six orthogonal relational primitives (`branch`, `mirror`, `place`, `rail`, `route`, `stub`) including `route(kind="corridor")` for single-net bounded read-only obstacle detours preserving Strict Locality. |
| **G5** | Write-only geometry output & missing cohort label solver | `src/cktir_flow/compiler.py:ModuleGeometryPlan` (L38–51) is emit-only v1 output without lockfile load/re-render or frozen-topology symmetry-cohort label placement. | Bidirectional `SketchGeometryLock` (`*.geom.json`, convertible to v1 `ModuleGeometryPlan`), `< 20 ms` zero-token re-render, and frozen-topology symmetric label placement. |
| **G6** | Non-local silent rerouting instead of constructive errors | `src/cktir_flow/layer_b/__init__.py:_run_p4_to_p7` triggers global band offsets, pitch stepping, MILP alignment, and rip-up A\* rerouting on local edits. | Zero-heuristic `guard.py` returning coordinate-grounded counterexamples (`OFF_LATTICE_COORD`, `KEEP_OUT_COLLISION`, `FOREIGN_BODY_OR_PIN_CROSSING`, `UNDECLARED_WIRE_SHORT_OR_TAP`, `SVS_NET_DIFF`) with zero global mutation. |

### 1.2 Goals and Non-Goals

- **In Scope (Goals):**
  - Land `PR-0A` in `why250/cktir` first/in parallel to unblock `<tspan>` and monochrome textbook SVG auditing under `API_VERSION == 2`.
  - Implement and test the entire `src/cktir_flow/sketch/` micro-kernel cleanly isolated from legacy `layer_a..d`.
  - Provide a headless synthesis & touchstone benchmark script (`scripts/eval_sketch_touchstones.py`) proving end-to-end zero-trust connectivity, compactness, Strict Locality, and `< 20 ms` lockfile re-rendering on 12 non-blind canonical analog/RF circuits.
- **Out of Scope (Non-Goals):**
  - Zero behavior changes to `src/cktir_flow/layer_a/`, `layer_b/`, `layer_c/`, `layer_d/`, `export/`, or `cli.py` in this Milestone.
  - Zero deletion of `semantic-layout-plan-v1..v3` (`1,623` raw LOC) in this Milestone; retirement executes in a follow-up Milestone once `sketch/` demonstrates parity on flat and hierarchical benchmarks.
  - Zero new runtime dependencies in `pyproject.toml` (`cktir>=4.1.0` and Python stdlib only inside `sketch/`).
  - Zero `API_VERSION` break (`API_VERSION == 2` remains intact).
  - Zero `cktir-eda` PR required in this Milestone (`SketchGeometryLock.to_v1_geometry_plan()` preserves compatibility with existing v1 `ModuleGeometryPlan` consumers).

---

## 2. Hard Invariants & Aggregate LOC Budget (`>= 20%` Safety Buffer)

1. **Apache-2.0 Clean-Room & Anti-Patch Discipline:** All symbol paths, geometry tables, typography rules, and routing logic are authored clean-room from first principles. Zero hardcoded circuit IDs, zero narrow device-count branches, and zero blind held-out circuit IDs (`heldout=49`) anywhere in code, tests, or PR evidence.
2. **Exact Lattice & Strict Locality Invariants:** Every placed pin, route vertex, tap junction, and stub anchor lies strictly on $\Lambda = 10\mathbb{Z}^2$. Calling `compile_sketch` or `route_bounded_corridor` **never** mutates previously placed devices, foreign pins, or already-committed wire segments.
3. **Host Audit Anti-Spoofing Invariant (`PR-0A`):** Optional `data-net` / `data-port` attributes in `_audit.py` may never override visible rendered text unless `attr_val.replace("_", "") == visible_text.replace("_", "")`.
4. **LOC Budget Allocation Table (Verified `>= 20%` Safety Buffer):**

| Repository & Budget Bucket | Current Baseline | Ceiling | Allocated Sum of Track Quotas | Remaining Safety Buffer |
| :--- | :---: | :---: | :---: | :---: |
| `why250/cktir` Ring-1 (non-blank LOC) | `9,207` | `9,240` | `<= +22` (`PR-0A`) | `>= 11` (`33.3%` of `33` available) |
| `why250/cktir-flow` Legacy Bucket (`src/cktir_flow/` excl. `sketch/`) | `25,902` | `26,250` (`MAX_LEGACY_SRC_RAW_LOC`) | `+0` (strictly frozen across all waves) | `348` (`100%` preserved) |
| `why250/cktir-flow` Sketch Bucket (`src/cktir_flow/sketch/**/*.py`) | `0` | `2,000` (`MAX_SKETCH_RAW_LOC`, `<= 400`/module) | `230 + 470 + 440 + 220 + 240 = 1,600` | `400` (`20.0%` buffer) |

> **Transitional Ratchet Exit Condition:** Dual-bucket enforcement in `tests/test_packaging_hygiene.py` stays strictly bounded to `MAX_LEGACY_SRC_RAW_LOC = 26_250` + `MAX_SKETCH_RAW_LOC = 2_000`. Once a follow-up parity & retirement Milestone removes the `1,623`-LOC `semantic_plan` stack (`semantic_plan.py`, `semantic_plan_io.py`, `p4_semantic.py`, `plan_overrides.py`, `plan_flows.py`, `rulebook.py`), `test_packaging_hygiene.py` collapses back to the single unified `MAX_SRC_RAW_LOC <= 26_250` ceiling.

---

## 3. Parallel-First Wave DAG & Disjoint Write-Set Matrix

```mermaid
flowchart TD
    P0A["Wave 0A: PR-0A (why250/cktir)<br/>_audit.py tspan & theme-neutral"]
    P0B["Wave 0B: PR-0B (why250/cktir-flow)<br/>sketch/types.py + geom_table.py & dual-bucket LOC ratchet"]
    P1A["Wave 1A: PR-1A (why250/cktir-flow)<br/>symbols + labels + monochrome SVG"]
    P1B["Wave 1B: PR-1B (why250/cktir-flow)<br/>algebra compiler + bounded corridor"]
    P1C["Wave 1C: PR-1C (why250/cktir-flow)<br/>constructive guard + SVS diff"]
    P2["Wave 2: PR-2 (why250/cktir-flow)<br/>priors + headless pipeline + 12-circuit eval"]

    P0A --> P1A
    P0B --> P1A
    P0B --> P1B
    P0B --> P1C
    P0A --> P2
    P1A --> P2
    P1B --> P2
    P1C --> P2
```

| Wave | PR | Repo & Branch | Fixes | Depends On | Parallel With | Allowed Write-Set (Disjoint Within Wave) | +LOC Quota | Risk | CI Impact |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: | :---: | :--- |
| **Wave 0A** | **PR-0A** | `cktir` `feat/svg-audit-tspan-theme-neutral` | `G1` | `origin/main@e74e2d008fbc` | `PR-0B` | `src/cktir/schematic/_audit.py`, `tests/test_svg_audit_theme_neutral.py` | `<= +22` nb src | Low | `+5s` |
| **Wave 0B** | **PR-0B** | `cktir-flow` `feat/sketch-wave0-contracts-and-ratchet` | `G2`, `G3`–`G5` contracts | `origin/main@440697ae5c1f` | `PR-0A` | `src/cktir_flow/sketch/__init__.py`, `src/cktir_flow/sketch/types.py`, `src/cktir_flow/sketch/geom_table.py`, `tests/test_packaging_hygiene.py`, `tests/test_sketch_types.py` | `<= +230` sketch (`0` legacy) | Low | `+5s` |
| **Wave 1A** | **PR-1A** | `cktir-flow` `feat/sketch-symbols-and-razavi-svg` | `G3`, `G5` | `PR-0A`, `PR-0B` | `PR-1B`, `PR-1C` | `src/cktir_flow/sketch/symbols.py`, `src/cktir_flow/sketch/labels.py`, `src/cktir_flow/sketch/render_svg.py`, `tests/test_sketch_symbols_and_svg.py` | `<= +470` sketch (`0` legacy) | Medium | `+10s` |
| **Wave 1B** | **PR-1B** | `cktir-flow` `feat/sketch-algebra-and-corridor-router` | `G4` | `PR-0B` | `PR-1A`, `PR-1C` | `src/cktir_flow/sketch/compiler.py`, `src/cktir_flow/sketch/corridor.py`, `tests/test_sketch_compiler_and_corridor.py` | `<= +440` sketch (`0` legacy) | Medium | `+10s` |
| **Wave 1C** | **PR-1C** | `cktir-flow` `feat/sketch-constructive-guard` | `G6` | `PR-0B` | `PR-1A`, `PR-1B` | `src/cktir_flow/sketch/guard.py`, `tests/test_sketch_guard.py` | `<= +220` sketch (`0` legacy) | Low | `+8s` |
| **Wave 2** | **PR-2** | `cktir-flow` `feat/sketch-headless-synthesis-and-eval` | Integration | `PR-0A`, `PR-1A`, `PR-1B`, `PR-1C` | None | `src/cktir_flow/sketch/priors.py`, `src/cktir_flow/sketch/pipeline.py`, `src/cktir_flow/sketch/__init__.py`, `scripts/eval_sketch_touchstones.py`, `tests/test_sketch_end_to_end.py` | `<= +240` sketch (`0` legacy) | Medium | `+15s` |

---

## 4. Detailed Track Specifications & Exact Interface Contracts

### PR-0A (`Wave 0A`, `why250/cktir`): Theme-Neutral & `<tspan>`-Aware Zero-Trust SVG Audit
- **Fixes Gap:** `G1`
- **Branch & Base:** `feat/svg-audit-tspan-theme-neutral` from `origin/main@e74e2d008fbc`
- **Allowed Write-Set:** `src/cktir/schematic/_audit.py`, `tests/test_svg_audit_theme_neutral.py`
- **Forbidden Shared Files:** All other `src/cktir/**` files (especially `Ring-2` and `api.py`), `docs/architecture.md`, `tests/test_v32_architecture_guardrails.py`.
- **`+LOC` Quota:** `<= +22` net non-blank lines in `src/cktir/schematic/_audit.py` (keeps `Ring-1 <= 9,229 / 9,240`).
- **Interface & Anti-Spoofing Contract:**
  - Add compact helper `_vis_label(el: ET.Element, attr: str = "") -> str`:
    - Computes `vis = "".join(el.itertext()).strip()`.
    - When `attr` is provided and `raw = el.attrib.get(attr, "").strip()` is non-empty, returns `raw` **if and only if** `raw.replace("_", "") == vis.replace("_", "")` (allowing `v_bp` rendered visually as `vbp` subscript without underscores while blocking spoofed hidden labels). Otherwise returns `vis`.
  - Add compact helper `_elem_segs(el: ET.Element) -> list[tuple[float, float, float, float]]` handling both `<path d="...">` and `<line x1 y1 x2 y2>`.
  - Recognize semantic SVG classes alongside legacy tokens (100% backward compatible):
    - Stub labels: `<g class="net-stub">` (wire segments added to `wire_segs`; `<text>` extracted via `_vis_label(child, "data-net")` anchored on nearest endpoint inside the group) alongside legacy `#ecfeff` capsule rects.
    - Power/ground rails: `<g class="power-rail">`, `<path class="power-rail">`, and `<g class="rail power|ground">` (segments added to `wire_segs`, labels via `_vis_label(el, "data-net")`) alongside legacy `#dc2626` paths and red `<text>`.
    - Ports: `<g class="port">` with `<circle cx cy>` or lead endpoint as anchor and `_vis_label(child, "data-port")` alongside legacy `<g class="port-badge">` polygons.
- **Risk & Mitigation:** Risk — over-permissive matching could hide real opens or allow hidden-attribute spoofing. Mitigation — unit tests include (a) valid `<tspan>` subscript pass, (b) pill-free `net-stub` / monochrome `power-rail` / hollow `port` pass, (c) genuine open detection, and (d) negative spoofing test where `data-net="GOOD"` wraps visible text `"BAD"` and must fail/ignore `data-net`.
- **Verification Commands & DoD:**
  ```bash
  ruff check src tests
  PYTHONPATH=src pytest -q tests/test_svg_audit_theme_neutral.py tests/test_visual_net_tiers_and_array_audit.py tests/test_v32_architecture_guardrails.py
  ```
  - `Ring-1 <= 9,240` non-blank LOC, `test_svg_audit_theme_neutral.py` passes all positive and negative spoofing cases, existing audit tests pass unchanged.
  - **Cross-Repo CI Sync:** After `PR-0A` merges into `why250/cktir@main`, confirm `why250/cktir-flow` CI installs `cktir@main` (or cut a `cktir` patch release, e.g., `v6.0.1`) before opening `PR-1A` so `<tspan>` and theme-neutral `audit_svg_connectivity` checks run identically locally and in CI.

### PR-0B (`Wave 0B`, `why250/cktir-flow`): Dual-Bucket LOC Ratchet, `sketch/` Types & Shared Geometry Table
- **Fixes Gap:** `G2` + defines shared Wave 1 type and exact-lattice geometry contracts (unblocking true zero-coupling parallelism across `PR-1A`, `PR-1B`, and `PR-1C`)
- **Branch & Base:** `feat/sketch-wave0-contracts-and-ratchet` from `origin/main@440697ae5c1f`
- **Allowed Write-Set:** `src/cktir_flow/sketch/__init__.py`, `src/cktir_flow/sketch/types.py`, `src/cktir_flow/sketch/geom_table.py`, `tests/test_packaging_hygiene.py`, `tests/test_sketch_types.py`
- **Forbidden Shared Files:** All `src/cktir_flow/{layer_a,layer_b,layer_c,layer_d,export}/**`, `cli.py`, `compiler.py`, `pyproject.toml`.
- **`+LOC` Quota:** `<= +230` raw LOC in `src/cktir_flow/sketch/`; `0` raw LOC in legacy bucket.
- **Interface & Schema Contracts (`src/cktir_flow/sketch/types.py` & `geom_table.py`):**
  - `GRID_STEP: int = 10`
  - `Orient = Literal["R0", "MY", "R90", "R180", "R270", "MX"]`
  - Frozen dataclasses: `PlacedSketchElement`, `BranchSpec`, `MirrorSpec`, `PlaceSpec`, `RailSpec`, `RouteSpec`, `StubSpec`, `SketchSpec`, `GuardViolation`, `LabelPlacement`, `SketchGeometryLock`.
  - `RouteSpec` supports `kind: Literal["direct", "ortho", "trunk", "diode", "corridor"]`, `side: Literal["auto", "top", "bottom", "left", "right"] = "auto"`, `pad_grids: int = 4`, `max_bends: int = 4`, plus optional `via`, `taps`, and `diode_side`.
  - `SketchGeometryLock` implements `.to_dict() -> dict[str, Any]`, `.from_dict(data: Mapping[str, Any]) -> SketchGeometryLock`, and `.to_v1_geometry_plan() -> ModuleGeometryPlan` (preserving compatibility with `cktir-eda`).
  - `src/cktir_flow/sketch/geom_table.py` exports pure-data `SymbolGeometry` plus `resolve_symbol_geometry(kind: str, orient: Orient = "R0", *, explicit_bulk: bool = False) -> SymbolGeometry` (exact pin offsets on $10\mathbb{Z}^2$ and body keepout boxes across all `D4` orientations: `NMOS`/`PMOS`/`BJT` channel eccentricity `+10` in `R0` / `-10` in `MY`, height `40`; 2-terminal passives span `40` centered at `(0, 0)`). Placing this pure-data lookup table in `PR-0B` lets `PR-1A` (`symbols.py` SVG paths), `PR-1B` (`compiler.py`/`corridor.py`), and `PR-1C` (`guard.py`) run in strict parallel with a single source of truth.
  - `tests/test_packaging_hygiene.py` defines `MAX_LEGACY_SRC_RAW_LOC = 26_250`, `MAX_SKETCH_RAW_LOC = 2_000`, `MAX_SKETCH_MODULE_RAW_LOC = 400`, replacing `test_src_total_raw_loc_budget` with `test_src_legacy_raw_loc_budget` and `test_sketch_subpackage_loc_and_module_budget`.
- **Verification Commands & DoD:**
  ```bash
  ruff check src tests scripts
  pytest -q tests/test_packaging_hygiene.py tests/test_sketch_types.py
  ```
  - Round-trip `SketchGeometryLock.from_dict(lock.to_dict()) == lock` passes; dual-bucket LOC tests pass with `legacy <= 26,250` and `sketch <= 2,000`.

### PR-1A (`Wave 1A`, `why250/cktir-flow`): Exact-on-Lattice Symbols, Cohort Labels & Monochrome SVG Renderer
- **Fixes Gap:** `G3`, `G5` (render half)
- **Branch & Base:** `feat/sketch-symbols-and-razavi-svg` from post-`PR-0B` `origin/main` (requires `PR-0A` in `cktir` for full `<tspan>` audit pass)
- **Allowed Write-Set:** `src/cktir_flow/sketch/symbols.py`, `src/cktir_flow/sketch/labels.py`, `src/cktir_flow/sketch/render_svg.py`, `tests/test_sketch_symbols_and_svg.py`
- **Forbidden Shared Files:** `sketch/types.py`, `sketch/geom_table.py`, `sketch/compiler.py`, `sketch/corridor.py`, `sketch/guard.py`, `sketch/__init__.py`, all legacy `src/cktir_flow/*`.
- **`+LOC` Quota:** `<= +470` raw LOC (`<= 400` per module).
- **Interface Contracts:**
  - `sketch/symbols.py` consumes `resolve_symbol_geometry` from `sketch/geom_table.py` and emits pure monochrome SVG path/glyph primitives aligned strictly to those $10\mathbb{Z}^2$ terminals.
  - `split_math_identifier(raw: str, role: Literal["device", "net", "power", "port"]) -> tuple[str, str]` — strips leading SPICE `X` prefix in display text for `device` role only; returns `(stem, subscript)` for italic stem + upright `0.75em` `<tspan>` subscript. **Character-Preservation Invariant (`net`/`port`/`power`):** for non-device roles, ONLY split stem vs. subscript (stripping `_` if needed) and NEVER rewrite or substitute characters (e.g., never rewrite `vinp` to `v_in+`), guaranteeing `raw.replace("_", "") == vis.replace("_", "")` under `PR-0A`'s `_vis_label` anti-spoofing check.
  - `solve_cohort_labels(lock: SketchGeometryLock) -> tuple[LabelPlacement, ...]` — freezes all placed elements and wire segments; chooses symmetric inner/outer clear pockets for mirrored cohorts minimizing `<tspan>` bbox collisions with wires, dots, and other labels.
  - `render_sketch_svg(module: Module, lock: SketchGeometryLock, *, dc_op: Mapping[str, float] | None = None, show_values: bool = False) -> CompiledSchematic` — emits monochrome SVG with merged colinear net `<path>` subpaths, branch-contact dots strictly for degree `>= 3`, implicit default bulk suppression, `class="net-stub"` / `class="power-rail"` / `class="port"` semantic groups, and SVG `<title>` parameter tooltips.
- **Verification Commands & DoD:**
  ```bash
  ruff check src tests scripts
  pytest -q tests/test_sketch_symbols_and_svg.py tests/test_packaging_hygiene.py
  ```
  - Every symbol pin across all supported kinds and `D4` orientations satisfies `x % 10 == 0 and y % 10 == 0`; emitted SVGs pass `cktir.schematic.audit_svg_connectivity` with `opens == ()`, `shorts == ()`, `floating_ports == ()`.

### PR-1B (`Wave 1B`, `why250/cktir-flow`): Relational Sketch Compiler & Bounded Read-Only Corridor Router
- **Fixes Gap:** `G4`
- **Branch & Base:** `feat/sketch-algebra-and-corridor-router` from post-`PR-0B` `origin/main`
- **Allowed Write-Set:** `src/cktir_flow/sketch/compiler.py`, `src/cktir_flow/sketch/corridor.py`, `tests/test_sketch_compiler_and_corridor.py`
- **Forbidden Shared Files:** `sketch/types.py`, `sketch/geom_table.py`, `sketch/symbols.py`, `sketch/labels.py`, `sketch/render_svg.py`, `sketch/guard.py`, `sketch/__init__.py`, all legacy `src/cktir_flow/*`.
- **`+LOC` Quota:** `<= +440` raw LOC (`<= 400` per module).
- **Interface Contracts:**
  - `compile_sketch(module: Module, sketch: SketchSpec) -> tuple[SketchGeometryLock, tuple[GuardViolation, ...]]` — compiles `branch` (with automatic MOS `±10` eccentric axis alignment), `mirror` (exact reflection across `symmetry_x`, toggling `R0 <-> MY`), `place` (lattice point or relative `align_pin`), `rail` (horizontal bus with auto-taps), `route` (`direct` / `ortho` / `trunk` / `diode` / `corridor`), and `stub`.
  - `route_bounded_corridor(src: tuple[int, int], dst: tuple[int, int], *, obstacles: FrozenObstacles, net: str, side: str = "auto", pad_grids: int = 4, max_bends: int = 4) -> tuple[tuple[int, int, int, int], ...] | GuardViolation` — deterministic orthogonal A\* on the $10\mathbb{Z}^2$ sub-grid strictly bounded by `(min_x - pad, min_y - pad, max_x + pad, max_y + pad)` (or outer perimeter feedback band `30–40` units outside placed keepouts when `side` is `"top"|"bottom"|"left"|"right"`). Treats all placed keepouts, foreign pins, and existing segments as **read-only frozen obstacles**. Returns `GuardViolation` cleanly if no path exists within `max_bends`.
- **Risk & Mitigation:** Risk — corridor search could become slow on huge grids or silently hug foreign wires. Mitigation — search strictly on coarse $10\mathbb{Z}^2$ lattice within bounded envelope, deterministic tie-breaking, hard `max_expanded_nodes` cap, and `0` mutation of `obstacles`.
- **Verification Commands & DoD:**
  ```bash
  ruff check src tests scripts
  pytest -q tests/test_sketch_compiler_and_corridor.py tests/test_packaging_hygiene.py
  ```
  - Tests prove: (a) `branch` MOS+passive stack achieves 0-jog vertical collinearity, (b) `mirror` achieves exact pixel-level symmetry (`x_l + x_r == 2 * symmetry_x`), (c) `corridor` detours around a blocking device within `pad_grids=4, max_bends=4` while leaving input `obstacles` bit-identical, and (d) an impossible wall returns a constructive `GuardViolation` instead of looping or ripping up wires.

### PR-1C (`Wave 1C`, `why250/cktir-flow`): Constructive Invariant Guard & Union-Find SVS Diff
- **Fixes Gap:** `G6`
- **Branch & Base:** `feat/sketch-constructive-guard` from post-`PR-0B` `origin/main`
- **Allowed Write-Set:** `src/cktir_flow/sketch/guard.py`, `tests/test_sketch_guard.py`
- **Forbidden Shared Files:** `sketch/types.py`, `sketch/geom_table.py`, `sketch/symbols.py`, `sketch/labels.py`, `sketch/render_svg.py`, `sketch/compiler.py`, `sketch/corridor.py`, `sketch/__init__.py`, all legacy `src/cktir_flow/*`.
- **`+LOC` Quota:** `<= +220` raw LOC.
- **Interface Contracts:**
  - `audit_sketch_lock(module: Module, lock: SketchGeometryLock) -> tuple[GuardViolation, ...]` — checks:
    1. `OFF_LATTICE_COORD`: any pin/segment/stub/tap not divisible by `10`;
    2. `KEEP_OUT_COLLISION`: overlapping symbol keepout boxes (citing both refs + overlap bbox);
    3. `FOREIGN_BODY_OR_PIN_CROSSING`: wire crossing unrelated device keepout or foreign-net pin (citing crossing coords + safe offset hint);
    4. `UNDECLARED_WIRE_SHORT_OR_TAP`: colinear segment overlap or foreign-net contact without declared tap/junction;
    5. `SVS_NET_DIFF`: union-find connectivity check against `module` (including implicit default bulk ties) returning exact floating/missing/shorted `ref.pin` endpoints.
- **Verification Commands & DoD:**
  ```bash
  ruff check src tests scripts
  pytest -q tests/test_sketch_guard.py tests/test_packaging_hygiene.py
  ```
  - One targeted positive control + one injected counterexample test for each of the 5 violation codes.

### PR-2 (`Wave 2`, `why250/cktir-flow`): Priors, Headless Synthesis Loop, Lockfile Re-Render & 12-Circuit Touchstone Eval
- **Depends On:** `PR-0A`, `PR-1A`, `PR-1B`, `PR-1C` merged
- **Branch & Base:** `feat/sketch-headless-synthesis-and-eval` from post-Wave-1 `origin/main`
- **Allowed Write-Set:** `src/cktir_flow/sketch/priors.py`, `src/cktir_flow/sketch/pipeline.py`, `src/cktir_flow/sketch/__init__.py`, `scripts/eval_sketch_touchstones.py`, `tests/test_sketch_end_to_end.py`
- **Forbidden Shared Files:** All legacy `src/cktir_flow/{layer_a,layer_b,layer_c,layer_d,export}/**`, `cli.py`, `pyproject.toml`.
- **`+LOC` Quota:** `<= +240` raw LOC in `src/cktir_flow/sketch/`.
- **Interface Contracts:**
  - `extract_synthesis_priors(module: Module) -> dict[str, Any]` — reuses `cktir.motifs.classify_rails`, `detect_motifs`, `cktir.semantics.build_signal_graph`, and `cktir.schematic.api.classify_visual_nets` to emit a compact deterministic summary (rails, motifs, Tier-1/2/3 nets, port causality).
  - `synthesize_sketch_loop(module: Module, transport: Callable[[dict[str, Any]], Mapping[str, Any]], *, max_repairs: int = 2) -> tuple[SketchGeometryLock, CompiledSchematic, tuple[GuardViolation, ...]]` — runs generate -> `compile_sketch` -> `audit_sketch_lock` -> constructive feedback repair (`<= max_repairs`) -> frozen-topology `solve_cohort_labels` -> `render_sketch_svg`.
  - `render_from_lockfile(module: Module, lock_path: Path, *, dc_op: Mapping[str, float] | None = None) -> CompiledSchematic` — loads `*.geom.json` deterministically (`< 20 ms`, zero LLM tokens), validates via `audit_sketch_lock`, and renders SVG.
  - `scripts/eval_sketch_touchstones.py` evaluates **12 non-blind canonical circuits**: `current_mirror`, `ota_5t`, `folded_cascode_ota`, `ahuja_ota`, `miller_ota_rz`, `strongarm_comp`, `bandgap_startup`, `sg13g2_lc_vco`, `sg13g2_loop_filter`, `sky130_ctle_5g`, `sky130_ldo_hv18`, and `sar_subblock` (exact module fixture list pinned in `tests/` without vendoring CC0 or held-out data).
- **Verification Commands & DoD:**
  ```bash
  ruff check src tests scripts
  pytest -q tests/test_sketch_end_to_end.py tests/test_packaging_hygiene.py
  python scripts/eval_sketch_touchstones.py --out-dir /tmp/sketch_eval
  ```
  - Passes all metrics in Section 5 below.

---

## 5. Quantitative Acceptance Dashboard, Verification Plan, Rollback & Stop Conditions

| Metric | Baseline (`440697ae5c1f` / `v0.28.0`) | Target After `PR-0A`–`PR-2` | Verification Layer |
| :--- | :---: | :---: | :--- |
| Host `_audit.py` `<tspan>` & theme-neutral SVG audit | Legacy `#ecfeff`/`#dc2626`/`child.text` only | `100%` pass + anti-spoofing negative control | L1 (`PR-0A`) |
| Off-lattice symbol pins in `sketch/` | `±16`/`±34` on `GRID_UNIT = 20` | **`0`** (`100%` on $10\mathbb{Z}^2$) | L1 (`PR-1A`) |
| `audit_svg_connectivity` + `audit_sketch_lock` on 12 touchstones | N/A (`sketch/` absent) | **`12 / 12`** (`0` opens / `0` shorts / `0` crossings / `0` overlaps) | L2 + L3 (`PR-2`) |
| Average constructive-guard repair turns | N/A | **`<= 2.0`** turns (mocked & live smoke) | L3 (`PR-2`) |
| Phase-3 label-solver wire/device coordinate mutations | N/A | **`0`** (Strict Locality verified) | L1 (`PR-1A`, `PR-2`) |
| Area utilization on 12 touchstones | Sparse (`140×140` default pitches) | **`[0.35, 0.45]`** target band | L3 (`PR-2`) |
| Deterministic lockfile re-render latency (`*.geom.json` → SVG) | N/A | **`< 20 ms`** median, `0` tokens | L3 (`PR-2`) |
| Legacy `layer_a..d` / `L4` held-out regression | `0` edits | **`0`** legacy LOC delta, `100%` CI green | CI (`L1`–`L3`) |

- **Rollback Order:**
  - `why250/cktir-flow`: revert in reverse DAG order (`PR-2` → `{PR-1A, PR-1B, PR-1C}` → `PR-0B`). Legacy production rendering is completely unaffected at every point.
  - `why250/cktir`: `PR-0A` is purely additive and independently revertible before `PR-1A`/`PR-2` land.
- **Stop Conditions (Return to Plan Gate):**
  - `PR-0A` cannot stay within `why250/cktir` `Ring-1 <= 9,240` non-blank LOC.
  - Any `sketch/` module exceeds `400` raw LOC or aggregate `sketch/` approaches `2,000` raw LOC.
  - `route_bounded_corridor` would need to move a placed device or rip up an existing wire to pass a touchstone circuit.
  - Any change would touch legacy `layer_a..d` or require raising `MAX_LEGACY_SRC_RAW_LOC` above `26,250`.

---

## 6. Per-Track Handoff Packets (Copy-Paste for Parallel Sessions)

```text
Track / Wave: PR-0A (Wave 0A — parallel with PR-0B)
Repository & branch: why250/cktir, feat/svg-audit-tspan-theme-neutral, base origin/main@e74e2d008fbc
Plan path & approved SHA: why250/cktir-flow:docs/plans/relational-sketch-microkernel-plan.md, <approved_sha>
Allowed write-set: src/cktir/schematic/_audit.py, tests/test_svg_audit_theme_neutral.py
Forbidden shared files: all other src/cktir/** files, docs/architecture.md, tests/test_v32_architecture_guardrails.py
+LOC quota & stop conditions: <= +22 net non-blank src LOC; stop if Ring-1 > 9,240 or legacy audit test regresses
Verification commands: ruff check src tests && PYTHONPATH=src pytest -q tests/test_svg_audit_theme_neutral.py tests/test_visual_net_tiers_and_array_audit.py tests/test_v32_architecture_guardrails.py
```

```text
Track / Wave: PR-0B (Wave 0B — parallel with PR-0A)
Repository & branch: why250/cktir-flow, feat/sketch-wave0-contracts-and-ratchet, base origin/main@440697ae5c1f
Plan path & approved SHA: docs/plans/relational-sketch-microkernel-plan.md, <approved_sha>
Allowed write-set: src/cktir_flow/sketch/__init__.py, src/cktir_flow/sketch/types.py, src/cktir_flow/sketch/geom_table.py, tests/test_packaging_hygiene.py, tests/test_sketch_types.py
Forbidden shared files: src/cktir_flow/{layer_a,layer_b,layer_c,layer_d,export}/**, cli.py, compiler.py, pyproject.toml
+LOC quota & stop conditions: <= +230 raw LOC in sketch/, 0 legacy src LOC; stop if any module > 400 raw LOC
Verification commands: ruff check src tests scripts && pytest -q tests/test_packaging_hygiene.py tests/test_sketch_types.py
```

```text
Track / Wave: PR-1A (Wave 1A — parallel with PR-1B, PR-1C; after PR-0A & PR-0B)
Repository & branch: why250/cktir-flow, feat/sketch-symbols-and-razavi-svg, base origin/main@<post_wave0_sha>
Plan path & approved SHA: docs/plans/relational-sketch-microkernel-plan.md, <approved_sha>
Allowed write-set: src/cktir_flow/sketch/symbols.py, src/cktir_flow/sketch/labels.py, src/cktir_flow/sketch/render_svg.py, tests/test_sketch_symbols_and_svg.py
Forbidden shared files: sketch/types.py, sketch/geom_table.py, sketch/compiler.py, sketch/corridor.py, sketch/guard.py, sketch/__init__.py, all legacy src/cktir_flow/*
+LOC quota & stop conditions: <= +470 raw LOC in sketch/ (<= 400/module); stop if any pin lands off 10*Z^2, net/port typography mutates characters, or audit_svg_connectivity fails
Verification commands: ruff check src tests scripts && pytest -q tests/test_sketch_symbols_and_svg.py tests/test_packaging_hygiene.py
```

```text
Track / Wave: PR-1B (Wave 1B — parallel with PR-1A, PR-1C; after PR-0B)
Repository & branch: why250/cktir-flow, feat/sketch-algebra-and-corridor-router, base origin/main@<post_wave0b_sha>
Plan path & approved SHA: docs/plans/relational-sketch-microkernel-plan.md, <approved_sha>
Allowed write-set: src/cktir_flow/sketch/compiler.py, src/cktir_flow/sketch/corridor.py, tests/test_sketch_compiler_and_corridor.py
Forbidden shared files: sketch/types.py, sketch/geom_table.py, sketch/symbols.py, sketch/labels.py, sketch/render_svg.py, sketch/guard.py, sketch/__init__.py, all legacy src/cktir_flow/*
+LOC quota & stop conditions: <= +440 raw LOC in sketch/ (<= 400/module); stop if corridor routing mutates any existing device or wire
Verification commands: ruff check src tests scripts && pytest -q tests/test_sketch_compiler_and_corridor.py tests/test_packaging_hygiene.py
```

```text
Track / Wave: PR-1C (Wave 1C — parallel with PR-1A, PR-1B; after PR-0B)
Repository & branch: why250/cktir-flow, feat/sketch-constructive-guard, base origin/main@<post_wave0b_sha>
Plan path & approved SHA: docs/plans/relational-sketch-microkernel-plan.md, <approved_sha>
Allowed write-set: src/cktir_flow/sketch/guard.py, tests/test_sketch_guard.py
Forbidden shared files: sketch/types.py, sketch/geom_table.py, sketch/symbols.py, sketch/labels.py, sketch/render_svg.py, sketch/compiler.py, sketch/corridor.py, sketch/__init__.py, all legacy src/cktir_flow/*
+LOC quota & stop conditions: <= +220 raw LOC in sketch/; stop if guard mutates geometry instead of returning GuardViolation tuples
Verification commands: ruff check src tests scripts && pytest -q tests/test_sketch_guard.py tests/test_packaging_hygiene.py
```

```text
Track / Wave: PR-2 (Wave 2 — join PR; after PR-0A, PR-1A, PR-1B, PR-1C)
Repository & branch: why250/cktir-flow, feat/sketch-headless-synthesis-and-eval, base origin/main@<post_wave1_sha>
Plan path & approved SHA: docs/plans/relational-sketch-microkernel-plan.md, <approved_sha>
Allowed write-set: src/cktir_flow/sketch/priors.py, src/cktir_flow/sketch/pipeline.py, src/cktir_flow/sketch/__init__.py, scripts/eval_sketch_touchstones.py, tests/test_sketch_end_to_end.py
Forbidden shared files: all legacy src/cktir_flow/{layer_a,layer_b,layer_c,layer_d,export}/**, cli.py, pyproject.toml
+LOC quota & stop conditions: <= +240 raw LOC in sketch/ (aggregate <= 2,000); stop if any touchstone fails SVS or lockfile re-render exceeds 20 ms
Verification commands: ruff check src tests scripts && pytest -q tests/test_sketch_end_to_end.py tests/test_packaging_hygiene.py && python scripts/eval_sketch_touchstones.py --out-dir /tmp/sketch_eval
```
