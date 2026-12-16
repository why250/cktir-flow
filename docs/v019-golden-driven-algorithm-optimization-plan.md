# `cktir-flow v0.19` Plan: Golden-Driven Layout/Routing Optimization, Offline Auto-Tuning & Multi-Candidate Selection

**Status**: Proposed (`v0.19.0` -> `v0.19.3`)  
**Baseline**: `why250/cktir-flow` `main@fbb7d29` (`v0.18.3`) | `why250/cktir-golden-schematics` `main@bda9585` (`165` verified CC0-1.0 circuits)  
**Scope**: Upgrade the automated golden calibration loop from *measurement & regression alerting* into *closed-loop algorithm optimization*—combining targeted placement/routing fixes (L1), offline stdlib hyperparameter auto-tuning on the 70% calibration split (L2), and deterministic compile-time multi-candidate selection driven by the golden-calibrated scorer (L4).

---

## 1. Code-Grounded Baseline (`v0.18.3` @ `fbb7d29`)

All figures below were measured directly on `main@fbb7d29` with `PYTHONPATH=src:../cktir/src` against `../cktir-golden-schematics/manifest.json` (`main@bda9585`):

| Dimension | Measured Value (`v0.18.3`) |
| :--- | :--- |
| **Source footprint (`src/cktir_flow/`)** | `58` Python files, **`13,911` raw lines** (`0` files `> 560` lines; max `layer_c/router.py` at `548` lines, `layer_b/p6_closure.py` at `540`, `layer_c/ortho_router.py` at `511`) |
| **Lint & Unit Tests** | `ruff check src tests scripts`: **0 errors**; `pytest`: **`142 passed, 2 skipped`** (39/39 internal Tier 1/2/3 hard-gate pass) |
| **Golden Corpus Compile Rate** | **`164 / 165` (`99.4%`)** (`115/116` calibration, `49/49` held-out; 1 SPICE `sin=` stimulus skip) |
| **Held-Out (`n = 49`) Ranking** | Pairwise Accuracy **`91.8%`** (`0.9184`), Inversion Rate **`16.3%`** (`8/49`), Mean Gap (`G - F`) **`+20.31`** |
| **Calibration (`n = 115`) Ranking** | Pairwise Accuracy **`90.4%`** (BT-fitted) / **`86.1%`** (default weights), Inversion Rate **`22.6%`** / **`26.1%`**, Mean Gap **`+15.06`** / **`+13.52`** |

### Measured Geometric Gaps (`feat(F) - feat(G)` on `v0.18.3`)

Now that `v0.18.3` eliminated SVG transform / nested-`<g>` measurement noise, the remaining Held-Out (`n = 49`) and Calibration (`n = 115`) deltas reflect genuine layout/routing gaps:

| Feature | Held-Out `G` Median | Held-Out `F` Median | Held-Out Mean Delta | Cal Mean Delta | Primary Code Evidence (`file:symbol`) |
| :--- | ---: | ---: | ---: | ---: | :--- |
| `wire_len_per_net` | `183.08 px` | **`614.96 px`** (`3.36x`) | **`+476.74 px`** | `+376.15 px` | `layer_c/grid_placer.py:GridSlotPlacementSolver`, `layer_c/corridor_expand.py:compact_wide_grid_placement` (no post-wrap pin-facing `flip_x` or intra-band adjacent swap; worst Held-Out: `849btky2jj +1500.9`, `9snpnsxfw5 +1482.3`, `xbgk9x4qcy +1164.0`) |
| `wire_bends_per_net` | `0.73` | **`2.55`** (`3.49x`) | **`+1.71`** | `+1.38` | `layer_c/ortho_router.py:_route_net_orthogonal` & `_pick_clear_trunk_y` (3-segment trunk routing used even when a clean 0-bend or 1-bend L-shot exists) |
| `wire_crossings_per_net` | `0.09` | **`1.09`** (`12.1x`) | **`+1.03`** | `+0.78` | `layer_c/ortho_router.py:_route_net_orthogonal`, `layer_c/grid_cost.py:place_shunts_banks_and_remaining` (fixed heuristic weights; no offline tuning or multi-candidate routing selection) |
| `local_stub_ratio` | `0.00` | `0.00` (tail spikes) | **`+0.25`** | `+0.37` | `layer_b/p6_svg_emit.py:select_crossing_stub_candidates` & `config.py:FlowConfig.signal_stub_span_threshold` (`520.0` heuristic promotes some low-fanout short nets to floating stubs) |
| `area_utilization` | `0.25` | `0.11` | **`-0.11`** | `-0.10` | `layer_c/corridor_expand.py:compact_wide_grid_placement` (single static wrap/pitch choice; no multi-candidate layout selection) |
| Loop Ledger & Dashboard Bugs | — | — | `bt_weights: {}` & `top_k=1` | — | `scripts/publish_calibration_loop.py:170` reads nonexistent `"bt_fitted_weights"` instead of `"weights"`; line `148` couples `top_k=max(1, render_top_k)` so `--render-top-k 0` truncates `dashboard.md` to 1 row |

