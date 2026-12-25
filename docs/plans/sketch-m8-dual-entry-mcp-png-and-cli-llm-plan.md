# Milestone M8 Plan: Dual-Entry Agent MCP (`PNG`/PDF, `patch_sketch`, Aesthetics) & Packaged CLI `--llm` Synthesis

- **Status:** `Draft (Plan Gate)`
- **PR Classification:** `Milestone` (Plan Gate — plan-only PR)
- **Target Repository & Compatibility:** `why250/cktir-flow` (`v0.29.0` RC on `main`, post-M7; `cktir>=4.1.0`, `API_VERSION == 2`; zero changes required in `why250/cktir`, `why250/cktir-eda`, or `pyproject.toml`)
- **Pinned Baselines (verified `2026-12-25`):**
  - `why250/cktir-flow`: `origin/main@a414d9859062` (post-Milestone M7 PRs `#187`–`#190`; `100` files in `src/cktir_flow/`, `26,120 / 26,250` raw LOC [`130` LOC headroom]; `sketch/` = `2,582` raw LOC across `14` modules; max `sketch/` module `render_svg.py` at `319 / 400`).
  - `why250/cktir`: `origin/main@fa1df71a198c` (`v6.0.0`, `API_VERSION == 2`).
  - `why250/cktir-eda`: `origin/main@326b853e6667` (`v0.5.0`).
- **Workflow Revision:** `why250/cktir@fa1df71a198c` (`docs/development-workflow.md`, `docs/improvement-plan-template.md`)
- **Related Docs:** [`README.md`](../../README.md), [`docs/architecture.md`](../architecture.md), [`docs/cli-and-exports.md`](../cli-and-exports.md), [`docs/sketch-synthesis-prompt.md`](../sketch-synthesis-prompt.md), [`archive/sketch-m7-analog-canvas-visual-parity-and-serdes-primitives-plan.md`](archive/sketch-m7-analog-canvas-visual-parity-and-serdes-primitives-plan.md).

> **Objective:** Elevate both headless entry points of `cktir-flow` to Analog Canvas-grade interactive and single-command ergonomics — (1) **`cktir-flow mcp`** gaining cross-platform **PNG/PDF rasterization**, incremental **`patch_sketch`** (`7` tools total), wheel-safe prompt contract loading, and non-blocking **`aesthetic_warnings`**, and (2) **`cktir-flow render --llm [--vlm-polish] [--png/--pdf]`** backed by a packaged stdlib-only `sketch/live_synth.py` (zero new runtime dependencies) — while polishing the final two micro-blemishes on `ahuja_ota_24dev` and keeping total `src/cktir_flow/` strictly under `26,250` raw LOC via zero-behavior-change `__init__.py` / import compaction.

---

## 1. Code-Audited Gaps & Non-Goals

### 1.1 Code-Audited Gaps (Verified on `origin/main@a414d9859062`)

