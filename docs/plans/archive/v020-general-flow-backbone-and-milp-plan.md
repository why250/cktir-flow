# `cktir-flow v0.20` Architecture Plan: General Flow Backbone, V1/V2/V3 Vertical Slot Refinement & Multi-Objective MILP Upgrade

**Status**: Proposed (`v0.20.0` -> `v0.20.2`, architectural successor to open `v0.19` PR `#51`)  
**Baseline**: `why250/cktir-flow` `main@fbb7d29` (`v0.18.3`, `58` Python files under `src/cktir_flow/`, `13,911` raw lines / `12,289` non-blank LOC, max file `layer_c/router.py` at `548` raw lines, `0` files `> 560`)  
**Companion Corpus**: `why250/cktir-golden-schematics` (`165` CC0-1.0 circuits: `116` calibration / `49` held-out)  
**Scope & Coordination Note**: Open PR `#51` (`docs/v019-golden-driven-algorithm-optimization-plan.md`, `v0.19.0–v0.19.3`) targets post-wrap `flip_x`, intra-band swap, 0/1-bend direct routing, and offline config tuning while leaving the core general-circuit placer (`GridSlotPlacementSolver` + `grid_cost.py`), discrete vertical actions (`lbfgs_refine.py`), and locked-MOSFET MILP (`milp_align.py`) unchanged. This `v0.20` milestone upgrades that underlying **placement + discrete slot + MILP backbone** cleanly without conflicting with PR `#51`.

---

## 1. Code-Audited Structural Root Causes (`main@fbb7d29`)

While internal Core 23 circuits hit known analog templates (`diff_pair`, `current_mirror`, `cascode`, `resistor_ladder`), real-world CC0 circuits fall through to the general placer path—where four structural disconnects explain the large Golden Held-Out deltas (`wire_len_per_net` `+476.74 px`, `wire_bends_per_net` `+1.71`, `wire_crossings_per_net` `+1.03`):

| ID | Root Cause | Exact Code Evidence (`file:symbol`) | Architectural Consequence |
|---|---|---|---|
| **A1** | **`col_map` & `quotient_boxes` dropped at general placement boundary** | `src/cktir_flow/layer_b/p4_placement.py:run_p4_placement` computes `col_map` (`_compute_dag_longest_path_columns`, `L98`) and receives `s3` (`QuotientBox` from `layer_b/p3_boxing.py`), yet calls `GridSlotPlacementSolver.solve(module, list(snap.motifs), list(snap.cktir_boxes), power_rails, ground_rails)` (`L246–L252`) without passing `col_map` or `quotient_boxes`. | Topological X-ordering and RC series bundling computed in P1/P3 are ignored whenever circuits do not hit a special-case branch (`L106–L240`). |
| **A2** | **Dictionary-order 3-row dump for general circuits** | `src/cktir_flow/layer_c/grid_cost.py:place_shunts_banks_and_remaining` (`L300–L336`) iterates `remaining` in raw `module.devices` insertion/dict order and assigns `row_ys = (170.0, 305.0, 440.0)` with monotonic `row_next_x[row_idx] += col_step`. | Strongly coupled non-motif neighbors end up scattered across distant columns, inflating wire length, bends, and crossings (`wire_len_per_net` `614.96 px` vs. `183.08 px` Golden median). |
| **A3** | **Missing V1/V2 vertical discrete degrees of freedom** | `src/cktir_flow/layer_c/lbfgs_refine.py:refine_slots_zero_regression` (`L136–L187`) computes an unused `compute_lbfgs_continuous_prior` (`L156`) and only searches **V3** (`_flip_passive_symbol_pins`, `L127–L133`, 180° `P<->N` swap). | Cannot shift floating passive/RC-series branches vertically to peer pin rows (**V1**) or swap vertically stacked series passives in the same column (**V2**) to untangle vertical X-crossings. |
| **A4** | **All-MOSFET Y lock + jog-only MILP (`< 40px`)** | `src/cktir_flow/layer_c/milp_align.py:solve_vertical_jog_milp` (`L78–L109`) excludes every `nmos`/`pmos` unconditionally (`kind not in ("nmos", "pmos")`) and only models `1.0 <= |y1 - y2| < 40.0` pairs (`shift` `±2` grid steps), leaving `FlowConfig.w_tee` / `w_rail` / `w_center` unused in the objective. | Active devices outside shared gate-bias buses stay misaligned across stages, T-junction stems remain off-center, and longer cross-column vertical step jogs (`>= 40px`) cannot be straightened by MILP. |

