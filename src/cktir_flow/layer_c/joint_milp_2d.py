"""Layer C: Unified 2D Joint MILP over affine-coupled DOFs (macro columns + jogs + channel spacing)."""
from __future__ import annotations

import importlib.util
from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from cktir.model import Module

from ..config import FlowConfig
from ..layer_a import snap_to_grid
from ..layer_a.primitives import SymbolRender, symbol_center
from ..layer_b.snapshot import SymmetryPair
from .affine_kinematics import (
    AffineInvariantReport,
    build_affine_kinematic_system,
)
from .slot_actions import bboxes_overlap, rerender_shifted_symbol


@dataclass(frozen=True)
class JointMilp2DResult:
    """Outcome of deterministic 2D joint MILP placement refinement."""

    placed_devs: dict[str, SymbolRender]
    solver_used: str  # "highspy_2d" | "fast_skip" | "unavailable_fallback"
    hpwl_before: float
    hpwl_after: float
    moved_devices: int
    node_limit: int
    invariants: AffineInvariantReport


def _is_highspy_available() -> bool:
    return importlib.util.find_spec("highspy") is not None


def _compute_signal_hpwl(
    module: Module,
    placed_devs: Mapping[str, SymbolRender],
    all_rails: set[str],
) -> float:
    net_xs: dict[str, list[float]] = defaultdict(list)
    net_ys: dict[str, list[float]] = defaultdict(list)
    for ref in sorted(placed_devs):
        dev = module.devices.get(ref)
        if dev is None:
            continue
        for pname, (px, py) in placed_devs[ref].pins.items():
            net = dev.pins.get(pname)
            if net and net not in all_rails:
                net_xs[net].append(px)
                net_ys[net].append(py)
    total = 0.0
    for net in net_xs:
        xs, ys = net_xs[net], net_ys[net]
        if len(xs) >= 2:
            total += (max(xs) - min(xs)) + (max(ys) - min(ys))
    return round(total, 4)


def _center_xy(sym: SymbolRender) -> tuple[float, float]:
    return symbol_center(sym)


