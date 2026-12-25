# Milestone M7 Plan: Analog Canvas Visual Parity, Dual-Rail Frame, `geom_export` Fixes & SKY130 SerDes Primitives

- **Status:** `Draft (Plan Gate)`
- **PR Classification:** `Milestone` (Plan Gate — plan-only PR)
- **Target Repository & Compatibility:** `why250/cktir-flow` (`v0.29.0` RC on `main`, skipping `v0.29.0` publication per maintainer directive; `cktir>=4.1.0`, `API_VERSION == 2`; zero changes required in `why250/cktir`, `why250/cktir-eda`, or `pyproject.toml`)
- **Pinned Baselines (verified `2026-12-25`):**
  - `why250/cktir-flow`: `origin/main@d9a67c16d20c` (`v0.29.0` RC, post-PRs `#182`–`#186`; `100` files in `src/cktir_flow/`, `26,136 / 26,250` raw LOC [`114` LOC headroom]; `sketch/` = `2,460` raw LOC across `14` modules; max `sketch/` module `labels.py` at `302 / 400`).
  - `why250/cktir`: `origin/main@fa1df71a198c` (`v6.0.0`, `API_VERSION == 2`).
  - `why250/cktir-eda`: `origin/main@326b853e6667` (`v0.5.0`).
- **Workflow Revision:** `why250/cktir@fa1df71a198c` (`docs/development-workflow.md`, `docs/improvement-plan-template.md`)
- **Related Docs:** [`README.md`](../../README.md), [`docs/architecture.md`](../architecture.md), [`docs/cli-and-exports.md`](../cli-and-exports.md), [`docs/sketch-synthesis-prompt.md`](../sketch-synthesis-prompt.md), [`archive/sketch-m6-replay-latency-hygiene-and-release-readiness-plan.md`](archive/sketch-m6-replay-latency-hygiene-and-release-readiness-plan.md).

> **Objective:** Eliminate the concrete visual micro-geometry gaps separating `cktir-flow`'s $10\mathbb{Z}^2$ `sketch/` output from the Analog Canvas textbook reference on 24-device `ahuja_ota`, fix `geom_export.py` rail duplication and `InstanceArray` classification, reclaim `>= 115` raw LOC via AST-verified deduplication so `sketch/` stays strictly under `MAX_SRC_RAW_LOC = 26,250`, and add the essential compact $10\mathbb{Z}^2$ primitives required by all 12 SKY130 5G SerDes modules (`diode` `A`/`K`, `SUB`/`DNW`/`ISO` implicit ties, `mutual`, `vswitch`, compact `inv`/`buf` gate symbols, and `RepeatSpec`).

---

## 0. Strategic North-Star Roadmap (`M7` -> `M8` -> `M9` -> `M10`)

Maintainer-confirmed product direction (`2026-12-25`):
1. **Pure Headless Dual Entry Points (no web drag editor):** Both **Agent MCP** (`cktir-flow mcp` with PNG visual feedback, incremental `patch_sketch`, and soft aesthetic warnings) and **single-command CLI** (`cktir-flow render --llm [--vlm-polish]`) must reach Analog Canvas-grade publication quality (SVG/PNG/PDF + Xschem `.sch`).
2. **Textbook Dual-Rail Default:** Multi-branch analog circuits (`>= 3` branches: OTAs, bandgaps, comparators, LDOs) default to a rectangular **top `VDD` rail + aligned bottom `VSS` rail** frame (local GND flags reserved for single-branch or isolated ground points).
3. **End Goal (`M9`–`M10`):** Upgrade `https://why250.github.io/cktir-flow/` to showcase `sketch/` schematics and upgrade `https://why250.github.io/cktir-eda/` so **all 12 SKY130 5G SerDes modules — plus interactive drill-down/tab switching into their transistor-level analog cores — render at Analog Canvas quality** from offline-polished deterministic `*.geom.json` lockfiles (`<20 ms` CI replay, zero LLM tokens in CI, `1-WL SVS`-verified Xschem `.sch` bundles).
4. **Release Policy:** Skip publishing `v0.29.0` now and proceed directly to Milestone M7.

