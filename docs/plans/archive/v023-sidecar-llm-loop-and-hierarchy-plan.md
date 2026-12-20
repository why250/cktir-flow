# cktir-flow v0.23 Improvement Plan: Sidecar Auto-Discovery, LLM Plan-Verify-Repair Loop, Hierarchical Plans & Release Sync

**Target Repository:** `why250/cktir-flow`
**Baseline Commit:** `main@0467be4` (`v0.22.0`, PR #57 merged)
**Host Compatibility:** `cktir>=4.1.0` (`API_VERSION == 2` unchanged; **zero changes required in `why250/cktir`**)
**Target Release:** `v0.23.0`

---

## 1. Verified Baseline (`main@0467be4`, `v0.22.0`)

- **Codebase Footprint:** `68` Python files under `src/cktir_flow/`, `16,556` raw LOC (`0 > 560`, `0 > 600`; largest file `layer_c/router.py` at `548` LOC).
  - Relevant entrypoints: `cli.py` (`274` LOC), `layer_b/__init__.py` (`254` LOC), `layer_b/p4_placement.py` (`395` LOC), `layer_b/p4_semantic.py` (`94` LOC), `layer_b/semantic_plan.py` (`233` LOC), `scripts/build_pages_showcase.py` (`532` LOC).
- **Static & Test Baseline:**
  - `ruff check src tests scripts`: `0` errors.
  - `pytest` (with `CKTIR_BENCHMARKS_DIR`): `176 passed, 2 skipped` (`ANALOG_CANVAS_REPO` env-gated).
- **Distribution & Docs Gap:**
  - PyPI latest published version is still `0.20.2` (behind `main` `0.22.0`).
  - `README.md` still displays `v0.4.0` benchmark tables, `v0.10.0` roadmap, and lacks `semantic-layout-plan-v1` / sidecar workflow documentation.

---

## 2. Root-Cause Gaps (`file:symbol` Evidence)

1. **No sidecar auto-discovery (`src/cktir_flow/cli.py:_cmd_render`):**
   `cktir-flow render dut.ckt.json` only loads a semantic plan when `--plan <path>` is passed explicitly or when `semantic_plan` is inlined into `module.hints["semantic_plan"]`. Inlining per-device `placements` into `.ckt.json` roughly doubles circuit token count and pollutes CktIR's coordinate-free design IR. Sidecar files (`<stem>.plan.json`, analogous to `.dc_op.json`) should be discovered automatically when present while keeping `.ckt.json` zero-bloat.
2. **Missing runnable LLM plan-verify-repair loop (`docs/semantic-layout-plan-prompt.md`):**
   `docs/semantic-layout-plan-prompt.md` defines the system prompt and `--strict-plan --json` error feedback contract, but no repository script executes the end-to-end `netlist -> LLM -> plan.json -> cktir-flow --strict-plan --strict --json -> 1-turn repair` workflow.
3. **Flat-only `semantic-layout-plan-v1` gating (`src/cktir_flow/layer_b/__init__.py:run_layer_b_pipeline`, `layer_b/p4_placement.py:run_p4_placement`, `layer_b/p4_semantic.py:place_from_semantic_plan`):**
   Currently gated on `not canon.instances and canon.devices`. Hierarchical top-level schematics (e.g., `sar_adc/sar_adc_top.ckt.json` with `7` instances) and mixed device+instance cells cannot consume `semantic-layout-plan-v1`, nor does `cli.py:_compile_recursive_submodules` load per-module sidecar `<module>.plan.json` files from a `--plan-dir`.
4. **Stale README, showcase & PyPI sync (`README.md`, `pyproject.toml`, `scripts/build_pages_showcase.py`):**
   PyPI (`0.20.2`) and `README.md` (`v0.4.0` table, `3 - Alpha` classifier) lag behind `v0.22.0`, and `scripts/build_pages_showcase.py` does not yet showcase a 3-way **Human Golden vs. Baseline Flow vs. Semantic Plan** comparison on hard analog topologies like `ss2hsg8c7j`.

---

## 3. Execution Matrix (E1 – E4)

| Phase | PR / Order | Dependencies | Parallelizable | Est. `+LOC` | Risk | CI Impact |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **E1** (`v0.22.1`) | PR 1: Sidecar Auto-Discovery & `--plan-dir` | None (`main@0467be4`) | Yes (with E2) | `~110` | Low | `< 0.5s` |
| **E2** (`v0.22.2`) | PR 2: Standalone LLM Plan-Verify-Repair CLI Script | None (`docs/semantic-layout-plan-prompt.md`) | Yes (with E1) | `~220` | Low (mocked LLM in tests) | `< 0.5s` |
| **E3** (`v0.23.0`) | PR 3: Hierarchical & Mixed-Module `semantic-layout-plan-v1` | E1 | No | `~240` | Medium (`inst:` routing/port handoff) | `< 1.0s` |
| **E4** (`v0.23.1`) | PR 4: README Modernization, 3-Way Showcase & PyPI `0.23.0` | E1–E3 | No | `~140` | Low | Pages build `+5s` |

All modified files under `src/cktir_flow/` remain `<= 560` raw LOC (`cli.py` `274 -> ~320`, `layer_b/__init__.py` `254 -> ~285`, `p4_semantic.py` `94 -> ~190`).

---

## 4. Explicit Interface, Schema & CLI Contracts

### E1 — Sidecar Auto-Discovery & Recursive `--plan-dir`
- **Discovery order in `src/cktir_flow/cli.py:_cmd_render`:**
  1. Explicit `--plan <file>` (highest priority; overrides everything).
  2. Auto-discovered sibling `<input_path.with_suffix("")>.plan.json` (or `<stem>.plan.json` for `.ckt.json`) when `--no-auto-plan` is **not** set and `input_path.with_name(f"{base_stem}.plan.json").is_file()`.
  3. `module.hints.get("semantic_plan")` (in-memory/opt-in fallback).
- **New CLI flags on `cktir-flow render` (`src/cktir_flow/cli.py:build_parser`):**
  - `--no-auto-plan` (`action="store_true"`): Disable automatic `<stem>.plan.json` sidecar discovery.
  - `--plan-dir <DIR>` (`type=Path, default=None`): Directory of `<module_name>.plan.json` sidecars consumed by `_compile_recursive_submodules` for `--recursive --html` builds.

### E2 — LLM Plan-Verify-Repair Script (`scripts/generate_semantic_plan.py`)
- **Zero core runtime dependency impact:** Lives strictly under `scripts/` using Python stdlib (`urllib.request`, `json`, `subprocess`) + OpenAI-compatible / Gemini REST endpoint via env var (`LLM_API_KEY` / `GEMINI_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`).
- **CLI contract:**
  ```bash
  python scripts/generate_semantic_plan.py dut.ckt.json -o dut.plan.json [--render-svg dut.svg] [--max-repairs 1]
  ```
- **Execution loop:**
  1. Converts input `.sp`/`.ckt.json` into compact device+pin+port summary (never raw pixel coordinates) and injects `docs/semantic-layout-plan-prompt.md` system prompt.
  2. Writes candidate `dut.plan.json` and runs `cktir-flow render <input> --plan dut.plan.json --strict-plan --strict --json`.
  3. On exit code `2`, feeds the stdout `semantic_plan_error` JSON back to the LLM for up to `--max-repairs` (default `1`) self-correction turn(s).

### E3 — Hierarchical & Mixed-Module Support (`semantic-layout-plan-v1`)
- **Backward-compatible schema extension (`src/cktir_flow/layer_b/semantic_plan.py`):**
  - Keep `schema: "semantic-layout-plan-v1"` unchanged.
  - `placements[*].ref` resolves against `module.devices` first, then `module.instances` (accepting either `<inst_name>` or `inst:<inst_name>`).
  - `parse_semantic_plan(raw, valid_device_refs, valid_instance_refs=())` enforces coverage of `valid_device_refs | valid_instance_refs`.
- **P4 hierarchical placement (`src/cktir_flow/layer_b/p4_semantic.py:place_from_semantic_plan`):**
  - Render instances via `layer_a.primitives.draw_subckt_block` (or existing `p4_hierarchical` helper), populate `placed_insts` alongside `placed_devs`, check combined `count_overlaps` across both sets, and step `col_pitch` / `row_pitch` deterministically on overlap.
  - Remove `not canon.instances` guard in `layer_b/__init__.py:run_layer_b_pipeline` and `layer_b/p4_placement.py:run_p4_placement`.

### E4 — Documentation, Showcase & Packaging Sync
- **`README.md`:** Replace `v0.4.0` benchmark table with current `39/39` internal + `49`-circuit Held-Out golden metrics, document the Sidecar (`--plan` / `<stem>.plan.json`) workflow, and link the live showcase.
- **`pyproject.toml`:** Bump `Development Status :: 4 - Beta` and sync release `0.23.0` to PyPI.
- **`scripts/build_pages_showcase.py`:** Add optional 3-way view (**Human Golden** vs. **Baseline Flow** vs. **Semantic Plan**) for `ss2hsg8c7j`.

---

## 5. Non-Goals & Compatibility Guardrails

- **No changes to `why250/cktir`:** `.ckt.json` Schema, `cktir.schematic.api.API_VERSION == 2`, and `cktir` CLI remain untouched; `.ckt.json` stays free of layout/rendering metadata by default.
- **Zero new core dependencies:** `pyproject.toml` dependencies remain strictly `["cktir>=4.1.0", "numpy>=1.26", "scipy>=1.11", "highspy>=1.7"]`.
- **Zero regression when no plan is provided:** `39/39` internal benchmarks and `176` existing tests must remain byte-for-byte deterministic.
- **File-size cap:** Every `src/cktir_flow/**/*.py` file `<= 560` raw LOC (`600` hard CI gate).

---

## 6. Risk & Mitigation

| Phase | Primary Failure Mode | Mitigation |
| :--- | :--- | :--- |
| **E1** | Stale `<stem>.plan.json` silently alters `render` output after netlist edits | `parse_semantic_plan` checks exact device/instance ref coverage; mismatch falls back to standard P4 (or fails loudly under `--strict-plan`), plus `--no-auto-plan` escape hatch. |
| **E2** | LLM API unavailability or flaky output in CI | Unit tests mock HTTP transport deterministically; `scripts/generate_semantic_plan.py` is never imported by `src/cktir_flow/`. |
| **E3** | Hierarchical instance blocks vary widely in height/width causing overlap or port-badge collisions | `place_from_semantic_plan` computes `max(inst_bbox_w)`/`max(inst_bbox_h)` floor for initial `col_pitch`/`row_pitch` before lattice stepping, and `audit_page` + widened retry guards P6 closure. |
| **E4** | `test_packaging_hygiene.py` drift between `pyproject.toml`, `__init__.py`, `CHANGELOG.md`, and `README.md` | Run `pytest tests/test_packaging_hygiene.py` as part of release gate before tagging. |

---

## 7. Verification Commands & Quantitative Definition of Done (DoD)

```bash
# 1. Lint & 560-LOC file-size gate
ruff check src tests scripts
python -c "import pathlib; bad=[(sum(1 for _ in p.open()), str(p)) for p in pathlib.Path('src/cktir_flow').rglob('*.py') if sum(1 for _ in p.open()) > 560]; assert not bad, bad"

# 2. Full test suite + packaging hygiene
CKTIR_BENCHMARKS_DIR=/path/to/cktir/benchmarks pytest -q -rs

# 3. 39-benchmark zero-regression gate
cktir bench --suite all --compiler flow

# 4. E1 sidecar auto-discovery + E3 hierarchical smoke check
cktir-flow render ss2hsg8c7j.sp --strict-plan --strict -o /tmp/ota.svg --json
cktir-flow render sar_adc_top.ckt.json --plan sar_adc_top.plan.json --strict-plan --strict -o /tmp/sar.svg --json
```

**Quantitative Acceptance Targets (`v0.23.0`):**
- `ruff check src tests scripts`: `0` errors; max `src/` file `<= 560` LOC.
- `cktir bench --suite all --compiler flow`: `39/39` pass (`0` hard-gate failures).
- Sidecar `<stem>.plan.json`: `.ckt.json` token count unchanged (`0` injected layout bytes), auto-discovered by `cktir-flow render`.
- Hierarchical `sar_adc_top.ckt.json` (`7` instances): compiles cleanly via `semantic-layout-plan-v1` with `hard_gates_passed == True` and `0` overlaps.
