# Milestone M9 Plan: Multi-Theme Sketch Parity, Zero-Warning Aesthetic Ratchet & Interactive Sketch Showcase (`Pages`)

- **Status:** `Draft (Plan Gate)`
- **PR Classification:** `Milestone` (Plan Gate — plan-only PR)
- **Target Repository & Compatibility:** `why250/cktir-flow` (`v0.29.0` RC on `main`, post-M8; `cktir>=4.1.0`, `API_VERSION == 2`; zero changes required in `why250/cktir`, `why250/cktir-eda`, or `pyproject.toml`)
- **Pinned Baselines (verified `2026-12-25`):**
  - `why250/cktir-flow`: `origin/main@605c0e3c7caa` (post-Milestone M8 PRs `#191`–`#194`; `101` files in `src/cktir_flow/`, `26,173 / 26,250` raw LOC [`77` LOC headroom]; `sketch/` = `2,718` raw LOC across `15` modules; max `sketch/` module `render_svg.py` at `319 / 400`; `cli.py` at `451 / 560`; `449` tests collected, `153/153` sketch tests pass).
  - `why250/cktir`: `origin/main@fa1df71a198c` (`v6.0.0`, `API_VERSION == 2`).
  - `why250/cktir-eda`: `origin/main@326b853e6667` (`v0.5.0`).
- **Workflow Revision:** `why250/cktir@fa1df71a198c` (`docs/development-workflow.md`, `docs/improvement-plan-template.md`)
- **Related Docs:** [`README.md`](../../README.md), [`docs/architecture.md`](../architecture.md), [`docs/cli-and-exports.md`](../cli-and-exports.md), [`docs/sketch-synthesis-prompt.md`](../sketch-synthesis-prompt.md), [`archive/sketch-m8-dual-entry-mcp-png-and-cli-llm-plan.md`](archive/sketch-m8-dual-entry-mcp-png-and-cli-llm-plan.md).

> **Objective:** Close the remaining visual-consistency, aesthetic-signoff, and public-showcase gaps across the $10\mathbb{Z}^2$ relational sketch stack — (1) **multi-theme sketch parity** (`classic`/`paper`/`dark`/`xschem` via `resolve_style_profile` across `render_sketch_svg`, `render_from_lockfile`, `cktir-flow render`, and `cktir-flow mcp`), (2) a **100% zero-warning aesthetic ratchet** (`audit_sketch_aesthetics == ()` across all `12/12` touchstones and `8/8` benchmarks, plus `aesthetic_warnings` wired into `run_headless_llm_synthesis` and `cli.py --json`), and (3) a **zero-CDN interactive Sketch Showcase (`sketch_showcase.html`)** on GitHub Pages comparing `P1–P7` vs `10*Z^2 Sketch` across all `8` benchmark circuits and `4` themes — while reclaiming `~125` raw LOC via AST-equivalent import/`__all__` compaction to lift unified headroom from `77` to `>= 115`.

---

## 1. Code-Audited Gaps & Non-Goals

### 1.1 Code-Audited Gaps (Verified on `origin/main@605c0e3c7caa`)