---

## 2. Execution Matrix (3 Sequenced PRs)

| PR | Target Version | Fixes | Depends On | Parallelizable With | Est. `src/` LOC Impact | Max File Line Check | Risk | CI Impact |
|---|---|---|---|---|---:|---:|---|---|
| **B1** | `v0.20.0` | A1, A2 | None *(rebases cleanly after PR `#51`)* | None | `+240` (`general_flow.py`), `-60` (`grid_cost.py`) | `<= 550` (`0 > 560`) | Medium | `+2s` |
| **B2** | `v0.20.1` | A3 | B1 | None | `+180` (`slot_actions.py`), `-30` (`lbfgs_refine.py`) | `<= 550` (`0 > 560`) | Medium | `+2s` |
| **B3** | `v0.20.2` | A4 | B1, B2 | None | `+140` (`milp_align.py`, `corridor_expand.py`) | `<= 550` (`0 > 560`) | Medium | `+2s` |

**LOC Headroom Check**: Baseline is `13,911` raw lines across `58` files (`max = 548` in `layer_c/router.py`). By isolating new general-flow and V1/V2/V3 operators into `src/cktir_flow/layer_c/general_flow.py` (`<= 320` lines) and `src/cktir_flow/layer_c/slot_actions.py` (`<= 280` lines), zero existing modules approach the `560`-line guardrail (`600` hard cap in `tests/test_packaging_hygiene.py`).

---

## 3. Sequenced PR Specifications & Exact `file:symbol` Boundaries

### B1 (`v0.20.0`): Topology-Driven General Flow Backbone (Replacing Dictionary-Order Row Dump)

**Goal**: Replace the raw insertion-order fallback in `place_shunts_banks_and_remaining` with a deterministic **Quotient-Box + `col_map` + DC-Conduction Column** backbone so arbitrary non-template circuits follow left-to-right signal flow and top-to-bottom DC potential order.

- **Target Files & Symbols**:
  - New: `src/cktir_flow/layer_c/general_flow.py` (`<= 320` raw lines)
  - Modified:
    - `src/cktir_flow/layer_b/p4_placement.py:run_p4_placement` (`L243–L252`)
    - `src/cktir_flow/layer_c/grid_placer.py:GridSlotPlacementSolver.solve` (`L26–L35`, `L403–L415`)
    - `src/cktir_flow/layer_c/grid_cost.py:place_shunts_banks_and_remaining` (`L221–L351`)
    - `src/cktir_flow/layer_c/dc_stratify.py:PlacementSolver`, `_compute_dc_potential_rows`
    - `src/cktir_flow/config.py:FlowConfig`
- **Explicit Interface Contracts**:
  ```python
  # src/cktir_flow/layer_c/general_flow.py
  @dataclass(frozen=True)
  class FlowColumnSlot:
      col_rank: int
      row_tier: int          # 0 = pull-up/VDD, 1 = signal/mid, 2 = sink/VSS
      refs: tuple[str, ...]  # co-axial DC chain or QuotientBox members
      anchor_net: str = ""

  def build_general_flow_columns(
      module: Module,
      placed_refs: set[str],
      col_map: Mapping[str, int],
      quotient_boxes: Sequence[QuotientBox],
      dc_rows: Mapping[str, int],
      power_rails: set[str],
      ground_rails: set[str],
  ) -> list[FlowColumnSlot]: ...

  def place_general_flow_backbone(
      module: Module,
      res: PlacementResult,
      placed_refs: set[str],
      used_bboxes: list[tuple[float, float, float, float]],
      *,
      col_map: Mapping[str, int],
      quotient_boxes: Sequence[QuotientBox],
      dc_rows: Mapping[str, int],
      power_rails: set[str],
      ground_rails: set[str],
      next_free_x: float,
      commit_dev: CommitDevFn,
  ) -> float: ...
  ```
  - Extend `GridSlotPlacementSolver.solve(..., col_map: Mapping[str, int] | None = None, quotient_boxes: Sequence[QuotientBox] = ())` with backward-compatible defaults (`None` / `()`).
  - Add `FlowConfig.enable_general_flow_backbone: bool = True` (opt-out toggle for clean A/B comparison).