| Milestone | Scope |
| :--- | :--- |
| **M7 (this plan)** | Visual parity (`ahuja_ota_24dev` dual-rail, junction dots, port-circle dedup, `&#937;` escaping, label breathing room), `geom_export` fixes, AST-verified LOC headroom recovery, and SKY130 SerDes $10\mathbb{Z}^2$ primitives |
| **M8** | Dual-entry Agent/CLI excellence: `cktir-flow mcp` PNG raster preview + incremental `patch_sketch` + non-blocking `aesthetic_warnings`; `cktir-flow render --llm [--vlm-polish]` + PNG/PDF export |
| **M9** | Cross-EDA `ModuleGeometryPlan v2` Xschem round-trip (`verify_xschem_extraction` `1-WL SVS == equal`) + `cktir-flow` Pages showcase migration to `sketch/` |
| **M10** | `why250/cktir-eda`: retire 12 legacy `*.plan.json` files, commit offline-polished `*.geom.json` lockfiles for all 12 SKY130 SerDes modules + transistor-level analog sub-cores with interactive drill-down tabs, deploy to GitHub Pages |

---

## 1. Code-Audited Gaps & Non-Goals

### 1.1 Code-Audited Gaps (Verified on `origin/main@d9a67c16d20c`)

| ID | Gap Area | Exact Code / Visual Evidence (`file:symbol:line`) | Target Production Standard |
| :--- | :--- | :--- | :--- |
| **G1** | Tight `114`-LOC headroom, helper duplication, `geom_export.py` bugs & label crowding | `src/cktir_flow/` is `26,136 / 26,250` raw LOC (`114` headroom). AST scan finds `4` truly zero-caller functions (`14` LOC: `layer_d/visual_audit.py:_extract_tagged_wire_segments` L61–68, `layer_c/slot_actions.py:infer_{flip_x,horizontal,pn_swapped}` L30–39), `6` duplicate `_center_xy` definitions (`layer_c/{affine_kinematics,bridge_place,joint_milp_2d,sugiyama_sweep}.py`, `layer_d/{orientation_audit,semantic_audit}.py`), and verbose multi-line `__all__` blocks in `src/cktir_flow/__init__.py` / `layer_c/__init__.py`. `sketch/geom_export.py:lock_to_geometry_plan` (L46, L52–56) duplicates `lock.rails` bus segments already in `lock.wires` and checks `el.ref in module.instances` instead of `el.is_instance` (misclassifying folded `InstanceArray`s). `sketch/labels.py` uses `pad=1` (`pad=0` in `count_label_collisions` L119), allowing mirrored `M_1`/`M_2` in `ahuja_ota_24dev` to sit `~2px` apart (`"M1 M2"` crowding). | Delete the `4` AST-verified dead functions, centralize `_center_xy` via a single helper, compact verbose `__all__` formatting (`>= 115` raw LOC reclaimed total), remove duplicate rail segments and fix `el.is_instance` in `geom_export.py` (with `to_v1_geometry_plan` delegating or sharing logic cleanly), and enforce `>= 4px` breathing pad (`min_label_gap`) in `labels.py`. |
| **G2** | Three visual micro-geometry defects exposed by side-by-side `ahuja_ota_24dev` comparison | (1) `src/cktir_flow/sketch/render_svg.py:190` emits a hollow `port-terminal` circle on *every* `StubSpec` whose `net in module.ports`, drawing **3** `iref` port circles on `ahuja_ota_24dev` (`iref` input port + `M_B1.G` + `M_T.G`) instead of 1 external port + flat internal named-net labels. (2) `render_svg.py:172` skips `rail_nets` when emitting junction dots, and `compiler.py:_compute_junctions` ignores device-pin lead incidence, omitting solder dots at `VDD`/`VSS` rail T-taps and pin+2-wire junctions. (3) `render_svg.py:_passive_value_text` emits raw UTF-8 `Ω`, producing `10kÎ©` mojibake when SVG fragments are rasterized in HTML/headless Chromium without an explicit charset header. | Add optional `show_port_circle: bool | None = None` on `StubSpec` (default auto-emits at most one port circle per external port net, favoring an explicit `port` element or `show_port_circle=True` stub, and never duplicating circles on internal bias taps); emit solder dots at confirmed degree-`>= 3` rail T-taps and pin-connected T-junctions; escape ohm symbol as `&#937;` in SVG text emission (keeping `count_label_collisions` & `audit_svg_connectivity` exact). |
| **G3** | Missing SKY130 5G SerDes $10\mathbb{Z}^2$ primitives in `sketch/` | (1) `src/cktir_flow/sketch/geom_table.py:26` maps `diode` to `("P", "N")`, whereas `cktir.model` (`model.py:21`) and `import_spice_lex.py:303` use canonical `("A", "K")` (blocks `sky130_serdes_hs_esd_5g`). (2) `compiler.py:259` records `implicit_ties` only for `"B"`, missing `"SUB"`, `"DNW"`, and `"ISO"` on PDK passives/diodes/BJTs. (3) `geom_table.py` and `symbols.py` lack zero-pin `mutual` (`K_ab` in `sky130_serdes_tcoil_5g`), 4-pin `vswitch`, compact textbook `inv`/`buf` triangle-bubble glyphs for 2-signal-pin CMOS inverter/buffer subcircuit instances (`lf_5g`, `ldo_hv18`, `pi_v4_5g`, `pfd_5g`, `sspd_5g`), and a `RepeatSpec` horizontal slice-replication primitive for `40–112`-element programmable arrays (`cp_v5`, `lf_5g`, `pi_v4_5g`, `pfd_5g`). | Support canonical `diode` `("A", "K")` (with `"P"`/`"N"` alias tolerance), extend `implicit_ties` to `("B", "SUB", "DNW", "ISO")`, add zero-pin `mutual` coupling glyph and 4-pin `vswitch` geometry on $10\mathbb{Z}^2$, support optional `symbol_hint: Literal["box", "inv", "buf"] = "box"` on `PlacedSketchElement` / `PlaceSpec` for compact textbook gate rendering, and add `RepeatSpec` expansion in `compile_sketch` (zero schema break on existing lockfiles). |
| **G4** | Single-ground ragged-floor prompt rule & `ahuja_ota_24dev` reference gap | `docs/sketch-synthesis-prompt.md:L48` advises *"do NOT draw an unnecessary full-width bottom ground bus bar"*, causing `ahuja_ota_24dev` to render 8 jagged-height local GND flags, a floating mid-air `V_DD` T-bar on `C_BP`, and dead dangling `v_bp` label ticks (`M_BC.D`, `M_3.G`) instead of a crisp dual-rail (`VDD` top + `VSS` bottom) rectangular textbook frame with inline `RouteSpec(..., label=True)` wire labels. | Update `docs/sketch-synthesis-prompt.md` and `sketch/priors.py` to recommend a rectangular **top `VDD` rail + aligned bottom `VSS` rail** for `>= 3`-branch circuits (local GND flags for single-branch/isolated grounds) and inline `RouteSpec(label=True)` over dummy stub ticks; upgrade `ahuja_ota_24dev` fixture in `scripts/eval_sketch_live_benchmark.py` to the dual-rail layout with `0` duplicate port circles, `0` dangling ticks, `0` mojibake, and verified side-by-side PNG sign-off against the Analog Canvas reference. |