| ID | Gap Area | Exact Code / Audit Evidence (`file:symbol:line`) | Target Production Standard |
| :--- | :--- | :--- | :--- |
| **G1** | Sketch renderer ignores `--theme` (`classic`, `paper`, `dark`, `xschem`) across CLI & MCP | `src/cktir_flow/sketch/style.py:StyleProfile` (L10–L37) defines only monochrome `TEXTBOOK_STYLE` (`#ffffff` / `#000000`). `src/cktir_flow/sketch/render_svg.py:render_sketch_svg` (L135) and `src/cktir_flow/sketch/pipeline.py:render_from_lockfile` (L151) accept no `theme` parameter. `src/cktir_flow/cli.py:_cmd_render_sketch` passes `theme=args.theme` to `build_static_html(...)` while emitting a white SVG, creating harsh visual mismatch on `--theme dark`/`paper`/`xschem`. `mcp_server.py:render_svg` also lacks `theme`. | Add `SKETCH_THEMES` and `resolve_style_profile(theme: str \| StyleProfile = "classic") -> StyleProfile` in `sketch/style.py` (`classic`/`textbook-v1`, `paper`, `dark`, `xschem`, preserving `TEXTBOOK_STYLE` as the exact default), wire optional `theme` through `render_sketch_svg`, `render_from_lockfile`, `cli.py:_cmd_render_sketch`, and `mcp_server.py:render_svg`. |
| **G2** | `6/12` touchstones & `3/8` benchmarks still emit `DUPLICATE_PORT_STUB`, and `--llm` ignores `aesthetic_warnings` | Live audit on `605c0e3c7caa`: `scripts/eval_sketch_touchstones.py` emits `DUPLICATE_PORT_STUB` on `folded_cascode_ota` (`vbn`, `vbp`), `ahuja_ota` (`vb`), `miller_ota_rz` (`vb`), `strongarm_comp` (`von`, `vop`), `sg13g2_lc_vco` (`von`, `vop`), and `sky130_ctle_5g` (`vb`); `scripts/eval_sketch_live_benchmark.py` emits `DUPLICATE_PORT_STUB` on `folded_cascode_ota`, `strongarm_comp`, and `sg13g2_lc_vco_noind`. Meanwhile `src/cktir_flow/sketch/live_synth.py:run_headless_llm_synthesis` (L95–L123) never runs or returns `audit_sketch_aesthetics`, nor includes `aesthetic_warnings` in VLM polish context or `cli.py --json`. | Set `show_port_circle=False` on secondary/internal taps across all `12` touchstones and `8` benchmarks so **`audit_sketch_aesthetics(mod, lock) == ()` on `12/12` touchstones and `8/8` benchmarks**; lock the ratchet in pytest; compute and return `aesthetic_warnings` in `run_headless_llm_synthesis` (and pass them into the VLM polish prompt and `cli.py --json` summary). |
| **G3** | GitHub Pages interactive showcase omits the $10\mathbb{Z}^2$ Relational Sketch Micro-Kernel | `scripts/build_pages_showcase.py:build_showcase` (L262–L334) builds `index.html` (Human Golden vs `P1–P7`) and `real_world_semantics.html`, with zero interactive gallery for the M1–M8 `sketch/` micro-kernel (`ahuja_ota_24dev` 24-dev dual-rail OTA, `folded_cascode_ota`, `strongarm_comp`, `sg13g2_lc_vco_noind`, etc.) or multi-theme live switching. | Add zero-CDN `sketch_showcase.html` (`scripts/_common/sketch_showcase_template.py`, wired into `scripts/build_pages_showcase.py` and linked from `scripts/_common/showcase_template.py`) comparing `P1–P7` vs `10*Z^2 Sketch` across all `8` benchmark circuits and `4` themes (`classic`/`paper`/`dark`/`xschem`) with pan/zoom, `[data-net]` click highlight, and live telemetry badges (`0` viols / `0` aesthetic warnings / `<10ms` lockfile replay). |
| **G4** | Tight `77`-LOC unified headroom (`26,173 / 26,250`) | `src/cktir_flow/` sits at `26,173 / 26,250` (`77` headroom). AST scan identifies `~150` lines of verbose multi-line imports/`__all__` in `layer_a/__init__.py` (`~20`), `layer_b/{p4_side_dock,p6_closure}.py` (`~26`), `layer_c/{__init__,ortho_router}.py` (`~39`), `layer_d/__init__.py` (`~54`), and `sketch/compiler.py` (`~13`). | Compact verbose multi-line imports/`__all__` (100% AST-equivalent, zero behavior change) in Wave 1A (`~ -125` raw LOC reclaimed), keeping post-M9 steady-state `<= 26,135 / 26,250` (`>= 115` headroom). |

### 1.2 Non-Goals

