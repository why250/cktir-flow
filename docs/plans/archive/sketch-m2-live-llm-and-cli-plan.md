# Milestone M2 Plan: Live Headless LLM Sketch Synthesis, Lockfile CLI & Real-World Triptych Evaluation

- **Status:** `Draft (Plan Gate)`
- **Target Repository & Compatibility:** `why250/cktir-flow` (`v0.28.0+`, `cktir>=4.1.0`, `API_VERSION == 2`; zero changes required in `why250/cktir` or `why250/cktir-eda`)
- **Pinned Baselines (verified `2026-12-24`):**
  - `why250/cktir-flow`: `origin/main@30287d9bac57` (`v0.28.0`, post-PRs `#148`–`#156`; legacy bucket `96` modules = `25,902 / 26,250` raw LOC [`348` LOC headroom]; `sketch/` bucket `12` modules = `1,890 / 2,000` raw LOC [`110` LOC headroom]; `priors.py = 74`, `pipeline.py = 144`, `types.py = 171`, `cli.py = 418`; `79` test files; `126/126` sketch + hygiene tests passing).
  - `why250/cktir`: `origin/main@071eb0d81aa0` (`v6.0.0`, post-PRs `#156`–`#157`).
- **Workflow Revision:** `why250/cktir@071eb0d81aa0` (`docs/development-workflow.md`, `docs/improvement-plan-template.md`)
- **Related Docs:** [`docs/papers/relational-schematic-sketch-and-microkernel-charter.md`](../papers/relational-schematic-sketch-and-microkernel-charter.md), [`docs/plans/relational-sketch-microkernel-plan.md`](relational-sketch-microkernel-plan.md), [`docs/specs/textbook-visual-contract.md`](../specs/textbook-visual-contract.md).

> **Objective:** Promote `src/cktir_flow/sketch/` from a fixture-driven prototype into an end-to-end, one-command live LLM schematic synthesizer and `< 20 ms` lockfile CLI renderer—strictly within existing dual-bucket LOC budgets (`sketch/ <= 2,000`, `legacy <= 26,250`)—and empirically benchmark live synthesis against legacy `Auto` and `semantic-layout-plan-v3` via 3-panel visual triptychs on the full 24-device `ahuja_ota` and real open-PDK analog/RF circuits.

---

## 1. Code-Audited Gaps, Goals, and Non-Goals

### 1.1 Code-Audited Gaps (Verified on `origin/main@30287d9bac57`)

| ID | Gap Area | Current Code Evidence (`file:symbol`) | Target Production Standard |
| :--- | :--- | :--- | :--- |
| **G1** | Incomplete `priors.py` drops device pin bindings, `VisualNetTiers`, and `module.semantics` | `src/cktir_flow/sketch/priors.py:extract_synthesis_priors` (L25–74) emits only `signal_adjacency: {net: [refs]}` without device `kind`, explicit `pins` (`D`/`G`/`S`/`B`, `P`/`N`), or passive values, and re-invents `_BIAS_TOKENS` instead of consuming `cktir.schematic.api.classify_visual_nets(module)` and `module.semantics`. | Emit compact `"devices": {ref: {"kind", "pins", "value"}}`, reuse `classify_visual_nets` (with `cktir 4.1.0` fallback), and pass through `module.semantics` (`rails`, `blocks`, `signal_paths`, `feedback_nets`, `matching`, `intent_notes`). |
| **G2** | Uncaught LLM schema errors & missing frozen-topology label override hook | `src/cktir_flow/sketch/pipeline.py:sketch_spec_from_dict` (L39–94) and `synthesize_sketch_loop` (L97–127) raise raw `KeyError`/`TypeError`/`ValueError` on malformed LLM JSON instead of returning constructive feedback, and lack a topology-frozen label-move hook for Phase-3 VLM polish. | Convert schema parse failures to `GuardViolation("SCHEMA_ERROR", ...)` inside the repair loop; add `apply_label_overrides(lock, overrides)` mutating `0` devices/wires/stubs/markers/junctions. |
| **G3** | No `SketchSpec` LLM prompt contract or headless live synthesis driver | `scripts/eval_sketch_touchstones.py:evaluate_touchstones` (L486) uses fixture lambdas (`lambda _p, _s=spec: _s`), and its `ahuja_ota` case (L148) is a 6-device stub rather than the full 24-device differential folded-cascode OTA. `scripts/_common/llm_client.py:make_multimodal_transport` already exists but is unwired. | Author clean-room `docs/sketch-synthesis-prompt.md` and `scripts/synthesize_sketch.py` reusing `llm_client.py` with bounded `<= 3` repair turns and optional `--vlm-polish`. |
| **G4** | Main `cktir-flow render` CLI does not accept `*.geom.json` lockfiles or `*.sketch.json` specs | `src/cktir_flow/cli.py:_cmd_render` & `build_parser` (L320–418) route solely through legacy `FlowSchematicCompiler` (`Layer B/C`). | Add `--geom <*.geom.json>`, `--sketch <*.sketch.json>`, and `--save-lock <*.geom.json>` (mutually exclusive with `--plan`), supporting `--dc-op`, `--html`, `--strict`, and `--json`. |
| **G5** | No empirical live-LLM vs. legacy `Auto` / `plan.json` triptych benchmark | No runner compares `Legacy Auto` vs. `Legacy Semantics/Plan` vs. `Sketch` side-by-side via `scripts/visual_diff_check.py:render_triptych_png` on the full 24-device `ahuja_ota` and open-PDK flat modules. | Add `scripts/eval_sketch_live_benchmark.py` (`--mode fixture|live`) emitting 3-panel triptych PNGs, `benchmark_summary.json`, and self-contained `triptych_gallery.html`. |

