# Schematic Rendering, Read-Only Viewer & Analog Canvas Interop Plan (`v0.10.2 -> v0.13.0`)

> **Baseline:** `main@bb09f06` (`v0.10.2`, `45` Python files in `src/cktir_flow/`, `8,779` non-blank/non-comment SLOC / `10,019` raw lines; largest modules `src/cktir_flow/layer_c/grid_placer.py` at `585 / 600` SLOC [`656` raw] and `src/cktir_flow/layer_b/p6_closure.py` at `566 / 600` SLOC [`615` raw]; `ruff check src tests` `0` errors; `pytest -q` `84 passed`; paired host `why250/cktir` `main@2180132` `v5.4.1`).
> **Objective:** Elevate `cktir-flow` rendering quality and interoperability across five cohesive, clean-room Apache-2.0 PRs: (1) CSS theme skins & publication-grade `--no-header` SVG mode, (2) complete horizontal analog/RF vector symbols & golden palette snapshots, (3) semantic `data-net` wire classes, optional `CrossingStyle.BRIDGE`, and headroom splitting for `p6_closure.py` / `grid_placer.py`, (4) strictly **read-only** hierarchical drill-down & click-to-highlight-net offline HTML / Web Viewer, and (5) true **RNL 0.4** & **`analog-canvas-eda-source-v3`** protocol interop so heavy interactive editing and publication finishing delegate cleanly to `analog-canvas` without duplicating a heavy editor or crossing AGPL-3.0 boundaries.
> **Related Docs:** [`docs/analog-canvas-bridge-plan.md`](analog-canvas-bridge-plan.md) · [`docs/standalone-spice-cli-and-html-export-plan.md`](standalone-spice-cli-and-html-export-plan.md) · [`docs/geometry-handoff-and-compat-ci-plan.md`](geometry-handoff-and-compat-ci-plan.md).

## 1. Code-Audited Gaps

| ID | Gap Area | Current Code Evidence (`file:symbol`) | Target Production Standard |
|---|---|---|---|
| **G1** | Inline hardcoded SVG styles & no publication-clean mode | `src/cktir_flow/layer_a/primitives.py:draw_mosfet` (`L42–L83`), `draw_two_terminal` (`L98–L120`), and `src/cktir_flow/layer_b/p7_annotate.py:_build_svg` (`L230–L248`) hardcode hex colors (`#0f172a`, `#2563eb`, `#ffffff`) and header chrome directly on SVG nodes; `FlowConfig` (`src/cktir_flow/config.py:21–40`) has no theme or frame-chrome option. | Introduce `src/cktir_flow/layer_a/theme.py:SchematicTheme` with 4 built-in CSS skins (`classic`, `paper`, `dark`, `xschem`) and `FlowConfig.minimal_frame` (`--no-header` CLI flag) for publication/slide-ready SVGs with zero regression on `classic`. |
| **G2** | Incomplete horizontal passive/source symbols & missing RF/BJT primitives | `src/cktir_flow/layer_a/primitives.py:draw_two_terminal` (`L101–L120`) specializes only `res` and `cap` for `horizontal=True`, falling back to a generic rectangle for `ind`, `diode`, `vsrc`, and `isrc`; no dedicated BJT (NPN/PNP) or SerDes center-tap T-Coil symbol; no symbol-palette snapshot regression test. | Complete horizontal vector glyphs for `ind`/`diode`/`vsrc`/`isrc`, add `src/cktir_flow/layer_a/symbols_rf.py` (`draw_bjt`, `draw_tcoil`), add `src/cktir_flow/layer_a/palette.py:render_symbol_palette`, and enforce grid-snapped pin/bbox regression in `tests/test_symbol_palette.py`. |
| **G3** | Missing wire net semantics, unwired `CrossingStyle.BRIDGE`, and tight 600-SLOC headroom | `src/cktir_flow/layer_b/p6_closure.py` (`566` SLOC / `615` raw) emits wire `<path>` elements without `data-net` or `data-net-class` attributes; `config.py:CrossingStyle.BRIDGE` (`L14–L18`) is defined but not wired end-to-end; `layer_c/grid_placer.py` sits at `585 / 600` SLOC (`656` raw). | Emit `data-net` and `data-net-class` (`power`/`ground`/`clock`/`bus`/`signal`) on every wire `<path>`, wire `CrossingStyle.BRIDGE` micro-hops (default remains `PLAIN`), and split `p6_closure.py` (`p6_svg_emit.py`) and `grid_placer.py` (`grid_cost.py`) to keep every module comfortably `<= 500` SLOC (`<= 600` raw). |
| **G4** | Flat single-module offline HTML & legacy `viewer.py` zoom | `src/cktir_flow/export/static_html.py:build_static_html` (`L26–L197`) embeds only one flat SVG with text-filter dimming (no click-to-highlight electrical net, no hierarchical subcircuit drill-down); `src/cktir_flow/viewer.py:build_viewer_html` (`L13–L160`) uses button-only `scale(zoom)` without cursor-anchored wheel zoom or drag-pan. | Extend `build_static_html` with optional `submodules` for **read-only** click-to-drill-down hierarchy + breadcrumb bar, `data-net` whole-net highlight, theme toggle, and SVG download (0 CDN, 0 editor state); align `viewer.py` pan/zoom/net-highlight; add `--recursive` to `cktir-flow render`. |
| **G5** | Non-standard RNL comments & missing `analog-canvas-eda-source-v3` handoff | `src/cktir_flow/export/rnl.py:export_snapshot_rnl` (`L74–L95`) emits custom `*# @VERSION("0.4")` comment lines instead of standard RNL 0.4 blocks (`* @RNL(type="header") { @USE-PACKAGE(name="rnl-std-all", version="0.4"); @VERSION("0.4")}` and `* @RNL { #ref @PLACE(...); &net @WIRE {...}; }`); `export/canvas_json.py` emits only a custom portable schema, not `analog-canvas-eda-source-v3`. | Align `export_snapshot_rnl` (`dialect="rnl04"` default, `"legacy"` opt-in) to standard RNL 0.4 syntax and add clean-room `export_eda_source_v3` (`"schema": "analog-canvas-eda-source-v3"`) plus CLI `--rnl` / `--eda-source` flags for seamless handoff to `analog-canvas`. |

