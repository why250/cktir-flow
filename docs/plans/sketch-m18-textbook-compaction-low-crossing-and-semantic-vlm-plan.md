# Milestone M18 Plan — Textbook Compaction, Crossing-Aware Routing, Seeded Synthesis & Semantic VLM Actions

- **Date:** `2026-12-27`
- **Status:** `Plan Gate (Docs-Only, Parallel Wave-DAG)`
- **Milestone:** `M18` (Phase-2 Visual Parity Wave following `M13`–`M17` / `v0.30.0`)
- **Workflow revision:** `why250/cktir@b9e21fa4c7d9e244e6d9aa87018e0f26fa531a5e` (`docs/development-workflow.md` & `docs/improvement-plan-template.md` §1.1 Parallel-First Wave-DAG; released floor `v6.0.0@071eb0d81aa0b09317db7b3db35f7254ba161707`, `API_VERSION = 2`)
- **Base repo revision:** `why250/cktir-flow@afff17ab18f635128b61008b4ebf77b221bbf573` (`v0.30.0`, post-PR `#230`)
- **Coordinated EDA revision:** `why250/cktir-eda@5be14e96b305fc1f0b762462c8054ce86e386c6b` (post-PR `#39`, pinned in `ci.yml`)
- **Baseline core footprint:** `43` files, `9,542 / 10,000` raw LOC (`458` LOC headroom; `sketch/` is `20` files / `4,639` LOC / `48.6%`, max `guard.py = 487 / 500`; `layer_d/` is `9` files / `2,297` LOC / `24.1%` with `0` imports inside `src/cktir_flow/`; root is `8` files / `1,502` LOC, max `cli.py = 505 / 560`; runtime deps = `["cktir>=6.0.0"]` only).
- **License & clean-room boundary:** Strictly `Apache-2.0`. Zero code or artwork copied from `AGPL-3.0-only` references (`analog-canvas`), zero vendored SPICE netlists, and zero vendored CC0-1.0 golden circuits.
- **Empirical M17 baseline (`docs/reports/m17_live_helium_summary.json`, `gemini-4-helium MEDIUM` on `analog12plus` — 9 real 12–53 device circuits):**
  - `post_repair_pass_rate`: `88.9%` (`8/9`; `LC_VCO` left `1` violation after `4` attempts)
  - `first_pass_rate (pass@1)`: `11.1%` (`1/9`; `70.6s–171.3s` per circuit)
  - `tier1_routed_ratio`: `1.0` (`100%`), `0` label-label overlaps, `0` silent VLM exceptions
  - `median_area_utilization`: `0.1021` (`BANDGAP_REF = 0.0566`, `LC_VCO = 0.0666`, `sar_seq_stage = 0.0868`)
  - `max_aspect_ratio`: `5.321` (`LC_VCO = 5.321`, `sar_bit_slice = 4.317`, `sar_seq_stage = 4.218`, `ahuja_ota_24dev = 3.514`)
  - `total_crossings`: `131` across `9` circuits (`sar_seq_stage = 60`, `BANDGAP_REF = 21`, `ahuja_ota_24dev = 13`, `sar_bit_slice = 13`, `CHARGE_PUMP = 8`, `LC_VCO = 8`, `06_fully_diff_ota_cmfb = 6`, `sar_clk_gen = 6`, `08_bandgap_ref = 2`)
  - `vlm_acceptance_rate`: `27.3%` (`3 / 11` VLM rounds accepted; `CHARGE_PUMP`, `BANDGAP_REF`, and `LC_VCO` ran `0` VLM rounds).

---

## 1. Gap Audit (`G1`–`G5`)