- Zero new third-party runtime dependencies (`pyproject.toml` untouched).
- Zero changes to `MAX_SRC_RAW_LOC` (`26,250`), `MAX_SKETCH_MODULE_RAW_LOC` (`400`), `why250/cktir`, or `why250/cktir-eda` (Xschem round-trip stays in `cktir-eda`).
- Zero changes to `P1–P7` layout behavior (import/`__all__` compaction is strictly AST-equivalent).
- Zero breaking changes to `TEXTBOOK_STYLE` defaults, `geometry_plan_version == 2` `*.geom.json` lockfiles, or the 7 MCP tool names/schemas.

---

## 2. Hard Invariants & Unified LOC Budget

1. **Order-Independent Wave 1 Safety (`MAX_SRC_RAW_LOC = 26,250`):**
   - `PR-M9-1` (`<= -90` net raw LOC) and `PR-M9-2` (`<= +15` net raw LOC) can merge in **either order**:
     - If `PR-M9-2` merges first: `26,173 + 15 = 26,188 <= 26,250`.
     - If `PR-M9-1` merges first: `26,173 - 90 = 26,083 <= 26,250`, then `26,083 + 15 = 26,098 <= 26,250`.
2. **Per-Module Raw LOC Ceilings:** Every `src/cktir_flow/*.py` stays `<= 600` (`<= 560` soft); every `src/cktir_flow/sketch/*.py` stays `<= 400` (expected max `<= 330`).
3. **Zero-Trust & Aesthetic Ratchet:** `12/12` touchstones and `8/8` benchmark circuits pass `audit_svg_connectivity` with `0` guard/SVS violations, `0` crossings, `0` label-label overlaps, `0` label-wire hits, `0` missing port terminals, **`0` `audit_sketch_aesthetics` warnings**, and `max_lockfile_rerender_ms < 20.0 ms` uncontended (`<= 30.0 ms` under CI xdist for 24-dev `ahuja_ota_24dev`).
4. **English-Only & Apache-2.0 Clean-Room Discipline:** All repo docs, code, comments, commit messages, and PR bodies are 100% English; Pages showcase remains 100% zero-CDN and Apache-2.0 clean.

| Budget Phase / Track | Raw LOC Delta | Resulting `src/cktir_flow/` Raw LOC | Ceiling | Headroom |
| :--- | :---: | :---: | :---: | :---: |
| Baseline (`605c0e3c7caa`) | — | `26,173` (`101` files) | `26,250` | `77` |
| **Wave 1A (`PR-M9-1`)** Import/`__all__` compaction (`~-125`) + `SKETCH_THEMES` / `resolve_style_profile` + `theme` in `render_svg`/`pipeline` | **`<= -90`** | `<= 26,083` | `26,250` | `>= 167` |
| **Wave 1B (`PR-M9-2`)** `12/12` + `8/8` zero-warning aesthetic ratchet + `aesthetic_warnings` in `sketch/live_synth.py` | `<= +15` | `<= 26,098` | `26,250` | `>= 152` |
| **Wave 2 (`PR-M9-3`)** CLI/MCP `theme` & `aesthetic_warnings` wiring + `sketch_showcase.html` Pages gallery + docs & M9 archive | `<= +35` | **`<= 26,133`** | **`26,250`** | **`>= 117`** |

---

## 3. Parallel-First Wave DAG & Disjoint Write-Set Matrix

```mermaid
flowchart TD
    W1A["Wave 1A: PR-M9-1 (Refactor/Feat)<br/>Import/__all__ compaction (~-125 LOC)<br/>SKETCH_THEMES · resolve_style_profile · theme in render_svg & pipeline"]
    W1B["Wave 1B: PR-M9-2 (Feat/Quality)<br/>12/12 touchstones & 8/8 benchmarks 0 aesthetic warnings<br/>aesthetic_warnings in sketch/live_synth.py + VLM context"]
    W2["Wave 2: PR-M9-3 (Join/Milestone)<br/>CLI & MCP theme wiring · sketch_showcase.html Pages gallery<br/>README/docs sync · archive M9 plan"]

    W1A --> W2
    W1B --> W2
```

