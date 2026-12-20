# Standalone SPICE-to-SVG/HTML CLI Plan (`v0.8.2 -> v0.9.0`)

> **Baseline:** `main@08747da` (`43` Python files in `src/cktir_flow/`, `8,365` non-blank/non-comment LOC, largest module `src/cktir_flow/layer_c/grid_placer.py` at `585 / 600` LOC, `70` pytest tests collected, `ruff check src tests` clean, `pyproject.toml` exposes `0` `[project.scripts]` CLI entrypoints, `src/cktir_flow/viewer.py` only serves a localhost HTTP workbench via `cktir serve`).
> **Objective:** Make `cktir-flow` immediately usable as a standalone SPICE/CktIR-to-SVG and self-contained offline HTML schematic compiler (`cktir-flow render netlist.sp -o out.svg --html out.html`) while keeping every module `<= 600` LOC and preserving the strict public-API import boundary with `cktir`.
> **Related Docs:** [`docs/api-v2-regression-plan.md`](api-v2-regression-plan.md) · [`docs/pypi-sync-and-docs-hygiene-plan.md`](pypi-sync-and-docs-hygiene-plan.md) · Companion host plan `why250/cktir:docs/ai-native-mcp-showcase-plan.md`.

## 1. Code-Audited Gaps

| ID | Gap Area | Current Code Evidence (`file:symbol`) | Target Production Standard |
|---|---|---|---|
| **G1** | No offline single-file HTML export | `src/cktir_flow/viewer.py:build_viewer_html` (`L13–L184`) and `serve_web_viewer` (`L255–L266`) require a running localhost HTTP server (`cktir serve`) and `WorkbenchKernel` file paths; schematics cannot be attached to GitHub PRs or hosted on static pages as interactive single-file HTML. | Add `src/cktir_flow/export/static_html.py:build_static_html(module, page, *, title=None, source_label=None) -> str` (`<= 220` LOC) emitting a 100% offline, zero-CDN, zero-`fetch` HTML viewer with embedded SVG, `LayoutMetrics` badge, pan/zoom, and client-side net/device highlight. |
| **G2** | No standalone `cktir-flow` CLI for direct SPICE input | `pyproject.toml` defines `[project.entry-points]` but `0` `[project.scripts]`; non-CktIR users with an existing `.sp`/`.spice`/`.cir` netlist must run `cktir import-spice` then `cktir render --compiler flow` in two separate steps. | Add `src/cktir_flow/cli.py:main` (`<= 220` LOC) registered as `[project.scripts] cktir-flow = "cktir_flow.cli:main"` with `cktir-flow render <input> [-o out.svg] [--html out.html] [--subckt NAME] [--pdk ...] [--solver flow|milp|fast] [--dc-op FILE] [--instance PATH]` auto-detecting `.sp`/`.spice`/`.cir`/`.net`/`.cdl` vs `.ckt.json`/`.ckt.jsonc`/`.ckt.yaml`. |
| **G3** | AST import boundary allowlist & release smoke check | `tests/test_plugin_contract.py:test_ast_import_boundary_against_cktir_api_v2` (`L184–L235`) allowlists `cktir.parser:load_design` but not `cktir.import_spice:import_spice_file`; `.github/workflows/publish.yml` does not smoke-test the standalone `cktir-flow` CLI. | Extend the AST boundary allowlist strictly to public `cktir.import_spice: {"import_spice_file"}` (zero private imports), add CLI + HTML tests, and add a `cktir-flow render` smoke check to `.github/workflows/publish.yml`. |

## 2. Execution Matrix (Dependencies, Risk & Budget)

| PR | Version | Fixes | Depends On | Parallelizable With | Est. Runtime LOC | Test/CI LOC | Risk | CI Impact |
|---|---|---|---|---|---:|---:|---|---|
| **C1** | `v0.9.0` prep | G1 | None | Host `cktir` M1 | `+180` | `+75` | Low | `< 2s` |
| **C2** | `v0.9.0` | G2, G3 | C1 | Host `cktir` M1, M2 | `+190` | `+95` | Medium | `< 5s` |

## 3. Sequenced PR Specifications

### C1 (`v0.9.0` prep): Self-Contained Static HTML Schematic Exporter
- **Fixes Gap:** `G1`
- **Target Files:**
  - `src/cktir_flow/export/static_html.py` (new, `<= 220` LOC)
  - `src/cktir_flow/export/__init__.py` (re-export `build_static_html`)
  - `tests/test_static_html_export.py` (new)
- **Interface Contract:**
  - `build_static_html(module: Module, page: SchematicPage, *, title: str | None = None, source_label: str | None = None) -> str`
  - Embeds:
    1. Compiled `page.svg` inline inside a pan/zoom viewport (`wheel` zoom + pointer drag + `Reset` button).
    2. Compact header displaying `module.name`, `source_label`, `page.metrics.layout_score`, `hard_gates_passed` badge, and device/net counts.
    3. Client-side device/net search filter highlighting matching SVG `<g>`/`<text>` elements with zero server roundtrips.
- **Non-Goals & Compatibility Guardrails:**
  - Zero external `<script src=...>` or `<link href=http...>` URLs; zero `fetch('/api/...')` calls.
  - Keep `src/cktir_flow/viewer.py` (`cktir serve`) 100% unchanged and backward compatible.
  - Module size strictly `<= 220 <= 600` LOC.
- **Risk & Mitigation:**
  - **Risk:** Unescaped device/net names or filenames break HTML/JS rendering (XSS or syntax error).
  - **Mitigation:** Escape all interpolated titles/labels with `html.escape` and serialize metadata via `json.dumps(...).replace("</", "<\\/")`; verify with a test containing `<>&"'` characters in `source_label`.
