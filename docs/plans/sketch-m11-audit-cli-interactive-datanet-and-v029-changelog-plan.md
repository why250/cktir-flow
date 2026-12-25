# Milestone M11 Plan: `cktir-flow audit` CI Gate, Interactive `[data-net]` Sketch Highlighting, Pages DC-OP Toggle & `v0.29.0` Changelog Parity

- **Repository:** `why250/cktir-flow`
- **Baseline Commit:** `main@4be92cd73bb9` (`v0.29.0` RC; post-M10 `#199`–`#202`)
- **Paired Ecosystem:** `why250/cktir` (`v6.0.0`) · `why250/cktir-eda` (`v0.5.0`)
- **License / Dependency Policy:** Apache-2.0 clean-room; zero new third-party runtime dependencies; zero changes to `pyproject.toml`, `why250/cktir`, or `why250/cktir-eda`.

---

## 1. Code-Grounded Baseline (`main@4be92cd73bb9`)

| Metric | Measured Baseline | Guardrail / Target |
| :--- | :---: | :---: |
| `src/cktir_flow/` raw LOC | `26,173` (`101` modules) | `<= 26,250` (`<= 26,208` post-M11, `>= 42` headroom) |
| Max `src/cktir_flow/sketch/*.py` LOC | `338` (`render_svg.py`) | `<= 340` target (`<= 400` hard cap) |
| `src/cktir_flow/cli.py` LOC | `454` | `<= 500` (`<= 560` soft cap) |
| Sketch Touchstones (`eval_sketch_touchstones.py`) | `12/12` pass (`0` viols, `0` warns, `0.88 ms` med) | `12/12` pass, `0` warns, `< 20 ms` |
| 8-Circuit Benchmark (`eval_sketch_live_benchmark.py`) | `8/8` pass (`100%` 1st-pass, `0` warns, `7.34 ms` max) | `8/8` pass, `0` warns, `< 20 ms` uncontended |
| Targeted Sketch + Pages + Hygiene `pytest` | `180 passed, 2 skipped` (`ruff`: `0` errors) | `100%` pass, `0` Ruff errors |

---

## 2. Code-Grounded Gap Table

| ID | Gap | Exact Code Evidence (`file:symbol`) | Impact |
| :--- | :--- | :--- | :--- |
| **G1** | `<g class="net-stub">`, `<g class="power-rail">`, `<g class="rail ground">`, `<g class="power-flag">`, `<g class="ground-flag">`, and `<g class="port">` omit `data-net="..."`, so clicking a net in offline HTML viewers (`viewer_js.py`) fails to highlight stubs, rails, markers, and port circles. | `src/cktir_flow/sketch/render_svg.py:render_sketch_svg` (lines 238, 267, 283, 292); `src/cktir_flow/viewer_js.py` (`querySelectorAll("[data-net]")`) | Incomplete interactive net-click highlighting on $10\mathbb{Z}^2$ schematics exported via `--html` or MCP `save_lockfile(html_path=...)`. |
| **G2** | No dedicated `cktir-flow audit` CLI subcommand exists to validate a circuit + `*.geom.json` / `*.sketch.json` (or sibling sidecar) against all 4 zero-trust gates (SVS/lattice guard, `audit_sketch_aesthetics`, `audit_svg_connectivity`, label collisions, reload latency, area utilization) without writing output files. | `src/cktir_flow/cli.py:build_parser` (lines 409–454) | CI/CD pipelines must invoke `render -o ...` and manually run separate Python scripts to gate lockfile aesthetics and connectivity. |
| **G3** | GitHub Pages `sketch_showcase.html` does not expose a live `DC-OP Overlay` toggle for M10's themed `<g class="dc-op-badges">` voltage pills. | `scripts/build_pages_showcase.py:_build_sketch_showcase_records`; `scripts/_common/sketch_showcase_template.py:render_sketch_showcase_html` | Visitors cannot interactively preview M10 DC operating-point badges across the 8 benchmark circuits and 4 themes. |
| **G4** | `CHANGELOG.md` `## [0.29.0]` entry stops at M6 (still lists 6 MCP tools) and omits M7–M11 features. | `CHANGELOG.md` (lines 7–27) | Release notes are stale ahead of any future `v0.29.0` tag / PyPI publication. |