| ID | Gap Area | Exact Code / Visual Evidence (`file:symbol:line`) | Target Production Standard |
| :--- | :--- | :--- | :--- |
| **G1** | `cktir-flow mcp` lacks PNG/PDF visual feedback, incremental patching, aesthetic warnings & wheel-safe prompt loading | `src/cktir_flow/sketch/mcp_server.py:render_svg` (L142–L145) returns raw SVG XML only, leaving multimodal agents (Antigravity, Claude Code) blind to crowding, ragged floors, and dangling ticks. `compile_and_guard` requires resending the full `SketchSpec` JSON on every edit (no `patch_sketch`). `guard.py` reports hard electrical/overlap violations only (no non-blocking `CROWDED_LABELS`, `DANGLING_LABEL_TICK`, `DUPLICATE_PORT_STUB`, or `RAGGED_GROUND_FLOOR` warnings). `_prompt_contract_text()` (L36) reads `parents[3] / "docs" / "sketch-synthesis-prompt.md"`, silently degrading to a 1-line stub in installed wheels. | Add `patch_sketch` tool (`7` tools total) backed by deterministic `patch_sketch_spec`; return non-blocking `aesthetic_warnings` from `compile_and_guard` and `patch_sketch`; add optional `png_path` / `pdf_path` / `scale` parameters to `render_svg` using cross-platform `rasterize_svg`; ship wheel-safe `load_sketch_prompt_contract()` with a concise built-in fallback contract. |
| **G2** | Headless LLM/VLM synthesis lives in `scripts/` only and lacks CLI parity | `scripts/synthesize_sketch.py` imports `scripts._common.llm_client` (not included in installed wheels), omits `check_port_terminals=True` in `run_live_synthesis` (L131–L136), and duplicates a pre-M4 `_count_label_collisions` (L68–L80) instead of calling `sketch/labels.py:count_label_collisions`. `src/cktir_flow/cli.py` lacks `--llm`, `--vlm-polish`, `--provider`, `--model`, `--base-url`, `--max-repairs`, `--png`, and `--pdf`. | Package a compact stdlib-only `src/cktir_flow/sketch/live_synth.py` (`<= 120` raw LOC: `rasterize_svg`, `extract_json_object`, `make_llm_transport`, `run_headless_llm_synthesis`, `load_sketch_prompt_contract`), wire it into `cli.py` (`cktir-flow render --llm [--vlm-polish] [--png/--pdf]`) with `check_port_terminals=True` and `count_label_collisions` VLM gating, and delegate `scripts/_common/llm_client.py` and `scripts/synthesize_sketch.py` to it. |
| **G3** | Residual micro-blemishes on post-M7 `ahuja_ota_24dev` & 3 divergent `area_utilization` formulas | Post-M7 Chromium PNG inspection (`ahuja_m7.png`) confirmed dual-rail parity, junction dots, single `iref` port circle, crisp `10k&#937;`, and `M_1`/`M_2` breathing room — leaving only **2** tiny blemishes: `3` dummy `10px` label-only stub ticks (`M_BC.D`, `M_3.G`, `M_B1.G`) replaceable by `RouteSpec(..., label=True)` and `C_BP 5pF` value text sitting `~1px` from the vertical `VDD` wire (`labels.py` wire `pad=1`). Meanwhile `mcp_server.py:44`, `scripts/eval_sketch_touchstones.py`, and `scripts/eval_sketch_live_benchmark.py` implement `3` different `area_utilization` formulas. | Raise wire-clearance pad in `labels.py` (`pad=1 -> 2`), replace the 3 dummy `10px` label ticks on `ahuja_ota_24dev` with inline `RouteSpec(..., label=True)` (`0` `aesthetic_warnings`), and unify `area_utilization` via a single `compute_sketch_area_utilization(lock) -> float` helper in `guard.py`. |
| **G4** | Tight `130`-LOC unified headroom before adding packaged `live_synth.py`, MCP tools & CLI `--llm`/`--png`/`--pdf` | `src/cktir_flow/` stands at `26,120 / 26,250` raw LOC (`130` headroom). AST scan identifies `236+` lines of verbose 1-item-per-line imports and `__all__` blocks in `layer_a/__init__.py` (`58` lines), `layer_b/__init__.py` (`36` lines), `layer_c/{__init__,ortho_router}.py` (`55` lines), and `layer_d/{__init__,defects,scene}.py` (`165` lines), plus `sketch/types.py:to_v1_geometry_plan` (`12` lines duplicating `geom_export.lock_to_geometry_plan`). | Compact verbose multi-line imports/`__all__` formatting (preserving exact exported symbol sets and behavior) and delegate `types.py:to_v1_geometry_plan` (`~ -235` raw LOC reclaimed), keeping post-M8 total `<= 26,175 / 26,250` (`>= 75` headroom). |

### 1.2 Non-Goals

