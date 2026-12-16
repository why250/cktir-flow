# Changelog

All notable changes to **cktir-flow** are documented in this file.

## [0.15.3] - 2026-12-15

### Added
- **Visual Honesty Audit & Text-Aware ViewBox (`v0.15.0`)**: Added `src/cktir_flow/layer_d/visual_audit.py` (`audit_wire_wire_crossings`, `audit_svg_text_clipping`, `audit_svg_text_overlaps`, `audit_terminal_departures`), integrated `<text>` viewBox clipping into `audit_svg_viewbox_clipping`, extended `compute_full_extrema_viewbox` and post-fold label reflow + viewBox expansion, and added a calibrated soft wire-crossing penalty in `layer_d/scorer.py`. Eliminated all text viewBox clipping (`2 -> 0`) and reduced SVG text overlaps across 39 benchmarks by `74%` (`27 -> 7`, `0` on `opamp_cascode`).
- **Dummy-Device Isolation Dock (`v0.15.1`)**: Added `src/cktir_flow/layer_b/p4_dummy_dock.py` and `FlowConfig.isolate_dummy_devices: bool = True`. Deterministically isolates layout-matching `D == S` shorted dummy MOS devices (excluding diode-connected `G == D` loads and rail-tied MOS decoupling caps) into a labeled bottom **"Dummy Devices"** dock with SVS-verified local named stub pills and rail flags (`0` opens / `0` shorts, full `isolate_dummy_devices=False` opt-out preserved).
- **Crossing-Aware Orthogonal Trunk Router & Local Rail Flag Promotion (`v0.15.2`)**: Added `FlowConfig.crossing_penalty_weight: float = 12.0` and `FlowConfig.local_rail_span_threshold: float = 420.0`. Upgraded `layer_c/ortho_router.py`, `layer_c/astar.py`, and `layer_c/router.py` with crossing-aware trunk Y selection, lowest-crossing 1-bend L-elbow selection, and bend-bounded crossing-aware A* routing; upgraded `layer_b/p6_svg_emit.py:render_vdd_safe_power_rails` to promote isolated wide-span rail taps to local power flags.
- **Compact Textbook Labels, Density Tuning & Env-Gated Tier 4 Stress Suite (`v0.15.3`)**: Added `FlowConfig.label_style: str = "compact"` (`"compact"` | `"verbose"`) and CLI `--label-style`, shortening verbose dummy/folded prefixes in display text while preserving exact `data-ref` / `data-folded-refs` attributes; tuned `layer_c/corridor_expand.py` & `layer_c/grid_cost.py` compaction and raised `scorer.py` graduated soft utilization floor to `0.26`; added `tests/test_v015_visual_fidelity.py` and env-gated `tests/test_benchmarks_tier4_external.py`.

## [0.14.3] - 2026-12-15

### Added
- **Stratified Benchmark Expansion (`v0.14.0`)**: Added 12 self-contained Tier 2 multi-domain RF/BJT/Behavioral/Mixed-Signal benchmarks (`tests/fixtures/benchmarks_tier2/`) covering `ind`, `tcoil`, `npn`, `diode`, `isrc`, `vcvs`, `vccs`, `switch` (14+ total gated device kinds with Core 23), plus 4 Tier 3 PDK/PEX scale benchmarks (`ota_cmfb_tb`, `inverter_pex`, `opamp_cascode`, `preamplifier`) in `tests/test_benchmarks_tier2_tier3.py`.
- **4-Terminal Behavioral & Switch Symbol Support (`v0.14.0`)**: Added `draw_four_terminal` (`CP`, `CN`, `P`, `N`) in `layer_a/symbols_rf.py` and dispatched 4-pin `vcvs`/`vccs`/`ccvs`/`cccs`/`vswitch`/`switch` devices in `layer_a/primitives.py` for zero missing visible pins.
- **Parallel Multi-Finger Schematic Folding (`v0.14.1`)**: Added `layer_b/p4_parallel_fold.py`, `FlowConfig.fold_parallel_fingers: bool = True`, and `parallel_fold_min_count: int = 2`. Renders a single leader symbol with `(×M)` badge and `data-folded-refs="..."`, expands `compiled.pin_coords` for zero-open/zero-short connectivity audits against the original un-folded netlist, preserves raw netlist in RNL 0.4, and populates `instanceGroups` in `eda-source-v3`.
- **Medium-Scale Adaptive Multi-Band Compaction & Routing (`v0.14.2`)**: Added `layer_c/corridor_expand.py` (`compact_wide_grid_placement` for `N >= 16`, `AR > 4.0`), fixed `p4_placement.py` `single_dut_tb` testbench misclassification for multi-port active circuits, widened `p6_closure.py` single-page analog closure (`<= 45` devices) and multi-pass rip-up/reroute, and added PDK passive/BJT `SUB` pins to `_IMPLICIT_BULK_PINS` in `layer_d/scorer.py`.
- **CLI Batch Single-Cell Export & Cross-Repo Smoke (`v0.14.3`)**: Added `--module <NAME>` (target specific cell for `--eda-source`) and `--eda-source-dir <DIR>` (batch-export every module in `design.modules` to `<DIR>/<cellName>.eda.json`, strictly `maxItems: 1` per file) to `cktir-flow render`, plus env-gated `ANALOG_CANVAS_REPO` smoke validation.