### 1.2 Non-Goals

- Zero changes to `pyproject.toml`, `why250/cktir`, or `why250/cktir-eda` (Xschem round-trip and SerDes Pages live in M9–M10).
- Zero changes to `MAX_SRC_RAW_LOC` (`26,250`) or `MAX_SKETCH_MODULE_RAW_LOC` (`400`).
- Zero new third-party runtime dependencies.
- Zero `cktir-flow mcp` PNG rasterization / `patch_sketch` / CLI `--llm` yet (scheduled in M8 right after M7 stabilizes visuals & primitives).
- Zero `v0.29.0` tag or PyPI publication (skipped per maintainer directive).

---

## 2. Hard Invariants & Unified LOC Budget

1. **Order-Independent Wave 1 Safety (`MAX_SRC_RAW_LOC = 26,250`):**
   - `PR-M7-1` (`<= -115` raw LOC) and `PR-M7-2` (`<= +110` raw LOC) can merge in **either order**:
     - If `PR-M7-2` merges first: `26,136 + 110 = 26,246 <= 26,250`.
     - If `PR-M7-1` merges first: `26,136 - 115 = 26,021 <= 26,250`, then `26,021 + 110 = 26,131 <= 26,250`.
2. **Per-Module Caps:** Every `src/cktir_flow/*.py` stays `<= 600` raw LOC (`<= 560` soft); every `src/cktir_flow/sketch/*.py` stays `<= 400` raw LOC.
3. **Backward-Compatible Lockfiles:** Existing `geometry_plan_version == 2` `*.geom.json` lockfiles continue to load and pass `audit_sketch_lock` cleanly with new fields defaulting safely.
4. **Zero-Trust & Replay Speed:** `12/12` touchstones and `8/8` benchmark circuits pass `audit_svg_connectivity` with `0` crossings, `0` label-label overlaps, `0` label-wire hits, `0` missing port terminals, and `max_lockfile_rerender_ms < 20.0 ms`.
5. **Clean-Room & English-Only Discipline:** Strictly Apache-2.0 clean-room geometry, English-only repo files/commits/PRs, zero circuit-ID or exact device-count special cases.