- Zero new third-party runtime dependencies (`live_synth.py` uses Python stdlib `urllib.request`, `shutil`, `subprocess`, `base64`, `json`, `re` only).
- Zero changes to `pyproject.toml`, `MAX_SRC_RAW_LOC` (`26,250`), `MAX_SKETCH_MODULE_RAW_LOC` (`400`), `why250/cktir`, or `why250/cktir-eda` (Xschem round-trip and Pages migration belong to M9–M10).
- Zero changes to `P1–P7` layout behavior (compacting `__init__.py` imports/`__all__` is 100% AST-equivalent).
- Zero breaking changes to `geometry_plan_version == 2` `*.geom.json` lockfiles or existing 6 MCP tool names/schemas.

---

## 2. Hard Invariants & Unified LOC Budget

1. **Order-Independent Wave 1 Safety (`MAX_SRC_RAW_LOC = 26,250`):**
   - `PR-M8-1` (`<= -150` net raw LOC) and `PR-M8-2` (`<= +120` raw LOC) can merge in **either order**:
     - If `PR-M8-2` merges first: `26,120 + 120 = 26,240 <= 26,250`.
     - If `PR-M8-1` merges first: `26,120 - 150 = 25,970 <= 26,250`, then `25,970 + 120 = 26,090 <= 26,250`.
2. **Per-Module Raw LOC Ceilings:** Every `src/cktir_flow/*.py` stays `<= 600` raw LOC (`<= 560` soft); every `src/cktir_flow/sketch/*.py` stays `<= 400` raw LOC (expected max `<= 330`).
3. **Zero-Trust & Replay Speed:** `12/12` touchstones and `8/8` benchmark circuits pass `audit_svg_connectivity` with `0` crossings, `0` label-label overlaps, `0` label-wire hits, `0` missing port terminals, and `max_lockfile_rerender_ms < 20.0 ms`.
4. **English-Only & Clean-Room Discipline:** All repo docs, code, comments, commit messages, and PR bodies are 100% English; zero held-out circuit IDs or exact device-count special cases.

| Budget Phase / Track | Raw LOC Delta | Resulting `src/cktir_flow/` Raw LOC | Ceiling | Headroom |
| :--- | :---: | :---: | :---: | :---: |
| Baseline (`a414d9859062`) | — | `26,120` (`100` files) | `26,250` | `130` |
| **Wave 1A (`PR-M8-1`)** Import/`__all__` compaction + `audit_sketch_aesthetics` + `compute_sketch_area_utilization` + `patch_sketch_spec` + label wire pad | **`<= -150`** | `<= 25,970` | `26,250` | `>= 280` |
| **Wave 1B (`PR-M8-2`)** Packaged stdlib `sketch/live_synth.py` + `scripts/` delegation | `<= +120` | `<= 26,090` | `26,250` | `>= 160` |
| **Wave 2 (`PR-M8-3`)** MCP `7` tools + PNG/PDF + CLI `--llm`/`--png`/`--pdf` + `ahuja_ota_24dev` polish & docs | `<= +85` | **`<= 26,175`** | **`26,250`** | **`>= 75`** |

---

## 3. Parallel-First Wave DAG & Disjoint Write-Set Matrix

```mermaid
flowchart TD
    W1A["Wave 1A: PR-M8-1 (Refactor/Feat)<br/>Import/__all__ compaction (~-235 LOC)<br/>audit_sketch_aesthetics · patch_sketch_spec · area_util · label pad"]
    W1B["Wave 1B: PR-M8-2 (Feat)<br/>Packaged stdlib sketch/live_synth.py (<=120 LOC)<br/>rasterize_svg PNG/PDF · REST LLM/VLM · scripts/ delegation"]
    W2["Wave 2: PR-M8-3 (Join/Milestone)<br/>MCP patch_sketch + PNG/PDF + aesthetic_warnings<br/>CLI --llm/--vlm-polish/--png/--pdf · ahuja inline labels · archive M8"]

    W1A --> W2
    W1B --> W2
```

