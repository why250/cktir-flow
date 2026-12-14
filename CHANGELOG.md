# Changelog

All notable changes to **cktir-flow** are documented in this file.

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