| Wave | PR | Class | Branch | Fixes | Depends On | Parallel With | Allowed Write-Set (Disjoint Within Wave) | `src/` LOC Quota | Risk |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: | :---: |
| **1A** | **PR-M9-1** | Feat | `feat/sketch-m9-themes-and-headroom` | `G1`, `G4` | `origin/main@605c0e3c7caa` | `PR-M9-2` | `src/cktir_flow/{layer_a/__init__.py, layer_b/p4_side_dock.py, layer_b/p6_closure.py, layer_c/__init__.py, layer_c/ortho_router.py, layer_d/__init__.py}`, `src/cktir_flow/sketch/{compiler.py, style.py, render_svg.py, pipeline.py}`, `tests/test_sketch_m7_geom_and_labels.py` | **`<= -90`** | Low |
| **1B** | **PR-M9-2** | Feat | `feat/sketch-m9-aesthetics-ratchet-and-live-synth` | `G2` | `origin/main@605c0e3c7caa` | `PR-M9-1` | `src/cktir_flow/sketch/live_synth.py`, `scripts/{eval_sketch_touchstones.py, eval_sketch_live_benchmark.py}`, `tests/{test_sketch_live_benchmark.py, test_sketch_live_synth.py}` | `<= +15` | Low |
| **2** | **PR-M9-3** | Milestone | `feat/sketch-m9-cli-mcp-themes-pages-and-signoff` | `G1`, `G2`, `G3` | `PR-M9-1`, `PR-M9-2` | None | `src/cktir_flow/{cli.py, sketch/__init__.py, sketch/mcp_server.py}`, `scripts/{build_pages_showcase.py, _common/sketch_showcase_template.py, _common/showcase_template.py}`, `tests/{test_pages_showcase.py, test_sketch_cli_and_lockfile.py, test_sketch_mcp_server.py}`, `README.md`, `docs/{architecture.md, cli-and-exports.md}`, `docs/plans/sketch-m9-themes-aesthetics-ratchet-and-pages-showcase-plan.md` (archive to `docs/plans/archive/`) | `<= +35` | Medium |

- **Strictly Disjoint Wave 1 Write-Sets:** `PR-M9-1` never touches `sketch/live_synth.py`, `sketch/mcp_server.py`, `cli.py`, `scripts/**`, or `tests/test_sketch_live_*.py`. `PR-M9-2` never touches `layer_{a,b,c,d}/**`, `sketch/{compiler,style,render_svg,pipeline,mcp_server}.py`, `cli.py`, or `tests/test_sketch_m7_*.py`.

---

## 4. Detailed Track Specifications & Explicit Interface Contracts