- **Concrete Implementation Steps**:
  1. Pass `col_map` and `s3.quotient_boxes` from `p4_placement.py:run_p4_placement` into `GridSlotPlacementSolver.solve`.
  2. In `general_flow.py:build_general_flow_columns`:
     - Group unplaced devices that belong to a `QuotientBox` (e.g., series RC compensation pairs) into atomic column/row pairs;
     - Trace vertical DC conduction chains along `D<->S` / `C<->E` / `A<->K` terminals (`other_conducting_net`, `device_touches_conducting`) sharing the same `(col_rank, conduction_axis)` so stacked pull-up/pull-down devices align coaxially instead of drifting horizontally;
     - Order slots deterministically by `(col_map[ref], connected_placed_x_barycenter, dc_rows[ref], ref)` rather than raw dict order, placing 2-terminal bias/coupling passives vertically or horizontally based on whether terminals connect across columns vs. within a column.
  3. Delegate `grid_cost.py:place_shunts_banks_and_remaining` step `P3/P4-8` to `place_general_flow_backbone` when `col_map` is provided, retaining the legacy `dc_rows` fallback only when `enable_general_flow_backbone=False`.
- **Non-Goals & Compatibility Guardrails**:
  - Do NOT alter placements for `folded_array`, `bit_slice_matrix`, `single_dut_tb`, `hierarchical_top`, `connectivity_hierarchical`, `cmos_digital`, or locked analog motif stages (`diff_pair` + `current_mirror` + `tail_source` + `cross_coupled_pair` in `grid_placer.py:L93–L366`).
  - Zero third-party dependencies in `general_flow.py`; 100% deterministic across dict key permutations (`canonicalize_module`).

---

### B2 (`v0.20.1`): Constrained 2D Discrete Slot Refinement (`V1`, `V2`, `V3`) + Post-Route Flip Guard

**Goal**: Upgrade `refine_slots_zero_regression` from V3-only passive pin swaps into a full **V1 (vertical row shift) + V2 (same-column series swap) + V3 (180° polarity flip)** discrete optimizer with exact HPWL + crossing proxy zero-regression gating.

- **Target Files & Symbols**:
  - New: `src/cktir_flow/layer_c/slot_actions.py` (`<= 280` raw lines)
  - Modified:
    - `src/cktir_flow/layer_c/lbfgs_refine.py:refine_slots_zero_regression`, `_compute_total_hpwl`
    - `src/cktir_flow/layer_b/p4_placement.py:run_p4_placement` (pass `locked_refs` for motif/array members)
    - `src/cktir_flow/layer_b/p6_closure.py:run_p6_closure` & `src/cktir_flow/layer_c/ortho_router.py` (optional post-route 1-pass `flip_x` hook on unlocked hook-wire pins when `bends + crossings` strictly drops)
- **Explicit Interface Contracts**:
  ```python
  # src/cktir_flow/layer_c/slot_actions.py
  @dataclass(frozen=True)
  class DiscreteActionStats:
      v1_row_shifts: int = 0
      v2_series_swaps: int = 0
      v3_polarity_flips: int = 0
      post_route_flips: int = 0

  def apply_v1_floating_row_shifts(
      module: Module,
      placed_devs: dict[str, SymbolRender],
      placed_insts: dict[str, SymbolRender],
      all_rails: set[str],
      *,
      locked_refs: frozenset[str],
      grid_unit: int = 20,
      row_step: float = 135.0,
  ) -> tuple[dict[str, SymbolRender], int]: ...

  def apply_v2_column_series_swaps(
      module: Module,
      placed_devs: dict[str, SymbolRender],
      placed_insts: dict[str, SymbolRender],
      all_rails: set[str],
      *,
      locked_refs: frozenset[str],
      col_tol: float = 20.0,
  ) -> tuple[dict[str, SymbolRender], int]: ...
  ```