| ID | Target `file:symbol` | Verified Post-M17 Gap | M18 Target |
|---|---|---|---|
| **G1** | `src/cktir_flow/layer_d/golden_calibration.py` (`304` LOC); `semantic_audit.py` (`506` LOC); `visual_audit.py` (`40` LOC); `defects.py` (`111` LOC); `layer_d/__init__.py`; `scripts/_common/golden_calibration_runner.py` (new); callers in `scripts/{build_pages_showcase,calibrate_scorer,golden_diff_critic,tune_layout_hyperparams,visual_diff_check}.py` | `src/cktir_flow/` has only `458` LOC headroom under `10,000`, while `layer_d/` occupies `2,297` LOC (`24.1%`) with `0` imports inside `src/cktir_flow/`. Several calibration/rendering functions have zero test callers and belong in `scripts/_common/`. | Relocate script-only calibration and rendering helpers (`extract_corpus_priors`, `fit_bradley_terry_weights`, `write_calibration_reports`, `render_visual_diff_png`, `evaluate_calibration_pairs`) to `scripts/_common/golden_calibration_runner.py`; compact `layer_d/semantic_audit.py` (`506 -> <= 260` LOC preserving `SemanticReadabilityReport` and `audit_semantic_readability`); prune strictly zero-caller helpers (`audit_svg_text_overlaps`, `estimate_text_bbox`, `extract_svg_device_bboxes`) while preserving `100%` of test-referenced exports. Reclaim **`>= 650` raw LOC** (`src/cktir_flow/` down to `<= 8,892` LOC -> `>= 1,108` LOC headroom). |
| **G2** | `src/cktir_flow/sketch/compact.py` (new, `<= 280` LOC); `src/cktir_flow/sketch/mcp_server.py` (Tool #10 `compact_sketch`, Wave 2A); `src/cktir_flow/sketch/agent_loop.py` (Wave 2A); `src/cktir_flow/sketch/__init__.py` (Wave 2A) | Zero post-placement compaction. LLMs leave huge whitespace gaps to avoid collisions (`median_area_utilization = 0.1021`, `max_aspect_ratio = 5.321`, `BANDGAP_REF = 0.0566`). | Implement pure-Python `10*Z^2`-locked 1D/2D whitespace compactor `compact_sketch_spec(module, spec, *, min_col_gap=30, min_row_gap=30, max_aspect_ratio=2.8)` preserving `MirrorSpec` symmetry axes (`x_left + x_right == 2 * axis_x`), `BranchSpec` coaxial vertical alignment, and `RailSpec` framing, with congestion-adaptive gaps (`min_gap + 10 * min(4, n_cross // 2)`), piecewise-monotonic `via` remapping, `auto_net` re-compilation, and strict monotonic SVS + zero-violation + non-increasing-crossing rollback. Expose as MCP Tool #10 (`compact_sketch`) and auto-invoke post-SVS in Wave 2A. |
| **G3** | `src/cktir_flow/sketch/compiler.py:_compile_route`, `compile_sketch`; `src/cktir_flow/sketch/net_router.py:_try_l_route`, `_select_best_trunk`, `route_auto_net`, `reroute_high_crossing_auto_nets` (new); `src/cktir_flow/sketch/corridor.py:route_bounded_corridor` | `compiler.py` routes `auto_net` in arbitrary JSON order; `_try_l_route` accepts 1-bend L-routes with `>= 1` crossing without probing crossing-free corridor/Z-detours; zero Rip-Up-and-Reroute (R&R) pass -> `131` crossings on `analog12plus` (`sar_seq_stage = 60`, `BANDGAP_REF = 21`). | Compile explicit-geometry routes first (preserving locked fixtures), then sort `auto_net` routes by `(len(taps), hpwl_bbox(taps), net_name)` ascending; when `_try_l_route` incurs `>= 1` crossing, probe bounded corridor (`crossing_penalty=200`, `max_expanded_nodes=4_000`) and keep minimum `(crossings, bends, manhattan_len)`; run up to `2` deterministic R&R passes over top `K <= 6` crossing `auto_net` nets (`crossing_penalty=240`, `< 15 ms` budget), committing each single-net swap strictly iff total crossings strictly drops with `0` violations. Keep `net_router.py <= 380 / 500`, `compiler.py <= 420 / 500`, `corridor.py <= 300 / 500`. |
| **G4** | `src/cktir_flow/sketch/priors.py:build_seed_sketch_prior`; `src/cktir_flow/sketch/semantic_ops.py` (new, `<= 240` LOC); `src/cktir_flow/sketch/mcp_server.py` (Tool #11 `apply_semantic_action`, Wave 2A); `src/cktir_flow/sketch/agent_loop.py:run_agentic_sketch_synthesis` (Wave 2A); `docs/sketch-synthesis-prompt.md` (Wave 2A) | Turn 0 provides zero placement coordinates (`pass@1 = 11.1%`, `LC_VCO` failed); VLM receives no compactness/crossing metrics and must emit fragile raw coordinate `patch` JSON (`27.3%` acceptance); `CHARGE_PUMP`/`BANDGAP_REF` ran `0` VLM rounds with no `vlm_skipped_reason` logged. | (a) Provide optional compact `seed_skeleton` (`use_seed_skeleton=True` for `>= 8` elements, toggleable for A/B ablation) synthesized deterministically via `auto_sketch` on Turn 0 so the LLM refines a legal motif-aligned topology instead of guessing blind coordinates; (b) expose 6 deterministic semantic VLM actions (`compact_layout`, `swap_columns`, `align_row`, `align_column`, `flip_device`, `shift_group`; `compact_layout` accepts an injectable `compact_fn` callback so Wave 1D stays decoupled from Wave 1B `compact.py`) alongside backward-compatible `patch`/`label_overrides` that preserve pin connectivity and re-route `auto_net`; (c) enrich VLM prompt payload with `area_utilization`, `aspect_ratio`, `total_crossings`, and `top_crossing_nets`; (d) tighten monotonic VLM acceptance gate to require strict improvement on `(crossings, warnings, label_collisions, area_utilization)` with `0` violations / `0` SVS regressions; (e) execute VLM on every passing circuit when `max_vlm_rounds > 0` and log explicit `vlm_skipped_reason` otherwise. |
| **G5** | `scripts/eval_sketch_live_benchmark.py`; `docs/reports/m18_live_parity_summary.json` (new); `docs/ROADMAP.md`; `CHANGELOG.md` | No quantitative M17-vs-M18 delta table or clean-room Razavi textbook parity benchmark alongside `analog12plus`. | Add `--suite razavi_parity` (`8` clean-room Razavi circuits: 5T OTA, Folded-Cascode OTA, Fully-Diff OTA + CMFB, StrongARM Comparator, Bandgap Reference, LC VCO, Charge Pump, Common-Source Active-Load Amp — zero AGPL code or assets copied), `--no-seed-skeleton` ablation flag, M17-vs-M18 delta report, and `vlm_skipped_reason` telemetry. Execute frontier LLM/VLM pass (`gemini-4-helium MEDIUM` apples-to-apples vs M17), commit sanitized `docs/reports/m18_live_parity_summary.json`, and deliver paired PNG visual sign-off (M17 vs M18 vs clean-room `analog-canvas` visual reference). |

---

## 2. Exact Contracts & Algorithmic Invariants

### 2.1 Compactor Contract (`src/cktir_flow/sketch/compact.py` + MCP Tool #10)

```python
@dataclass(frozen=True)
class CompactResult:
    spec: SketchSpec
    lock: SketchGeometryLock
    before_util: float
    after_util: float
    before_aspect: float
    after_aspect: float
    before_crossings: int
    after_crossings: int
    committed: bool
    reason: str
```

- **MCP Tool #10 — `compact_sketch`**
  - Input: `{"session_id": str, "min_col_gap": 30, "min_row_gap": 30, "max_aspect_ratio": 2.8}`
  - Output: `{"ok": bool, "committed": bool, "reason": str, "before": {...}, "after": {...}, "violations": [...]}`
- **Congestion-adaptive spacing:** Between adjacent occupied column bands (or row bands) with `n_cross` foreign orthogonal wire segments crossing the cut line, minimum clear gap is `min_gap + 10 * min(4, n_cross // 2)` on `10*Z^2`.
- **Piecewise-monotonic `via` remapping:** Explicit `ortho` via coordinates follow the exact cumulative shift table applied to their flanking band boundaries so manual detours stay aligned with shifted devices.
- **Monotonic rollback gate:** Commit only when `violations == ()`, `audit_svg_connectivity(...).passed == True`, `after_crossings <= before_crossings`, and either `after_util > before_util` or `after_aspect < before_aspect` (never degrading label overlap counts).

### 2.2 Crossing-Aware Router & Bounded R&R (`net_router.py`, `compiler.py`, `corridor.py`)

- **Deterministic route ordering:** Compile all explicit-geometry routes (`ortho`, `diode`, `trunk`, etc.) first to guarantee `0` drift on pre-locked fixtures; then compile `auto_net` routes sorted ascending by `(len(taps), hpwl_bbox(taps), net_name)`.
- **Corridor detour probe:** Parameterize `route_bounded_corridor(..., crossing_penalty: int = 120)`. Inside `route_auto_net`, when `_try_l_route` yields `>= 1` crossing, probe `route_bounded_corridor(..., crossing_penalty=200, max_expanded_nodes=4_000)` and select minimum `(crossings, bends, manhattan_len)`.
- **Bounded Rip-Up-and-Reroute (`reroute_high_crossing_auto_nets`):** Run at most `2` passes over the top `K <= 6` crossing `auto_net` nets with `crossing_penalty=240` under a `< 15 ms` per-circuit wall-clock budget. Each single-net swap is committed strictly iff total wire crossings strictly decrease and `0` violations are introduced.

### 2.3 Seeded Turn-0 Skeleton & Semantic VLM Actions (`priors.py`, `semantic_ops.py`, `agent_loop.py`)

- **Turn-0 `seed_skeleton` (`priors.py:build_seed_sketch_prior`):**
  - Enabled when `use_seed_skeleton=True` and `len(devices) + len(instances) >= 8` (opt-out via `--no-seed-skeleton` for ablation).
  - Deterministically builds a compact, motif-aligned `SketchSpec` skeleton via `auto_sketch`, stripping raw geometry locks and presenting editable placement/mirror/branch/rail/auto_net entries so the LLM refines topology instead of guessing coordinates blind.
- **MCP Tool #11 — `apply_semantic_action` (6 deterministic actions):**
  - `{"action": "compact_layout", "min_col_gap": 30, "min_row_gap": 30, "max_aspect_ratio": 2.8}`
  - `{"action": "swap_columns", "ref_a": str, "ref_b": str}` (swaps X columns while preserving symmetry partners)
  - `{"action": "align_row", "refs": [str, ...], "anchor": "median|top|bottom|<ref>"}`
  - `{"action": "align_column", "refs": [str, ...], "anchor": "median|left|right|<ref>"}`
  - `{"action": "flip_device", "ref": str, "axis": "h|v"}`
  - `{"action": "shift_group", "refs": [str, ...], "dx": int, "dy": int}` (`dx % 10 == 0`, `dy % 10 == 0`)
  - Every action enforces `10*Z^2` snapping, updates partner constraints, re-routes affected `auto_net` trunks, and rolls back atomically on any guard or SVS failure.
- **Updated VLM Response JSON Schema:**
  ```json
  {
    "done": false,
    "rationale": "Short structural diagnosis citing metrics",
    "actions": [{"action": "swap_columns", "ref_a": "M3", "ref_b": "M4"}],
    "patch": {},
    "label_overrides": {}
  }
  ```
- **Enriched VLM Context Payload:** Adds `area_utilization`, `aspect_ratio`, `total_crossings`, `top_crossing_nets`, and `compact_summary` alongside PNG image, `labels`, `aesthetic_warnings`, `clear_lanes`, and `elements`.
- **Telemetry & Skip Transparency:** Always record `vlm_skipped_reason` (`"disabled"`, `"initial_violations"`, `"svg_audit_failed"`, `"done_by_vlm"`, or `""`) when `vlm_rounds == 0`, ensuring zero unexplained skips.

### 2.4 Non-Negotiable Invariants

1. **$10\mathbb{Z}^2$ integrality:** Every device coordinate, via, wire segment, and shift (`dx`, `dy`) stays strictly on `10*Z^2`.
2. **Analog symmetry preservation:** `MirrorSpec` axes satisfy `x_left + x_right == 2 * axis_x`; `BranchSpec` coaxial vertical alignment is never broken by compaction or semantic moves.
3. **Strict monotonic SVS rollback:** Zero SVS regressions, zero new hard guard violations, and zero silent VLM exceptions accepted in any round.
4. **Anti-patch & clean-room discipline:** Zero circuit-ID, filename, or device-count special cases; every heuristic improvement must demonstrate support across `>= 3` distinct calibration circuits; zero `AGPL-3.0-only` code or symbol bytes copied.
5. **Blind-set isolation:** Zero held-out circuit IDs, individual results, or images from `why250/cktir-golden-schematics` (`heldout=49`) may appear in docs, PRs, or reports.

---

## 3. Quantitative M17-vs-M18 Acceptance Matrix

| Metric | M17 Measured Baseline (`m17_live_helium_summary.json`) | M18 Hard Target (DoD) |
|---|---|---|
| `first_pass_rate` (`pass@1`) on `analog12plus` (`9` circuits) | `11.1%` (`1/9`) | **`>= 60%` (`>= 6/9`)** |
| `post_repair_pass_rate` on `analog12plus` (`9` circuits) | `88.9%` (`8/9`; `LC_VCO` failed) | **`100%` (`9/9`)** |
| `tier1_routed_ratio` | `1.00` (`100%`) | **`1.00` (no regression)** |
| `median_area_utilization` (`analog12plus`) | `0.1021` (`BANDGAP_REF = 0.0566`) | **`>= 0.28`** (`>= 2.7x`; `BANDGAP_REF >= 0.18`) |
| `max_aspect_ratio` (`analog12plus`) | `5.321` | **`<= 2.8`** |
| `total_crossings` (`analog12plus` 9 circuits) | `131` (`sar_seq_stage = 60`) | **`<= 52`** (`>= 60%` drop; `sar_seq_stage <= 20`) |
| `vlm_acceptance_rate` (passing circuits, `max_vlm_rounds=2`) | `27.3%` (`3/11`; `2` passing skipped) | **`>= 70%`** (`100%` of passing circuits enter VLM) |
| `label_label_overlaps` / `vlm_errors` | `0` / `0` | **`0` / `0`** |
| Offline locked asset regression guard | `12/12` touchstones, `8/8` core8, `8/8` SG13G2, `12/12` SerDes pass | **`0` violations, `0` warnings, `0` visual regressions** |

---

## 4. Parallel Wave-DAG Execution Matrix & Merge-Order Gate

Structured per [`why250/cktir/docs/improvement-plan-template.md`](https://github.com/why250/cktir/blob/main/docs/improvement-plan-template.md) §1.1 (Parallel-First Wave-DAG): **Wave 0** freezes contracts and write-sets -> **Wave 1 (`1A`–`1E`)** fans out **5 strictly disjoint concurrent PRs** -> **Wave 2A** exclusively joins high-contention hubs -> **Wave 2B** runs live frontier LLM/VLM sign-off and closes M18.

| Wave | PR | Branch | Fixes | Depends On | Parallel With | Allowed Write-Set (Disjoint Within Wave) | `+LOC` Quota (`src/`) | Standalone Total | Risk |
|---|---|---|---|---|---|---|---:|---:|---|
| **Wave 0** | **PR-0 (`#231`)** | `docs/sketch-m18-plan` | Contract freeze | `origin/main` (`v0.30.0`) | None (unlocks Wave 1) | `docs/plans/sketch-m18-*.md`, `docs/ROADMAP.md` | `0` | `9,542` | Low |
| **Wave 1A** | **PR-1A** | `refactor/m18-layer-d-slimming` | `G1` | PR-0 | `1B`, `1C`, `1D`, `1E` | `src/cktir_flow/layer_d/**`, `scripts/_common/golden_calibration_runner.py`, `scripts/{build_pages_showcase,calibrate_scorer,golden_diff_critic,tune_layout_hyperparams,visual_diff_check}.py` | **`<= -650`** (target `-700`) | `<= 8,892` | Medium |
| **Wave 1B** | **PR-1B** | `feat/m18-sketch-compactor` | `G2` | PR-0 | `1A`, `1C`, `1D`, `1E` | `src/cktir_flow/sketch/compact.py` (new), `tests/test_sketch_m18_compact.py` (new) | **`<= +280`** | `<= 9,822` | Medium |
| **Wave 1C** | **PR-1C** | `feat/m18-crossing-aware-router` | `G3` | PR-0 | `1A`, `1B`, `1D`, `1E` | `src/cktir_flow/sketch/{compiler,corridor,net_router}.py`, `tests/test_sketch_m18_router.py` (new) | **`<= +140`** | `<= 9,682` | Medium |
| **Wave 1D** | **PR-1D** | `feat/m18-seed-and-semantic-ops` | `G4A` | PR-0 | `1A`, `1B`, `1C`, `1E` | `src/cktir_flow/sketch/priors.py`, `src/cktir_flow/sketch/semantic_ops.py` (new), `tests/test_sketch_m18_semantic_ops.py` (new) | **`<= +280`** | `<= 9,822` | Low–Med |
| **Wave 1E** | **PR-1E** | `feat/m18-razavi-parity-harness` | `G5A` | PR-0 | `1A`, `1B`, `1C`, `1D` | `scripts/_common/razavi_parity_cases.py` (new), `scripts/eval_sketch_live_benchmark.py`, `tests/test_sketch_m18_parity_suite.py` (new) | **`0`** | `9,542` | Low |
| **Wave 2A** | **PR-2A** | `feat/m18-agent-mcp-join` | `G4B` (Join) | `1A`, `1B`, `1C`, `1D` | None | `src/cktir_flow/sketch/__init__.py`, `src/cktir_flow/sketch/mcp_server.py`, `src/cktir_flow/sketch/agent_loop.py`, `docs/sketch-synthesis-prompt.md`, `tests/test_sketch_m18_agent_integration.py` (new) | **`<= +120`** | `<= 9,712` | Medium |
| **Wave 2B** | **PR-2B** | `feat/m18-live-signoff-closure` | `G5B` (Sign-Off) | `2A`, `1E` | None | `docs/reports/m18_live_parity_summary.json` (new), `docs/plans/archive/*`, `docs/ROADMAP.md`, `CHANGELOG.md` | **`0`** | `<= 9,712` | Low |

### 4.1 Merge-Order LOC Gate & Shared-Hub Isolation

- **Concurrent CI safety:** Against `main` (`9,542 / 10,000`), every Wave 1 PR passes standalone (`max = 9,822 <= 10,000`).
- **Batched merge order:** **PR-1A (`layer_d/` `-650` LOC) MUST merge FIRST**, lowering `main` to `<= 8,892 / 10,000`. Once PR-1A is merged, `PR-1B`, `PR-1C`, `PR-1D`, and `PR-1E` may merge in **any order** with zero file conflicts and peak `<= 9,592 / 10,000`.
- **Forbidden shared files during Wave 1:** `src/cktir_flow/sketch/__init__.py`, `mcp_server.py`, `agent_loop.py`, `docs/sketch-synthesis-prompt.md`, `docs/ROADMAP.md`, and `CHANGELOG.md` are strictly locked until Wave 2A/2B.
- **Wave 1D decoupling:** `semantic_ops.py:apply_semantic_action` accepts an optional `compact_fn: Callable[[Module, SketchSpec, ...], CompactResult] | None = None` callback for `action="compact_layout"`, so PR-1D never imports or touches `compact.py` in Wave 1; Wave 2A wires `compact_sketch_spec` cleanly as the default.

### 4.2 Track PR Specifications

- **PR-1A (`Wave 1A`, `G1`):** Relocate script-only helpers from `layer_d/golden_calibration.py` (`extract_corpus_priors`, `fit_bradley_terry_weights`, `write_calibration_reports`, `render_visual_diff_png`, `evaluate_calibration_pairs`) to `scripts/_common/golden_calibration_runner.py`, update imports in the 5 caller scripts, compact `layer_d/semantic_audit.py` (`506 -> <= 260` LOC), and prune strictly zero-caller helpers while keeping `100%` of test-referenced exports in `layer_d/__init__.py`. Verify: `ruff check src tests scripts` + `pytest -n 2 -q -rs`.
- **PR-1B (`Wave 1B`, `G2`):** Implement `CompactResult` and `compact_sketch_spec` in `src/cktir_flow/sketch/compact.py` (`<= 280` LOC) with `MirrorSpec` axis locking, `BranchSpec` alignment, congestion-adaptive gaps, piecewise-monotonic `via` remapping, and atomic SVS/violation/crossing rollback. Verify: `ruff check src tests scripts` + `pytest -q -rs tests/test_sketch_m18_compact.py`.
- **PR-1C (`Wave 1C`, `G3`):** Update `compiler.py` (`<= 420` LOC) to compile explicit routes first then sorted `auto_net` routes by `(len(taps), hpwl_bbox(taps), net_name)`; parameterize `crossing_penalty` in `corridor.py` (`<= 300` LOC); add corridor detour probe and bounded R&R (`reroute_high_crossing_auto_nets`, `max_passes=2`, `K<=6`, `< 15 ms`) in `net_router.py` (`<= 380` LOC). Verify: `ruff check src tests scripts` + `pytest -q -rs tests/test_sketch_m18_router.py tests/test_sketch_m15_net_router.py`.
- **PR-1D (`Wave 1D`, `G4A`):** Add `build_seed_sketch_prior` to `priors.py` (enabled for `>= 8` elements, opt-out toggleable) and create `semantic_ops.py` (`<= 240` LOC) implementing the 6 semantic actions (`compact_layout` via injectable `compact_fn`, `swap_columns`, `align_row`, `align_column`, `flip_device`, `shift_group`) with `10*Z^2` snapping and atomic rollback. Verify: `ruff check src tests scripts` + `pytest -q -rs tests/test_sketch_m18_semantic_ops.py`.
- **PR-1E (`Wave 1E`, `G5A`):** Add `scripts/_common/razavi_parity_cases.py` (`8` clean-room Razavi circuits: 5T OTA, Folded-Cascode OTA, Fully-Diff OTA + CMFB, StrongARM Comparator, Bandgap Reference, LC VCO, Charge Pump, Common-Source Active-Load Amp) and extend `scripts/eval_sketch_live_benchmark.py` with `--suite razavi_parity`, `--no-seed-skeleton`, M17-vs-M18 delta output, and `vlm_skipped_reason` telemetry. Verify: `ruff check src tests scripts` + `pytest -q -rs tests/test_sketch_m18_parity_suite.py tests/test_sketch_live_benchmark.py`.
- **PR-2A (`Wave 2A`, `G4B` Join):** Export `compact_sketch_spec`, `CompactResult`, `reroute_high_crossing_auto_nets`, `build_seed_sketch_prior`, and `apply_semantic_action` from `sketch/__init__.py`; wire MCP Tool #10 (`compact_sketch`) and Tool #11 (`apply_semantic_action`) in `mcp_server.py` (`<= 430` LOC); upgrade `agent_loop.py` (`<= 280` LOC) with Turn-0 `seed_skeleton`, post-SVS auto-compact, enriched VLM metrics, semantic action dispatch with default `compact_fn=compact_sketch_spec`, strict multi-metric rollback, and `vlm_skipped_reason`; update `docs/sketch-synthesis-prompt.md`. Verify: `ruff check src tests scripts` + `pytest -n 2 -q -rs`.
- **PR-2B (`Wave 2B`, `G5B` Sign-Off):** Execute frontier LLM/VLM pass on `analog12plus` (`9`) + `razavi_parity` (`8`) + `--no-seed-skeleton` ablation (env-var API key only); commit sanitized `docs/reports/m18_live_parity_summary.json`; attach paired PNG visual sign-off (M17 vs M18 vs clean-room `analog-canvas` visual reference); archive M18 plan to `docs/plans/archive/`; update `docs/ROADMAP.md` & `CHANGELOG.md`.

---

## 5. Aggregate LOC, Dependency & Architecture Budget

| Stage | Delta (`src/cktir_flow/`) | Projected Total / `10,000` | Headroom |
|---|---:|---:|---:|
| Post-M17 / `v0.30.0` baseline | `0` | `9,542` | `458` |
| Wave 1A (`PR-1A`, **merges first**) | `<= -650` (target `-700`) | `<= 8,892` (`~8,842`) | `>= 1,108` |
| Wave 1B (`PR-1B`: `compact.py`) | `<= +280` | `<= 9,172` (`~9,122`) | `>= 828` |
| Wave 1C (`PR-1C`: router + R&R) | `<= +140` | `<= 9,312` (`~9,262`) | `>= 688` |
| Wave 1D (`PR-1D`: `priors.py` + `semantic_ops.py`) | `<= +280` | `<= 9,592` (`~9,542`) | `>= 408` |
| Wave 1E (`PR-1E`: scripts/tests only) | `0` | `<= 9,592` (`~9,542`) | `>= 408` |
| Wave 2A (`PR-2A`: shared hubs join) | `<= +120` | `<= 9,712` (`~9,662`) | `>= 288` (`~338`) |
| Wave 2B (`PR-2B`: reports/docs closure) | `0` | `<= 9,712` (`~9,662`) | `>= 288` (`~338`) |

- **Per-file LOC caps:** Every `src/cktir_flow/sketch/*.py <= 500` raw LOC (`guard.py` untouched at `487 / 500`, `compact.py <= 280`, `semantic_ops.py <= 240`, `net_router.py <= 380`, `compiler.py <= 420`, `corridor.py <= 300`, `agent_loop.py <= 280`, `mcp_server.py <= 430`); every `src/cktir_flow/**/*.py <= 560` soft / `600` hard (`cli.py <= 560`).
- **Safety buffer:** Every Wave 1 PR respects an independent `+LOC` cap so combined post-join steady state retains `>= 288` LOC headroom (`~338` at `-700` target) under `10,000`.
- **Runtime dependencies:** Strictly `dependencies = ["cktir>=6.0.0"]` only (zero `numpy`, zero `highspy`, zero external SDKs).

---

## 6. Risks, Pitfalls & Rollback

| Risk / Pitfall | Mitigation |
|---|---|
| **Compactor over-tightening** causing crowded labels or blocked routes | Congestion-adaptive `gap_x` / `gap_y` + atomic rollback on any SVS, continuity, crossing, or label-collision regression. |
| **R&R oscillation or latency spikes** on `50+` device circuits | Hard cap `max_passes = 2`, `K <= 6`, `max_expanded_nodes = 4_000`, `< 15 ms` wall-clock budget, and strictly-decreasing single-net commit rule. |
| **Seed skeleton over-anchoring** LLM into rigid grids | Prompt frames `seed_skeleton` as an editable starting topology; `--no-seed-skeleton` provides clean A/B ablation evidence. |
| **`layer_d/` refactor regressions** in scripts or tests | Preserve `100%` of test-imported exports in `layer_d/__init__.py`; verify full `pytest -n 2 -q -rs` + script import smoke checks before merging `PR-1A` first in the Wave 1 batch. |
| **Rollback** | Clean per-PR revert; every new kernel stage (`compact_sketch_spec`, `reroute_high_crossing_auto_nets`, `build_seed_sketch_prior`, `apply_semantic_action`) is isolated behind clear module boundaries and opt-out flags. |

---

## 7. Verification Matrix (L1–L5 + Visual Sign-Off) & Definition of Done

- **L1 (lint, unit, contract & docs hygiene):**
  - `ruff check src tests scripts`
  - `pytest -n 2 -q -rs`
- **L2 (host bridge integration):**
  - `CKTIR_REQUIRE_FLOW_BRIDGES=1 pytest -q -rs ./_cktir_host/tests/test_flow_bridge_integration.py`
- **L3 (benchmarks, strict audits & live A/B):**
  - `python scripts/eval_sketch_live_benchmark.py --mode fixture --suite core8 --out-dir /tmp/m18_core8`
  - `python scripts/eval_sketch_live_benchmark.py --mode live --suite analog12plus --auto-fold --max-vlm-rounds 2 --strict-continuity --out-dir /tmp/m18_analog12plus`
  - `python scripts/eval_sketch_live_benchmark.py --mode live --suite razavi_parity --max-vlm-rounds 2 --strict-continuity --out-dir /tmp/m18_razavi_parity`
  - `python scripts/eval_sketch_serdes_sky130.py --cktir-repo <cktir> --serdes-repo <serdes> --strict --out /tmp/m18_serdes.json`
  - `python ./_cktir_host/benchmarks/external_pdk/audit_sar12_top.py --compiler flow --strict --out /tmp/sar12_top_flow`
- **L4 (blind held-out evaluation):**
  - Because M18 modifies layout compaction and routing heuristics, run aggregate-only evaluation on the frozen `why250/cktir-golden-schematics` held-out split (`heldout=49`) reporting the full 2x2 matrix (A/B/C/D) if scoring also changes; zero held-out IDs, individual results, or images in PRs or logs.
- **L5 (clean wheel install & CLI smoke):**
  - Build wheel and verify `cktir-flow --help`, `cktir-flow render`, `cktir-flow audit`, and `cktir-flow mcp` with `cktir>=6.0.0`.
- **Visual sign-off (mandatory before M18 closure):**
  - Attach paired non-blind PNG images (largest improvement, worst regression / smallest gain, and one seeded random non-blind circuit with exact metric and seed) comparing M17 baseline vs M18 output vs clean-room `analog-canvas` visual reference.

### Definition of Done

1. `layer_d/` reclaimed `>= 650` raw LOC in Wave 1A (`PR-1A`, merged first) with all tests green; final `src/cktir_flow/` stays `<= 9,712 / 10,000` raw LOC with zero new runtime dependencies.
2. `sketch/compact.py` (Tool #10), crossing-aware router + bounded R&R, Turn-0 `seed_skeleton`, and `sketch/semantic_ops.py` (Tool #11) all merged across Waves 1B–1D and joined in Wave 2A with strict monotonic SVS rollback and `100%` unit-test coverage of core invariants.
3. Live `analog12plus` (`9` circuits) hits all Section 3 hard targets (`pass@1 >= 60%`, `post_repair = 100%`, `tier1_routed_ratio = 1.00`, `median_area_utilization >= 0.28`, `max_aspect_ratio <= 2.8`, `total_crossings <= 52`, `vlm_acceptance_rate >= 70%`, `0` label overlaps, `0` silent VLM errors).
4. `razavi_parity` (`8` clean-room circuits) run completed, sanitized `docs/reports/m18_live_parity_summary.json` committed, and human visual sign-off approved.
5. Offline regression checks pass `100%` (`12/12` touchstones, `8/8` core8, `8/8` SG13G2, `12/12` SerDes); all required GitHub Actions CI jobs pass green; M18 plan archived and `ROADMAP.md` / `CHANGELOG.md` updated.

---

## 8. Per-Track Handoff Packets (Copy-Paste for Parallel Sessions)

```text
Track / Wave: PR-1A (Wave 1A — parallel with PR-1B, PR-1C, PR-1D, PR-1E; MERGES FIRST)
Repository & branch: why250/cktir-flow, refactor/m18-layer-d-slimming, base origin/main@afff17ab18f635128b61008b4ebf77b221bbf573
Plan path & PR: docs/plans/sketch-m18-textbook-compaction-low-crossing-and-semantic-vlm-plan.md (PR #231)
Allowed write-set: src/cktir_flow/layer_d/**, scripts/_common/golden_calibration_runner.py, scripts/build_pages_showcase.py, scripts/calibrate_scorer.py, scripts/golden_diff_critic.py, scripts/tune_layout_hyperparams.py, scripts/visual_diff_check.py
Forbidden shared files: src/cktir_flow/sketch/**, scripts/eval_sketch_live_benchmark.py, docs/sketch-synthesis-prompt.md, docs/ROADMAP.md, CHANGELOG.md
LOC quota & stop conditions: <= -650 net src raw LOC (target -700; resulting total <= 8,892); stop if any test-imported layer_d symbol is removed or breaks
Verification commands: ruff check src tests scripts; pytest -n 2 -q -rs
```

```text
Track / Wave: PR-1B (Wave 1B — parallel with PR-1A, PR-1C, PR-1D, PR-1E)
Repository & branch: why250/cktir-flow, feat/m18-sketch-compactor, base origin/main@afff17ab18f635128b61008b4ebf77b221bbf573
Plan path & PR: docs/plans/sketch-m18-textbook-compaction-low-crossing-and-semantic-vlm-plan.md (PR #231)
Allowed write-set: src/cktir_flow/sketch/compact.py, tests/test_sketch_m18_compact.py
Forbidden shared files: src/cktir_flow/sketch/__init__.py, mcp_server.py, agent_loop.py, compiler.py, corridor.py, net_router.py, priors.py, semantic_ops.py, src/cktir_flow/layer_d/**, docs/**
LOC quota & stop conditions: <= +280 net src raw LOC (compact.py <= 280; standalone <= 9,822); stop if MirrorSpec/BranchSpec invariants or SVS rollback regress
Verification commands: ruff check src tests scripts; pytest -q -rs tests/test_sketch_m18_compact.py
```

```text
Track / Wave: PR-1C (Wave 1C — parallel with PR-1A, PR-1B, PR-1D, PR-1E)
Repository & branch: why250/cktir-flow, feat/m18-crossing-aware-router, base origin/main@afff17ab18f635128b61008b4ebf77b221bbf573
Plan path & PR: docs/plans/sketch-m18-textbook-compaction-low-crossing-and-semantic-vlm-plan.md (PR #231)
Allowed write-set: src/cktir_flow/sketch/compiler.py, src/cktir_flow/sketch/corridor.py, src/cktir_flow/sketch/net_router.py, tests/test_sketch_m18_router.py
Forbidden shared files: src/cktir_flow/sketch/__init__.py, compact.py, priors.py, semantic_ops.py, mcp_server.py, agent_loop.py, src/cktir_flow/layer_d/**, docs/**
LOC quota & stop conditions: <= +140 net src raw LOC (net_router.py <= 380, compiler.py <= 420, corridor.py <= 300; standalone <= 9,682); stop if any locked fixture drifts or R&R exceeds 15 ms
Verification commands: ruff check src tests scripts; pytest -q -rs tests/test_sketch_m18_router.py tests/test_sketch_m15_net_router.py
```

```text
Track / Wave: PR-1D (Wave 1D — parallel with PR-1A, PR-1B, PR-1C, PR-1E)
Repository & branch: why250/cktir-flow, feat/m18-seed-and-semantic-ops, base origin/main@afff17ab18f635128b61008b4ebf77b221bbf573
Plan path & PR: docs/plans/sketch-m18-textbook-compaction-low-crossing-and-semantic-vlm-plan.md (PR #231)
Allowed write-set: src/cktir_flow/sketch/priors.py, src/cktir_flow/sketch/semantic_ops.py, tests/test_sketch_m18_semantic_ops.py
Forbidden shared files: src/cktir_flow/sketch/__init__.py, compact.py, mcp_server.py, agent_loop.py, compiler.py, corridor.py, net_router.py, src/cktir_flow/layer_d/**, docs/sketch-synthesis-prompt.md
LOC quota & stop conditions: <= +280 net src raw LOC (semantic_ops.py <= 240; standalone <= 9,822); compact_layout must use injectable compact_fn callback (no import of compact.py in Wave 1)
Verification commands: ruff check src tests scripts; pytest -q -rs tests/test_sketch_m18_semantic_ops.py
```

```text
Track / Wave: PR-1E (Wave 1E — parallel with PR-1A, PR-1B, PR-1C, PR-1D)
Repository & branch: why250/cktir-flow, feat/m18-razavi-parity-harness, base origin/main@afff17ab18f635128b61008b4ebf77b221bbf573
Plan path & PR: docs/plans/sketch-m18-textbook-compaction-low-crossing-and-semantic-vlm-plan.md (PR #231)
Allowed write-set: scripts/_common/razavi_parity_cases.py, scripts/eval_sketch_live_benchmark.py, tests/test_sketch_m18_parity_suite.py
Forbidden shared files: src/cktir_flow/**, docs/**, all other scripts/**
LOC quota & stop conditions: 0 src LOC; strictly Apache-2.0 clean-room Razavi cases (zero AGPL code/symbol bytes)
Verification commands: ruff check src tests scripts; pytest -q -rs tests/test_sketch_m18_parity_suite.py tests/test_sketch_live_benchmark.py
```

```text
Track / Wave: PR-2A (Wave 2A Join — starts after PR-1A, PR-1B, PR-1C, PR-1D merge)
Repository & branch: why250/cktir-flow, feat/m18-agent-mcp-join, base origin/main@<post_wave1_sha>
Plan path & PR: docs/plans/sketch-m18-textbook-compaction-low-crossing-and-semantic-vlm-plan.md (PR #231)
Allowed write-set: src/cktir_flow/sketch/__init__.py, src/cktir_flow/sketch/mcp_server.py, src/cktir_flow/sketch/agent_loop.py, docs/sketch-synthesis-prompt.md, tests/test_sketch_m18_agent_integration.py
Forbidden shared files: src/cktir_flow/layer_d/**, scripts/eval_sketch_live_benchmark.py, docs/ROADMAP.md, CHANGELOG.md
LOC quota & stop conditions: <= +120 net src raw LOC (mcp_server.py <= 430, agent_loop.py <= 280; steady state <= 9,712 / 10,000); stop if any VLM error is swallowed silently or SVS regresses
Verification commands: ruff check src tests scripts; pytest -n 2 -q -rs
```

```text
Track / Wave: PR-2B (Wave 2B Sign-Off & Closure — starts after PR-2A and PR-1E merge)
Repository & branch: why250/cktir-flow, feat/m18-live-signoff-closure, base origin/main@<post_wave2a_sha>
Plan path & PR: docs/plans/sketch-m18-textbook-compaction-low-crossing-and-semantic-vlm-plan.md (PR #231)
Allowed write-set: docs/reports/m18_live_parity_summary.json, docs/plans/archive/*, docs/ROADMAP.md, CHANGELOG.md
Forbidden shared files: src/cktir_flow/**, benchmarks/**
LOC quota & stop conditions: 0 src LOC; API keys read strictly from env vars (never committed/logged); zero heldout=49 IDs/images
Verification commands: python scripts/eval_sketch_live_benchmark.py --mode live --suite analog12plus --auto-fold --max-vlm-rounds 2 --strict-continuity --out-dir /tmp/m18_analog12plus; python scripts/eval_sketch_live_benchmark.py --mode live --suite razavi_parity --max-vlm-rounds 2 --strict-continuity --out-dir /tmp/m18_razavi_parity; ruff check src tests scripts; pytest -q -rs tests/test_pr5_tooling_and_docs_hygiene.py
```