| Budget Phase / Track | Raw LOC Delta | Resulting `src/cktir_flow/` Raw LOC | Ceiling | Headroom |
| :--- | :---: | :---: | :---: | :---: |
| Baseline (`d9a67c16d20c`) | — | `26,136` (`100` files) | `26,250` | `114` |
| **Wave 1A (`PR-M7-1`)** Dead-symbol cleanup, `_center_xy` dedup, `__all__` compaction, `geom_export` + label gap | **`<= -115`** | `<= 26,021` | `26,250` | `>= 229` |
| **Wave 1B (`PR-M7-2`)** Visual micro-geometry fixes + SerDes $10\mathbb{Z}^2$ primitives (`diode` `A`/`K`, `SUB`, `mutual`, `vswitch`, `inv`/`buf`, `RepeatSpec`) | `<= +110` | `<= 26,131` | `26,250` | `>= 119` |
| **Wave 2 (`PR-M7-3`)** Dual-rail prompt rule, `ahuja_ota_24dev` parity fixture & visual sign-off | `<= +10` | **`<= 26,141`** | **`26,250`** | **`>= 109`** |

---

## 3. Parallel-First Wave DAG & Disjoint Write-Set Matrix

```mermaid
flowchart TD
    W1A["Wave 1A: PR-M7-1 (Refactor/Patch)<br/>AST dead defs + _center_xy dedup + __all__ compaction (<= -115 LOC)<br/>geom_export rail dedup & is_instance · label breathing gap"]
    W1B["Wave 1B: PR-M7-2 (Feat)<br/>Port-circle dedup · rail/pin junction dots · &#937; escaping<br/>diode A/K · SUB/DNW/ISO ties · mutual/vswitch · inv/buf · RepeatSpec"]
    W2["Wave 2: PR-M7-3 (Bench/Docs)<br/>Dual-rail textbook rule in prompt & priors.py<br/>Upgrade ahuja_ota_24dev fixture · PNG visual sign-off · archive M7 plan"]

    W1A --> W2
    W1B --> W2
```

| Wave | PR | Class | Branch | Fixes | Depends On | Parallel With | Allowed Write-Set (Disjoint Within Wave) | `src/` LOC Quota | Risk |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: | :---: |
| **1A** | **PR-M7-1** | Patch | `refactor/m7-dedup-headroom-geom-export-and-label-gap` | `G1` | `origin/main@d9a67c16d20c` | `PR-M7-2` | `src/cktir_flow/{__init__.py, layer_a/primitives.py, layer_c/__init__.py, layer_c/slot_actions.py, layer_c/affine_kinematics.py, layer_c/bridge_place.py, layer_c/joint_milp_2d.py, layer_c/sugiyama_sweep.py, layer_d/visual_audit.py, layer_d/orientation_audit.py, layer_d/semantic_audit.py}`, `src/cktir_flow/sketch/{geom_export.py, labels.py}`, `tests/test_sketch_cli_and_lockfile.py`, `tests/test_sketch_symbols_and_svg.py` (label gap assertion only — wait: keep disjoint by putting label gap test in `tests/test_sketch_cli_and_lockfile.py` or a new `tests/test_sketch_m7_geom_and_labels.py`) | **`<= -115`** | Low |
| **1B** | **PR-M7-2** | Feat | `feat/sketch-m7-visual-fidelity-and-serdes-primitives` | `G2`, `G3` | `origin/main@d9a67c16d20c` | `PR-M7-1` | `src/cktir_flow/sketch/{types.py, geom_table.py, symbols.py, compiler.py, guard.py, pipeline.py, render_svg.py}`, `tests/{test_sketch_symbols_and_svg.py, test_sketch_hierarchy_and_arrays.py, test_sketch_compiler_and_corridor.py}` | `<= +110` | Medium |
| **2** | **PR-M7-3** | Milestone | `feat/sketch-m7-dual-rail-ahuja-parity-and-signoff` | `G4` | `PR-M7-1`, `PR-M7-2` | None | `src/cktir_flow/sketch/priors.py`, `docs/sketch-synthesis-prompt.md`, `scripts/{eval_sketch_live_benchmark.py, eval_sketch_touchstones.py}`, `tests/test_sketch_live_benchmark.py`, `README.md`, `docs/plans/sketch-m7-analog-canvas-visual-parity-and-serdes-primitives-plan.md` (archive to `docs/plans/archive/`) | `<= +10` | Low |