- **Concrete Implementation Steps**:
  1. **V1 (Floating Branch Vertical Tier Shift)**: Identify unlocked 2-terminal passive devices not directly tied to `all_rails` (`top_bot == (None, None)`) whose connected non-rail neighbor pins sit `>= 0.5 * row_step` higher or lower; evaluate `dy in {-row_step, +row_step}` (snapped to `grid_unit`), reject on `_bboxes_overlap`, and accept iff weighted `HPWL + 40.0 * est_crossings` strictly decreases.
  2. **V2 (Same-Column Series Pair Swap)**: Identify pairs of vertically stacked 2-terminal passives sharing the same X column (`|cx_a - cx_b| <= col_tol`) connected via a degree-2 internal net (and not hard-pinned to rails); test swapping `(cy_a <-> cy_b)` plus matching V3 pin orientation, accepting iff `HPWL + 40.0 * est_crossings` strictly decreases with zero overlap.
  3. **V3 (180° Polarity Flip)**: Keep existing `_flip_passive_symbol_pins` and extend `_compute_total_hpwl` scoring with lightweight vertical-crossing-pair penalty so V3 flips resolve vertical hook-wire crossings even when bounding-box HPWL ties.
  4. **Zero-Regression Guard**: Wire `apply_v1_floating_row_shifts` -> `apply_v2_column_series_swaps` -> V3 into `lbfgs_refine.py:refine_slots_zero_regression`, passing motif/box `locked_refs` from `p4_placement.py` so analog differential pairs and mirrors stay strictly untouched.
- **Risk & Mitigation**:
  - *Risk*: Swapping or shifting a `QuotientBox` or internal-SVG device invalidates pre-drawn `box_internal_svg`.  
  - *Mitigation*: Include `box_routed_pairs` device refs in `locked_refs` (or invalidate `box_internal_svg` cleanly using the `compacted` flag pattern already proven in `p4_placement.py:L278–L279`).

---

### B3 (`v0.20.2`): Multi-Objective HiGHS MILP Upgrade (Selective MOSFET Unlocking, Multi-Grid Span & Tee-Centering)

**Goal**: Upgrade `milp_align.py:solve_vertical_jog_milp` from `< 40px` passive-only step elimination into a true hierarchical MILP aligner (`W_jog >> W_tee >> W_rail >> W_center >> W_stay`) with selective unlocking of non-bias-bus MOSFETs and safe bbox separation constraints.

- **Target Files & Symbols**:
  - Modified:
    - `src/cktir_flow/layer_c/milp_align.py:solve_vertical_jog_milp`, `MilpAlignResult`
    - `src/cktir_flow/config.py:FlowConfig` (`milp_max_step_k: int = 4`, `milp_unlock_isolated_mosfets: bool = True`)
- **Explicit Interface Contracts**:
  - Preserve `solve_vertical_jog_milp(module, placed_devs, all_rails, *, solver_mode="flow", config=None, bias_locked_refs: frozenset[str] = frozenset()) -> MilpAlignResult` backward compatibility.
  - Extend `MilpAlignResult` with backward-compatible defaulted fields: `tees_centered: int = 0`, `unlocked_mosfets: int = 0`.