## 2. Execution Matrix (Dependencies, Risk & Budget)

| PR | Target Version | Fixes | Depends On | Parallelizable With | Est. Runtime SLOC | Test SLOC | Risk | CI Impact |
|---|---|---|---|---|---:|---:|---|---|
| **PR-1** | `v0.11.0` | G1 | None | PR-2 | `+220` | `+90` | Low | `< 2s` |
| **PR-2** | `v0.11.1` | G2 | None | PR-1 | `+280` | `+110` | Low | `< 2s` |
| **PR-3** | `v0.11.2` | G3 | None | PR-1, PR-2 | `+140` (split refactor) | `+95` | Medium | `< 4s` |
| **PR-4** | `v0.12.0` | G4 | PR-1, PR-3 | PR-5 | `+320` | `+120` | Medium | `< 5s` |
| **PR-5** | `v0.13.0` | G5 | PR-3 | PR-4 | `+260` | `+130` | Medium | `< 3s` |

## 3. Sequenced PR Specifications

### PR-1 (`v0.11.0`): CSS Theme Skins & Publication-Grade `--no-header` Mode
- **Fixes Gap:** `G1`
- **Target Files:**
  - `src/cktir_flow/layer_a/theme.py` (new, `<= 180` SLOC)
  - `src/cktir_flow/config.py`, `src/cktir_flow/layer_b/p7_annotate.py`, `src/cktir_flow/layer_d/defects.py`, `src/cktir_flow/cli.py`
  - `tests/test_themes_and_minimal_frame.py` (new)
- **Interface & CLI Contracts:**
  - `SchematicTheme` frozen dataclass with `get_theme(name: str) -> SchematicTheme` supporting `"classic"`, `"paper"`, `"dark"`, and `"xschem"`.
  - `FlowConfig` adds `theme: str = "classic"` and `minimal_frame: bool = False`.
  - `cktir-flow render` adds `--theme {classic,paper,dark,xschem}` and `--no-header`.