- **Verification Commands & Definition of Done:**
  ```bash
  ruff check src tests
  CKTIR_BENCHMARKS_DIR=../cktir/benchmarks pytest -q -rs tests/test_static_html_export.py tests/test_plugin_contract.py
  ```
  - Output HTML contains `<!DOCTYPE html>`, `<svg`, `hard_gates_passed` / score badge, `0` occurrences of `http://`, `https://` CDN scripts, or `fetch("/api/`, and passes `test_src_module_per_file_loc_ceiling`.

### C2 (`v0.9.0` release): Standalone `cktir-flow` CLI (SPICE & CktIR -> SVG / HTML)
- **Fixes Gaps:** `G2`, `G3`
- **Target Files:**
  - `src/cktir_flow/cli.py` (new, `<= 220` LOC)
  - `pyproject.toml` (`[project.scripts] cktir-flow = "cktir_flow.cli:main"`, bump `version = "0.9.0"`)
  - `src/cktir_flow/__init__.py` (`__version__ = "0.9.0"`)
  - `tests/test_cli_standalone.py` (new)
  - `tests/test_plugin_contract.py` (allowlist public `cktir.import_spice: {"import_spice_file"}`)
  - `.github/workflows/publish.yml` (add `cktir-flow render` smoke check in wheel test)
  - `README.md`, `CHANGELOG.md`
- **Interface & CLI Contract:**
  - `cktir-flow render <input> [-o out.svg] [--html out.html] [--subckt NAME] [--pdk sky130|gf180mcu|ihp_sg13g2] [--solver flow|milp|fast] [--dc-op FILE] [--instance PATH]`
  - Behavior:
    - If `<input>` suffix (case-insensitive) is in `{".sp", ".spice", ".cir", ".net", ".cdl"}`: imports via `cktir.import_spice:import_spice_file(path, pdk=args.pdk)` into a temporary `Design` and selects `--subckt` (or `design.root` if omitted); fails with exit code `2` and lists available module names if `--subckt` is not found.
    - Otherwise loads via `cktir.parser:load_design(path)` and selects `--subckt` (or `design.root`).
    - Compiles via `compile_schematic(module, compiler="flow", solver=args.solver, dc_op=..., instance_path=...)`.
    - Writes SVG to `-o` (defaults to `<stem>.svg` if neither `-o` nor `--html` is given) and/or static HTML to `--html` via `build_static_html(...)`.
    - Prints a concise one-line JSON or human summary (`module`, `score`, `hard_gates_passed`, `svg`, `html`) and exits `0` (or `1` on hard-gate failure when `--strict` is passed).
- **Non-Goals & Compatibility Guardrails:**
  - Do NOT duplicate SPICE parsing inside `cktir-flow`; delegate 100% to `cktir.import_spice:import_spice_file`.
  - Preserve `cktir>=3.8.0` dependency floor, API v1/v2 compatibility, all `5` entry points, and `<= 600` LOC/file guardrail.
- **Risk & Mitigation:**
  - **Risk:** `import_spice_file` signature differences between `cktir 3.8.0` (API v1 pinned wheel in `ci.yml`) and `cktir 4.x` (API v2).
  - **Mitigation:** Inspect `import_spice_file` kwargs compatibility on both `3.8.0` and `4.x` (or pass only `path` / inspect supported kwargs before passing `pdk`) and verify via the existing pinned `3.8.0` + `4.1.0` wheel CI matrix in `.github/workflows/ci.yml`.
- **Verification Commands & Definition of Done:**
  ```bash
  ruff check src tests
  CKTIR_BENCHMARKS_DIR=../cktir/benchmarks pytest -q -rs tests/test_cli_standalone.py tests/test_static_html_export.py tests/test_plugin_contract.py
  cktir-flow render ../cktir/examples/diff_stage.ckt.json -o /tmp/diff.svg --html /tmp/diff.html
  ```
  - `cktir-flow render` succeeds on both `.ckt.json` and `.sp` netlist inputs, producing valid SVG and offline HTML with `hard_gates_passed == True`.
  - Full test suite passes (`>= 78` passed, `0` skipped, `0` AST boundary violations), including both pinned `3.8.0` and `4.1.0` host wheel jobs in CI.

## 4. Quantitative Acceptance Dashboard

| Metric / Gate | Current Baseline (`main@08747da`) | Target After Plan (`v0.9.0`) |
|---|---|---|
| `src/cktir_flow/` non-blank/comment LOC | `8,365` (max `585 / 600`) | `~8,735` (max `585 / 600`, all new files `<= 220`) |
| Standalone CLI entrypoints (`[project.scripts]`) | `0` | `1` (`cktir-flow render`) |
| Direct SPICE `.sp` -> SVG / offline HTML | Unsupported (2-step manual) | Single command (`cktir-flow render net.sp -o out.svg --html out.html`) |
| `pytest` tests collected | `70` | `>= 78` (`0` failures, `0` skips) |
| Private `cktir` imports in `src/cktir_flow/` | `0` | `0` (AST-enforced) |

## 5. Roadmap Handoff & LOC Budget Check

- **Downstream Unblock:** Unlocks standalone adoption of `cktir-flow` by any SPICE user (PR schematic diffs, GitHub Pages previews, quick netlist visualization), creating an organic top-of-funnel back into `cktir`.
- **LOC Budget:** Projected `src/cktir_flow/` LOC grows by `~+370` lines (`8,365 -> ~8,735`) across two focused modules (`static_html.py` and `cli.py`), keeping every file strictly under the `<= 600` LOC hard ceiling.