### 1.2 Goals and Non-Goals

- **In Scope (Goals):**
  - Complete live-LLM synthesis readiness inside `sketch/` (`PR-M2-A`), clean-room prompt contract and headless CLI synthesizer (`PR-M2-B`), `--geom` / `--sketch` support in `cktir-flow render` (`PR-M2-C`), and an 8-circuit real-world triptych benchmark (`PR-M2-D`).
- **Out of Scope (Non-Goals — Deferred to Milestone M3):**
  - Hierarchical `module.instances` block symbols and folded array support inside `sketch/`.
  - Local offline Stdio MCP server (`cktir-flow mcp`).
  - Retirement of legacy `semantic-layout-plan-v1..v3` (`1,623` raw LOC) and collapse of dual-bucket LOC guardrails back to unified `MAX_SRC_RAW_LOC <= 26_250`.
  - Any edits to `src/cktir_flow/layer_{a,b,c,d}/`, `export/`, `pyproject.toml`, `docs/semantic-layout-plan-prompt.md`, `why250/cktir`, or `why250/cktir-eda`.

---

## 2. Hard Invariants & Aggregate LOC Budget (`>= 20%` Safety Buffer)

1. **Apache-2.0 Clean-Room & Blind-Set Isolation:** Zero code or path constants copied from non-Apache-2.0 sources; zero held-out circuit IDs (`heldout=49`); zero benchmark special-casing in `src/`.
2. **Zero-Dependency Runtime & Host Compatibility:** `sketch/` and `cli.py` use only `cktir>=4.1.0` and Python stdlib (no new runtime dependencies). Optional `cktir 6.0` APIs (`classify_visual_nets`) must guard imports cleanly so `host-4.1.0-api-v2` CI remains green.
3. **Strict Locality & Zero-Trust Audit Parity:** `apply_label_overrides` must preserve all `elements`, `wires`, `stubs`, `markers`, `rails`, `junctions`, and `implicit_ties` bit-identically. Every emitted SVG must pass `cktir.schematic.audit_svg_connectivity`.
4. **Dual-Bucket LOC Budget Allocation Table (Verified `>= 20%` Safety Buffer):**

| Budget Bucket | Current Baseline | Ceiling | Available Headroom | Allocated Sum of M2 Quotas | Remaining Safety Buffer |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `sketch/` (`src/cktir_flow/sketch/**/*.py`) | `1,890` | `2,000` (`<= 400`/mod) | `110` | `<= +80` (`PR-M2-A` only) | `>= 30` (**`27.3%`** of headroom) |
| `legacy` (`src/cktir_flow/` excl. `sketch/`) | `25,902` | `26,250` | `348` | `<= +45` (`PR-M2-C`, `cli.py` only) | `>= 303` (**`87.1%`** of headroom) |
| `docs/` & `scripts/` | N/A | Uncapped (no `src/` impact) | N/A | `0` `src/` LOC (`PR-M2-B`, `PR-M2-D`) | `100%` |