- **Risk & Mitigation:** `layer_d/defects.py:audit_vdd_label_crossings` and `audit_devices_above_vdd` currently match `#dc2626`; update both to recognize `data-net-class="power"` / `class="rail power"` first with `#dc2626` fallback so non-red themes (`paper`) remain audited accurately.

### PR-2 (`v0.11.1`): Analog/RF Vector Symbols & Symbol Palette Snapshot Regression
- **Fixes Gap:** `G2`
- **Target Files:**
  - `src/cktir_flow/layer_a/primitives.py` (complete horizontal `ind`/`diode`/`vsrc`/`isrc`)
  - `src/cktir_flow/layer_a/symbols_rf.py` (new, `<= 220` SLOC: `draw_bjt`, `draw_tcoil`)
  - `src/cktir_flow/layer_a/palette.py` (new, `<= 140` SLOC: `render_symbol_palette(theme: str = "classic") -> str`)
  - `tests/test_symbol_palette.py` (new)
- **Interface Contract:**
  - `draw_bjt(cx, cy, *, kind: str, ref: str, title: str, subtitle: str, flip_x: bool = False) -> SymbolRender` (`pins={"C", "B", "E"}`).
  - `draw_tcoil(cx, cy, *, ref: str, title: str, subtitle: str) -> SymbolRender` (`pins={"P1", "P2", "CT"}`).
- **Risk & Mitigation:** Verify every new symbol's pins sit on integer lattice coordinates on/at the `bbox` boundary and pass end-to-end `audit_svg_connectivity` in minimal BJT and SerDes T-Coil circuits.

### PR-3 (`v0.11.2`): Semantic Wire Attributes, `CrossingStyle.BRIDGE` & 600-LOC Headroom Refactor
- **Fixes Gap:** `G3`
- **Target Files:**
  - `src/cktir_flow/layer_b/p6_closure.py` + new `src/cktir_flow/layer_b/p6_svg_emit.py`
  - `src/cktir_flow/layer_c/grid_placer.py` + new `src/cktir_flow/layer_c/grid_cost.py`
  - `tests/test_packaging_hygiene.py`, `tests/test_layer_c_routing.py`
- **Interface Contract:**
  - Every routed wire `<path>` carries `data-net="{net}"` and `data-net-class="{power|ground|clock|bus|signal}"`.
  - `FlowConfig(crossing_style=CrossingStyle.BRIDGE)` emits M/L micro-bridge hops only when a non-connecting orthogonal crossing is `>= 10.0px` clear of both segment endpoints and every device/instance `bbox`; default remains `CrossingStyle.PLAIN`.
- **Risk & Mitigation:** Assert `audit_svg_connectivity` (`opens == 0`, `shorts == 0`) and `wire_device_crossings == 0` under both `PLAIN` and `BRIDGE` modes.

### PR-4 (`v0.12.0`): Read-Only Hierarchical Offline HTML Viewer & `viewer.py` Alignment
- **Fixes Gap:** `G4`
- **Target Files:**
  - `src/cktir_flow/export/static_html.py`, `src/cktir_flow/viewer.py`, `src/cktir_flow/cli.py`
  - `demo/sar_adc_top.html` (regenerated with hierarchical drill-down)
  - `tests/test_static_html_export.py`
- **Interface & CLI Contracts:**
  - `build_static_html(module, page, *, title=None, source_label=None, submodules: dict[str, CompiledSchematic] | None = None, theme: str = "classic") -> str`.
  - `cktir-flow render` adds `--recursive` to compile referenced subcircuits once per unique module name and embed them in a single zero-CDN HTML file.
  - Clicking an `instance` group opens its compiled subcircuit with a breadcrumb bar (`TOP > CHILD > LEAF`); clicking any wire or pin highlights all `data-net` elements for that net; includes light/dark canvas toggle and SVG download button.
- **Risk & Mitigation:** Deduplicate embedded submodule SVGs by canonical module name (maintaining an instance-path stack in JS rather than duplicating SVG payloads) to bound HTML file size on multi-instance arrays.