- **Strictly Disjoint Wave 1 Write-Sets:** `PR-M7-1` owns `layer_{a,c,d}/**`, root `__init__.py`, `sketch/{geom_export,labels}.py`, and `tests/{test_sketch_cli_and_lockfile.py, test_sketch_m7_geom_and_labels.py}`. `PR-M7-2` owns `sketch/{types,geom_table,symbols,compiler,guard,pipeline,render_svg}.py` and `tests/{test_sketch_symbols_and_svg.py, test_sketch_hierarchy_and_arrays.py, test_sketch_compiler_and_corridor.py}`. Zero overlapping files.

---

## 4. Detailed Track Specifications & Explicit Interface Contracts

### PR-M7-1 (`Wave 1A`, parallel with `PR-M7-2`): LOC Recovery, `geom_export` Fixes & Label Breathing Gap
- **Fixes Gap:** `G1`
- **Concrete Steps:**
  1. Remove the `4` AST-verified zero-caller functions (`14` LOC): `layer_d/visual_audit.py:_extract_tagged_wire_segments` and `layer_c/slot_actions.py:infer_{flip_x,horizontal,pn_swapped}`.
  2. Export a single shared `symbol_center_xy(sym: SymbolRender) -> tuple[float, float]` helper in `layer_a/primitives.py` (computing `0.5 * (bbox[0] + bbox[2]), 0.5 * (bbox[1] + bbox[3])`) and reuse it across the `6` duplicate `_center_xy` call sites in `layer_c/{affine_kinematics,bridge_place,joint_milp_2d,sugiyama_sweep}.py` and `layer_d/{orientation_audit,semantic_audit}.py` (verify zero SVG regression on existing tests).
  3. Compact verbose 1-item-per-line `__all__` tuples/lists in `src/cktir_flow/__init__.py` and `src/cktir_flow/layer_c/__init__.py` (preserving exact exported symbol sets and alphabetical order) so net `PR-M7-1` delta is `<= -115` raw LOC.
  4. `src/cktir_flow/sketch/geom_export.py:lock_to_geometry_plan`:
     - Deduplicate segments across `lock.wires`, `lock.rails`, `lock.stubs`, and `lock.markers` per net (canonicalized endpoint order) so rail bus segments are emitted **once**, not twice.
     - Set `role="instance" if el.is_instance else "general"` (fixing folded `InstanceArray` classification).
  5. `src/cktir_flow/sketch/labels.py`:
     - Raise label-label collision pad in `solve_cohort_labels._score` from `1` to `3` (ensuring `>= 6px` visual breathing gap between adjacent labels like mirrored `M_1` / `M_2`).
     - Keep `count_label_collisions` backward-compatible with an optional keyword parameter `min_gap: int = 0` so callers can audit both strict overlaps (`min_gap=0`) and crowding warnings (`min_gap=3`).
     - Keep `labels.py` `<= 320 / 400` raw LOC.
- **Tests (`tests/test_sketch_m7_geom_and_labels.py` + `tests/test_sketch_cli_and_lockfile.py`):**
  - Assert `lock_to_geometry_plan` emits zero duplicate rail bus segments and tags `is_instance=True` elements (including folded `InstanceArray` refs absent from scalar `module.instances`) as `role == "instance"`.
  - Assert mirrored `M_1` / `M_2` labels on `ahuja_ota_24dev` maintain `>= 4px` horizontal clearance (`count_label_collisions(..., min_gap=2)[0] == 0`).