---

## 3. Parallel-First Wave DAG & Disjoint Write-Set Matrix

```mermaid
flowchart TD
    M2A["Wave 1A: PR-M2-A<br/>sketch priors + SCHEMA_ERROR + label overrides"]
    M2C["Wave 1B: PR-M2-C<br/>cli.py --geom / --sketch / --save-lock"]
    M2B["Wave 2: PR-M2-B<br/>prompt contract + scripts/synthesize_sketch.py"]
    M2D["Wave 3: PR-M2-D<br/>8-circuit live benchmark + 3-panel triptych"]

    M2A --> M2B
    M2B --> M2D
    M2C --> M2D
```

| Wave | PR | Branch | Fixes | Depends On | Parallel With | Allowed Write-Set (Disjoint Within Wave) | +LOC Quota (`src/`) | Risk | CI Impact |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: | :---: | :--- |
| **Wave 1A** | **PR-M2-A** | `feat/sketch-m2a-priors-and-overrides` | `G1`, `G2` | `origin/main@30287d9bac57` | `PR-M2-C` | `src/cktir_flow/sketch/{types.py,priors.py,pipeline.py,__init__.py}`, `tests/test_sketch_m2a_priors_and_overrides.py` | `<= +80` sketch (`0` legacy) | Low | `+6s` |
| **Wave 1B** | **PR-M2-C** | `feat/sketch-m2c-cli-lockfile-and-eda` | `G4` | `origin/main@30287d9bac57` | `PR-M2-A` | `src/cktir_flow/cli.py`, `tests/test_sketch_cli_and_lockfile.py` | `<= +45` legacy (`0` sketch) | Low | `+8s` |
| **Wave 2** | **PR-M2-B** | `feat/sketch-m2b-prompt-and-live-synth` | `G3` | `PR-M2-A` | None | `docs/sketch-synthesis-prompt.md`, `scripts/synthesize_sketch.py`, `tests/test_synthesize_sketch.py` | `0` | Medium | `+6s` |
| **Wave 3** | **PR-M2-D** | `feat/sketch-m2d-live-benchmark-and-triptych` | `G5` | `PR-M2-B`, `PR-M2-C` | None | `scripts/eval_sketch_live_benchmark.py`, `tests/test_sketch_live_benchmark.py` | `0` | Low | `+12s` |

---

## 4. Detailed Track Specifications & Exact Interface Contracts