### PR-5 (`v0.13.0`): True RNL 0.4 Compliance & `analog-canvas-eda-source-v3` Interop
- **Fixes Gap:** `G5`
- **Target Files:**
  - `src/cktir_flow/export/rnl.py`, `src/cktir_flow/export/canvas_json.py`, `src/cktir_flow/export/__init__.py`, `src/cktir_flow/cli.py`
  - `tests/test_export_rnl.py`, `tests/test_export_canvas_json.py`
- **Interface & CLI Contracts:**
  - `export_snapshot_rnl(design, *, solver="flow", include_wires=True, invert_y=True, dialect: Literal["rnl04", "legacy"] = "rnl04", config=None) -> str`:
    - Emits valid SPICE netlist + `* @RNL(type="header") { @USE-PACKAGE(name="rnl-std-all", version="0.4"); @VERSION("0.4")}` + `* @RNL { #ref @PLACE(gx, gy) => @ORIENT(...); &net @WIRE {#a:p #b:q}; ... }`.
  - `export_eda_source_v3(design, *, solver="flow", config=None) -> dict[str, Any]`:
    - Clean-room serializer emitting `"schema": "analog-canvas-eda-source-v3"` with `circuits[].{cellName, sourceDocumentId, nets, ports, instances}` and solved `sourcePosition` / `sourceTransform`.
  - `cktir-flow render` adds `--rnl <path>` and `--eda-source <path>`.
- **Risk & Mitigation:** Validate SPICE+RNL round-trip via `cktir.import_spice.import_spice_file` + `cktir.check_svs` (`equivalent is True`) and validate `eda-source-v3` JSON structure deterministically in unit tests without importing or copying any AGPL-3.0 code from `analog-canvas`.

## 4. Non-Goals & Compatibility Guardrails
- **Strict Clean-Room / License Separation:** Zero code, symbol geometry, font, or asset copying from AGPL-3.0 `analog-canvas`; `cktir-flow` remains 100% Apache-2.0 and interacts strictly via open file protocols (RNL 0.4, EDA Source v3 JSON).
- **No Interactive Schematic Editor in `cktir-flow`:** No drag-to-edit wiring, undo/redo transaction stacks, or npm/React/D3/ELK runtime dependencies. Offline HTML and `viewer.py` remain strictly **read-only**, 0-CDN, and self-contained; manual schematic editing is delegated to `analog-canvas` or `xschem`.
- **Zero Regression Invariants:** Default `theme="classic"`, `minimal_frame=False`, and `crossing_style=CrossingStyle.PLAIN` preserve `23/23` hard gates passed, `23/23 >= 85.0` (avg `>= 92.5`), byte-identical determinism, and `<= 600` LOC per source module.

## 5. Verification Commands & Acceptance Dashboard

```bash
ruff check src tests
pytest -q
python3 -c 'from pathlib import Path; bad=[(str(p), len(p.read_text().splitlines())) for p in Path("src/cktir_flow").rglob("*.py") if len(p.read_text().splitlines())>600]; assert not bad, bad; print("All <= 600 raw lines")'
cktir-flow render ../cktir/benchmarks/analog_ip/01_five_t_ota.ckt.json --theme paper --no-header -o /tmp/ota_paper.svg --rnl /tmp/ota.rnl.sp --eda-source /tmp/ota.eda.json --strict
cktir-flow render ../cktir/benchmarks/sar_adc/sar_adc_top.ckt.json --html /tmp/sar_top.html --recursive --strict
```

| Metric | Baseline (`v0.10.2`) | Target (`v0.13.0`) |
|---|---|---|
| Files in `src/cktir_flow/` over `600` raw lines | `2` (`656`, `615`) | **`0`** |
| Built-in SVG themes & `--no-header` mode | `1` (hardcoded), none | **`4` skins + `--no-header`** |
| Horizontal passive/source + BJT/T-Coil glyphs | 4 fallback rectangles | **100% vector + palette snapshot tests** |
| Offline HTML read-only interaction | Single-module text filter | **`--recursive` drill-down + `data-net` net highlight** |
| `analog-canvas` protocol handoff | Custom `*#` RNL + custom JSON | **Standard RNL 0.4 + `analog-canvas-eda-source-v3`** |
| Test & benchmark gates | `84 passed`, `23/23 >= 85.0` | **`>= 105 passed`, `23/23 >= 85.0`, `ruff` 0 errors** |