---

## 3. Parallel-First Wave DAG & Execution Matrix

```text
Plan Gate (docs/sketch-m11-plan)
   ├── Wave 1A: PR-M11-1 (Interactive [data-net] parity in render_svg.py + Pages DC-OP toggle)
   └── Wave 1B: PR-M11-2 (cktir-flow audit CI/CD subcommand in cli.py)
            │
            ▼ (both merged)
       Wave 2: PR-M11-3 (CHANGELOG.md v0.29.0 M7-M11 parity + README/docs + M11 archive/signoff)
```

| Track | Wave | Branch | Depends On | Parallelizable | Net Raw LOC Quota | Risk | CI Impact |
| :--- | :---: | :--- | :--- | :---: | :---: | :---: | :--- |
| **Plan Gate** | 0 | `docs/sketch-m11-plan` | `main@4be92cd7` | — | `0` | Low | Docs-only |
| **`PR-M11-1`** | 1A | `feat/sketch-m11-interactive-datanet-and-pages-dcop` | Plan Gate | Yes (with 1B) | `0` | Low | Sketch + Pages tests |
| **`PR-M11-2`** | 1B | `feat/sketch-m11-cli-audit-subcommand` | Plan Gate | Yes (with 1A) | `<= +35` | Low | CLI + Hygiene tests |
| **`PR-M11-3`** | 2 | `docs/sketch-m11-changelog-and-signoff` | `PR-M11-1`, `PR-M11-2` | No (Join) | `0` | Low | Full M11 signoff |

**Total Milestone M11 Net Raw LOC Budget:** `<= +35` (`26,173 -> <= 26,208 / 26,250`, preserving `>= 42` LOC headroom).

---

## 4. Disjoint Write-Set & Interface Contracts

### Wave 1A — `PR-M11-1` (`feat/sketch-m11-interactive-datanet-and-pages-dcop`)
- **Allowed Write-Set:**
  - `src/cktir_flow/sketch/render_svg.py`
  - `scripts/build_pages_showcase.py`
  - `scripts/_common/sketch_showcase_template.py`
  - `tests/test_sketch_m7_geom_and_labels.py`
  - `tests/test_pages_showcase.py`
- **Forbidden Files:** `cli.py`, `CHANGELOG.md`, `README.md`, `docs/`.
- **Interface Contract:**
  1. `render_sketch_svg` (`sketch/render_svg.py`): attach `data-net="{escape(net)}"` on `<g class="net-stub">`, `<g class="{cls}">` (rails & markers), and `<g class="port">` (`e.ref`) while keeping `render_svg.py == 338` LOC (`0` net LOC) and `audit_svg_connectivity` 100% pass.
  2. `scripts/build_pages_showcase.py` & `scripts/_common/sketch_showcase_template.py`: add representative deterministic DC-OP voltages per benchmark circuit (`sketchDcOpSvgs` for all 4 themes) and a `DC-OP Badges` checkbox toggle in `sketch_showcase.html` (100% zero-CDN).

### Wave 1B — `PR-M11-2` (`feat/sketch-m11-cli-audit-subcommand`)
- **Allowed Write-Set:**
  - `src/cktir_flow/cli.py`
  - `tests/test_sketch_cli_and_lockfile.py`