---

## 2. Execution Matrix

| PR | Release | Title | Depends On | Parallelizable | Est. `+LOC` | Risk | CI Impact |
| :--- | :--- | :--- | :--- | :--- | ---: | :--- | :--- |
| **PR-1** | `v0.19.0` | Calibration Ledger Fidelity, Top-K Decoupling & Wire-Gap Attribution | None | Yes (with PR-2) | `+65` | Low | `+0.2s` |
| **PR-2** | `v0.19.1` | Pin-Facing Orientation (`flip_x`) & Intra-Band Adjacent-Swap Refinement (L1) | None | Yes (with PR-1) | `+220` | Medium | `+1.5s` |
| **PR-3** | `v0.19.2` | Direct-Shot 0/1-Bend Routing Polish & Low-Fanout Stub Restraint (L1) | PR-2 | No | `+210` | Medium | `+1.5s` |
| **PR-4** | `v0.19.3` | Offline Golden Hyperparameter Auto-Tuner (L2) & Multi-Candidate Selection (L4) | PR-1, PR-2, PR-3 | No | `+340` | Medium | `+3.0s` |

**Steady-State LOC Budget Check**: Current `src/cktir_flow/` is `13,911` lines (`0` files `> 560`). Because `layer_c/ortho_router.py` (`511` lines), `layer_b/p6_closure.py` (`540` lines), and `layer_c/router.py` (`548` lines) are near the `560`-line guardrail, PR-2, PR-3, and PR-4 isolate all new logic into dedicated modules (`layer_c/pin_orientation.py`, `layer_c/route_polish.py`, `layer_b/candidate_select.py`) so **zero** files exceed `560` lines (projected total `~14,550` lines across `61` files).

---

## 3. Detailed PR Specifications & Contracts

### PR-1 (`v0.19.0`): Calibration Ledger Fidelity, Top-K Decoupling & Wire-Gap Attribution

**Goal**: Fix the two live defects discovered in `v0.18.3` `publish_calibration_loop.py` and surface per-feature worst offenders directly in the dashboard so every weekly sync highlights exact algorithm targets.

- **Exact Changes**:
  1. `scripts/publish_calibration_loop.py:170`: Change `cal_json.get("bt_fitted_weights", {})` to `cal_json.get("weights", {})` so `metrics_history.jsonl` records the actual 10-feature Bradley-Terry weight vector on every run.
  2. `scripts/publish_calibration_loop.py:148`: Decouple report table depth from PNG rendering by passing `top_k=max(5, render_top_k)` (keeping `render_png=(render_top_k > 0)` unchanged).
  3. `scripts/publish_calibration_loop.py:_render_dashboard`: Add a compact **"Top Held-Out Wire-Length Offenders"** section (top 5 circuits ranked by `feature_deltas["wire_len_per_net"]` with `wire_bends_per_net` and `wire_crossings_per_net` deltas) derived from `heldout_json["entries"]`.
- **Interface Contract**:
  - `metrics_history.jsonl` schema unchanged; `bt_weights` becomes non-empty `dict[str, float]` matching `DEFAULT_CALIBRATION_WEIGHTS.keys()`.
  - CLI flags for `scripts/publish_calibration_loop.py` remain 100% backward-compatible.
