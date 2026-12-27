# Milestone M18 Plan — Textbook Compaction, Crossing-Aware Routing, Seeded Synthesis & Semantic VLM Actions

- **Date:** `2026-12-27`
- **Status:** `Plan Gate (Docs-Only)`
- **Milestone:** `M18` (Phase-2 Visual Parity Wave following `M13`–`M17` / `v0.30.0`)
- **Workflow revision:** `why250/cktir@b9e21fa4c7d9e244e6d9aa87018e0f26fa531a5e` (`docs/development-workflow.md`; released floor `v6.0.0@071eb0d81aa0b09317db7b3db35f7254ba161707`, `API_VERSION = 2`)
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
| **G2** | `src/cktir_flow/sketch/compact.py` (new, `<= 320` LOC); `src/cktir_flow/sketch/mcp_server.py` (Tool #10 `compact_sketch`); `src/cktir_flow/sketch/agent_loop.py`; `src/cktir_flow/sketch/__init__.py` | Zero post-placement compaction. LLMs leave huge whitespace gaps to avoid collisions (`median_area_utilization = 0.1021`, `max_aspect_ratio = 5.321`, `BANDGAP_REF = 0.0566`). | Implement pure-Python `10*Z^2`-locked 1D/2D whitespace compactor `compact_sketch_spec(module, spec, *, min_col_gap=30, min_row_gap=30, max_aspect_ratio=2.8)` preserving `MirrorSpec` symmetry axes (`x_left + x_right == 2 * axis_x`), `BranchSpec` coaxial vertical alignment, and `RailSpec` framing, with congestion-adaptive gaps (`min_gap + 10 * min(4, n_cross // 2)`), piecewise-monotonic `via` remapping, `auto_net` re-compilation, and strict monotonic SVS + zero-violation + non-increasing-crossing rollback. Expose as MCP Tool #10 (`compact_sketch`) and auto-invoke post-SVS before the VLM phase. |
| **G3** | `src/cktir_flow/sketch/compiler.py:_compile_route`, `compile_sketch`; `src/cktir_flow/sketch/net_router.py:_try_l_route`, `_select_best_trunk`, `route_auto_net`, `reroute_high_crossing_auto_nets` (new); `src/cktir_flow/sketch/corridor.py:route_bounded_corridor` | `compiler.py` routes `auto_net` in arbitrary JSON order; `_try_l_route` accepts 1-bend L-routes with `>= 1` crossing without probing crossing-free corridor/Z-detours; zero Rip-Up-and-Reroute (R&R) pass -> `131` crossings on `analog12plus` (`sar_seq_stage = 60`, `BANDGAP_REF = 21`). | Compile explicit-geometry routes first (preserving locked fixtures), then sort `auto_net` routes by `(len(taps), hpwl_bbox(taps), net_name)` ascending; when `_try_l_route` incurs `>= 1` crossing, probe bounded corridor (`crossing_penalty=200`, `max_expanded_nodes=4_000`) and keep minimum `(crossings, bends, manhattan_len)`; run up to `2` deterministic R&R passes over top `K <= 6` crossing `auto_net` nets (`crossing_penalty=240`, `< 15 ms` budget), committing each single-net swap strictly iff total crossings strictly drops with `0` violations. Keep `net_router.py <= 380 / 500`, `compiler.py <= 420 / 500`, `corridor.py <= 300 / 500`. |
| **G4** | `src/cktir_flow/sketch/priors.py:build_seed_sketch_prior`; `src/cktir_flow/sketch/semantic_ops.py` (new, `<= 260` LOC); `src/cktir_flow/sketch/mcp_server.py` (Tool #11 `apply_semantic_action`); `src/cktir_flow/sketch/agent_loop.py:run_agentic_sketch_synthesis`; `docs/sketch-synthesis-prompt.md` | Turn 0 provides zero placement coordinates (`pass@1 = 11.1%`, `LC_VCO` failed); VLM receives no compactness/crossing metrics and must emit fragile raw coordinate `patch` JSON (`27.3%` acceptance); `CHARGE_PUMP`/`BANDGAP_REF` ran `0` VLM rounds with no `vlm_skipped_reason` logged. | (a) Provide optional compact `seed_skeleton` (`use_seed_skeleton=True` for `>= 8` elements, toggleable for A/B ablation) synthesized deterministically via `auto_sketch` on Turn 0 so the LLM refines a legal motif-aligned topology instead of guessing blind coordinates; (b) expose 6 deterministic semantic VLM actions (`compact_layout`, `swap_columns`, `align_row`, `align_column`, `flip_device`, `shift_group`) alongside backward-compatible `patch`/`label_overrides` that preserve pin connectivity and re-route `auto_net`; (c) enrich VLM prompt payload with `area_utilization`, `aspect_ratio`, `total_crossings`, and `top_crossing_nets`; (d) tighten monotonic VLM acceptance gate to require strict improvement on `(crossings, warnings, label_collisions, area_utilization)` with `0` violations / `0` SVS regressions; (e) execute VLM on every passing circuit when `max_vlm_rounds > 0` and log explicit `vlm_skipped_reason` otherwise. |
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

## 4. Atomic Implementation Slices (`Slice 1`–`Slice 4`)

Follow `One milestone, one PR` (or cleanly stacked sequential slice PRs) with strict verification at each boundary:

1. **Slice 1 (`G1` — `layer_d/` Headroom Reclamation):**
   - Move script-only calibration and visual-diff helpers from `src/cktir_flow/layer_d/golden_calibration.py` to `scripts/_common/golden_calibration_runner.py`; update imports in the 5 caller scripts (`build_pages_showcase.py`, `calibrate_scorer.py`, `golden_diff_critic.py`, `tune_layout_hyperparams.py`, `visual_diff_check.py`).
   - Compact `src/cktir_flow/layer_d/semantic_audit.py` (`506 -> <= 260` LOC) while preserving `SemanticReadabilityReport` and `audit_semantic_readability`.
   - Remove strictly zero-caller helpers (`audit_svg_text_overlaps`, `estimate_text_bbox`, `extract_svg_device_bboxes`) while preserving every symbol referenced by `tests/`.
   - Gate: `src/cktir_flow/ <= 8,892 / 10,000` raw LOC (`>= 1,108` headroom), full `ruff` + `pytest -n 2 -q -rs` green.

2. **Slice 2 (`G2` + `G3` — Compactor & Crossing-Aware Router):**
   - Add `src/cktir_flow/sketch/compact.py` (`<= 320` LOC) and wire MCP Tool #10 (`compact_sketch`) in `mcp_server.py`.
   - Upgrade `compiler.py` deterministic route ordering, `corridor.py` parameterized `crossing_penalty`, and `net_router.py` corridor detour probe + bounded R&R (`reroute_high_crossing_auto_nets`).
   - Add `tests/test_sketch_m18_compact_and_router.py` verifying symmetry preservation, $10\mathbb{Z}^2$ integrality, `area_utilization` gain, `aspect_ratio` cap, and crossing reduction across `>= 3` distinct multi-device calibration circuits plus zero-regression replay on locked fixtures.

3. **Slice 3 (`G4` — Seeded Skeleton + Semantic VLM Actions):**
   - Add `priors.py:build_seed_sketch_prior` (`use_seed_skeleton=True` for `>= 8` elements, opt-out toggleable).
   - Add `src/cktir_flow/sketch/semantic_ops.py` (`<= 260` LOC) and wire MCP Tool #11 (`apply_semantic_action`) in `mcp_server.py`.
   - Upgrade `agent_loop.py` to emit Turn-0 `seed_skeleton`, auto-run `compact_sketch_spec` post-SVS before VLM polish, enrich VLM payload with compactness/crossing metrics, execute semantic `actions` with backward-compatible `patch`/`label_overrides` and strict multi-metric rollback, and record explicit `vlm_skipped_reason`.
   - Update `docs/sketch-synthesis-prompt.md` and add `tests/test_sketch_m18_seeded_and_semantic_vlm.py`.

4. **Slice 4 (`G5` — Clean-Room Parity Suite, Live Frontier LLM A/B Sign-Off & Closure):**
   - Add `--suite razavi_parity` (`8` clean-room Razavi circuits: 5T OTA, Folded-Cascode OTA, Fully-Diff OTA + CMFB, StrongARM Comparator, Bandgap Reference, LC VCO, Charge Pump, Common-Source Active-Load Amp) and `--no-seed-skeleton` ablation toggle to `scripts/eval_sketch_live_benchmark.py`.
   - Execute real frontier LLM/VLM pass on `analog12plus` (`9` circuits) + `razavi_parity` (`8` circuits) using maintainer-supplied env-var API key (never committed or logged); also run `--no-seed-skeleton` ablation on a subset to isolate Turn-0 seed vs compactor/R&R contributions.
   - Commit sanitized `docs/reports/m18_live_parity_summary.json`, deliver paired non-blind PNG visual sign-off (M17 vs M18 vs clean-room `analog-canvas` visual reference for largest improvement, worst regression/smallest gain, and 1 seeded random non-blind circuit with metric & seed), archive this M18 plan, and update `docs/ROADMAP.md` & `CHANGELOG.md`.

---

## 5. LOC, Dependency & Architecture Budget

| Stage | Delta (`src/cktir_flow/`) | Projected Total / `10,000` | Headroom |
|---|---:|---:|---:|
| Post-M17 / `v0.30.0` baseline | `0` | `9,542` | `458` |
| Slice 1 (`G1`: `layer_d/` reclamation) | `<= -650` (target `-700`) | `<= 8,892` (`~8,842`) | `>= 1,108` |
| Slice 2 (`G2` + `G3`: `compact.py` + router/R&R) | `<= +400` | `<= 9,292` (`~9,242`) | `>= 708` |
| Slice 3 (`G4`: `seed_skeleton` + `semantic_ops.py` + VLM) | `<= +350` | `<= 9,642` (`~9,592`) | `>= 358` |
| Slice 4 (`G5`: scripts/reports/docs only) | `0` | `<= 9,642` (`~9,592`) | `>= 358` |

- **Per-file LOC caps:** Every `src/cktir_flow/sketch/*.py <= 500` raw LOC (`guard.py` untouched at `487 / 500`, `compact.py <= 320`, `semantic_ops.py <= 260`, `net_router.py <= 380`, `compiler.py <= 420`, `corridor.py <= 300`, `agent_loop.py <= 280`, `mcp_server.py <= 430`); every `src/cktir_flow/**/*.py <= 560` soft / `600` hard (`cli.py <= 560`).
- **Runtime dependencies:** Strictly `dependencies = ["cktir>=6.0.0"]` only (zero `numpy`, zero `highspy`, zero external SDKs).

---

## 6. Risks, Pitfalls & Rollback

| Risk / Pitfall | Mitigation |
|---|---|
| **Compactor over-tightening** causing crowded labels or blocked routes | Congestion-adaptive `gap_x` / `gap_y` + atomic rollback on any SVS, continuity, crossing, or label-collision regression. |
| **R&R oscillation or latency spikes** on `50+` device circuits | Hard cap `max_passes = 2`, `K <= 6`, `max_expanded_nodes = 4_000`, `< 15 ms` wall-clock budget, and strictly-decreasing single-net commit rule. |
| **Seed skeleton over-anchoring** LLM into rigid grids | Prompt frames `seed_skeleton` as an editable starting topology; `--no-seed-skeleton` provides clean A/B ablation evidence. |
| **`layer_d/` refactor regressions** in scripts or tests | Preserve `100%` of test-imported exports in `layer_d/__init__.py`; verify full `pytest -n 2 -q -rs` + script import smoke checks before moving to Slice 2. |
| **Rollback** | Clean per-slice revert; every new kernel stage (`compact_sketch_spec`, `reroute_high_crossing_auto_nets`, `build_seed_sketch_prior`, `apply_semantic_action`) is isolated behind clear module boundaries and opt-out flags. |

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

1. `layer_d/` reclaimed `>= 650` raw LOC in Slice 1 with all tests green; final `src/cktir_flow/` stays `<= 9,642 / 10,000` raw LOC with zero new runtime dependencies.
2. `sketch/compact.py` (Tool #10), crossing-aware router + bounded R&R, Turn-0 `seed_skeleton`, and `sketch/semantic_ops.py` (Tool #11) all merged with strict monotonic SVS rollback and `100%` unit-test coverage of core invariants.
3. Live `analog12plus` (`9` circuits) hits all Section 3 hard targets (`pass@1 >= 60%`, `post_repair = 100%`, `tier1_routed_ratio = 1.00`, `median_area_utilization >= 0.28`, `max_aspect_ratio <= 2.8`, `total_crossings <= 52`, `vlm_acceptance_rate >= 70%`, `0` label overlaps, `0` silent VLM errors).
4. `razavi_parity` (`8` clean-room circuits) run completed, sanitized `docs/reports/m18_live_parity_summary.json` committed, and human visual sign-off approved.
5. Offline regression checks pass `100%` (`12/12` touchstones, `8/8` core8, `8/8` SG13G2, `12/12` SerDes); all required GitHub Actions CI jobs pass green; M18 plan archived and `ROADMAP.md` / `CHANGELOG.md` updated.