## [0.13.2] - 2026-12-15
- **Zero-Error Draft-2020-12 `analog-canvas-eda-source-v3` Compliance (`src/cktir_flow/export/eda_source_v3.py`)**: Aligned `export_eda_source_v3` to pass Draft-2020-12 JSON Schema validation with 0 errors across all benchmarks: enforced single-cell `circuits` (`minItems: 1, maxItems: 1`, exporting `design.root` by default with optional `module_name=...` for subcircuit export), renamed `instances[*].pins` to `nodes` and added required `sourceParameters`/`sourceLengthUnit`/`sourceReviewedBinding`, normalized `deviceClass` to the 7-value enum (`mos` + `kind: nmos|pmos`, `voltage-source`, `current-source`, etc.), mapped `sourceTransform.mirror` to `none`/`horizontal`/`vertical`/`both`, normalized `ports[*].sourceDirection` to the 5-value enum, and emitted full `sourceGeometry` (`coordinateSystem`, `bounds`, `portOccurrences`, `internalNetMarkers`, `junctions`, `routes`, `contacts`, `unrouted`, `omittedDrawing`) in y-down source coordinates.
- **RNL 0.4 Local Supply/Ground Symbol Bindings (`src/cktir_flow/export/rnl.py`)**: Updated `_emit_rnl04_cell` to emit standard RNL 0.4 local `$SUPPLY` / `$GROUND` symbol bindings (`%sN = $SUPPLY @ATTACH #ref:pin::net => @PLACE(x, y); #ref:pin::net @WIRE {#ref:pin %sN:p};` and `$GROUND` equivalent) with collision-free grid coordinates.

## [0.13.1] - 2026-12-15
- **Strict `analog-canvas-eda-source-v3` Schema Compliance (`src/cktir_flow/export/eda_source_v3.py`, `src/cktir_flow/export/canvas_json.py`)**: Extracted clean-room Apache-2.0 `export_eda_source_v3` into `eda_source_v3.py` (re-exported from `canvas_json.py` and `export/__init__.py`), emitting strict top-level `{"schema", "circuits"}`, all 8 required circuit keys (`cellName`, `sourceDocumentId`, `nets`, `ports`, `instances`, `instanceGroups`, `sourceGeometry`, `extractionDiagnostics`), `sourceTransform.mirror` (`none`/`x`/`y`), structured `pins` arrays with `netId`/`sourcePoint`, and verified `netId` referential integrity.
- **Strict RNL 0.4 Grammar Alignment (`src/cktir_flow/export/rnl.py`)**: Updated `export_snapshot_rnl` (`dialect="rnl04"`, `grid_scale=GRID_UNIT`) to emit quoted `@ORIENT("...")`, logical grid coordinates (`round(px / grid_scale)` with deterministic collision resolution), SPICE positional pin indices (`#M1:1`/`#M1:2`/`#M1:3`), and `$SUPPLY_NET_SET` / `$SUPPLY` / `$GROUND` rail attachments while maintaining 23/23 SVS round-trip equivalence and `dialect="legacy"`.
- **`bus_corridor.py` Headroom Refactor (`src/cktir_flow/layer_c/bus_corridor.py`, `src/cktir_flow/layer_c/port_bundles.py`)**: Extracted `route_port_bundles` into `port_bundles.py` (re-exported from `bus_corridor.py` for zero caller churn), reducing `bus_corridor.py` from 593 to 406 raw lines and max file size repo-wide to 552 raw lines (`<= 555`).