### PR-M9-1 (`Wave 1A`, parallel with `PR-M9-2`): Compaction & Multi-Theme Sketch Parity
- **Fixes Gaps:** `G1` (core renderer/style parts), `G4`
- **Explicit Interface Contracts:**
  1. **Zero-behavior-change compaction (`~ -125` raw LOC):**
     - Pack multi-line `from ... import (...)` and `__all__ = [...]` blocks within Ruff's `line-length = 120` in `layer_a/__init__.py`, `layer_b/{p4_side_dock,p6_closure}.py`, `layer_c/{__init__,ortho_router}.py`, `layer_d/__init__.py`, and `sketch/compiler.py` (preserving exact exported `__all__` sets and runtime behavior).
  2. **`src/cktir_flow/sketch/style.py`:**
     - `SKETCH_THEMES: dict[str, StyleProfile]` mapping:
       - `"classic"` / `"textbook-v1"`: `TEXTBOOK_STYLE` (`bg="#ffffff"`, `fg="#000000"`, `value_fg="#000000"`).
       - `"paper"`: warm publication paper (`bg="#fdfbf7"`, `fg="#1e1b18"`, `value_fg="#3f3a34"`).
       - `"dark"`: high-contrast dark slate (`bg="#0f172a"`, `fg="#e2e8f0"`, `value_fg="#94a3b8"`).
       - `"xschem"`: crisp CAD ink (`bg="#ffffff"`, `fg="#0f2942"`, `value_fg="#1d4ed8"`).
     - `resolve_style_profile(theme: str | StyleProfile | None = None) -> StyleProfile`: returns `theme` if already a `StyleProfile`, `TEXTBOOK_STYLE` when `None`, or `SKETCH_THEMES[theme.lower()]` (raising `ValueError` on unknown theme name).
  3. **`src/cktir_flow/sketch/render_svg.py` & `src/cktir_flow/sketch/pipeline.py`:**
     - Add optional `theme: str | None = None` to `render_sketch_svg(..., style: StyleProfile = TEXTBOOK_STYLE, theme: str | None = None)` and `render_from_lockfile(..., theme: str | None = None)` (when `theme is not None`, resolves via `resolve_style_profile(theme)`).
     - Ensure `render_sketch_svg` uses `style.bg` for SVG canvas background and `style.fg` / `style.value_fg` consistently for wires, symbols, port fills/strokes, and labels so dark theme has crisp contrast and zero invisible white-on-white or black-on-dark strokes.
- **Tests (`tests/test_sketch_m7_geom_and_labels.py`):** Verify `resolve_style_profile` for all 4 themes + invalid theme `ValueError`; verify `render_sketch_svg(..., theme="dark")` emits `#0f172a` background and `#e2e8f0` strokes while passing `audit_svg_connectivity`; verify `render_from_lockfile(..., theme="paper")` works identically.

### PR-M9-2 (`Wave 1B`, parallel with `PR-M9-1`): `12/12` + `8/8` Zero-Warning Aesthetic Ratchet & `live_synth` Wiring
- **Fixes Gaps:** `G2`
- **Explicit Interface Contracts:**
  1. **`scripts/eval_sketch_touchstones.py` & `scripts/eval_sketch_live_benchmark.py`:**
     - Set `show_port_circle=False` on secondary/internal taps of shared external signal ports (`folded_cascode_ota`, `ahuja_ota`, `miller_ota_rz`, `strongarm_comp`, `sg13g2_lc_vco`, `sky130_ctle_5g`, `sg13g2_lc_vco_noind`) so each external signal port renders `<= 1` port terminal circle and **`audit_sketch_aesthetics(mod, lock) == ()`** across all `12/12` touchstones and `8/8` benchmarks while preserving `0` guard/SVS violations, `0` crossings, `0` label collisions, and `audit_svg_connectivity.passed == True`.
     - Include `"aesthetic_warnings": len(audit_sketch_aesthetics(mod, lock))` in telemetry rows for both scripts.
  2. **`src/cktir_flow/sketch/live_synth.py`:**
     - Compute `aesthetic_warnings = audit_sketch_aesthetics(module, lock)` after synthesis (and after VLM polish if accepted), include `aesthetic_warnings` in the VLM polish JSON prompt payload so VLM polish can resolve `CROWDED_LABELS`, and return `"aesthetic_warnings": aesthetic_warnings` in `run_headless_llm_synthesis(...)`.
- **Tests (`tests/test_sketch_live_benchmark.py`, `tests/test_sketch_live_synth.py`):**
  - Assert `audit_sketch_aesthetics(mod, lock) == ()` across **all `12/12` touchstones and `8/8` benchmarks**.
  - Verify `run_headless_llm_synthesis` returns `"aesthetic_warnings"` tuple and passes `aesthetic_warnings` into the VLM polish user prompt.

