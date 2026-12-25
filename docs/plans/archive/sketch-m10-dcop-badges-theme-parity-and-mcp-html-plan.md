# Milestone M10 Plan: DC-OP Visual Badges, Full Theme/Label-Style Propagation & MCP Offline HTML Parity

- **Repository:** `why250/cktir-flow`
- **Baseline Commit:** `main@f2407c2cac3c` (`v0.29.0` RC; post-M9 `#195`–`#198`)
- **Paired Ecosystem:** `why250/cktir` (`v6.0.0`) · `why250/cktir-eda` (`v0.5.0`)
- **License / Dependency Policy:** Apache-2.0 clean-room; zero new third-party runtime dependencies; zero changes to `pyproject.toml`, `why250/cktir`, or `why250/cktir-eda`.

---

## 1. Code-Grounded Baseline (`main@f2407c2cac3c`)

| Metric | Measured Baseline | Guardrail / Target |
| :--- | :---: | :---: |
| `src/cktir_flow/` raw LOC | `26,145` (`101` modules) | `<= 26,250` (`<= 26,195` post-M10, `>= 55` headroom) |
| Max `src/cktir_flow/sketch/*.py` LOC | `323` (`render_svg.py`) | `<= 340` target (`<= 400` hard cap) |
| Max `src/cktir_flow/**/*.py` LOC | `531` (`layer_d/semantic_audit.py`) | `<= 560` soft cap (`<= 600` hard cap) |
| Sketch Touchstones (`eval_sketch_touchstones.py`) | `12/12` pass (`0` viols, `0` warns, `0.83 ms` med) | `12/12` pass, `0` warns, `< 20 ms` |
| 8-Circuit Benchmark (`eval_sketch_live_benchmark.py`) | `8/8` pass (`100%` 1st-pass, `0` warns, `7.53 ms` max) | `8/8` pass, `0` warns, `< 20 ms` uncontended |
| Targeted Sketch + Pages + Hygiene `pytest` | `177 passed, 2 skipped` (`ruff`: `0` errors) | `100%` pass, `0` Ruff errors |

---

## 2. Code-Grounded Gap Table

| ID | Gap | Exact Code Evidence (`file:symbol`) | Impact |
| :--- | :--- | :--- | :--- |
| **G1** | `dc_op` operating-point voltages are hidden inside device `<title>` tooltips; no visible node-voltage badges render on $10\mathbb{Z}^2$ sketch SVGs. | `src/cktir_flow/sketch/render_svg.py:render_sketch_svg` (lines 296–297); `src/cktir_flow/sketch/style.py:StyleProfile` | Designers using `--dc-op` or MCP `render_svg(dc_op=...)` cannot visually inspect node voltages in SVG/PNG/PDF exports. |
| **G2** | `FlowSchematicCompiler` sidecar dispatch drops `self.config.theme` and `self.config.label_style == "verbose"`. | `src/cktir_flow/compiler.py:FlowSchematicCompiler._try_compile_sketch_sidecar` (line 334) | Programmatic `FlowSchematicCompiler(FlowConfig(theme="dark", label_style="verbose")).compile(mod)` silently ignores theme and verbose values on sidecar circuits. |
| **G3** | `synthesize_sketch_loop`, `run_headless_llm_synthesis`, and `cli._cmd_render_sketch` drop `show_values` (`--label-style verbose`) and force double-rendering for non-classic `--llm --theme`. | `src/cktir_flow/sketch/pipeline.py:synthesize_sketch_loop` (line 102); `src/cktir_flow/sketch/live_synth.py:run_headless_llm_synthesis` (line 96); `src/cktir_flow/cli.py:_cmd_render_sketch` (lines 156–198) | Inconsistent behavior between `P1–P7` and `sketch` modes for `--label-style verbose` and unnecessary extra render pass in `--llm`. |
| **G4** | MCP `save_lockfile` ignores `theme`/`show_values`/`dc_op` when writing `svg_path` and cannot emit an offline interactive `html_path` viewer. | `src/cktir_flow/sketch/mcp_server.py:SketchMCPServer.call_tool` (lines 52, 161–176) | Agent workflows must invoke a separate CLI command to produce a themed SVG or interactive zero-CDN HTML preview from a locked session. |

---

## 3. Parallel-First Wave DAG & Execution Matrix

```text
Plan Gate (docs/sketch-m10-plan)
   ├── Wave 1A: PR-M10-1 (DC-OP visual badges + StyleProfile tokens + pipeline theme)
   └── Wave 1B: PR-M10-2 (Compiler sidecar + live_synth + MCP save_lockfile HTML/theme)
            │
            ▼ (both merged)
       Wave 2: PR-M10-3 (CLI --label-style/single-render parity + docs + M10 archive/signoff)
```