### PR-M7-2 (`Wave 1B`, parallel with `PR-M7-1`): Visual Micro-Geometry Fixes & SKY130 SerDes Primitives
- **Fixes Gaps:** `G2`, `G3`
- **Explicit Interface Contracts:**
  1. **Port-circle deduplication (`types.py`, `pipeline.py`, `render_svg.py`):**
     - Add optional `show_port_circle: bool | None = None` on `StubSpec` (serialized cleanly via `lock.stubs` 4th optional flag or tracked without breaking 3-tuple legacy `*.geom.json` decoding).
     - `render_sketch_svg` renders at most **one** hollow `port-terminal` circle per net in `module.ports` (suppressed when an explicit `port` element exists for that net, when `show_port_circle is False`, or when another stub on the same port net already emitted the circle; explicit `show_port_circle=True` wins). Internal bias taps on `iref` / `vbp` / `vbn` render cleanly as flat named-net labels without duplicate hollow circles.
  2. **Complete T-junction solder dots (`compiler.py`, `render_svg.py`):**
     - Compute confirmed degree-`>= 3` solder dots across **all** nets including `rail_nets`, counting wire segments, rail bus segments, rail taps, stubs, marker leads, and connected device-pin lead endpoints — eliminating missing dots at `VDD`/`VSS` T-taps and diode-tie junctions while keeping orthogonal pass-through crossings strictly dotless.
  3. **Renderer-invariant `&#937;` escaping (`render_svg.py`):**
     - Emit `&#937;` (numeric XML entity) instead of raw UTF-8 `Ω` inside SVG `<text>` nodes (`_passive_value_text` / XML escaping helper), eliminating `10kÎ©` mojibake in headless Chromium and HTML embeddings lacking a UTF-8 meta header.
  4. **SKY130 5G SerDes $10\mathbb{Z}^2$ primitives (`types.py`, `geom_table.py`, `symbols.py`, `compiler.py`, `guard.py`, `pipeline.py`):**
     - **Diode `A`/`K`:** Map `diode` in `geom_table.py` to canonical `("A", (0, -20))` / `("K", (0, 20))` (supporting legacy `("P", "N")` when `dev.pins` uses `"P"`/`"N"`).
     - **PDK substrate ties:** Extend `compiler.py` `implicit_ties` from `("B",)` to `("B", "SUB", "DNW", "ISO")` (matching `cktir/import_spice_lex.py:315`).
     - **Zero-pin `mutual` & 4-pin `vswitch`:** Add `mutual` (`pins=()`, keepout `(-10, -10, 10, 10)`, coupling-arc + polarity-dot glyph in `symbols.py`) and `vswitch` (`P:(0,-20)`, `N:(0,20)`, `CP:(-20,-10)`, `CN:(-20,10)`, keepout `(-20, -20, 10, 20)`).
     - **Compact `inv`/`buf` gate symbols:** Add optional `symbol_hint: Literal["box", "inv", "buf"] = "box"` on `PlaceSpec` and `PlacedSketchElement` (backward-compatible default `"box"`). When `symbol_hint in ("inv", "buf")` on a 2-signal-pin subcircuit instance, `resolve_subckt_geometry` returns a compact `40x30` textbook triangle (+ bubble for `inv`) with input `(-20, 0)`, output `(+20, 0)`, and optional top/bottom supply pins at `(0, -20)` / `(0, +20)` — all strictly on $10\mathbb{Z}^2$.
     - **`RepeatSpec` slice replication:** Add `RepeatSpec(id: str, refs: tuple[str, ...], start_x: int, start_y: int, dx: int = 80, dy: int = 0, orient: Orient = "R0", symbol_hint: Literal["box", "inv", "buf"] = "box")` on `SketchSpec.repeats` (default `()`), deterministically expanding horizontal/vertical programmable slices in `compile_sketch`.
- **Tests:** Cover port-circle deduplication (3 stubs on `iref` -> 1 circle), rail T-tap & diode-tie junction dots, `&#937;` entity output, `diode` `A`/`K`, `SUB` implicit tie, `mutual`, `vswitch`, `inv` gate symbol on $10\mathbb{Z}^2$, and `RepeatSpec` expansion. Verify every `src/cktir_flow/sketch/*.py` remains `<= 400` raw LOC.

### PR-M7-3 (`Wave 2`, after `PR-M7-1` + `PR-M7-2`): Dual-Rail Textbook Rule & `ahuja_ota_24dev` Visual Parity Sign-Off
- **Fixes Gap:** `G4`
- **Concrete Steps:**
  1. Update `docs/sketch-synthesis-prompt.md` Section 2 & `src/cktir_flow/sketch/priors.py`:
     - Recommend a rectangular **top `VDD` rail + aligned bottom `VSS` rail** for multi-branch circuits (`>= 3` branches), keeping local GND flags only for single-branch / isolated ground points.
     - Recommend `RouteSpec(..., label=True)` for internal net names (`v_bp`, `v_cp`, `v_cn`, `g1`) instead of dangling dead-end stub ticks.
     - Document `show_port_circle`, `diode` `A`/`K`, `mutual`, `vswitch`, `symbol_hint="inv"|"buf"`, and `repeats` concisely.
  2. Upgrade `_build_ahuja_ota_24dev()` in `scripts/eval_sketch_live_benchmark.py` to match the Analog Canvas textbook frame:
     - Top `VDD` rail (`y=40`) + aligned bottom `VSS` rail (`y=290` or equivalent exact $10\mathbb{Z}^2$ coordinate) capturing all grounded sources (`M_B1`, `M_S1`, `M_BN`, `C_BN`, `M_5`, `M_T`, `M_6`, `M_8`) with `C_BP` tapped cleanly to `VDD` (no floating mid-air `V_DD` T-bar).
     - Exactly `1` hollow port circle for each external port (`iref`, `vinn`, `vinp`, `vout`), inline wire labels for `v_bp`, `v_cp`, `v_cn`, `g1` (zero dangling label ticks).
  3. Re-render `ahuja_ota_24dev` PNG via Chromium/cairosvg and visually verify side-by-side against the Analog Canvas reference; update `tests/test_sketch_live_benchmark.py` to assert `<= 1` `port-terminal` circle per port net, zero raw UTF-8 `Ω` mojibake risk (`&#937;`), `0` crossings, `0` label overlaps, `0` label-wire hits, `0` missing port terminals, and `max_lockfile_rerender_ms < 20.0 ms`; update `README.md` metrics and `git mv` this plan to `docs/plans/archive/`.