- **Forbidden Files:** `sketch/render_svg.py`, `scripts/`, `CHANGELOG.md`, `README.md`, `docs/`.
- **Interface Contract:**
  1. New CLI subcommand:
     ```bash
     cktir-flow audit INPUT [--geom PATH | --sketch PATH] [--subckt NAME] [--pdk PROFILE] [--fail-on-warnings] [--json]
     ```
  2. Auto-discovers sibling `.geom.json` / `.sketch.json` sidecar via `discover_sketch_sidecar(input_path)` when neither `--geom` nor `--sketch` is passed (exiting `2` with a clear error if none exists).
  3. Runs all 4 gates (`audit_sketch_lock(..., check_port_terminals=True)`, `audit_sketch_aesthetics`, `audit_svg_connectivity`, `count_label_collisions`) plus `compute_sketch_area_utilization` and lockfile `reload_ms`.
  4. Emits structured JSON (`module`, `source`, `passed`, `violations`, `aesthetic_warnings`, `svg_audit_passed`, `label_collisions`, `area_utilization`, `reload_ms`) with `--json` (or concise one-line summary without `--json`); returns `0` iff `violations == 0 and svg_audit_passed and (not fail_on_warnings or aesthetic_warnings == 0)`, else `2`.

### Wave 2 — `PR-M11-3` (`docs/sketch-m11-changelog-and-signoff`)
- **Allowed Write-Set:**
  - `CHANGELOG.md`
  - `README.md`
  - `docs/architecture.md`
  - `docs/cli-and-exports.md`
  - `docs/plans/sketch-m11-audit-cli-interactive-datanet-and-v029-changelog-plan.md` (`git mv` to `docs/plans/archive/`)
- **Interface Contract:**
  1. Bring `CHANGELOG.md` `## [0.29.0]` fully up to date across M6–M11 (7-tool MCP, PNG/PDF, `--llm`/`--vlm-polish`, 4-theme parity, DC-OP visual badges, `cktir-flow audit`, interactive `[data-net]` highlighting, Pages `sketch_showcase.html`).
  2. Document `cktir-flow audit` in `README.md` and `docs/cli-and-exports.md`, update `docs/architecture.md`, and archive the M11 plan.

---

## 5. Non-Goals & Compatibility Guardrails

- **Non-Goals:** No `pyproject.toml` version bump, no PyPI/tag release, no changes to `P1–P7` heuristics or external repos (`cktir`, `cktir-eda`).
- **Hard Invariants:**
  - `src/cktir_flow/` raw LOC `<= 26,250`; every `sketch/*.py <= 340`; `cli.py <= 500`.
  - `12/12` touchstones & `8/8` benchmarks pass with `0` violations, `0` aesthetic warnings, and `< 20 ms` uncontended lockfile replay.
  - Zero external CDN URLs in Pages HTML artifacts.

---

## 6. Verification Commands & Quantitative DoD

```bash
export PYTHONPATH="$PWD:$PWD/src:$PWD/../cktir/src"
ruff check src tests scripts
pytest -q -rs tests/test_pr5_tooling_and_docs_hygiene.py tests/test_packaging_hygiene.py -k "not metadata"
pytest -q -rs tests/test_sketch*.py tests/test_pages_showcase.py tests/test_showcase_ratchet.py
python3 scripts/eval_sketch_touchstones.py --out-dir /tmp/m11_touchstones
python3 scripts/eval_sketch_live_benchmark.py --mode fixture --out-dir /tmp/m11_bench
```

### Before-vs-Target Acceptance Dashboard

| Dimension | Baseline (`M10`) | Target (`M11`) |
| :--- | :--- | :--- |
| Interactive `[data-net]` highlighting on Sketch SVGs | Wires & labels only | Wires, labels, stubs, rails, markers, and port circles (`100%`) |
| Zero-output CI/CD lockfile & sketch verification CLI | None (`render` only) | `cktir-flow audit [--geom\|--sketch] [--fail-on-warnings] [--json]` |
| Pages `sketch_showcase.html` DC-OP preview | Static clean SVGs only | Interactive `DC-OP Badges` toggle across 8 circuits × 4 themes |
| `CHANGELOG.md` `v0.29.0` coverage | Stale at M6 (6 MCP tools) | Complete M1–M11 release-ready changelog |
| `src/cktir_flow/` raw LOC | `26,173 / 26,250` (`77` headroom) | `<= 26,208 / 26,250` (`>= 42` headroom) |