- **Concrete Implementation Steps**:
  1. **Selective MOSFET Locking**: Instead of locking *all* `nmos`/`pmos` (`milp_align.py:L78–L80`), lock only:
     - Devices in `bias_locked_refs` (motif pairs: `diff_pair`, `current_mirror`, `cascode`, `cross_coupled_pair`), and
     - Active devices sharing a multi-fanout common gate net (`len(gate_fanout) >= 2` and `gate_net not in all_rails`), protecting horizontal common-gate bias buses.
     - Allow isolated non-motif active devices (e.g., single switches, buffers, pass transistors) to shift vertically along with passives.
  2. **Expand Vertical Shift Window & Multi-Tier Objective**:
     - Expand integer grid shift `k_r` from `[-2, 2]` (`±40px`) to `[-cfg.milp_max_step_k, +cfg.milp_max_step_k]` (`±80px` at `grid_unit=20`), bounded by `mip_max_nodes = cfg.milp_node_limit` (`800`, strictly deterministic single-thread `random_seed=0`).
     - Wire `FlowConfig.w_jog` (`1000.0`), `w_tee` (`100.0`, penalizing vertical offset between a 3+ pin net's stem pin and median trunk Y), and `w_stay` (`1.0`).
     - Encode explicit same-column pairwise vertical separation rows (`|y_a' - y_b'| >= min_sep_y`) for fixed-X column neighbors inside Highs, plus the final zero-overlap acceptance check (`_bboxes_overlap`).
- **Risk & Mitigation**:
  - *Risk*: Increasing search range `k in [-4, 4]` and unlocking isolated MOSFETs could cause `mip_max_nodes=800` to exit suboptimal or introduce row swaps.  
  - *Mitigation*: Enforce relative vertical order preservation constraints (`y_top' + min_sep <= y_bot'`) for every same-column neighbor pair before `h.run()`, and keep the zero-overlap + HPWL/jog monotonic verification check (`MilpAlignResult`) before committing `updated`.

---

## 4. Non-Goals & Compatibility Guardrails

- **No Conflict with `v0.19` PR `#51`**: Do not modify `docs/v019-golden-driven-algorithm-optimization-plan.md` or duplicate `pin_orientation.py` / `route_polish.py` / `candidate_select.py`. `B1–B3` compose cleanly upstream of `PR #51`'s post-wrap orientation & routing polish.
- **Pure Clean-Room Apache-2.0**: Zero internal/proprietary code, zero AGPL-3.0 code, zero gallery circuits vendored into `cktir-flow`.
- **Core 23 & Internal 39 Benchmark Lock**: `39/39` internal Tier 1/2/3 hard-gate pass and Core 23 `min >= 85.0` remain strict merge blockers on every PR (`B1`, `B2`, `B3`).
- **Determinism & Size Guardrails**: Byte-for-byte deterministic output, `0` files `> 560` raw lines (`600` hard ceiling in `tests/test_packaging_hygiene.py`), `ruff check src tests scripts` clean.

---

## 5. Verification Commands & Golden Quantitative Acceptance Dashboard

```bash
# 1. Code hygiene, file-size ceiling, and unit/regression suites
ruff check src tests scripts
PYTHONPATH="src;../cktir/src" pytest -q tests/test_packaging_hygiene.py tests/test_v018_continuous_calibration_loop.py

# 2. Full 165-circuit continuous Golden calibration check (requires local sibling cktir-golden-schematics)
PYTHONPATH="src:../cktir/src" python3 scripts/publish_calibration_loop.py \
  --manifest ../cktir-golden-schematics/manifest.json \
  --history /tmp/v020_metrics_history.jsonl \
  --out /tmp/v020_cal_out \
  --render-top-k 5
```

| Metric | `v0.18.3` Measured Baseline (`fbb7d29`) | `v0.19.3` Target (PR `#51`) | `v0.20.2` Target (`B1–B3`) | Hard Gate |
| :--- | ---: | ---: | ---: | :--- |
| Held-Out (`n = 49`) `wire_len_per_net` delta (`F - G`) | `+476.74 px` | `<= +360.0 px` | **`<= +220.0 px`** (`-54%` vs `v0.18.3`) | Strict drop vs `v0.19` |
| Held-Out (`n = 49`) `wire_bends_per_net` delta | `+1.71` | `<= +1.30` | **`<= +0.90`** (`-47%` vs `v0.18.3`) | Strict drop vs `v0.19` |
| Held-Out (`n = 49`) `wire_crossings_per_net` delta | `+1.03` | `<= +0.80` | **`<= +0.55`** (`-47%` vs `v0.18.3`) | Strict drop vs `v0.19` |
| Held-Out (`n = 49`) `area_utilization` delta | `-0.11` | `>= -0.09` | **`>= -0.06`** (`F_med >= 0.18`) | Non-degrading |
| Held-Out (`n = 49`) Inversion Rate (`margin=8.0`) | `16.3%` | `<= 20.0%` | **`<= 14.0%`** | `<= 16.3%` |
| Internal 39 Benchmarks Hard-Gate Pass | `39 / 39` | `39 / 39` | **`39 / 39` (`Core 23 min >= 85.0`)** | `39 / 39` |
| Max `src/cktir_flow/*.py` raw lines | `548` lines | `<= 560` lines | **`<= 560` lines (`0 > 560`)** | `<= 600` (`test_packaging_hygiene.py`) |