## [0.13.0] - 2026-12-15
- **Standard RNL 0.4 & `analog-canvas-eda-source-v3` Interop (`src/cktir_flow/export/rnl.py`, `src/cktir_flow/export/canvas_json.py`, `src/cktir_flow/cli.py`)**: Aligned `export_snapshot_rnl` (`dialect="rnl04"` default, `"legacy"` opt-in) to standard RNL 0.4 block syntax (`* @RNL(type="header") { @USE-PACKAGE(name="rnl-std-all", version="0.4"); @VERSION("0.4") }`, `#ref @PLACE(gx, gy) => @ORIENT(...)`, `&net @WIRE { ... }`) verified with 23/23 SVS round-trips; added clean-room Apache-2.0 `export_eda_source_v3` (`"schema": "analog-canvas-eda-source-v3"`) and CLI `--rnl` / `--eda-source` flags.

## [0.12.0] - 2026-12-15
- **Read-Only Hierarchical Offline HTML Viewer & `viewer.py` Alignment (`src/cktir_flow/export/static_html.py`, `src/cktir_flow/viewer.py`, `src/cktir_flow/cli.py`, `demo/sar_adc_top.html`)**: Extended `build_static_html` with deduplicated `submodules` for click-to-drill-down hierarchy and breadcrumb navigation, whole-net `data-net` click highlighting, light/dark canvas toggle, and client-side SVG download (0 CDN, 0 editor state); added `--recursive` to `cktir-flow render`; aligned `viewer.py` with cursor-anchored wheel zoom, drag-pan, and net highlight; regenerated `demo/sar_adc_top.html` recursively.

## [0.11.2] - 2026-12-15
- **Semantic Wire Attributes, `CrossingStyle.BRIDGE` & 600-Line Headroom Refactor (`src/cktir_flow/layer_b/p6_closure.py`, `src/cktir_flow/layer_b/p6_svg_emit.py`, `src/cktir_flow/layer_c/grid_placer.py`, `src/cktir_flow/layer_c/grid_cost.py`)**: Emitted `data-net` and `data-net-class` (`power`/`ground`/`clock`/`bus`/`signal`) on every routed wire `<path>`, wired `CrossingStyle.BRIDGE` M/L micro-bridge hops (default remains `PLAIN`), and split `p6_closure.py` / `grid_placer.py` so every file in `src/cktir_flow/` stays `<= 600` raw lines.

## [0.11.1] - 2026-12-15
- **Analog/RF Vector Symbols & Palette Regression (`src/cktir_flow/layer_a/primitives.py`, `src/cktir_flow/layer_a/symbols_rf.py`, `src/cktir_flow/layer_a/palette.py`, `tests/test_symbol_palette.py`)**: Completed horizontal vector glyphs for `ind`, `diode`, `vsrc`, and `isrc`, added `symbols_rf.py` (`draw_bjt`, `draw_tcoil`) and `palette.py` (`render_symbol_palette`), and added integer-lattice pin/bbox and end-to-end BJT/T-Coil connectivity regression tests.

## [0.11.0] - 2026-12-15
- **CSS Theme Skins & Publication-Grade `--no-header` Mode (`src/cktir_flow/layer_a/theme.py`, `src/cktir_flow/config.py`, `src/cktir_flow/layer_b/p7_annotate.py`, `src/cktir_flow/layer_d/defects.py`, `src/cktir_flow/cli.py`)**: Added `SchematicTheme` with 4 built-in skins (`classic`, `paper`, `dark`, `xschem`), `FlowConfig.theme` & `FlowConfig.minimal_frame`, CLI `--theme` / `--no-header` flags, and theme-aware power-rail defect audits.