### PR-M2-A (`Wave 1A`): Live-LLM Synthesis Priors, `SCHEMA_ERROR` Repair & Frozen Label Overrides
- **Fixes Gaps:** `G1`, `G2`
- **Branch & Base:** `feat/sketch-m2a-priors-and-overrides` from `origin/main@30287d9bac57`
- **Allowed Write-Set:** `src/cktir_flow/sketch/types.py`, `src/cktir_flow/sketch/priors.py`, `src/cktir_flow/sketch/pipeline.py`, `src/cktir_flow/sketch/__init__.py`, `tests/test_sketch_m2a_priors_and_overrides.py`
- **Forbidden Shared Files:** `src/cktir_flow/cli.py`, `src/cktir_flow/sketch/{compiler,corridor,guard,labels,render_svg,symbols,geom_table,style}.py`, all legacy `src/cktir_flow/{layer_a,layer_b,layer_c,layer_d,export}/**`.
- **`+LOC` Quota:** `<= +80` raw LOC in `src/cktir_flow/sketch/` (`sketch/ <= 1,970 / 2,000`, every module `<= 400`).
- **Interface Contracts:**
  1. `types.py`: extend `ViolationCode` Literal with `"SCHEMA_ERROR"`.
  2. `priors.py:extract_synthesis_priors(module: Module, *, high_fanout_threshold: int = 8) -> dict[str, Any]`:
     - Add `"devices": {ref: {"kind": str(dev.kind), "pins": dict(dev.pins), "value": str(val)}}` where `value` extracts the primary passive value (`r`/`c`/`l`/`value`) when present.
     - Import `cktir.schematic.api.classify_visual_nets` inside `try / except ImportError`; when available, populate `visual_tiers` (`tier1_signal`, `tier2_micro_ties`, `tier3_stub`) directly from `VisualNetTiers`, otherwise fall back cleanly to the existing topology heuristic for `cktir 4.1.0` compatibility.
     - Include `"semantics": dict(module.semantics)` (copying `rails`, `blocks`, `signal_paths`, `feedback_nets`, `matching`, `intent_notes` when present and non-empty).
  3. `pipeline.py`:
     - In `synthesize_sketch_loop`, wrap `sketch_spec_from_dict(raw_spec)` in `try / except (KeyError, TypeError, ValueError) as exc`: emit `GuardViolation("SCHEMA_ERROR", str(exc), hint="Return valid SketchSpec JSON matching docs/sketch-synthesis-prompt.md")` and continue to the next repair attempt instead of aborting.
     - Add `apply_label_overrides(lock: SketchGeometryLock, overrides: Mapping[str, Any]) -> SketchGeometryLock`: accepts `{owner: (x, y)}` or `{owner: {"x": int, "y": int, "anchor": ...}}`, updates only matching `LabelPlacement` entries and recomputes their `bbox` via `style.measure_label_bbox`, keeping `elements`, `wires`, `stubs`, `markers`, `rails`, `junctions`, and `implicit_ties` bit-identical.
  4. `__init__.py`: re-export `apply_label_overrides` and `sketch_spec_from_dict`.
- **Verification Commands & DoD:**
  ```bash
  ruff check src tests scripts
  pytest -q tests/test_sketch_m2a_priors_and_overrides.py tests/test_sketch_end_to_end.py tests/test_packaging_hygiene.py
  ```
  - Unit tests assert: (a) `devices` includes exact `kind`/`pins`/`value`, (b) `module.semantics` surfaces verbatim, (c) malformed LLM JSON produces `SCHEMA_ERROR` and recovers on attempt 2, (d) `apply_label_overrides` preserves all non-label geometry bit-identically, and (e) `sketch/` raw LOC `<= 1,970`.

### PR-M2-C (`Wave 1B`, parallel with `PR-M2-A`): `cktir-flow render --geom` / `--sketch` Lockfile CLI
- **Fixes Gap:** `G4`
- **Branch & Base:** `feat/sketch-m2c-cli-lockfile-and-eda` from `origin/main@30287d9bac57`
- **Allowed Write-Set:** `src/cktir_flow/cli.py`, `tests/test_sketch_cli_and_lockfile.py`
- **Forbidden Shared Files:** All `src/cktir_flow/sketch/**`, all `src/cktir_flow/{layer_a,layer_b,layer_c,layer_d,export}/**`.
- **`+LOC` Quota:** `<= +45` raw LOC in `src/cktir_flow/cli.py` (`cli.py <= 463 / 560` soft cap; `legacy <= 25,947 / 26,250`).
- **Interface Contracts:**
  - New flags on `cktir-flow render`:
    - `--geom <Path>`: load `*.geom.json` lockfile via `sketch.render_from_lockfile` (supports `--dc-op`, `--html`, `--strict`, `--json`; skips `Layer B/C` entirely).
    - `--sketch <Path>`: load `*.sketch.json`, run `sketch_spec_from_dict` → `compile_sketch` → `audit_sketch_lock` → `solve_cohort_labels` → `render_sketch_svg`; when `--strict` is set and violations are non-empty, exit code `2` with structured JSON `violations`.
    - `--save-lock <Path>`: valid with `--sketch`; writes `lock.to_dict()` as formatted UTF-8 JSON.
    - Reject combining `--geom` or `--sketch` with `--plan` (exit code `2` with clear message).
- **Verification Commands & DoD:**
  ```bash
  ruff check src tests scripts
  pytest -q tests/test_sketch_cli_and_lockfile.py tests/test_packaging_hygiene.py
  ```
  - Tests assert `--sketch` + `--save-lock` → `--geom` deterministic round-trip, `< 20 ms` lockfile render latency, `--strict` exit code `2` on invalid sketch, `--dc-op` + `--html` output, and `SketchGeometryLock.to_v1_geometry_plan()` compatibility with `ModuleGeometryPlan` schema.