### PR-M9-3 (`Wave 2`, depends on `PR-M9-1` & `PR-M9-2`): CLI/MCP Theme Wiring, Interactive Sketch Pages Showcase & M9 Signoff
- **Fixes Gaps:** `G1` (CLI/MCP), `G2` (CLI JSON), `G3` (Pages showcase)
- **Explicit Interface Contracts:**
  1. **`src/cktir_flow/sketch/__init__.py`:** Export `SKETCH_THEMES` and `resolve_style_profile`.
  2. **`src/cktir_flow/cli.py`:**
     - Pass `theme=args.theme` into `render_from_lockfile` and `render_sketch_svg` in `_cmd_render_sketch` (covering `--geom`, `--sketch`, `--llm`, and sidecar-first dispatch) and include `"aesthetic_warnings": len(...)` in `--json` output for `--sketch` and `--llm`.
  3. **`src/cktir_flow/sketch/mcp_server.py`:**
     - Add optional `theme` (`classic`/`paper`/`dark`/`xschem`) parameter to `render_svg` schema and call `render_sketch_svg(..., theme=args.get("theme"))`.
  4. **GitHub Pages Sketch Showcase (`scripts/_common/sketch_showcase_template.py`, `scripts/build_pages_showcase.py`, `scripts/_common/showcase_template.py`):**
     - Build `sketch_showcase.html` alongside `index.html` and `real_world_semantics.html` inside `build_showcase(...)`, rendering all `8` benchmark circuits (`P1–P7` vs `10*Z^2 Sketch` across `classic`/`paper`/`dark`/`xschem` themes, reusing `viewer_js` pan/zoom + `[data-net]` highlight, zero external CDN dependencies) with live `0` violations / `0` aesthetic warnings / `<10ms` lockfile badges, and add a top-bar navigation link from `index.html` to `sketch_showcase.html`.
  5. **Tests, Docs & Archival:**
     - Update `tests/test_sketch_cli_and_lockfile.py` (`--theme dark` on `--geom`/`--sketch`/`--llm`), `tests/test_sketch_mcp_server.py` (`render_svg` with `theme="dark"`), and `tests/test_pages_showcase.py` (verify `sketch_showcase.html` is generated, contains all 8 benchmark names, 4 theme selectors, zero CDN links, and is linked from `index.html`).
     - Update `README.md`, `docs/architecture.md`, `docs/cli-and-exports.md`, and `git mv` this plan to `docs/plans/archive/sketch-m9-themes-aesthetics-ratchet-and-pages-showcase-plan.md`.

---

## 5. Risk & Mitigation Matrix

| PR | Primary Risk | Mitigation |
| :--- | :--- | :--- |
| **PR-M9-1** | `dark` theme port-terminal circle fill (`#ffffff` hardcoded in `symbols.py` or `render_svg.py`) looks washed out or breaks SVG connectivity audit | Audit every hardcoded `#fff` / `#000` literal in `render_svg.py` and replace with `style.bg` / `style.fg`; run `audit_svg_connectivity` across all 4 themes in pytest. |
| **PR-M9-2** | Setting `show_port_circle=False` on secondary taps could hide the only port terminal if misapplied on a 1-tap port | Keep exactly 1 visible port terminal per external signal port net and verify `audit_sketch_lock(..., check_port_terminals=True) == ()` and `audit_svg_connectivity.passed == True` on all `12/12` touchstones + `8/8` benchmarks. |
| **PR-M9-3** | `sketch_showcase.html` bloats `build_pages_showcase.py` runtime or breaks existing `tests/test_pages_showcase.py` fixtures | Render `sketch_showcase.html` using deterministic `synthesize_sketch_loop` (`max_repairs=0`, `<150 ms` total for all 8 circuits × 4 themes) and verify full `tests/test_pages_showcase.py` + `tests/test_showcase_ratchet.py`. |

---

## 6. Verification Commands & Quantitative DoD