## [0.10.2] - 2026-12-15
- **SKY130 SerDes 5G Live GitHub Pages Demo Upgrade (`M3`, `demo/cross_eda_migration.html`, `demo/index.html`, `tests/test_static_html_export.py`)**: Upgraded the 4th zero-CDN showcase card from `FIVE_T_OTA` to flagship **`SERDES_TCOIL_CTLE_TOP`** (`14 devs · K/S/Hierarchy · <0.1 dB`), embedding interactive Top (`90.3`) / `CTLE_STAGE` (`92.2`) Flow schematics, live `ngspice` CTLE + T-Coil AC peaking Bode parity (`+3.74 dB @ 1.97 GHz`, `max |ΔGain| = 0.000 dB`), and the 16/16 4×4 SerDes migration scoreboard (`cktir-eda v0.4.0`).

## [0.10.1] - 2026-12-15
- **Live GitHub Pages Cross-EDA Demo Upgrade (`demo/cross_eda_migration.html`, `demo/index.html`, `tests/test_static_html_export.py`)**: Added a 4th zero-CDN showcase card (`Cross-EDA Migration: Xschem ↔ KiCad ↔ LTspice`) combining the compiled `FIVE_T_OTA` schematic, overlaid live `ngspice` DC OP & AC Bode parity SVG, verified 4×4 bidirectional compatibility matrix (`16/16` SVS), and 1-click CLI copy bar.

## [0.10.0] - 2026-12-14
- **Complete Geometry Handoff (`src/cktir_flow/compiler.py`, `tests/test_compile_geometry.py`)**: Upgraded `FlowSchematicCompiler.compile_geometry` to return typed `ModuleGeometryPlan` / `PlacedSymbolPlan` (`geometry_plan_version=1`) covering both leaf devices (`snap.placed_devs`) and hierarchical instances (`snap.placed_insts`), serializing per-net orthogonal wire segments (including stub segments) from `PassSnapshot.wire_segments`, and reading `grid_step` from `FlowConfig.grid_unit`. Verified flat OTA (`5/5` devices, 6 wire nets), hierarchical `SAR_ADC_8B_TOP` (`7/7` instances, 38 wire nets, 123 segments), and mixed device+instance modules with deterministic output.
- **Version-Compat & Current-Pair Wheel CI (`.github/workflows/ci.yml`)**: Fixed the unsupported-host (`<3.8.0`) check to derive the current `cktir-flow` version from `pyproject.toml` and assert that pip fails specifically due to `cktir>=3.8.0`. Added a pinned current-pair wheel job (`cktir@5.3.0` + `cktir-eda@0.3.0` + `cktir-flow`) with `pip check`, entry-point verification, hierarchical `SAR_ADC_8B_TOP` `compile_geometry` probe (`7/7` placements), and zero-skip bridge tests.
- **Host Compatibility Policy & Drift Guard (`README.md`, `tests/test_packaging_hygiene.py`)**: Documented the `cktir>=3.8.0` floor, API v1+v2 support, intentional upper-bound policy paired with runtime `API_VERSION` gating, and floor-bump trigger; added a packaging hygiene test preventing `pyproject.toml` and `README.md` from drifting.

## [0.9.1] - 2026-12-14
- **EDA Geometry Handoff (`compile_geometry`)**: Added lightweight `compile_geometry` handoff on `FlowSchematicCompiler` so external EDA backends (`cktir-eda`) can reuse deterministic Flow placement and routing.
- **Hierarchical Static HTML Fix (`src/cktir_flow/export/static_html.py`)**: Fixed `AttributeError` on hierarchical modules (`SAR_ADC_8B_TOP`) by reading `Instance.pin_bindings` with regression coverage in `tests/test_static_html_export.py`.
- **Live Interactive GitHub Pages Demo (`demo/`, `.github/workflows/pages.yml`)**: Published zero-CDN interactive schematics (`STRONGARM_COMP`, `RRIO_OPAMP`, `SAR_ADC_8B_TOP`) at `https://why250.github.io/cktir-flow/`.