| Wave | PR | Class | Branch | Fixes | Depends On | Parallel With | Allowed Write-Set (Disjoint Within Wave) | `src/` LOC Quota | Risk |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: | :---: |
| **1A** | **PR-M8-1** | Feat | `feat/sketch-m8-aesthetics-patch-and-headroom` | `G1`, `G3`, `G4` | `origin/main@a414d9859062` | `PR-M8-2` | `src/cktir_flow/{layer_a/__init__.py, layer_b/__init__.py, layer_c/__init__.py, layer_c/ortho_router.py, layer_d/__init__.py, layer_d/defects.py, layer_d/scene.py}`, `src/cktir_flow/sketch/{types.py, guard.py, labels.py, pipeline.py}`, `tests/{test_sketch_guard.py, test_sketch_m7_geom_and_labels.py}` | **`<= -150`** | Low |
| **1B** | **PR-M8-2** | Feat | `feat/sketch-m8-packaged-live-synth-and-rasterizer` | `G2` | `origin/main@a414d9859062` | `PR-M8-1` | `src/cktir_flow/sketch/live_synth.py`, `scripts/{_common/llm_client.py, synthesize_sketch.py}`, `tests/test_sketch_live_synth.py` | `<= +120` | Low |
| **2** | **PR-M8-3** | Milestone | `feat/sketch-m8-mcp-png-cli-llm-and-signoff` | `G1`, `G2`, `G3` | `PR-M8-1`, `PR-M8-2` | None | `src/cktir_flow/{cli.py, sketch/__init__.py, sketch/mcp_server.py}`, `scripts/{eval_sketch_live_benchmark.py, eval_sketch_touchstones.py}`, `tests/{test_sketch_mcp_server.py, test_sketch_cli_and_lockfile.py, test_sketch_live_benchmark.py}`, `README.md`, `docs/{architecture.md, cli-and-exports.md}`, `docs/plans/sketch-m8-dual-entry-mcp-png-and-cli-llm-plan.md` (archive to `docs/plans/archive/`) | `<= +85` | Medium |

- **Strictly Disjoint Wave 1 Write-Sets:** `PR-M8-1` never touches `sketch/live_synth.py`, `sketch/mcp_server.py`, `cli.py`, or `scripts/**`. `PR-M8-2` never touches `layer_{a,b,c,d}/**`, `sketch/{types,guard,labels,pipeline,mcp_server}.py`, `cli.py`, or existing `tests/test_sketch_*.py`.

---

## 4. Detailed Track Specifications & Explicit Interface Contracts