### PR-M2-B (`Wave 2`, depends on `PR-M2-A`): Clean-Room Prompt Contract & Headless Live Synthesizer CLI
- **Fixes Gap:** `G3`
- **Branch & Base:** `feat/sketch-m2b-prompt-and-live-synth` from post-`PR-M2-A` `origin/main`
- **Allowed Write-Set:** `docs/sketch-synthesis-prompt.md`, `scripts/synthesize_sketch.py`, `tests/test_synthesize_sketch.py`
- **Forbidden Shared Files:** All `src/cktir_flow/**`, `docs/semantic-layout-plan-prompt.md`.
- **`+LOC` Quota:** `0` `src/` LOC.
- **Interface Contracts:**
  - `docs/sketch-synthesis-prompt.md` (~180–220 lines): Clean-room system prompt teaching $\Lambda = 10\mathbb{Z}^2$ pin offsets, canonical spacing (`60` vertical stack, `80–100` adjacent branch, `120–140` facing mirror pair, `120–160` stage-to-stage), complete `SketchSpec` JSON schema (`branches`, `mirrors`, `places`, `rails`, `routes` including `corridor`, `stubs`, `markers`), single-ground local `MarkerSpec` default, analog layout idioms (folded-cascode input pair beside adjacent core stacks, horizontal compensation alignment, Tier-3 bias stubs), constructive `GuardViolation` repair rules, and Phase-3 VLM `{"label_overrides": {...}}` schema.
  - `scripts/synthesize_sketch.py` CLI:
    `python scripts/synthesize_sketch.py <input.sp|dut.ckt.json> [-o out.svg] [--save-lock out.geom.json] [--save-sketch out.sketch.json] [--html out.html] [--subckt NAME] [--pdk auto|sky130|gf180mcu|ihp_sg13g2] [--provider auto|gemini|openai] [--model NAME] [--base-url URL] [--max-repairs 3] [--vlm-polish] [--json]`
    - Reuses `scripts/_common/llm_client.py:make_multimodal_transport` and `extract_json_object` (zero new dependencies).
    - Optional `--vlm-polish`: rasterizes SVG via optional `cairosvg` / `rsvg-convert`, applies `apply_label_overrides(lock, overrides)`, and keeps the updated labels **only** if `audit_svg_connectivity` stays `passed == True` and label collisions do not increase.
- **Verification Commands & DoD:**
  ```bash
  ruff check src tests scripts
  pytest -q tests/test_synthesize_sketch.py tests/test_packaging_hygiene.py
  ```
  - Mock-transport tests verify: (a) 0-turn valid synthesis, (b) recovery from `SCHEMA_ERROR` + `FOREIGN_BODY_OR_PIN_CROSSING` within `<= 2` turns, (c) `--vlm-polish` zero wire/device mutation guarantee, and (d) `--json` output contract.

### PR-M2-D (`Wave 3`, depends on `PR-M2-B` + `PR-M2-C`): 8-Circuit Real-World Benchmark & 3-Panel Triptych Suite
- **Fixes Gap:** `G5`
- **Branch & Base:** `feat/sketch-m2d-live-benchmark-and-triptych` from post-Wave-2 `origin/main`
- **Allowed Write-Set:** `scripts/eval_sketch_live_benchmark.py`, `tests/test_sketch_live_benchmark.py`
- **Forbidden Shared Files:** All `src/cktir_flow/**`, `scripts/eval_sketch_touchstones.py`.
- **`+LOC` Quota:** `0` `src/` LOC.
- **Benchmark Suite (8 Non-Blind Flat Analog/RF Circuits):**
  1. Full **24-device `ahuja_ota`** (differential folded-cascode core + bias network + `RCP`/`RCN`/`CBP`/`CBN`/`CBB` + Ahuja compensation `CC`)
  2. `ota_5t`
  3. `folded_cascode_ota` (differential input pair + folded cascode core)
  4. `strongarm_comp`
  5. `bandgap_startup`
  6. `sg13g2_lc_vco_noind` (loaded from `--sg13g2-repo` if provided, else built-in clean-room equivalent)
  7. `sg13g2_loop_filter`
  8. `sky130_ldo_hv18`