- **Verification & DoD**:
  - Running `publish_calibration_loop.py --render-top-k 0` emits non-empty `bt_weights` (10 keys) in `metrics_history.jsonl` and 5 rows in `Top Held-Out Inversion Cases`.

---

### PR-2 (`v0.19.1`): Pin-Facing Orientation (`flip_x`) & Intra-Band Adjacent-Swap Refinement (L1 Placement)

**Goal**: Cut excessive wire length (`F_med = 615 px` vs `G_med = 183 px`) and detours caused by non-motif devices facing away from their connected nets and suboptimal left-to-right ordering inside multi-band rows.

- **New Module**: `src/cktir_flow/layer_c/pin_orientation.py` (`<= 240` lines)
  ```python
  def optimize_device_orientations(
      module: Module,
      placed_devs: dict[str, SymbolRender],
      placed_insts: dict[str, SymbolRender],
      *,
      locked_refs: frozenset[str] = frozenset(),
      min_hpwl_gain: float = 20.0,
      grid_unit: int = 20,
  ) -> dict[str, SymbolRender]: ...

  def refine_band_x_order(
      module: Module,
      placed_devs: dict[str, SymbolRender],
      placed_insts: dict[str, SymbolRender],
      *,
      locked_refs: frozenset[str] = frozenset(),
      max_passes: int = 3,
      grid_unit: int = 20,
  ) -> dict[str, SymbolRender]: ...
  ```
- **Algorithm Rules**:
  1. `locked_refs` protects all motif-paired devices (differential pairs, current mirrors, cascode stacks, dummy dock devices) so canonical analog symmetry is never disturbed.
  2. For each unlocked 3/4-pin active device (MOS/BJT) whose `G`/`B` pin faces opposite the centroid X of its connected non-rail nets, re-render with toggled `flip_x`, check `_has_symbol_overlap`, and accept iff total connected-net HPWL strictly decreases by `>= min_hpwl_gain`.
  3. After `compact_wide_grid_placement` in `layer_b/p4_placement.py`, group unlocked devices sharing the same horizontal band (`|cy_a - cy_b| <= grid_unit`) and run deterministic adjacent-swap passes (`<= max_passes`) accepting swaps that strictly reduce combined HPWL + inter-column net-span overlap with zero bbox overlap.
- **Config Contract (`src/cktir_flow/config.py`)**:
  - Add `optimize_pin_orientation: bool = True` to `FlowConfig` (opt-out supported).
- **Risk & Mitigation**:
  - *Risk*: Flipping a device invalidates cached `box_internal_svg` or causes a pin-to-symbol collision.  
  - *Mitigation*: Re-instantiate via `build_device_symbol(..., flip_x=new_flip)`, clear `snap.box_internal_svg` when any device moves/flips, and guard every move with `_has_symbol_overlap` + SVS hard gate.

---

### PR-3 (`v0.19.2`): Direct-Shot 0/1-Bend Routing Polish & Low-Fanout Stub Restraint (L1 Routing)

**Goal**: Drive `wire_bends_per_net` (`2.55 -> <= 1.85`) and `wire_crossings_per_net` (`1.09 -> <= 0.85`) toward Golden medians while curbing unnecessary floating signal stubs (`local_stub_ratio` delta `+0.25 -> <= +0.16`).

- **New Module**: `src/cktir_flow/layer_c/route_polish.py` (`<= 220` lines; keeps `ortho_router.py` at `<= 530` lines)
  ```python
  def try_direct_or_l_route(
      pins: Sequence[tuple[float, float]],
      obstacles: Sequence[tuple[float, float, float, float]],
      prior_hv: tuple[list[tuple[float, float, float]], list[tuple[float, float, float]]],
      other_pins: set[tuple[int, int]],
      *,
      crossing_penalty: float = 12.0,
  ) -> list[tuple[float, float, float, float]] | None: ...

  def should_promote_signal_stub(
      net_name: str,
      pin_coords: Sequence[tuple[float, float]],
      span_x: float,
      crossings: int,
      *,
      span_threshold: float,
  ) -> bool: ...
  ```