### PR-M8-1 (`Wave 1A`, parallel with `PR-M8-2`): Compaction, Aesthetic Warnings, `patch_sketch_spec` & Label Clearance
- **Fixes Gaps:** `G1` (guard/patch parts), `G3` (pad & area metric parts), `G4`
- **Explicit Interface Contracts:**
  1. **Zero-behavior-change compaction (`~ -235` raw LOC):**
     - Pack multi-line `from ... import (...)` and `__all__ = [...]` blocks within Ruff's `line-length = 120` in `layer_a/__init__.py`, `layer_b/__init__.py`, `layer_c/{__init__,ortho_router}.py`, and `layer_d/{__init__,defects,scene}.py` (preserving exact symbol sets).
     - Delegate `sketch/types.py:to_v1_geometry_plan()` to reuse `geom_export.lock_to_geometry_plan` or drop redundant tuple formatting cleanly.
  2. **`src/cktir_flow/sketch/guard.py`:**
     - `audit_sketch_aesthetics(module: Module, lock: SketchGeometryLock) -> tuple[GuardViolation, ...]`: strictly read-only, non-blocking aesthetic diagnostics returning codes:
       - `"CROWDED_LABELS"`: adjacent label bboxes closer than `min_gap=3` (`count_label_collisions(..., min_gap=3)`).
       - `"DANGLING_LABEL_TICK"`: internal non-port `StubSpec` of length `<= 10` anchored on a pin that already connects to a wire of the same net (e.g., dummy `v_bp` tick on `M_3.G` / `M_BC.D`).
       - `"DUPLICATE_PORT_STUB"`: more than one `port` element / `port`-terminal stub targeting the same external port net.
       - `"RAGGED_GROUND_FLOOR"`: multi-branch circuit (`>= 3` grounded pins across distinct x coordinates with `>= 2` distinct y coordinates) using local `ground` markers instead of an aligned bottom `VSS` rail.
     - `compute_sketch_area_utilization(lock: SketchGeometryLock) -> float`: single canonical definition returning `round(min(1.0, dev_keepout_area / max(1.0, viewbox_area)), 4)` (using `lock.viewbox` if non-zero, else tight element keepout bbox + `24px` padding).
  3. **`src/cktir_flow/sketch/labels.py`:**
     - Raise wire-clearance pad in `solve_cohort_labels._score` from `1` to `2` (`pad=2`) so `C_BP 5pF` value text cleanly separates from adjacent vertical `VDD` wires while preserving `0` label-label overlaps and `0` label-wire hits across all `12` touchstones and `8` benchmarks.
  4. **`src/cktir_flow/sketch/pipeline.py`:**
     - `patch_sketch_spec(base: SketchSpec, patch: Mapping[str, Any]) -> SketchSpec`: deterministic incremental patch supporting:
       - `upsert`: dict keyed by collection name (`branches`, `mirrors`, `repeats`, `places`, `rails`, `routes`, `stubs`, `markers`); replaces matching identity (`id` for `branches`/`mirrors`/`repeats`, `ref` for `places`, `net` for `rails`, `(ref, pin, net)` for `stubs`/`markers`, `(net, kind, a, b, diode_ref, coord)` for `routes`) or appends if new.
       - `remove`: dict keyed by collection name listing identities (or integer indices for `routes`/`stubs`/`markers`) to delete.
       - Rejects unknown top-level patch keys or invalid entries with `ValueError`.
- **Tests:** Verify `audit_sketch_aesthetics` fires on each of the 4 synthetic defect patterns and returns `()` on a clean dual-rail OTA; verify `patch_sketch_spec` upserts/removes cleanly without mutating unrelated collections; verify `compute_sketch_area_utilization` matches bounds `[0.0, 1.0]`.

### PR-M8-2 (`Wave 1B`, parallel with `PR-M8-1`): Packaged Stdlib `sketch/live_synth.py` & Cross-Platform Rasterizer
- **Fixes Gap:** `G2`
- **Explicit Interface Contracts (`src/cktir_flow/sketch/live_synth.py`, `<= 120` raw LOC, stdlib-only):**
  1. `load_sketch_prompt_contract() -> str`: loads `docs/sketch-synthesis-prompt.md` when running from source checkout; falls back to a concise, self-contained $10\mathbb{Z}^2$ contract embedded in code (covering lattice, pin offsets, dual-rail rule, `SketchSpec` keys, and repair codes) when running from an installed wheel.
  2. `rasterize_svg(svg_text: str, out_path: Path, *, fmt: Literal["png", "pdf"] = "png", scale: float = 2.0) -> tuple[bool, str]`:
     - Deterministic fallback chain: `cairosvg` -> `rsvg-convert` -> `resvg` -> headless Chromium (`msedge` / `google-chrome` / `chromium` via `<meta charset="utf-8">` HTML wrapper sized from SVG `viewBox` width/height `* scale` with `--headless --disable-gpu --screenshot=...` for PNG or `--print-to-pdf=... --no-pdf-header-footer` for PDF).
     - Returns `(True, backend_name)` on success or `(False, "unavailable")` when no rasterizer is installed (never crashes cleanly optional preview calls).
  3. `extract_json_object(raw_text: str, *, source: str = "LLM") -> dict[str, Any]` and `make_llm_transport(*, provider="auto", api_key=None, base_url=None, model=None, temperature=0.0, json_mode=True, timeout_s=120.0) -> Callable[[list[dict[str, Any]]], str]` (clean stdlib Gemini + OpenAI-compatible REST transport matching `scripts/_common/llm_client.py`).
  4. `run_headless_llm_synthesis(module, *, llm_transport, vlm_transport=None, max_repairs=3, vlm_polish=False, dc_op=None) -> dict[str, Any]`:
     - Always runs `synthesize_sketch_loop(..., check_port_terminals=True)`.
     - Uses `sketch/labels.py:count_label_collisions` (eliminating duplicate `_count_label_collisions`) for Phase-3 VLM polish non-regression gating.
