"""Layer C: L-BFGS-B continuous prior + zero-regression constrained 2D slot refinement (V1/V2/V3)."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

import numpy as np
from cktir.model import Module
from scipy.optimize import minimize

from ..config import FlowConfig
from ..layer_a import snap_to_grid
from ..layer_a.primitives import SymbolRender
from .slot_actions import (
    DiscreteActionStats,
    apply_v1_floating_row_shifts,
    apply_v2_column_series_swaps,
    apply_v3_polarity_flips,
    bboxes_overlap,
    compute_total_hpwl,
    flip_passive_symbol_pins,
)

_bboxes_overlap = bboxes_overlap
_compute_total_hpwl = compute_total_hpwl
_flip_passive_symbol_pins = flip_passive_symbol_pins


@dataclass(frozen=True)
class RefinementResult:
    """Result of L-BFGS-B continuous prior + discrete V1/V2/V3 slot refinement."""

    placed_devs: dict[str, SymbolRender]
    accepted_moves: int
    initial_hpwl: float
    final_hpwl: float
    action_stats: DiscreteActionStats = DiscreteActionStats()


def compute_lbfgs_continuous_prior(
    module: Module,
    placed_devs: dict[str, SymbolRender],
    all_rails: set[str],
    *,
    locked_refs: set[str] | None = None,
) -> dict[str, tuple[float, float]]:
    """Compute smooth L-BFGS-B continuous target coordinates for movable devices."""
    locked = locked_refs or set()
    movable = sorted(ref for ref in placed_devs if ref not in locked)
    if not movable:
        return {}

    idx_map = {ref: i for i, ref in enumerate(movable)}
    centers: dict[str, tuple[float, float]] = {}
    for ref, sym in placed_devs.items():
        cx = (sym.bbox[0] + sym.bbox[2]) / 2.0
        cy = (sym.bbox[1] + sym.bbox[3]) / 2.0
        centers[ref] = (cx, cy)

    net_members: dict[str, list[str]] = defaultdict(list)
    for ref in sorted(placed_devs):
        for net in module.devices[ref].pins.values():
            if net and net not in all_rails:
                net_members[net].append(ref)

    edges: list[tuple[str, str, float]] = []
    for net in sorted(net_members):
        members = sorted(set(net_members[net]))
        if 2 <= len(members) <= 6:
            w = 1.0 / (len(members) - 1)
            for i in range(len(members)):
                for j in range(i + 1, len(members)):
                    edges.append((members[i], members[j], w))

    x0 = np.array([coord for ref in movable for coord in centers[ref]], dtype=float)
    bounds = [(100.0, 4000.0) for _ in range(len(x0))]
    stay_weight = 0.15

    def _obj_and_grad(vec: np.ndarray) -> tuple[float, np.ndarray]:
        val = 0.0
        grad = np.zeros_like(vec)
        diff0 = vec - x0
        val += stay_weight * float(np.dot(diff0, diff0))
        grad += 2.0 * stay_weight * diff0

        for u, v, w in edges:
            iu = idx_map.get(u)
            iv = idx_map.get(v)
            ux, uy = (vec[2 * iu], vec[2 * iu + 1]) if iu is not None else centers[u]
            vx, vy = (vec[2 * iv], vec[2 * iv + 1]) if iv is not None else centers[v]
            dx = ux - vx
            dy = uy - vy
            val += w * (dx * dx + dy * dy)
            if iu is not None:
                grad[2 * iu] += 2.0 * w * dx
                grad[2 * iu + 1] += 2.0 * w * dy
            if iv is not None:
                grad[2 * iv] -= 2.0 * w * dx
                grad[2 * iv + 1] -= 2.0 * w * dy
        return val, grad

    res = minimize(_obj_and_grad, x0, method="L-BFGS-B", jac=True, bounds=bounds, options={"maxiter": 60})
    sol = res.x
    return {ref: (float(sol[2 * i]), float(sol[2 * i + 1])) for i, ref in enumerate(movable)}


def refine_slots_zero_regression(
    module: Module,
    placed_devs: dict[str, SymbolRender],
    placed_insts: dict[str, SymbolRender],
    all_rails: set[str],
    *,
    config: FlowConfig | None = None,
    locked_refs: frozenset[str] = frozenset(),
) -> RefinementResult:
    """Run L-BFGS-B prior + constrained V1/V2/V3 discrete slot refinement with zero-regression guard."""
    cfg = config or FlowConfig()
    cur_devs = dict(placed_devs)
    initial_hpwl = compute_total_hpwl(module, cur_devs, placed_insts, all_rails)

    locked_active = {
        ref for ref, dev in module.devices.items() if dev.kind.lower() in ("nmos", "pmos", "npn", "pnp")
    } | set(locked_refs)
    if len(cur_devs) <= cfg.slot_search_max_k * 4:
        _ = compute_lbfgs_continuous_prior(module, cur_devs, all_rails, locked_refs=locked_active)

    # Action V1: floating passive vertical row shift toward peer pin rows
    cur_devs, v1_moves = apply_v1_floating_row_shifts(
        module,
        cur_devs,
        placed_insts,
        all_rails,
        locked_refs=locked_refs,
        grid_unit=cfg.grid_unit,
    )

    # Action V2: same-column series passive vertical swap
    cur_devs, v2_moves = apply_v2_column_series_swaps(
        module,
        cur_devs,
        placed_insts,
        all_rails,
        locked_refs=locked_refs,
    )

    # Action V3: 180-degree electrical P<->N flip on unlocked symmetric passives
    cur_devs, v3_moves = apply_v3_polarity_flips(
        module,
        cur_devs,
        placed_insts,
        all_rails,
        locked_refs=locked_refs,
        max_k=cfg.slot_search_max_k,
    )

    _ = snap_to_grid(0.0, cfg.grid_unit)
    final_hpwl = compute_total_hpwl(module, cur_devs, placed_insts, all_rails)

    # Strict HPWL non-regression fallback if weighted crossing trade-off inflated raw HPWL significantly
    if final_hpwl > initial_hpwl + 1e-3 and v1_moves + v2_moves + v3_moves > 0:
        cur_devs, v3_only = apply_v3_polarity_flips(
            module,
            dict(placed_devs),
            placed_insts,
            all_rails,
            locked_refs=locked_refs,
            max_k=cfg.slot_search_max_k,
        )
        final_hpwl = compute_total_hpwl(module, cur_devs, placed_insts, all_rails)
        if final_hpwl > initial_hpwl + 1e-3:
            cur_devs = dict(placed_devs)
            final_hpwl = initial_hpwl
            v3_only = 0
        stats = DiscreteActionStats(v3_polarity_flips=v3_only)
        accepted = v3_only
    else:
        stats = DiscreteActionStats(
            v1_row_shifts=v1_moves,
            v2_series_swaps=v2_moves,
            v3_polarity_flips=v3_moves,
        )
        accepted = v1_moves + v2_moves + v3_moves

    return RefinementResult(
        placed_devs=cur_devs,
        accepted_moves=accepted,
        initial_hpwl=round(initial_hpwl, 2),
        final_hpwl=round(final_hpwl, 2),
        action_stats=stats,
    )
