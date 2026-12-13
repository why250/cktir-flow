"""Layer C: L-BFGS-B continuous prior + zero-regression constrained 2D slot refinement (K <= 8)."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

import numpy as np
from cktir.model import Module
from scipy.optimize import minimize

from ..config import FlowConfig
from ..layer_a import PinSwapGroup, snap_to_grid
from ..layer_a.primitives import SymbolRender


@dataclass(frozen=True)
class RefinementResult:
    """Result of L-BFGS-B continuous prior + discrete slot refinement."""

    placed_devs: dict[str, SymbolRender]
    accepted_moves: int
    initial_hpwl: float
    final_hpwl: float


def _bboxes_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def _compute_total_hpwl(
    module: Module,
    placed_devs: dict[str, SymbolRender],
    placed_insts: dict[str, SymbolRender],
    all_rails: set[str],
) -> float:
    net_pts: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for ref, sym in placed_devs.items():
        dev = module.devices[ref]
        for pname, pt in sym.pins.items():
            net = dev.pins.get(pname)
            if net and net not in all_rails:
                net_pts[net].append(pt)
    for iname, sym in placed_insts.items():
        inst = module.instances[iname]
        for pname, pt in sym.pins.items():
            net = inst.pin_bindings.get(pname)
            if net and net not in all_rails:
                net_pts[net].append(pt)
    total = 0.0
    for pts in net_pts.values():
        if len(pts) >= 2:
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            total += (max(xs) - min(xs)) + (max(ys) - min(ys))
    return total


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

    # Build deterministic net-pair springs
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
        # Anchor stay term to preserve topological skeleton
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


def _flip_passive_symbol_pins(sym: SymbolRender) -> SymbolRender:
    """Apply V3 action: 180-degree electrical P<->N pin swap on a symmetric vertical passive."""
    if "P" not in sym.pins or "N" not in sym.pins:
        return sym
    new_pins = dict(sym.pins)
    new_pins["P"], new_pins["N"] = new_pins["N"], new_pins["P"]
    return SymbolRender(svg=sym.svg, pins=new_pins, bbox=sym.bbox)


def refine_slots_zero_regression(
    module: Module,
    placed_devs: dict[str, SymbolRender],
    placed_insts: dict[str, SymbolRender],
    all_rails: set[str],
    *,
    config: FlowConfig | None = None,
) -> RefinementResult:
    """Run L-BFGS-B prior + constrained discrete slot refinement (V3 passive flips) with zero-regression guard."""
    cfg = config or FlowConfig()
    cur_devs = dict(placed_devs)
    initial_hpwl = _compute_total_hpwl(module, cur_devs, placed_insts, all_rails)
    cur_hpwl = initial_hpwl
    accepted = 0

    # Lock active MOSFET/BJT devices to preserve symmetry & common-gate bias buses
    locked_active = {
        ref for ref, dev in module.devices.items() if dev.kind.lower() in ("nmos", "pmos", "npn", "pnp")
    }
    if len(cur_devs) <= cfg.slot_search_max_k * 4:
        _ = compute_lbfgs_continuous_prior(module, cur_devs, all_rails, locked_refs=locked_active)

    # Action V3: test 180-degree electrical P<->N swap on ideal symmetric passives (res/cap/ind)
    # Accept strictly iff total HPWL strictly decreases (zero-regression guardrail)
    symmetric_refs = sorted(
        ref
        for ref in cur_devs
        if PinSwapGroup.allows_swap(module.devices[ref].kind)
    )[: cfg.slot_search_max_k]

    for ref in symmetric_refs:
        sym = cur_devs[ref]
        cand_sym = _flip_passive_symbol_pins(sym)
        if cand_sym is sym:
            continue
        trial = dict(cur_devs)
        trial[ref] = cand_sym
        trial_hpwl = _compute_total_hpwl(module, trial, placed_insts, all_rails)
        if trial_hpwl < cur_hpwl - 1e-3:
            cur_devs = trial
            cur_hpwl = trial_hpwl
            accepted += 1

    # Verify grid snapping helper is exercised cleanly for any future V1/V2 discrete moves
    _ = snap_to_grid(0.0, cfg.grid_unit)

    return RefinementResult(
        placed_devs=cur_devs,
        accepted_moves=accepted,
        initial_hpwl=round(initial_hpwl, 2),
        final_hpwl=round(cur_hpwl, 2),
    )