- **Scripts delegation:** Update `scripts/_common/llm_client.py` (re-export `extract_json_object`) and `scripts/synthesize_sketch.py` (delegate `run_live_synthesis` and rasterization to `cktir_flow.sketch.live_synth`, dropping duplicate `_count_label_collisions`).
- **Tests (`tests/test_sketch_live_synth.py`):** Mocked LLM repair loop (1st attempt `OFF_LATTICE_COORD` or `MISSING_PORT_TERMINAL`, 2nd attempt clean), mocked VLM label polish acceptance/rejection, wheel-safe prompt fallback, and `rasterize_svg` test (skipped gracefully if neither `cairosvg`, `rsvg-convert`, `resvg`, nor Chromium is present).

### PR-M8-3 (`Wave 2`, after `PR-M8-1` + `PR-M8-2`): MCP `7` Tools + PNG/PDF, CLI `--llm` & `ahuja_ota_24dev` Polish
- **Fixes Gaps:** `G1`, `G2`, `G3`
- **Concrete Steps:**
  1. `src/cktir_flow/sketch/__init__.py`: export `audit_sketch_aesthetics`, `compute_sketch_area_utilization`, `patch_sketch_spec`, `rasterize_svg`, `run_headless_llm_synthesis`, `load_sketch_prompt_contract`.
  2. `src/cktir_flow/sketch/mcp_server.py`:
     - Add 7th tool **`patch_sketch({"session_id", "patch", "check_port_terminals"?})`** applying `patch_sketch_spec` to `sess.spec`, recompiling, running hard + aesthetic audits, and returning `ok`, `svs_equal`, `violations`, `aesthetic_warnings`, `area_utilization`, `label_count`, `label_collisions`.
     - Include `aesthetic_warnings` in `compile_and_guard` response too.
     - Extend `render_svg({"session_id", "dc_op"?, "show_values"?, "png_path"?, "pdf_path"?, "scale"?})` to optionally rasterize PNG/PDF via `rasterize_svg`, returning `png_path`/`pdf_path`/`raster_backend` alongside `svg` and `audit`.
     - Use `load_sketch_prompt_contract()` and `compute_sketch_area_utilization(lock)` (removing duplicate `_area_utilization`).
  3. `src/cktir_flow/cli.py`:
     - Add `--llm`, `--vlm-polish`, `--provider` (`auto`/`gemini`/`openai`), `--model`, `--base-url`, `--max-repairs`, `--png`, and `--pdf` flags to `cktir-flow render`.
     - When `--llm` is passed, run `run_headless_llm_synthesis` directly inside `cktir-flow render` (working in installed wheels with zero `scripts/` dependency), save `--save-lock` / `--output` / `--html` / `--png` / `--pdf` / `--sketch` outputs cleanly, and honor `--strict` on violations/SVS audit.
     - When `--png` / `--pdf` is passed alongside `--geom`, `--sketch`, or Sidecar-First `sketch/`, rasterize directly via `rasterize_svg`.
  4. `scripts/eval_sketch_live_benchmark.py` & `scripts/eval_sketch_touchstones.py`:
     - Replace the 3 dummy `10px` label ticks (`M_BC.D`, `M_3.G`, `M_B1.G`) in `_build_ahuja_ota_24dev()` with inline `RouteSpec(..., label=True)` so `audit_sketch_aesthetics` reports `0` `DANGLING_LABEL_TICK` / `0` `DUPLICATE_PORT_STUB` / `0` `RAGGED_GROUND_FLOOR`.
     - Replace local `_area_utilization` / `compute_area_utilization` with `compute_sketch_area_utilization`.
  5. Re-render `ahuja_ota_24dev` PNG via the new built-in `rasterize_svg`, visually inspect confirming crisp `C_BP 5pF` clearance and `0` dangling label ticks; update `README.md`, `docs/architecture.md`, `docs/cli-and-exports.md` (documenting `7` MCP tools & `cktir-flow render --llm`), and `git mv` this plan to `docs/plans/archive/`.