## [0.9.0] - 2026-12-13
- **Standalone `cktir-flow` CLI (`src/cktir_flow/cli.py`, `pyproject.toml`)**: Added `[project.scripts] cktir-flow = "cktir_flow.cli:main"` with `cktir-flow render <input> [-o out.svg] [--html out.html] [--subckt NAME] [--pdk ...] [--solver flow|milp|fast] [--dc-op FILE] [--instance PATH] [--strict] [--json]`, auto-detecting `.sp`/`.spice`/`.cir`/`.net`/`.cdl` SPICE netlists (delegating to `cktir.import_spice:import_spice_file`) as well as `.ckt.json`/`.ckt.jsonc`/`.ckt.yaml` files.
- **Offline Single-File HTML Exporter (`src/cktir_flow/export/static_html.py`)**: Added `build_static_html(module, page, *, title=None, source_label=None)` emitting a 100% offline, zero-CDN, zero-`fetch` interactive HTML viewer with inline SVG, pan/zoom/Reset controls, layout score & hard-gate badges, and client-side device/net highlight search.
- **Contract & Release Gate (`tests/test_cli_standalone.py`, `tests/test_static_html_export.py`, `tests/test_plugin_contract.py`, `.github/workflows/publish.yml`)**: Added standalone CLI and HTML exporter regression tests, allowlisted public `cktir.import_spice:import_spice_file` in the AST boundary test, and added a `cktir-flow render` SPICE-to-SVG/HTML smoke check to the wheel publish workflow.

## [0.8.2] - 2026-12-13
- **Release Pipeline Wheel Smoke Test (`.github/workflows/publish.yml`)**: Added an isolated clean-venv wheel installation check (`pip check`, all 5 registered entry points `flow`, `flow-rnl`, `flow-canvas`, `sa`, `milp`, and `cktir info | grep -q flow`) prior to PyPI Trusted Publishing.
- **Docs & Packaging Hygiene (`README.md`, `CHANGELOG.md`, `tests/test_packaging_hygiene.py`)**: Synchronized `README.md` to reflect completed `v0.8.1` API v1/v2 compatibility and `pip install "cktir[schematic]"` / `pip install cktir-flow` installation, added `CHANGELOG.md`, and added packaging/link hygiene tests.

## [0.8.1] - 2026-12-13
- **API v2 Test Migration (`tests/`)**: Migrated test imports from removed `cktir` core internals to `cktir.schematic.api` and replaced builtin compiler comparison with deterministic `flow` regression assertions (`68 passed, 0 skipped`).
- **Paired Host CI Matrix (`.github/workflows/ci.yml`)**: Added pinned API v1 (`cktir==3.8.0`) and API v2 (`cktir==4.1.0`) wheel jobs alongside host `main` verification.

## [0.8.0] - 2026-12-13
- **Self-Contained Renderer & Web Viewer (`src/cktir_flow/render/`, `src/cktir_flow/viewer/`)**: Adopted SVG symbol/rendering primitives, interactive Web Workbench (`build_viewer_html`, `serve_web_viewer`), and `sa`/`milp` placement solver entry points (`cktir.placement_solvers`) to decouple from `cktir` core.
- **Modular Layer B & Guardrails**: Split monolithic `p4_placement` into focused strategy modules with an enforced `<= 600` LOC per-file guardrail and AST import boundary (`cktir.schematic.api` only).

## [0.7.0] - 2026-12-12
- **SAR12 Top-Level Routing & Instance DC Overlays**: Improved multi-instance top-level placement/routing for `SAR_ADC_12bit` (`0` opens/shorts/floating ports) and added hierarchical instance-scoped DC operating-point overlay filtering (`--instance`).

## [0.5.0] - 2026-12-11
- **Geometry Bridge Exporters (`flow-rnl`, `flow-canvas`)**: Added `cktir.backends` entry points exporting `RNL 0.4` (`@PLACE`/`@WIRE`) and clean-room Portable Canvas JSON (`export_design_canvas_json`, `export_snapshot_canvas_json`, `export_snapshot_rnl`) for out-of-process interoperability with `analog-canvas`.