| Track | Wave | Branch | Depends On | Parallelizable | Net Raw LOC Quota | Risk | CI Impact |
| :--- | :---: | :--- | :--- | :---: | :---: | :---: | :--- |
| **Plan Gate** | 0 | `docs/sketch-m10-plan` | `main@f2407c2c` | — | `0` | Low | Docs-only |
| **`PR-M10-1`** | 1A | `feat/sketch-m10-dcop-badges` | Plan Gate | Yes (with 1B) | `<= +25` | Low–Med | Sketch unit/render tests |
| **`PR-M10-2`** | 1B | `feat/sketch-m10-compiler-live-synth-and-mcp-parity` | Plan Gate | Yes (with 1A) | `<= +20` | Low | Compiler + MCP + live_synth tests |
| **`PR-M10-3`** | 2 | `feat/sketch-m10-cli-parity-docs-and-signoff` | `PR-M10-1`, `PR-M10-2` | No (Join) | `<= +5` | Low | Full M10 signoff |

**Total Milestone M10 Net Raw LOC Budget:** `<= +50` (`26,145 -> <= 26,195 / 26,250`, preserving `>= 55` LOC headroom).

---

## 4. Disjoint Write-Set & Interface Contracts

### Wave 1A — `PR-M10-1` (`feat/sketch-m10-dcop-badges`)
- **Allowed Write-Set:**
  - `src/cktir_flow/sketch/style.py`
  - `src/cktir_flow/sketch/render_svg.py`
  - `src/cktir_flow/sketch/pipeline.py`
  - `tests/test_sketch_m7_geom_and_labels.py`
- **Forbidden Files:** `compiler.py`, `cli.py`, `sketch/live_synth.py`, `sketch/mcp_server.py`, `sketch/__init__.py`, `README.md`, `docs/`.
- **Interface Contract:**
  1. `StyleProfile` (`sketch/style.py`): add `badge_bg: str = "#eff6ff"`, `badge_fg: str = "#1d4ed8"`, `badge_border: str = "#93c5fd"`, with calibrated per-theme values in `SKETCH_THEMES["paper"]`, `SKETCH_THEMES["dark"]`, and `SKETCH_THEMES["xschem"]`.
  2. `render_sketch_svg` (`sketch/render_svg.py`): when `dc_op` is non-empty, emit `<g class="dc-op-badges">` containing compact rounded `<rect>` + `<text>` voltage badges (`data-dc-net="..."`, formatted via `_format_dc_voltage(v)` e.g. `1.80V`, `900mV`, `0V`) anchored cleanly beside matching stub/port/route net labels (at most 1 badge per net). When `dc_op` is `None` or empty, SVG output is bit-identical to M9. Keep `render_svg.py <= 340` LOC.
  3. `synthesize_sketch_loop` (`sketch/pipeline.py`): add optional keyword parameter `theme: str | None = None` and forward `theme=theme` into `render_sketch_svg(...)`.

### Wave 1B — `PR-M10-2` (`feat/sketch-m10-compiler-live-synth-and-mcp-parity`)
- **Allowed Write-Set:**
  - `src/cktir_flow/compiler.py`
  - `src/cktir_flow/sketch/live_synth.py`
  - `src/cktir_flow/sketch/mcp_server.py`
  - `tests/test_sketch_live_synth.py`
  - `tests/test_sketch_mcp_server.py`
- **Forbidden Files:** `sketch/style.py`, `sketch/render_svg.py`, `sketch/pipeline.py`, `cli.py`, `README.md`, `docs/`.
- **Interface Contract:**
  1. `FlowSchematicCompiler._try_compile_sketch_sidecar` (`compiler.py`): forward `theme=self.config.theme` and `show_values=(self.config.label_style == "verbose")` to `sk.render_sketch_svg(...)`.
  2. `run_headless_llm_synthesis` (`sketch/live_synth.py`): add optional `theme: str | None = None` and `show_values: bool = False`, forwarding `show_values` into `synthesize_sketch_loop` and re-rendering with `theme` (and preserving `theme`/`show_values` during VLM polish).
  3. `SketchMCPServer` (`sketch/mcp_server.py`): extend `save_lockfile` schema and handler with optional `theme`, `show_values`, `dc_op`, and `html_path` (writing zero-CDN `build_static_html(sess.module, reloaded, source_label=sess.module.name, theme=args.get("theme") or "classic")`, returning `"html_path"` when written).