---

## 5. Verification Commands & Acceptance Dashboard

```bash
# L1: lint & targeted suites
ruff check src tests scripts
pytest -q -rs tests/test_packaging_hygiene.py tests/test_pr5_tooling_and_docs_hygiene.py tests/test_sketch*.py

# L2: 12-touchstone & 8-circuit fixture benchmarks
python3 scripts/eval_sketch_touchstones.py --out-dir /tmp/m7_touchstones
python3 scripts/eval_sketch_live_benchmark.py --mode fixture --out-dir /tmp/m7_bench

# L3: unified LOC & sketch per-module gate
python3 - << 'EOF'
from pathlib import Path
files = sorted(Path("src/cktir_flow").rglob("*.py"))
total = sum(len(f.read_text(encoding="utf-8").splitlines()) for f in files)
assert total <= 26250, f"LOC cap exceeded: {total} > 26250"
for f in sorted(Path("src/cktir_flow/sketch").glob("*.py")):
    n = len(f.read_text(encoding="utf-8").splitlines())
    assert n <= 400, f"sketch module cap exceeded: {f} has {n} LOC"
print(f"LOC OK: {len(files)} files, {total}/26250 raw LOC (headroom {26250 - total})")
EOF
```

| Metric | Baseline (`d9a67c16d20c`) | Milestone M7 Target |
| :--- | :---: | :---: |
| Unified `src/cktir_flow/` raw LOC (`cap 26,250`) | `26,136` (`114` headroom) | **`<= 26,150`** (`>= 100` headroom) |
| Duplicate `port-terminal` circles on `ahuja_ota_24dev` (`iref`) | `3` | **`1`** (`<= 1` per port net) |
| `VDD`/`VSS` rail T-tap & diode-tie junction dots | Missing on rail nets | **Present** (`0` false dots on crossings) |
| Ohm glyph encoding in SVG text | Raw UTF-8 `Ω` (`10kÎ©` mojibake) | **`&#937;`** (`0` mojibake) |
| Mirrored `M_1`/`M_2` label clearance (`ahuja_ota_24dev`) | `~2px` (`"M1 M2"`) | **`>= 4px`** (`min_gap=2` count `0`) |
| `geom_export` duplicate rail segments / `InstanceArray` role bug | Present | **`0`** |
| SKY130 SerDes primitives (`diode` `A`/`K`, `SUB`, `mutual`, `vswitch`, `inv`/`buf`, `RepeatSpec`) | Missing | **All supported on $10\mathbb{Z}^2$** |
| `ahuja_ota_24dev` frame style | 8 jagged GND flags + dangling ticks | **Dual-rail `VDD`/`VSS` rectangular frame + inline labels** |
| `12` touchstones / `8` benchmark fixtures (`0` viols/cross/ll/lw, `<20ms`) | `12/12`, `8/8` (`13.47 ms`) | **`12/12`, `8/8` (`< 20.0 ms`)** |

- **Risks & Mitigations:**
  - *Legacy `*.geom.json` compatibility after adding `show_port_circle` / `symbol_hint`:* Both fields are strictly optional with backward-compatible defaults; add a round-trip test loading a pre-M7 3-tuple stub lockfile.
  - *`audit_svg_connectivity` recognizing `&#937;` & junction dots on rails:* `xml.etree.ElementTree` decodes `&#937;` natively; junction dots lie strictly on confirmed same-net T-taps so zero false shorts can occur (gated on `12/12` and `8/8`).
  - *`symbol_center_xy` refactor altering `P1–P7` rounding:* Preserve exact `0.5 * (bbox[0] + bbox[2])` arithmetic and run `tests/test_layer_c_solvers.py` + `tests/test_p3_semantics_generic_fixes.py` (plus CI full suite).