```bash
export PYTHONPATH="$PWD:$PWD/src:$PWD/../cktir/src"

# L1: Lint & Hygiene (LOC <= 26,250; every sketch/*.py <= 400)
ruff check src tests scripts
pytest -q -rs tests/test_pr5_tooling_and_docs_hygiene.py tests/test_packaging_hygiene.py -k "not metadata"

# L2: Full Sketch & Pages Showcase Suites
pytest -q -rs tests/test_sketch*.py tests/test_pages_showcase.py

# L3: 12 Touchstones & 8-Circuit Benchmark (0 viols, 0 aesthetic warnings, <20ms replay)
python3 scripts/eval_sketch_touchstones.py --out-dir /tmp/m9_ts
python3 scripts/eval_sketch_live_benchmark.py --mode fixture --out-dir /tmp/m9_bench
```

### Before vs. Target Acceptance Dashboard

| Metric | Baseline (`605c0e3c7caa`) | Milestone M9 Target |
| :--- | :---: | :---: |
| `src/cktir_flow/` raw LOC | `26,173 / 26,250` (`77` headroom) | **`<= 26,135 / 26,250` (`>= 115` headroom)** |
| Max `src/cktir_flow/sketch/*.py` raw LOC | `319 / 400` | **`<= 340 / 400`** |
| Supported sketch visual themes (`CLI` & `MCP`) | `1` (`textbook-v1` only) | **`4` (`classic`, `paper`, `dark`, `xschem`)** |
| Touchstones with `0` `audit_sketch_aesthetics` warnings | `6 / 12` | **`12 / 12` (100%)** |
| Benchmarks with `0` `audit_sketch_aesthetics` warnings | `5 / 8` | **`8 / 8` (100%)** |
| `run_headless_llm_synthesis` returns `aesthetic_warnings` | No | **Yes (wired to VLM polish & CLI `--json`)** |
| GitHub Pages `sketch_showcase.html` (`P1–P7` vs `Sketch`, 4 themes) | Absent | **Live, zero-CDN, `8/8` circuits, pytest-gated** |
| Touchstones & benchmarks hard-gate / SVS / crossings / label hits | `12/12`, `8/8` (`0` defects) | **`12/12`, `8/8` (`0` defects)** |

---

## 7. Independent Per-Track Handoff Packets (Parallel Execution Ready)

- **Packet 1A (`PR-M9-1`, branch `feat/sketch-m9-themes-and-headroom`, base `origin/main@605c0e3c7caa`):** Compact multi-line imports/`__all__` in allowed `layer_{a,b,c,d}` + `sketch/compiler.py` (`~-125` LOC), add `SKETCH_THEMES` + `resolve_style_profile` in `sketch/style.py`, wire `theme` into `render_sketch_svg` and `render_from_lockfile`, verify all 4 themes pass `audit_svg_connectivity` in `tests/test_sketch_m7_geom_and_labels.py`. Quota: `<= -90` net `src/` LOC.
- **Packet 1B (`PR-M9-2`, branch `feat/sketch-m9-aesthetics-ratchet-and-live-synth`, base `origin/main@605c0e3c7caa`):** Clear all `DUPLICATE_PORT_STUB` warnings across `scripts/eval_sketch_touchstones.py` (`6` circuits) and `scripts/eval_sketch_live_benchmark.py` (`sg13g2_lc_vco_noind`), add `aesthetic_warnings` to `sketch/live_synth.py:run_headless_llm_synthesis` & VLM polish payload, lock `12/12` + `8/8` `audit_sketch_aesthetics == ()` in `tests/test_sketch_live_benchmark.py` and `tests/test_sketch_live_synth.py`. Quota: `<= +15` net `src/` LOC.
- **Packet 2 (`PR-M9-3`, branch `feat/sketch-m9-cli-mcp-themes-pages-and-signoff`, base `main` after `PR-M9-1` + `PR-M9-2`):** Export theme APIs in `sketch/__init__.py`, wire `theme` + `aesthetic_warnings` into `cli.py` and `mcp_server.py`, build zero-CDN `sketch_showcase.html` in `scripts/build_pages_showcase.py`, update `tests/`, `README.md`, `docs/{architecture,cli-and-exports}.md`, and archive this plan to `docs/plans/archive/`. Quota: `<= +35` net `src/` LOC.