- **Interface Contracts:**
  - CLI: `python scripts/eval_sketch_live_benchmark.py --mode fixture|live --out-dir <DIR> [--provider ... --model ... --base-url ... --sg13g2-repo <PATH>]`
  - Emits per-circuit 3-panel triptych PNGs (`Legacy Auto | Legacy Semantics/Plan | Sketch`) via `scripts/visual_diff_check.py:render_triptych_png`, `benchmark_summary.json` (1st-pass pass rate, post-repair pass rate, repair turns, area utilization, lockfile re-render ms, `audit_svg_connectivity`), and self-contained `triptych_gallery.html`.
- **Verification Commands & DoD:**
  ```bash
  ruff check src tests scripts
  pytest -q tests/test_sketch_live_benchmark.py tests/test_packaging_hygiene.py
  python scripts/eval_sketch_live_benchmark.py --mode fixture --out-dir /tmp/sketch_m2_bench
  ```
  - `--mode fixture` passes `8/8` (`0` violations, `audit_svg_connectivity == True`, `< 20 ms` CLI `--geom` re-render) and emits `triptych_gallery.html` + `benchmark_summary.json`.

---

## 5. Quantitative Acceptance Dashboard, Risks, Rollback & Stop Conditions

| Metric | Baseline (`30287d9bac57`) | Target After `PR-M2-A`–`PR-M2-D` | Layer |
| :--- | :---: | :---: | :--- |
| `priors.py` exposes `devices` (`kind`/`pins`/`value`), `VisualNetTiers`, `semantics` | Missing | **`100%`** (+ `cktir 4.1.0` safe fallback) | L1 (`PR-M2-A`) |
| Malformed LLM JSON → `SCHEMA_ERROR` recovery (no crash) | `0%` (raw exception) | **`100%`** | L1 (`PR-M2-A`, `PR-M2-B`) |
| `apply_label_overrides` wire/device coordinate churn | N/A | **`0`** | L1 (`PR-M2-A`) |
| `cktir-flow render --geom` median latency (`*.geom.json` → SVG) | Unavailable | **`< 20 ms`**, `0` tokens | L1 / L3 (`PR-M2-C`, `PR-M2-D`) |
| 8-circuit benchmark (`--mode fixture` CI gate) | Unavailable | **`8 / 8`** (`0` violations, SVS `equal`) | L3 (`PR-M2-D`) |
| 8-circuit live LLM eval (`--mode live`, incl. 24-dev `ahuja_ota`) | Unavailable | **`>= 7 / 8`** (`ahuja_ota` PASS, `<= 3` turns, util `[0.35, 0.45]`) + human triptych review | L3 + Human (`PR-M2-D`) |
| `sketch/` & `legacy` raw LOC guardrails | `1,890 / 2,000` & `25,902 / 26,250` | **`<= 1,970 / 2,000`** & **`<= 25,947 / 26,250`** | L1 (`test_packaging_hygiene.py`) |

- **Risks & Mitigations:**
  - *Risk 1 (`cktir 4.1.0` wheel compatibility):* `classify_visual_nets` does not exist in `cktir 4.1.0`. **Mitigation:** `try / except ImportError` fallback in `priors.py`, verified by `wheel-install-check` CI.
  - *Risk 2 (`sketch/` raw LOC ceiling):* Only `110` LOC headroom remains. **Mitigation:** Strict `+80` quota on `PR-M2-A`, `0` sketch LOC on `PR-M2-B/C/D`.
  - *Risk 3 (LLM syntax drift on 24-device `ahuja_ota`):* **Mitigation:** `SCHEMA_ERROR` repair loop + `corridor` routing + `max_repairs=3`.
- **Rollback Order:** Reverse DAG revert (`PR-M2-D` → `PR-M2-B` → `{PR-M2-A, PR-M2-C}`). Legacy `layer_a..d` pipelines remain untouched throughout.
- **Stop Conditions (Return to Plan Gate):** Any `sketch/` module exceeds `400` raw LOC; `sketch/` exceeds `2,000` raw LOC; `legacy` exceeds `26,250` raw LOC; `cli.py` exceeds `560` raw LOC; or `host-4.1.0-api-v2` CI fails.