- **Rollback Order:** Reverse DAG revert (`PR-M7-3` -> `{PR-M7-2, PR-M7-1}`).
- **Stop Conditions (Return to Plan Gate):** Any `sketch/*.py` exceeds `400` raw LOC; total `src/cktir_flow/` exceeds `26,250` raw LOC; any `audit_svg_connectivity` failure on `12` touchstones or `8` benchmarks; or `max_lockfile_rerender_ms >= 20.0 ms`.

---

## 6. Independent Per-Track Handoff Packets

```text
Track / Wave: PR-M7-1 (Wave 1A, Patch — parallel with PR-M7-2)
Repository & branch: why250/cktir-flow, refactor/m7-dedup-headroom-geom-export-and-label-gap, base origin/main@d9a67c16d20c
Plan path: docs/plans/sketch-m7-analog-canvas-visual-parity-and-serdes-primitives-plan.md
Allowed write-set: src/cktir_flow/{__init__.py, layer_a/primitives.py, layer_c/__init__.py, layer_c/slot_actions.py, layer_c/affine_kinematics.py, layer_c/bridge_place.py, layer_c/joint_milp_2d.py, layer_c/sugiyama_sweep.py, layer_d/visual_audit.py, layer_d/orientation_audit.py, layer_d/semantic_audit.py}, src/cktir_flow/sketch/{geom_export.py, labels.py}, tests/test_sketch_cli_and_lockfile.py, tests/test_sketch_m7_geom_and_labels.py
Forbidden shared files: src/cktir_flow/sketch/{types,geom_table,symbols,compiler,guard,pipeline,render_svg,priors}.py, docs/sketch-synthesis-prompt.md, scripts/**, pyproject.toml
LOC quota & stop conditions: <= -115 raw LOC; stop if any P1-P7 or sketch test regresses
Verification commands: ruff check src tests scripts && pytest -q -rs tests/test_packaging_hygiene.py tests/test_layer_c_solvers.py tests/test_sketch_cli_and_lockfile.py tests/test_sketch_m7_geom_and_labels.py
```

```text
Track / Wave: PR-M7-2 (Wave 1B, Feat — parallel with PR-M7-1)
Repository & branch: why250/cktir-flow, feat/sketch-m7-visual-fidelity-and-serdes-primitives, base origin/main@d9a67c16d20c
Plan path: docs/plans/sketch-m7-analog-canvas-visual-parity-and-serdes-primitives-plan.md
Allowed write-set: src/cktir_flow/sketch/{types.py, geom_table.py, symbols.py, compiler.py, guard.py, pipeline.py, render_svg.py}, tests/{test_sketch_symbols_and_svg.py, test_sketch_hierarchy_and_arrays.py, test_sketch_compiler_and_corridor.py}
Forbidden shared files: src/cktir_flow/{__init__.py, layer_a/**, layer_b/**, layer_c/**, layer_d/**}, src/cktir_flow/sketch/{geom_export.py, labels.py, priors.py}, scripts/**, pyproject.toml
LOC quota & stop conditions: <= +110 raw LOC (every sketch/*.py <= 400); stop if any off-lattice pin or legacy lockfile break appears
Verification commands: ruff check src tests scripts && pytest -q -rs tests/test_sketch_symbols_and_svg.py tests/test_sketch_hierarchy_and_arrays.py tests/test_sketch_compiler_and_corridor.py tests/test_sketch_guard.py
```

```text
Track / Wave: PR-M7-3 (Wave 2, Milestone — after PR-M7-1 & PR-M7-2)
Repository & branch: why250/cktir-flow, feat/sketch-m7-dual-rail-ahuja-parity-and-signoff, base origin/main@<post_wave1_sha>
Plan path: docs/plans/sketch-m7-analog-canvas-visual-parity-and-serdes-primitives-plan.md
Allowed write-set: src/cktir_flow/sketch/priors.py, docs/sketch-synthesis-prompt.md, scripts/{eval_sketch_live_benchmark.py, eval_sketch_touchstones.py}, tests/test_sketch_live_benchmark.py, README.md, docs/plans/sketch-m7-analog-canvas-visual-parity-and-serdes-primitives-plan.md (git mv to archive/)
Forbidden shared files: all other src/**, pyproject.toml
LOC quota & stop conditions: <= +10 src raw LOC (total <= 26,250); stop if duplicate port circles, missing dual-rail frame, mojibake, or rerender >= 20 ms appears
Verification commands: ruff check src tests scripts && pytest -q -rs tests/test_sketch*.py tests/test_pr5_tooling_and_docs_hygiene.py && python3 scripts/eval_sketch_touchstones.py --out-dir /tmp/m7_touchstones && python3 scripts/eval_sketch_live_benchmark.py --mode fixture --out-dir /tmp/m7_bench
```