def solve_joint_2d_milp(
    module: Module,
    placed_devs: Mapping[str, SymbolRender],
    all_rails: Collection[str],
    *,
    symmetry_pairs: Sequence[SymmetryPair] = (),
    column_map: Mapping[str, int] | None = None,
    locked_refs: Collection[str] = (),
    min_channel_gap: float = 40.0,
    max_step_x: int = 3,
    max_step_y: int = 3,
    solver_mode: str = "flow",
    config: FlowConfig | None = None,
) -> JointMilp2DResult:
    """Solve deterministic 2D joint MILP unifying macro column spacing, vertical jogs, and affine invariants.

    Decision variables are integer grid step offsets ``dk_j in [-max_step, +max_step]`` for each
    independent DOF ``q_j`` of the ``AffineKinematicSystem`` (``p(q) = A * q + b``).
    Because coordinates are parameterized through ``A``, mirror reflection symmetry and
    common-gate bias-row co-linearity are preserved algebraically inside the MILP!
    """
    cfg = config or FlowConfig()
    rails_set = set(all_rails)
    system = build_affine_kinematic_system(module, placed_devs, symmetry_pairs, rails_set)
    base_centers = {r: _center_xy(s) for r, s in placed_devs.items()}
    hpwl_before = _compute_signal_hpwl(module, placed_devs, rails_set)
    base_inv = system.verify_invariants(base_centers)

    if solver_mode == "fast" or len(placed_devs) < 2:
        return JointMilp2DResult(
            placed_devs=dict(placed_devs),
            solver_used="fast_skip",
            hpwl_before=hpwl_before,
            hpwl_after=hpwl_before,
            moved_devices=0,
            node_limit=cfg.milp_node_limit,
            invariants=base_inv,
        )

    if not _is_highspy_available():
        return JointMilp2DResult(
            placed_devs=dict(placed_devs),
            solver_used="unavailable_fallback",
            hpwl_before=hpwl_before,
            hpwl_after=hpwl_before,
            moved_devices=0,
            node_limit=cfg.milp_node_limit,
            invariants=base_inv,
        )

    import highspy  # type: ignore[import-untyped]

    if hasattr(highspy.Highs, "resetGlobalScheduler"):
        highspy.Highs.resetGlobalScheduler(True)
    h = highspy.Highs()
    h.silent()
    h.setOptionValue("parallel", "off")
    h.setOptionValue("threads", 1)
    h.setOptionValue("random_seed", 0)
    h.setOptionValue("mip_max_nodes", int(cfg.milp_node_limit))

    inf = highspy.kHighsInf
    grid_step = float(cfg.grid_unit)
    ref_to_idx = {ref: i for i, ref in enumerate(system.device_order)}

    # 1. Integer shift variables dk_j for each affine DOF j
    locked_set = set(locked_refs)
    dk_vars: list[int] = []
    for spec in system.dofs:
        is_x = spec.kind.startswith("x")
        if any(r in locked_set for r in spec.coupled_refs):
            bound_k = 0
        else:
            bound_k = max(0, int(max_step_x if is_x else max_step_y))
        lo_k = float(-bound_k)
        hi_k = float(bound_k)
        # Enforce lower bound (e.g., half_sep >= min_pair_half_sep)
        if spec.kind == "x_half_sep":
            min_dk = (spec.lower_bound - spec.initial_value) / grid_step
            lo_k = max(lo_k, float(int(min_dk) if min_dk <= 0 else int(min_dk) + 1))
        if lo_k > hi_k:
            lo_k = hi_k = 0.0

        v_dk = h.addVariable(lo_k, hi_k, 0.0)
        h.changeColIntegrality(v_dk, highspy.HighsVarType.kInteger)
        dk_vars.append(v_dk)

        # Stay-near-anchor L1 regularization
        v_abs = h.addVariable(0.0, float(bound_k), cfg.w_stay)
        h.addRow(0.0, inf, 2, [v_abs, v_dk], [1.0, -1.0])
        h.addRow(0.0, inf, 2, [v_abs, v_dk], [1.0, 1.0])

    # Helper: linear expression for device center coordinate shift (dx or dy)
    def _coord_shift_terms(ref: str, axis: int) -> tuple[list[int], list[float]]:
        row_idx = 2 * ref_to_idx[ref] + axis
        cols: list[int] = []
        vals: list[float] = []
        for j in range(system.num_dofs):
            coeff = float(system.A[row_idx, j])
            if abs(coeff) > 1e-9:
                cols.append(dk_vars[j])
                vals.append(coeff * grid_step)
        return cols, vals

    def _combine_linear(
        t1: tuple[list[int], list[float]],
        t2: tuple[list[int], list[float]],
        scale2: float = -1.0,
    ) -> tuple[list[int], list[float]]:
        acc: dict[int, float] = defaultdict(float)
        for c, v in zip(t1[0], t1[1], strict=True):
            acc[c] += v
        for c, v in zip(t2[0], t2[1], strict=True):
            acc[c] += scale2 * v
        items = [(c, v) for c, v in sorted(acc.items()) if abs(v) > 1e-9]
        return [c for c, _ in items], [v for _, v in items]

    # 2. Non-overlap & macro column ordering / channel spacing constraints
    # Preserve existing relative horizontal or vertical separation between every pair of devices
    all_refs = list(system.device_order)
    col_map = dict(column_map or {})
    for i, ra in enumerate(all_refs):
        ba = placed_devs[ra].bbox
        cxa, cya = base_centers[ra]
        for rb in all_refs[i + 1 :]:
            bb = placed_devs[rb].bbox
            cxb, cyb = base_centers[rb]

            # Check horizontal vs vertical separation
            x_overlap = min(ba[2], bb[2]) - max(ba[0], bb[0])
            y_overlap = min(ba[3], bb[3]) - max(ba[1], bb[1])

            if x_overlap > -min_channel_gap and y_overlap <= 2.0:
                # Vertically separated in same/adjacent column -> preserve vertical order + gap
                top_r, bot_r = (ra, rb) if cya <= cyb else (rb, ra)
                slack = (placed_devs[bot_r].bbox[1] - placed_devs[top_r].bbox[3]) - 24.0
                if slack >= 0.0:
                    cols, vals = _combine_linear(
                        _coord_shift_terms(top_r, 1), _coord_shift_terms(bot_r, 1), -1.0
                    )
                    if cols:
                        h.addRow(-inf, slack, len(cols), cols, vals)

            # Macro column ordering or horizontally separated in same row band
            ca, cb = col_map.get(ra), col_map.get(rb)
            enforce_horiz = (ca is not None and cb is not None and ca != cb) or (
                y_overlap > -min_channel_gap and x_overlap <= 2.0
            )
            if enforce_horiz:
                left_r, right_r = (ra, rb) if cxa <= cxb else (rb, ra)
                req_gap = max(min_channel_gap, 40.0)
                slack_x = (placed_devs[right_r].bbox[0] - placed_devs[left_r].bbox[2]) - req_gap
                if slack_x >= 0.0:
                    cols, vals = _combine_linear(
                        _coord_shift_terms(left_r, 0), _coord_shift_terms(right_r, 0), -1.0
                    )
                    if cols:
                        h.addRow(-inf, slack_x, len(cols), cols, vals)

    # 3. 2D HPWL minimization across all multi-pin non-rail signal nets
    net_pins: dict[str, list[tuple[str, float, float]]] = defaultdict(list)
    for ref in all_refs:
        dev = module.devices.get(ref)
        if dev is None:
            continue
        cx, cy = base_centers[ref]
        for pname, (px, py) in placed_devs[ref].pins.items():
            net = dev.pins.get(pname)
            if net and net not in rails_set:
                net_pins[net].append((ref, px - cx, py - cy))

    w_hpwl = 2.0 / max(grid_step, 1.0)
    for net in sorted(net_pins):
        entries = net_pins[net]
        if len(entries) < 2:
            continue
        # Bounding box variables for X and Y
        x_min = h.addVariable(-1e5, 1e5, -w_hpwl)
        x_max = h.addVariable(-1e5, 1e5, w_hpwl)
        y_min = h.addVariable(-1e5, 1e5, -w_hpwl)
        y_max = h.addVariable(-1e5, 1e5, w_hpwl)
        for ref, off_x, off_y in entries:
            bx, by = base_centers[ref]
            px0 = bx + off_x
            py0 = by + off_y
            cx_cols, cx_vals = _coord_shift_terms(ref, 0)
            cy_cols, cy_vals = _coord_shift_terms(ref, 1)
            # x_min <= px0 + dx  =>  x_min - dx <= px0
            h.addRow(-inf, px0, 1 + len(cx_cols), [x_min, *cx_cols], [1.0, *(-v for v in cx_vals)])
            # x_max >= px0 + dx  =>  x_max - dx >= px0
            h.addRow(px0, inf, 1 + len(cx_cols), [x_max, *cx_cols], [1.0, *(-v for v in cx_vals)])
            # y_min <= py0 + dy
            h.addRow(-inf, py0, 1 + len(cy_cols), [y_min, *cy_cols], [1.0, *(-v for v in cy_vals)])
            # y_max >= py0 + dy
            h.addRow(py0, inf, 1 + len(cy_cols), [y_max, *cy_cols], [1.0, *(-v for v in cy_vals)])

    # 4. Solve deterministically and verify zero overlaps + affine invariants before commit
    h.run()
    sol = h.getSolution().col_value
    if not sol:
        return JointMilp2DResult(
            placed_devs=dict(placed_devs),
            solver_used="highspy_2d",
            hpwl_before=hpwl_before,
            hpwl_after=hpwl_before,
            moved_devices=0,
            node_limit=cfg.milp_node_limit,
            invariants=base_inv,
        )

    q_new = system.q0.copy()
    for j, v_dk in enumerate(dk_vars):
        dk = int(round(sol[v_dk]))
        q_new[j] = snap_to_grid(system.q0[j] + dk * grid_step, cfg.grid_unit)

    new_centers = system.evaluate(q_new)
    updated: dict[str, SymbolRender] = {}
    moved = 0
    for ref in all_refs:
        old_sym = placed_devs[ref]
        ox, oy = base_centers[ref]
        nx, ny = new_centers[ref]
        if abs(nx - ox) > 0.5 or abs(ny - oy) > 0.5:
            updated[ref] = rerender_shifted_symbol(module.devices[ref], old_sym, nx, ny)
            moved += 1
        else:
            updated[ref] = old_sym

    # Protect top VDD rail / header ceiling: never push devices above initial min Y
    min_y_before = min(s.bbox[1] for s in placed_devs.values())
    min_y_after = min(s.bbox[1] for s in updated.values())
    if min_y_after < min_y_before - 1.0:
        return JointMilp2DResult(
            placed_devs=dict(placed_devs),
            solver_used="highspy_2d",
            hpwl_before=hpwl_before,
            hpwl_after=hpwl_before,
            moved_devices=0,
            node_limit=cfg.milp_node_limit,
            invariants=base_inv,
        )

    # Strict zero-overlap guard
    has_overlap = any(
        bboxes_overlap(updated[all_refs[i]].bbox, updated[all_refs[j]].bbox)
        for i in range(len(all_refs))
        for j in range(i + 1, len(all_refs))
    )
    if has_overlap or moved == 0:
        return JointMilp2DResult(
            placed_devs=dict(placed_devs),
            solver_used="highspy_2d",
            hpwl_before=hpwl_before,
            hpwl_after=hpwl_before,
            moved_devices=0,
            node_limit=cfg.milp_node_limit,
            invariants=base_inv,
        )

    hpwl_after = _compute_signal_hpwl(module, updated, rails_set)
    if hpwl_after > hpwl_before + 1e-3:
        return JointMilp2DResult(
            placed_devs=dict(placed_devs),
            solver_used="highspy_2d",
            hpwl_before=hpwl_before,
            hpwl_after=hpwl_before,
            moved_devices=0,
            node_limit=cfg.milp_node_limit,
            invariants=base_inv,
        )

    final_centers = {r: _center_xy(s) for r, s in updated.items()}
    return JointMilp2DResult(
        placed_devs=updated,
        solver_used="highspy_2d",
        hpwl_before=hpwl_before,
        hpwl_after=hpwl_after,
        moved_devices=moved,
        node_limit=cfg.milp_node_limit,
        invariants=system.verify_invariants(final_centers),
    )


__all__ = ["JointMilp2DResult", "solve_joint_2d_milp"]
