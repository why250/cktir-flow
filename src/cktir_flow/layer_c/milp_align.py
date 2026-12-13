"""Layer C: Deterministic highspy MILP vertical jog elimination (NODE_LIMIT=800, locked MOSFET Y)."""
from __future__ import annotations

import importlib.util
from collections import defaultdict
from dataclasses import dataclass

from cktir.model import Module

from ..config import FlowConfig
from ..layer_a import build_device_box, render_device_box, snap_to_grid
from ..layer_a.primitives import SymbolRender


@dataclass(frozen=True)
class MilpAlignResult:
    """Outcome of deterministic MILP vertical jog elimination."""

    placed_devs: dict[str, SymbolRender]
    solver_used: str  # "highspy" | "fast_skip" | "unavailable_fallback"
    jogs_eliminated: int
    locked_mosfets: int
    node_limit: int


def is_highspy_available() -> bool:
    return importlib.util.find_spec("highspy") is not None


def _bboxes_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def solve_vertical_jog_milp(
    module: Module,
    placed_devs: dict[str, SymbolRender],
    all_rails: set[str],
    *,
    solver_mode: str = "flow",
    config: FlowConfig | None = None,
) -> MilpAlignResult:
    """Eliminate small (< 40px) horizontal-to-horizontal Z-jogs via deterministic highspy MILP.

    Invariants:
    - All MOSFET (nmos/pmos) Y coordinates are STRICTLY LOCKED to protect common-gate bias buses.
    - Terminates strictly by branch-and-bound node cap (``mip_max_nodes = config.milp_node_limit``),
      single-threaded with fixed seed, NEVER by wall-clock time, guaranteeing 100% determinism.
    - Zero-regression guardrail: only applies shifts that introduce zero device overlaps.
    """
    cfg = config or FlowConfig()
    locked_mosfets = sum(
        1 for ref in placed_devs if module.devices[ref].kind.lower() in ("nmos", "pmos")
    )

    if solver_mode == "fast" or not placed_devs:
        return MilpAlignResult(
            placed_devs=dict(placed_devs),
            solver_used="fast_skip",
            jogs_eliminated=0,
            locked_mosfets=locked_mosfets,
            node_limit=cfg.milp_node_limit,
        )

    if not is_highspy_available():
        if solver_mode == "milp":
            raise RuntimeError("solver='milp' requested, but 'highspy' is not installed.")
        return MilpAlignResult(
            placed_devs=dict(placed_devs),
            solver_used="unavailable_fallback",
            jogs_eliminated=0,
            locked_mosfets=locked_mosfets,
            node_limit=cfg.milp_node_limit,
        )

    import highspy  # type: ignore[import-untyped]

    # Identify movable (non-MOSFET) devices whose pin Y differs by 0 < |dy| < 40 from a connected pin
    movable_refs = sorted(
        ref for ref in placed_devs if module.devices[ref].kind.lower() not in ("nmos", "pmos")
    )
    if not movable_refs:
        return MilpAlignResult(
            placed_devs=dict(placed_devs),
            solver_used="highspy",
            jogs_eliminated=0,
            locked_mosfets=locked_mosfets,
            node_limit=cfg.milp_node_limit,
        )

    net_pins: dict[str, list[tuple[str, str, float, float]]] = defaultdict(list)
    for ref in sorted(placed_devs):
        dev = module.devices[ref]
        for pname, (px, py) in placed_devs[ref].pins.items():
            net = dev.pins.get(pname)
            if net and net not in all_rails:
                net_pins[net].append((ref, pname, px, py))

    # Collect candidate jog pairs (u, v, target_dy_for_u) where 0 < |y_u - y_v| < 40
    jog_pairs: list[tuple[str, str, float, float]] = []
    for net in sorted(net_pins):
        entries = sorted(net_pins[net])
        for i in range(len(entries)):
            for j in range(i + 1, len(entries)):
                r1, _, x1, y1 = entries[i]
                r2, _, x2, y2 = entries[j]
                if r1 == r2:
                    continue
                if abs(x1 - x2) >= 20.0 and 1.0 <= abs(y1 - y2) < 40.0:
                    jog_pairs.append((r1, r2, y1, y2))

    if not jog_pairs:
        return MilpAlignResult(
            placed_devs=dict(placed_devs),
            solver_used="highspy",
            jogs_eliminated=0,
            locked_mosfets=locked_mosfets,
            node_limit=cfg.milp_node_limit,
        )

    # Formulate deterministic HiGHS MILP over discrete vertical shifts dy_r in [-40, +40] (step 20)
    h = highspy.Highs()
    h.silent()
    h.setOptionValue("threads", 1)
    h.setOptionValue("random_seed", 0)
    h.setOptionValue("mip_max_nodes", int(cfg.milp_node_limit))

    inf = highspy.kHighsInf
    shift_var: dict[str, int] = {}
    abs_shift_var: dict[str, int] = {}

    for ref in movable_refs:
        # Integer grid-step shift k in {-2, -1, 0, 1, 2} -> world shift = 20 * k
        v_k = h.addVariable(-2.0, 2.0, 0.0)
        h.changeColIntegrality(v_k, highspy.HighsVarType.kInteger)
        v_abs = h.addVariable(0.0, 2.0, cfg.w_stay)
        h.addRow(0.0, inf, 2, [v_abs, v_k], [1.0, -1.0])
        h.addRow(0.0, inf, 2, [v_abs, v_k], [1.0, 1.0])
        shift_var[ref] = v_k
        abs_shift_var[ref] = v_abs

    big_m = 200.0
    for r1, r2, y1, y2 in jog_pairs:
        v1 = shift_var.get(r1)
        v2 = shift_var.get(r2)
        if v1 is None and v2 is None:
            continue
        # Binary indicator z_jog = 1 iff residual | (y1 + 20*k1) - (y2 + 20*k2) | > 0
        z_jog = h.addVariable(0.0, 1.0, cfg.w_jog)
        h.changeColIntegrality(z_jog, highspy.HighsVarType.kInteger)
        d0 = y1 - y2
        # (y1 + 20*k1) - (y2 + 20*k2) <= big_m * z_jog  => 20*k1 - 20*k2 - big_m*z <= -d0
        # -(y1 + 20*k1) + (y2 + 20*k2) <= big_m * z_jog => -20*k1 + 20*k2 - big_m*z <= d0
        cols_p: list[int] = [z_jog]
        vals_p: list[float] = [-big_m]
        cols_n: list[int] = [z_jog]
        vals_n: list[float] = [-big_m]
        if v1 is not None:
            cols_p.append(v1)
            vals_p.append(float(cfg.grid_unit))
            cols_n.append(v1)
            vals_n.append(-float(cfg.grid_unit))
        if v2 is not None:
            cols_p.append(v2)
            vals_p.append(-float(cfg.grid_unit))
            cols_n.append(v2)
            vals_n.append(float(cfg.grid_unit))
        h.addRow(-inf, -d0, len(cols_p), cols_p, vals_p)
        h.addRow(-inf, d0, len(cols_n), cols_n, vals_n)

    h.run()
    sol = h.getSolution().col_value
    if not sol:
        return MilpAlignResult(
            placed_devs=dict(placed_devs),
            solver_used="highspy",
            jogs_eliminated=0,
            locked_mosfets=locked_mosfets,
            node_limit=cfg.milp_node_limit,
        )

    # Apply shifts only if zero overlaps are introduced
    updated = dict(placed_devs)
    shifts_applied = 0
    for ref in movable_refs:
        k_val = int(round(sol[shift_var[ref]]))
        if k_val == 0:
            continue
        dy = float(k_val * cfg.grid_unit)
        old_sym = updated[ref]
        cx = (old_sym.bbox[0] + old_sym.bbox[2]) / 2.0
        cy = snap_to_grid((old_sym.bbox[1] + old_sym.bbox[3]) / 2.0 + dy, cfg.grid_unit)
        dev = module.devices[ref]
        gbox = build_device_box(dev)
        cand_sym = render_device_box(gbox, dev, cx, cy)
        overlaps_any = any(
            _bboxes_overlap(cand_sym.bbox, other.bbox)
            for oref, other in updated.items()
            if oref != ref
        )
        if not overlaps_any:
            updated[ref] = cand_sym
            shifts_applied += 1

    return MilpAlignResult(
        placed_devs=updated,
        solver_used="highspy",
        jogs_eliminated=shifts_applied,
        locked_mosfets=locked_mosfets,
        node_limit=cfg.milp_node_limit,
    )
