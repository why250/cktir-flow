# Changelog

All notable changes to **cktir-flow** are documented in this file.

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