- **Algorithm Rules**:
  1. In `layer_c/ortho_router.py:_route_net_orthogonal`, before allocating a 3-segment horizontal trunk for 2-pin nets (and 3-pin nets where two pins share X or Y), invoke `try_direct_or_l_route`:
     - Prefer 0-bend collinear straight segment if obstacle-free and pin-safe;
     - Otherwise evaluate both 1-bend L-elbows (`(x1,y1)->(x2,y1)->(x2,y2)` and `(x1,y1)->(x1,y2)->(x2,y2)`), selecting the obstacle-free elbow with strictly fewer crossings (and accepting when crossings `<= 1` or strictly lower than trunk cost).
  2. In `layer_b/p6_svg_emit.py:select_crossing_stub_candidates`, call `should_promote_signal_stub`: require `len(pin_coords) >= 3 or span_x >= span_threshold` (unless `_is_bias_or_control_net(net_name)` with `crossings >= 2`), preventing short 2-pin signal nets from being broken into floating stub pills.
- **Risk & Mitigation**:
  - *Risk*: Direct L-segments could graze an unrelated pin or produce T-junction shorts.  
  - *Mitigation*: Reuse `_segment_hits_any_obstacle`, `_segment_hits_other_pin`, and `_segment_conflicts_prior_wires` verbatim; validate `0` SVS opens/shorts across all 39 internal benchmarks and 164 golden circuits.

---

### PR-4 (`v0.19.3`): Offline Golden Hyperparameter Auto-Tuner (L2) & Multi-Candidate Layout Selection (L4)

**Goal**: Close the loop so the golden corpus both tunes `FlowConfig` defaults offline and directly powers compile-time layout selection.

- **Part A — Offline Auto-Tuner (`scripts/tune_layout_hyperparams.py`, `<= 220` lines, pure stdlib)**:
  - Runs deterministic coordinate descent over bounded `FlowConfig` search grids strictly on the **70% `calibration` split (`n = 115`)**:
    - `crossing_penalty_weight in (8.0, 12.0, 16.0, 22.0)`
    - `signal_stub_span_threshold in (420.0, 520.0, 640.0, 760.0)`
    - `local_rail_span_threshold in (360.0, 420.0, 520.0)`
  - Objective (minimized on `calibration`): `mean_wire_len_delta / 100.0 + 1.5 * mean_bends_delta + 2.5 * mean_crossings_delta + 10.0 * max(0.0, inversion_rate - 0.20)`.
  - Hard acceptance gate: Candidate parameter tuple is accepted **only** if all 39 internal benchmarks pass hard gates (`min >= 85.0` on Core 23) **and** Held-Out (`n = 49`) improves without increasing Held-Out inversion rate (`<= 20.0%`). Emits `tuned_config.json` (never auto-commits).
- **Part B — Deterministic Multi-Candidate Layout Selection (`src/cktir_flow/layer_b/candidate_select.py`, `<= 190` lines)**:
  ```python
  @dataclass(frozen=True)
  class CandidateResult:
      label: str
      config: FlowConfig
      snapshot: PassSnapshot
      compiled: CompiledSchematic
      combined_score: float

  def build_candidate_configs(base: FlowConfig, k: int) -> list[tuple[str, FlowConfig]]: ...

  def select_best_candidate(
      candidates: Sequence[CandidateResult],
  ) -> CandidateResult: ...
  ```
  - **Config & CLI Contract**:
    - `FlowConfig.candidate_search_k: int = 1` (`1` = default single-pass compile with **zero** runtime overhead; `1 <= k <= 4`, validated in `FlowConfig.__post_init__`).
    - CLI (`cktir_flow/cli.py`): add `--candidates N` (default `1`, range `1..4`).
  - **Deterministic Candidate Roster (`k <= 4`)**:
    1. `"base"`: `base` config as-is.
    2. `"low_crossing"`: `replace(base, crossing_penalty_weight=base.crossing_penalty_weight * 1.5)`.
    3. `"compact_stubs"`: `replace(base, signal_stub_span_threshold=max(360.0, base.signal_stub_span_threshold * 1.25))`.
    4. `"no_flip"` (or `"alt_rail"`): `replace(base, optimize_pin_orientation=not base.optimize_pin_orientation)`.
  - **Selection Function**: Reject any candidate failing `compiled.ok` (hard gate); among passing candidates, maximize `0.5 * compiled.score + 0.5 * score_feature_vector(extract_layout_features(compiled.svg))` with deterministic tie-break by candidate index (`0, 1, 2, 3`).
