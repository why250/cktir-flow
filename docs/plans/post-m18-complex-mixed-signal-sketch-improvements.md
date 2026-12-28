# Post-M18 Maintenance RFC: Complex Mixed-Signal $10\mathbb{Z}^2$ Sketch Improvements

**Status**: Proposed (Docs-only RFC; `src/cktir_flow/**` untouched in this PR)  
**Context**: Distilled from authoring and auditing **19 textbook-readable SKY130A 5 Gb/s SerDes core schematics** (up to 112 flat devices in `pfd_5g_prog_pdk` and 66 devices + 24 stdcell instances in `sspd_5g_pdk`, all passing `audit_sketch_lock` with `0` violations; synced in `#241`).  
**Scope Guardrail**: `cktir-flow` remains in Post-M18 Maintenance Mode (`<= 10%` effort, Apache-2.0 headless baseline layout kernel). Every item below is tightly scoped, backwards-compatible, and independently shippable as a small maintenance patch.

---

## 1. Root-Cause Findings & Prioritized Improvement Backlog

| Priority | Target Files / Functions | Observed Failure Mode (SKY130 SerDes 19-Sheet Campaign) | Proposed Minimal Fix | Est. `src/` LOC |
| :---: | :--- | :--- | :--- | :---: |
| **P0-1** | `src/cktir_flow/sketch/compiler.py:_build_obs`<br>`src/cktir_flow/sketch/corridor.py:is_segment_clear` | `auto_net` avoids device bodies, but routinely routes horizontal signal wires directly across the `±10` top/bottom T-bar of adjacent `MarkerSpec` (`vdd`/`vss`) symbols, triggering paired `UNDECLARED_WIRE_SHORT_OR_TAP` audit violations (accounted for ~80% of manual coordinate tweaks in `cp_5g`, `pfd_5g`, and `sspd_5g`). | Register each `power`/`ground` `PlacedMarker` T-bar segment `(tip_x - 10, tip_y, tip_x + 10, tip_y)` (or a `20×10` tip keepout box) in `FrozenObstacles` inside `_build_obs()`, preventing foreign nets from crossing or overlapping marker tips. | `~15–25` |
| **P0-2** | `src/cktir_flow/sketch/compiler.py:_pin_sides_from_layout`, `_make_element`<br>`src/cktir_flow/sketch/symbols.py:_subckt_glyph` | Generic `sky130_fd_sc_hd__*` stdcell instances without an explicit `SubcktPinLayout` place all signal pins (`P1..P9`) on the left edge (`R0`) or right edge (`MY`). Cascaded digital logic chains (24 stdcells in `sspd_5g_pdk`) cannot flow left-to-right and must be stacked into tall single columns with congested left channels. | Add a deterministic stdcell pin-side heuristic: detect standard output pin names (`Y`, `X`, `Q`, `Q_N`, `Z`) or the trailing non-supply pin (`P6`/`P8`/`P9` excluding `VDD`/`VSS`/`VPWR`/`VGND`) on logic-cell naming patterns (`*_inv*`, `*_buf*`, `*_nand*`, `*_nor*`, `*_and*`, `*_or*`, `*_df*`) and place outputs on `right` and inputs on `left`. | `~25–40` |
| **P1-1** | `src/cktir_flow/sketch/corridor.py:route_bounded_corridor` | When a long cross-zone net in a 90–112 device sheet is unroutable within `pad_grids=12, max_bends=8`, A* explores excessive bend states and stalls for minutes (`sspd_5g_pdk` dropped from timeout to ~9 s once reduced to `pad_grids=6, max_bends=6`). | Add a `max_expansions: int = 15_000` budget to `route_bounded_corridor()`. On budget exhaustion, fast-fail with `CORRIDOR_UNROUTABLE` plus the nearest blocking element ref and `suggest_clear_via()` coordinate hint. | `~15–20` |
| **P1-2** | `src/cktir_flow/sketch/compiler.py:compile_sketch`<br>`src/cktir_flow/sketch/geom_export.py` | `compile_sketch()` returns `labels=()` by default unless `solve_label_cohorts()` is invoked separately, causing saved `.geom.json` lockfiles to omit pre-solved cohort labels (and tripping strict schema assertions). | Add optional `solve_labels: bool = False` parameter to `compile_sketch()` (enabled by default in CLI/lockfile writers) so persisted `.geom.json` files always carry deterministic pre-solved cohort labels. | `~10–15` |
| **P2** | `scripts/eval_sketch_serdes_sky130.py:build_serdes_sketch_showcase_records` | `benchmarks/sketch_serdes_sky130/` now stores 25 paired lockfiles (19 textbook core sheets + 6 legacy top-level wrappers), but the Pages showcase builder only iterates the 12 `top_module` entries in `sources.json`, leaving the 13 newly added inner core sheets (CTLE, SA comparator, LC-VCO core, HV18 LDO core, etc.) unrendered on GitHub Pages. | Extend `build_serdes_sketch_showcase_records()` to include the 13 inner core sheets from `benchmarks/sketch_serdes_sky130/` (or add a dedicated `SKY130 SerDes Textbook Core (19)` showcase section). | `0` (`scripts/` only) |