### Wave 2 — `PR-M10-3` (`feat/sketch-m10-cli-parity-docs-and-signoff`)
- **Allowed Write-Set:**
  - `src/cktir_flow/cli.py`
  - `tests/test_sketch_cli_and_lockfile.py`
  - `README.md`
  - `docs/architecture.md`
  - `docs/cli-and-exports.md`
  - `docs/plans/sketch-m10-dcop-badges-theme-parity-and-mcp-html-plan.md` (`git mv` to `docs/plans/archive/`)
- **Interface Contract:**
  1. `cli._cmd_render_sketch`: compute `show_vals = args.label_style == "verbose"` and pass `show_values=show_vals, theme=args.theme` directly into `run_headless_llm_synthesis`, `render_from_lockfile`, and `render_sketch_svg` (removing the redundant post-`--llm` re-render).
  2. Verify `--dc-op` visual badges, `--label-style verbose`, and `--theme` end-to-end in CLI and `FlowSchematicCompiler` tests; update docs and archive M10 plan.

---

## 5. Non-Goals & Compatibility Guardrails

- **Non-Goals:** No changes to `P1–P7` placement/routing heuristics, `ALLOWED_P4_MODULES`, `ALLOWED_EXPORT_MODULES`, `pyproject.toml`, or external repos (`cktir`, `cktir-eda`). No changes to default `dc_op=None` SVG output or `SketchGeometryLock` JSON schema.
- **Hard Invariants:**
  - `audit_svg_connectivity` passes `100%` even when `dc_op` badges are rendered (badges use `<g class="dc-op-badges">` without altering wire/pin geometry or `data-net` attributes on wires/stubs).
  - `12/12` touchstones & `8/8` benchmarks maintain `0` violations, `0` crossings, `0` label overlaps, `0` `audit_sketch_aesthetics` warnings, and `< 20 ms` uncontended lockfile replay.
  - `src/cktir_flow/` raw LOC `<= 26,250`; every `sketch/*.py <= 340` (`<= 400` hard cap); zero external CDN URLs.

---

## 6. Risk & Mitigation

| Track | Primary Risk | Mitigation |
| :--- | :--- | :--- |
| `PR-M10-1` | DC-OP badge `<text>` could trigger `audit_svg_connectivity` false-positive net-label association or clip outside SVG `viewBox`. | Place badges in `<g class="dc-op-badges">` with `data-dc-net` (never `data-net`), clamp/pad `viewBox` if needed, and assert `audit_svg_connectivity(...).passed is True` with `dc_op` across all 4 themes. |
| `PR-M10-1` | `render_svg.py` (`323` LOC) exceeding `340` LOC target. | Keep `_format_dc_voltage` and badge rendering compact (`<= +15` LOC) so `render_svg.py <= 338`. |
| `PR-M10-2` | `build_static_html` import in `mcp_server.py` causing circular import or slowing `save_lockfile` `<20ms` reload metric. | Import `build_static_html` lazily inside `if args.get("html_path"):` **after** timing `reload_ms`. |

---

## 7. Verification Commands & Quantitative DoD

```bash
export PYTHONPATH="$PWD:$PWD/src:$PWD/../cktir/src"
ruff check src tests scripts
pytest -q -rs tests/test_pr5_tooling_and_docs_hygiene.py tests/test_packaging_hygiene.py -k "not metadata"
pytest -q -rs tests/test_sketch*.py tests/test_pages_showcase.py tests/test_showcase_ratchet.py
python3 scripts/eval_sketch_touchstones.py --out-dir /tmp/m10_touchstones
python3 scripts/eval_sketch_live_benchmark.py --mode fixture --out-dir /tmp/m10_bench
```

### Before-vs-Target Acceptance Dashboard

| Dimension | Baseline (`M9`) | Target (`M10`) |
| :--- | :--- | :--- |
| `dc_op` on $10\mathbb{Z}^2$ Sketch SVG | Hidden `<title>` tooltip only | Visible theme-aware `<g class="dc-op-badges">` pills passing `audit_svg_connectivity` |
| `FlowSchematicCompiler` sidecar `theme` & `label_style` | Ignored (`classic`, `show_values=False`) | Full parity with `FlowConfig(theme=..., label_style=...)` |
| CLI `--sketch`/`--geom`/`--llm` `--label-style verbose` | Ignored (`--llm` double-rendered non-classic) | Single-pass themed render + `show_values` parity |
| MCP `save_lockfile` | Classic SVG only, no HTML | Optional `theme`, `show_values`, `dc_op`, and zero-CDN `html_path` |
| `src/cktir_flow/` raw LOC | `26,145 / 26,250` (`105` headroom) | `<= 26,195 / 26,250` (`>= 55` headroom) |
| Touchstones / Benchmarks | `12/12` & `8/8`, `0` aesthetic warnings | `12/12` & `8/8`, `0` aesthetic warnings, `<20 ms` replay |