---

## 5. Verification Commands & Acceptance Dashboard

```bash
# L1: lint & targeted suites
ruff check src tests scripts
pytest -q -rs tests/test_pr5_tooling_and_docs_hygiene.py tests/test_packaging_hygiene.py -k "not metadata"
pytest -q -rs tests/test_sketch*.py

# L2: 12-touchstone & 8-circuit fixture benchmarks
python3 scripts/eval_sketch_touchstones.py --out-dir /tmp/m8_touchstones
python3 scripts/eval_sketch_live_benchmark.py --mode fixture --out-dir /tmp/m8_bench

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

| Metric | Baseline (`a414d9859062`) | Milestone M8 Target |
| :--- | :---: | :---: |
| Unified `src/cktir_flow/` raw LOC (`cap 26,250`) | `26,120` (`130` headroom) | **`<= 26,175`** (`>= 75` headroom) |
| Max `src/cktir_flow/sketch/*.py` raw LOC (`cap 400`) | `319` | **`<= 340`** |
| `cktir-flow mcp` tool count & visual preview | `6` tools, XML-only | **`7` tools (`+patch_sketch`), PNG/PDF preview, `aesthetic_warnings`** |
| `cktir-flow render --llm` in installed wheel | Absent (`scripts/` only) | **Built-in stdlib `--llm [--vlm-polish] [--png/--pdf]`** |
| `ahuja_ota_24dev` dangling label ticks / `C_BP 5pF` wire gap | `3` dummy ticks, `~1px` gap | **`0` ticks, `>= 2px` pad, `0` `aesthetic_warnings`** |
| `area_utilization` implementations across repo | `3` divergent copies | **`1` canonical `compute_sketch_area_utilization`** |
| `12` touchstones / `8` benchmark fixtures (`0` viols/cross/ll/lw, `<20ms`) | `12/12`, `8/8` (`15.95 ms`) | **`12/12`, `8/8` (`< 20.0 ms`)** |

- **Risks & Mitigations:**
  - *Headless Chromium absent on minimal CI runners:* `rasterize_svg` returns `(False, "unavailable")` cleanly when no backend is installed; tests check availability before asserting PNG bytes.
  - *Compacting `__all__` or multi-line imports triggers Ruff `I001` or drops an export:* Run `ruff check src tests scripts` and compare `set(mod.__all__)` before/after in Wave 1A.
  - *Wire `pad=2` in `labels.py` causes a label nudge regression on another circuit:* Assert `0` label-label overlaps, `0` label-wire hits, and `max_lockfile_rerender_ms < 20.0 ms` across all `12` touchstones and `8` benchmarks.
- **Rollback Order:** Reverse DAG revert (`PR-M8-3` -> `{PR-M8-2, PR-M8-1}`).
- **Stop Conditions (Return to Plan Gate):** Any `sketch/*.py` exceeds `400` raw LOC; total `src/cktir_flow/` exceeds `26,250` raw LOC; any new third-party runtime dependency is required; or `max_lockfile_rerender_ms >= 20.0 ms`.

---

## 6. Independent Per-Track Handoff Packets

```text
Track / Wave: PR-M8-1 (Wave 1A — parallel with PR-M8-2)
Repository & branch: why250/cktir-flow, feat/sketch-m8-aesthetics-patch-and-headroom, base origin/main@a414d9859062
Plan path: docs/plans/sketch-m8-dual-entry-mcp-png-and-cli-llm-plan.md
Allowed write-set: src/cktir_flow/{layer_a/__init__.py, layer_b/__init__.py, layer_c/__init__.py, layer_c/ortho_router.py, layer_d/__init__.py, layer_d/defects.py, layer_d/scene.py}, src/cktir_flow/sketch/{types.py, guard.py, labels.py, pipeline.py}, tests/{test_sketch_guard.py, test_sketch_m7_geom_and_labels.py}
Forbidden shared files: src/cktir_flow/sketch/{live_synth.py, mcp_server.py, __init__.py}, src/cktir_flow/cli.py, scripts/**, pyproject.toml
LOC quota & stop conditions: <= -150 net raw LOC (every sketch/*.py <= 400); stop if any __all__ export changes or any sketch test regresses
Verification commands: ruff check src tests scripts && pytest -q -rs tests/test_packaging_hygiene.py -k "not metadata" && pytest -q -rs tests/test_sketch_guard.py tests/test_sketch_m7_geom_and_labels.py tests/test_sketch_symbols_and_svg.py
```

```text
Track / Wave: PR-M8-2 (Wave 1B — parallel with PR-M8-1)
Repository & branch: why250/cktir-flow, feat/sketch-m8-packaged-live-synth-and-rasterizer, base origin/main@a414d9859062
Plan path: docs/plans/sketch-m8-dual-entry-mcp-png-and-cli-llm-plan.md
Allowed write-set: src/cktir_flow/sketch/live_synth.py, scripts/{_common/llm_client.py, synthesize_sketch.py}, tests/test_sketch_live_synth.py
Forbidden shared files: src/cktir_flow/{layer_a/**, layer_b/**, layer_c/**, layer_d/**, cli.py}, src/cktir_flow/sketch/{types.py, guard.py, labels.py, pipeline.py, mcp_server.py, __init__.py}, pyproject.toml
LOC quota & stop conditions: <= +120 raw LOC (zero new runtime deps); stop if live_synth.py exceeds 130 LOC or scripts/ loses behavior
Verification commands: ruff check src tests scripts && pytest -q -rs tests/test_sketch_live_synth.py tests/test_pr5_tooling_and_docs_hygiene.py
```

```text
Track / Wave: PR-M8-3 (Wave 2 — after PR-M8-1 & PR-M8-2)
Repository & branch: why250/cktir-flow, feat/sketch-m8-mcp-png-cli-llm-and-signoff, base origin/main@<post_wave1_sha>
Plan path: docs/plans/sketch-m8-dual-entry-mcp-png-and-cli-llm-plan.md
Allowed write-set: src/cktir_flow/{cli.py, sketch/__init__.py, sketch/mcp_server.py}, scripts/{eval_sketch_live_benchmark.py, eval_sketch_touchstones.py}, tests/{test_sketch_mcp_server.py, test_sketch_cli_and_lockfile.py, test_sketch_live_benchmark.py}, README.md, docs/{architecture.md, cli-and-exports.md}, docs/plans/sketch-m8-dual-entry-mcp-png-and-cli-llm-plan.md (git mv to archive/)
Forbidden shared files: layer_a/**, layer_b/**, layer_c/**, layer_d/**, pyproject.toml
LOC quota & stop conditions: <= +85 net raw LOC (unified <= 26,250); stop if any touchstone/benchmark regresses or max_lockfile_rerender_ms >= 20 ms
Verification commands: ruff check src tests scripts && pytest -q -rs tests/test_pr5_tooling_and_docs_hygiene.py tests/test_packaging_hygiene.py -k "not metadata" && pytest -q -rs tests/test_sketch*.py && python3 scripts/eval_sketch_touchstones.py --out-dir /tmp/m8_touchstones && python3 scripts/eval_sketch_live_benchmark.py --mode fixture --out-dir /tmp/m8_bench
```