---

## 2. Detailed Technical Specifications

### 2.1 P0-1: Power/Ground Marker T-Bar Keepout in `_build_obs()`
- **Current behavior (`src/cktir_flow/sketch/compiler.py:221-234`)**:
  - `markers` are appended to `FrozenObstacles.existing_wires` solely as the 1D vertical stem `(m.anchor[0], m.anchor[1], m.tip[0], m.tip[1])`.
  - Because `corridor.py:is_segment_clear()` allows orthogonal crossings (`_ortho_crossing`) of `existing_wires` while `guard.py` checks horizontal T-bar conductor overlap at `(tip_x ± 10, tip_y)`, `auto_net` legally routes through `(tip_x - 10, tip_y) -> (tip_x + 10, tip_y)` during compilation and immediately fails `audit_sketch_lock()`.
- **Fix**:
  - Add marker T-bar keepout boxes `BBox(tip_x - 10, tip_y, tip_x + 10, tip_y)` (or horizontal T-bar segments in a dedicated `marker_bars` obstacle tuple checked with strict non-intersection in `is_segment_clear()`).
- **Acceptance Test**:
  - Add a unit test in `tests/test_sketch_compiler.py` placing two vertically adjacent inverters with `MarkerSpec(role="power", length=10)` and routing a horizontal `auto_net` between columns; assert `len(audit_sketch_lock(mod, lock)) == 0`.

### 2.2 P0-2: Stdcell Left-Input / Right-Output Pin Partitioning
- **Current behavior**:
  - Unknown subcircuit instances without explicit pin metadata assign all non-supply pins to the left edge (`R0`).
- **Fix**:
  - Keep existing `SubcktPinLayout` precedence untouched.
  - Only when an instance has no explicit layout and matches a digital stdcell heuristic (or has explicit `Y`/`X`/`Q`/`Q_N`/`Z` output pin names), route outputs to `right` and inputs to `left` while keeping `VDD`/`VPWR` on `top` and `VSS`/`VGND` on `bottom`.
- **Acceptance Test**:
  - Add a unit test with a 2-stage `sky130_fd_sc_hd__inv_2` -> `sky130_fd_sc_hd__nand2_1` chain placed side-by-side (`R0`) and verify the inter-stage wire exits right from stage 1 and enters left into stage 2 with `0` audit violations.

### 2.3 P1-1: Bounded Expansion Budget in `route_bounded_corridor()`
- **Fix**:
  - Track `expansions += 1` inside the A* loop of `corridor.py:route_bounded_corridor()`; abort cleanly once `expansions > max_expansions` and emit `CORRIDOR_UNROUTABLE` with `suggest_clear_via()`.
- **Acceptance Test**:
  - Unit test with a deliberately walled-off 2-pin net and `max_expansions=500`; assert runtime `< 50 ms` and structured `CORRIDOR_UNROUTABLE` diagnostic.

### 2.4 P1-2: Pre-Solved Cohort Labels in `compile_sketch()`
- **Fix**:
  - Wire optional `solve_labels: bool = False` in `compile_sketch()` calling `solve_label_cohorts(module, lock)` before returning, and enable it in lockfile generation scripts so `lock.labels` is populated consistently.

### 2.5 P2: 19-Sheet Textbook Showcase on GitHub Pages
- **Fix**:
  - Update `scripts/eval_sketch_serdes_sky130.py` to discover and render all 19 textbook core `.geom.json` lockfiles alongside the existing 12 top-level benchmark records, keeping `tests/test_sketch_pages_upgrade.py` and `pages-smoke` green.

---

## 3. Recommended Execution Order (Post-M18 Maintenance Waves)
1. **Patch A (P0-1 + P1-1, `<= 45 src LOC`)**: Marker T-bar keepout + `max_expansions` fast-fail. Highest immediate ROI for LLM-driven and human-authored large mixed-signal sketches.
2. **Patch B (P0-2 + P1-2, `<= 55 src LOC`)**: Stdcell left-in/right-out heuristic + `solve_labels` option.
3. **Patch C (P2, `0 src LOC`)**: Pages showcase integration for all 19 SKY130 SerDes textbook core sheets.