---

## 6. Per-Track Handoff Packets (Copy-Paste for Parallel Sessions)

```text
Track / Wave: PR-M2-A (Wave 1A — parallel with PR-M2-C)
Repository & branch: why250/cktir-flow, feat/sketch-m2a-priors-and-overrides, base origin/main@30287d9bac57
Plan path & approved SHA: docs/plans/sketch-m2-live-llm-and-cli-plan.md, <approved_sha>
Allowed write-set: src/cktir_flow/sketch/{types.py,priors.py,pipeline.py,__init__.py}, tests/test_sketch_m2a_priors_and_overrides.py
Forbidden shared files: src/cktir_flow/cli.py, src/cktir_flow/sketch/{compiler,corridor,guard,labels,render_svg,symbols,geom_table,style}.py, all legacy src/cktir_flow/{layer_a,layer_b,layer_c,layer_d,export}/**
+LOC quota & stop conditions: <= +80 raw LOC in sketch/ (0 legacy); stop if sketch/ > 1,970 or any module > 400 or cktir 4.1.0 compat breaks
Verification commands: ruff check src tests scripts && pytest -q tests/test_sketch_m2a_priors_and_overrides.py tests/test_sketch_end_to_end.py tests/test_packaging_hygiene.py
```

```text
Track / Wave: PR-M2-C (Wave 1B — parallel with PR-M2-A)
Repository & branch: why250/cktir-flow, feat/sketch-m2c-cli-lockfile-and-eda, base origin/main@30287d9bac57
Plan path & approved SHA: docs/plans/sketch-m2-live-llm-and-cli-plan.md, <approved_sha>
Allowed write-set: src/cktir_flow/cli.py, tests/test_sketch_cli_and_lockfile.py
Forbidden shared files: all src/cktir_flow/sketch/**, all src/cktir_flow/{layer_a,layer_b,layer_c,layer_d,export}/**
+LOC quota & stop conditions: <= +45 raw LOC in cli.py (0 sketch); stop if cli.py > 560 or legacy > 26,250
Verification commands: ruff check src tests scripts && pytest -q tests/test_sketch_cli_and_lockfile.py tests/test_packaging_hygiene.py
```

```text
Track / Wave: PR-M2-B (Wave 2 — depends on PR-M2-A)
Repository & branch: why250/cktir-flow, feat/sketch-m2b-prompt-and-live-synth, base origin/main@<post_m2a_sha>
Plan path & approved SHA: docs/plans/sketch-m2-live-llm-and-cli-plan.md, <approved_sha>
Allowed write-set: docs/sketch-synthesis-prompt.md, scripts/synthesize_sketch.py, tests/test_synthesize_sketch.py
Forbidden shared files: all src/cktir_flow/**, docs/semantic-layout-plan-prompt.md
+LOC quota & stop conditions: 0 src/cktir_flow LOC; stop if new third-party runtime dependency is needed
Verification commands: ruff check src tests scripts && pytest -q tests/test_synthesize_sketch.py tests/test_packaging_hygiene.py
```

```text
Track / Wave: PR-M2-D (Wave 3 — depends on PR-M2-B + PR-M2-C)
Repository & branch: why250/cktir-flow, feat/sketch-m2d-live-benchmark-and-triptych, base origin/main@<post_m2b_m2c_sha>
Plan path & approved SHA: docs/plans/sketch-m2-live-llm-and-cli-plan.md, <approved_sha>
Allowed write-set: scripts/eval_sketch_live_benchmark.py, tests/test_sketch_live_benchmark.py
Forbidden shared files: all src/cktir_flow/**, scripts/eval_sketch_touchstones.py
+LOC quota & stop conditions: 0 src/cktir_flow LOC; stop if fixture mode fails audit_svg_connectivity or CLI --geom re-render exceeds 20 ms
Verification commands: ruff check src tests scripts && pytest -q tests/test_sketch_live_benchmark.py tests/test_packaging_hygiene.py && python scripts/eval_sketch_live_benchmark.py --mode fixture --out-dir /tmp/sketch_m2_bench
```