- **Tests (`tests/test_v019_golden_driven_optimization.py`)**:
  - Ledger `bt_weights` non-empty & `top_k >= 5` decoupling tests;
  - `optimize_device_orientations` & `refine_band_x_order` determinism + zero-overlap + locked-motif invariance tests;
  - `try_direct_or_l_route` 0/1-bend preference & pin-clearance tests;
  - `candidate_search_k=1` byte-for-byte identity vs `candidate_search_k=3` monotonic non-degradation and determinism tests.

---

## 4. Non-Goals & Compatibility Guardrails

- **Clean-Room Apache-2.0 Boundary**: Zero AGPL-3.0 code, zero CC BY-SA 4.0 symbol packs, and zero gallery circuit files vendored into `cktir-flow`. `cktir-golden-schematics` remains strictly external.
- **Zero New Runtime Dependencies**: Pure Python stdlib + `cktir` only; offline tuner (`scripts/tune_layout_hyperparams.py`) uses pure stdlib.
- **Default Runtime Budget**: `candidate_search_k` defaults to `1`, preserving single-pass compile latency for existing callers and CI.
- **Byte-for-Byte Determinism**: Identical SPICE inputs produce identical SVG/JSON bytes across repeated runs (no `random` without fixed seed, no wall-clock branching).
- **Hard Invariants**: `39/39` internal benchmark hard-gate pass, Core 23 `min >= 85.0`, `0` SVS opens/shorts, `0` files in `src/cktir_flow/` `> 560` raw lines.

---

## 5. Verification Commands & Acceptance Dashboard

```bash
# 1. Lint, file-size guardrail, and full unit test suite
ruff check src tests scripts
find src/cktir_flow -name "*.py" -exec wc -l {} + | awk '$1 > 560 && $2 != "total" {print; err=1} END {exit err}'
PYTHONPATH=src:../cktir/src pytest -q tests/test_v019_golden_driven_optimization.py tests/test_v018_continuous_calibration_loop.py

# 2. Full 165-circuit continuous calibration loop (local verification)
PYTHONPATH=src:../cktir/src python3 scripts/publish_calibration_loop.py \
  --manifest ../cktir-golden-schematics/manifest.json \
  --history /tmp/v019_metrics_history.jsonl \
  --out /tmp/v019_cal_out \
  --render-top-k 0

# 3. Offline hyperparameter tuner dry-run (calibration split only)
PYTHONPATH=src:../cktir/src python3 scripts/tune_layout_hyperparams.py \
  --manifest ../cktir-golden-schematics/manifest.json \
  --out /tmp/v019_tuned_config.json
```

### Before-vs-Target Quantitative Acceptance Dashboard

| Metric | `v0.18.3` Baseline | `v0.19.3` Target | Hard Gate |
| :--- | ---: | ---: | :--- |
| Held-Out (`n = 49`) `wire_len_per_net` delta | `+476.74 px` | **`<= +360.0 px`** (`-24%+`) | Must decrease |
| Held-Out (`n = 49`) `wire_bends_per_net` delta | `+1.71` | **`<= +1.30`** (`-24%+`) | Must decrease |
| Held-Out (`n = 49`) `wire_crossings_per_net` delta | `+1.03` | **`<= +0.80`** (`-22%+`) | Must decrease |
| Held-Out (`n = 49`) `local_stub_ratio` delta | `+0.25` | **`<= +0.16`** | Must decrease |
| Held-Out (`n = 49`) Pairwise Accuracy | `91.8%` | **`>= 90.0%`** (still `HEALTHY`) | `>= 88.8%` (`<= 3%` drop) |
| Held-Out (`n = 49`) Inversion Rate (`margin=8.0`) | `16.3%` | **`<= 20.0%`** (`HEALTHY`) | `<= 20.0%` |
| `metrics_history.jsonl` `bt_weights` keys | `0` (`{}`) | **`10`** | Non-empty |
| Internal 39 Benchmarks Hard-Gate Pass | `39 / 39` | **`39 / 39`** | `39 / 39` |
| Max `src/cktir_flow/*.py` file length | `548` lines | **`<= 560`** lines | `<= 600` hard cap |
