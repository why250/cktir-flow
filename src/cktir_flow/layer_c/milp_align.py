"""Layer C: Deterministic highspy MILP vertical alignment (selective MOSFET unlock, tee-centering)."""
from __future__ import annotations

import importlib.util
from collections import defaultdict
from dataclasses import dataclass

from cktir.model import Module

from ..config import FlowConfig
from ..layer_a import snap_to_grid
from ..layer_a.primitives import SymbolRender, symbol_center
from .slot_actions import bboxes_overlap, rerender_shifted_symbol

_bboxes_overlap = bboxes_overlap


@dataclass(frozen=True)
class MilpAlignResult:
    """Outcome of deterministic MILP vertical jog elimination and tee centering."""

    placed_devs: dict[str, SymbolRender]
    solver_used: str  # "highspy" | "fast_skip" | "unavailable_fallback"
    jogs_eliminated: int
    locked_mosfets: int
    node_limit: int
    tees_centered: int = 0
    unlocked_mosfets: int = 0


def is_highspy_available() -> bool:
    return importlib.util.find_spec("highspy") is not None


def _identify_locked_mosfets(
    module: Module,
    placed_devs: dict[str, SymbolRender],
    all_rails: set[str],
    *,
    bias_locked_refs: frozenset[str],
    unlock_isolated: bool,
) -> tuple[set[str], int]:
    """Lock motif/bias-bus MOSFETs while optionally unlocking isolated non-motif switches/buffers."""
    mos_refs = [
        ref for ref in sorted(placed_devs) if module.devices[ref].kind.lower() in ("nmos", "pmos")
    ]
    if not unlock_isolated:
        return set(mos_refs), 0

    gate_fanout: dict[str, list[str]] = defaultdict(list)
    for ref in mos_refs:
        g_net = module.devices[ref].pins.get("G", "")
        if g_net and g_net not in all_rails:
            gate_fanout[g_net].append(ref)

    locked: set[str] = set()
    unlocked_count = 0
    for ref in mos_refs:
        g_net = module.devices[ref].pins.get("G", "")
        if ref in bias_locked_refs or len(gate_fanout.get(g_net, ())) >= 2:
            locked.add(ref)
        else:
            unlocked_count += 1
    return locked, unlocked_count


def solve_vertical_jog_milp(
    module: Module,
    placed_devs: dict[str, SymbolRender],
    all_rails: set[str],
    *,
    solver_mode: str = "flow",
    config: FlowConfig | None = None,
    bias_locked_refs: frozenset[str] | None = None,
) -> MilpAlignResult:
    """Eliminate vertical Z-jogs and center T-junction stems via deterministic highspy MILP.

    Invariants:
    - Motif and multi-fanout common-gate bias-bus MOSFET Y coordinates are STRICTLY LOCKED.
    - Terminates strictly by branch-and-bound node cap (``mip_max_nodes = config.milp_node_limit``),
      single-threaded with fixed seed, NEVER by wall-clock time, guaranteeing 100% determinism.
    - Preserves same-column vertical ordering and enforces zero device overlaps before commit.
    """
    cfg = config or FlowConfig()
    effective_bias_locked = bias_locked_refs if bias_locked_refs is not None else frozenset()
    locked_mos_set, unlocked_mosfets = _identify_locked_mosfets(
        module,
        placed_devs,
        all_rails,
        bias_locked_refs=effective_bias_locked,
        unlock_isolated=(cfg.milp_unlock_isolated_mosfets and bias_locked_refs is not None),
    )
    locked_mosfets = len(locked_mos_set)

    if solver_mode == "fast" or not placed_devs:
        return MilpAlignResult(
            placed_devs=dict(placed_devs),
            solver_used="fast_skip",
            jogs_eliminated=0,
            locked_mosfets=locked_mosfets,
            node_limit=cfg.milp_node_limit,
            tees_centered=0,
            unlocked_mosfets=unlocked_mosfets,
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
            tees_centered=0,
            unlocked_mosfets=unlocked_mosfets,
        )

    import highspy  # type: ignore[import-untyped]

    hard_locked = locked_mos_set | set(effective_bias_locked)
    movable_refs = sorted(ref for ref in placed_devs if ref not in hard_locked)
    if not movable_refs:
        return MilpAlignResult(
            placed_devs=dict(placed_devs),
            solver_used="highspy",
            jogs_eliminated=0,
            locked_mosfets=locked_mosfets,
            node_limit=cfg.milp_node_limit,
            tees_centered=0,
            unlocked_mosfets=unlocked_mosfets,
        )

    max_k = max(1, int(cfg.milp_max_step_k))
    max_jog_span = float(max_k * cfg.grid_unit)

    net_pins: dict[str, list[tuple[str, str, float, float]]] = defaultdict(list)
    for ref in sorted(placed_devs):
        dev = module.devices[ref]
        for pname, (px, py) in placed_devs[ref].pins.items():
            net = dev.pins.get(pname)
            if net and net not in all_rails:
                net_pins[net].append((ref, pname, px, py))

    jog_pairs: list[tuple[str, str, float, float]] = []
    tee_targets: list[tuple[str, float, float]] = []
    movable_set = set(movable_refs)

    for net in sorted(net_pins):
        entries = sorted(net_pins[net])
        for i in range(len(entries)):
            for j in range(i + 1, len(entries)):
                r1, _, x1, y1 = entries[i]
                r2, _, x2, y2 = entries[j]
                if r1 == r2 or (r1 not in movable_set and r2 not in movable_set):
                    continue
                if abs(x1 - x2) >= 20.0 and abs(y1 - y2) <= max_jog_span:
                    jog_pairs.append((r1, r2, y1, y2))

        # 3+ pin trunk centering: pull movable stem pins toward median trunk Y
        if len(entries) >= 3:
            ys_sorted = sorted(e[3] for e in entries)
            median_y = ys_sorted[len(ys_sorted) // 2]
            for ref, _pn, _px, py in entries:
                if ref in movable_set and 1.0 <= abs(py - median_y) <= max_jog_span:
                    tee_targets.append((ref, py, median_y))

    has_active_jog = any(abs(y1 - y2) >= 1.0 for _r1, _r2, y1, y2 in jog_pairs)
    if not has_active_jog and not tee_targets:
        return MilpAlignResult(
            placed_devs=dict(placed_devs),
            solver_used="highspy",
            jogs_eliminated=0,
            locked_mosfets=locked_mosfets,
            node_limit=cfg.milp_node_limit,
            tees_centered=0,
            unlocked_mosfets=unlocked_mosfets,
        )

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
    shift_var: dict[str, int] = {}

    for ref in movable_refs:
        v_k = h.addVariable(float(-max_k), float(max_k), 0.0)
        h.changeColIntegrality(v_k, highspy.HighsVarType.kInteger)
        v_abs = h.addVariable(0.0, float(max_k), cfg.w_stay)
        h.addRow(0.0, inf, 2, [v_abs, v_k], [1.0, -1.0])
        h.addRow(0.0, inf, 2, [v_abs, v_k], [1.0, 1.0])
        shift_var[ref] = v_k

    # Preserve same-column vertical ordering and minimum vertical separation
    all_refs = sorted(placed_devs)
    for i, r_a in enumerate(all_refs):
        ba = placed_devs[r_a].bbox
        cya = (ba[1] + ba[3]) / 2.0
        for r_b in all_refs[i + 1 :]:
            bb = placed_devs[r_b].bbox
            if min(ba[2], bb[2]) - max(ba[0], bb[0]) <= 2.0:
                continue
            cyb = (bb[1] + bb[3]) / 2.0
            top_r, bot_r = (r_a, r_b) if cya <= cyb else (r_b, r_a)
            vt = shift_var.get(top_r)
            vb = shift_var.get(bot_r)
            if vt is None and vb is None:
                continue
            y_top_max = placed_devs[top_r].bbox[3]
            y_bot_min = placed_devs[bot_r].bbox[1]
            slack = (y_bot_min - y_top_max) - 4.0
            if slack < 0.0:
                continue
            # grid_step * k_top - grid_step * k_bot <= slack
            cols: list[int] = []
            vals: list[float] = []
            if vt is not None:
                cols.append(vt)
                vals.append(grid_step)
            if vb is not None:
                cols.append(vb)
                vals.append(-grid_step)
            h.addRow(-inf, slack, len(cols), cols, vals)

    big_m = float(max(240.0, 2.0 * max_jog_span + 80.0))
    for r1, r2, y1, y2 in jog_pairs:
        v1 = shift_var.get(r1)
        v2 = shift_var.get(r2)
        if v1 is None and v2 is None:
            continue
        z_jog = h.addVariable(0.0, 1.0, cfg.w_jog)
        h.changeColIntegrality(z_jog, highspy.HighsVarType.kInteger)
        d0 = y1 - y2
        cols_p: list[int] = [z_jog]
        vals_p: list[float] = [-big_m]
        cols_n: list[int] = [z_jog]
        vals_n: list[float] = [-big_m]
        if v1 is not None:
            cols_p.append(v1)
            vals_p.append(grid_step)
            cols_n.append(v1)
            vals_n.append(-grid_step)
        if v2 is not None:
            cols_p.append(v2)
            vals_p.append(-grid_step)
            cols_n.append(v2)
            vals_n.append(grid_step)
        h.addRow(-inf, -d0, len(cols_p), cols_p, vals_p)
        h.addRow(-inf, d0, len(cols_n), cols_n, vals_n)

    # Hierarchical tee-centering objective (W_tee / grid_step per px residual)
    tee_weight = cfg.w_tee / max(grid_step * 4.0, 1.0)
    for ref, py, median_y in tee_targets:
        vk = shift_var.get(ref)
        if vk is None:
            continue
        d_tee = h.addVariable(0.0, big_m, tee_weight)
        offset = py - median_y
        # d_tee >= offset + grid_step * k  =>  d_tee - grid_step * k >= offset
        # d_tee >= -(offset + grid_step * k) => d_tee + grid_step * k >= -offset
        h.addRow(offset, inf, 2, [d_tee, vk], [1.0, -grid_step])
        h.addRow(-offset, inf, 2, [d_tee, vk], [1.0, grid_step])

    h.run()
    sol = h.getSolution().col_value
    if not sol:
        return MilpAlignResult(
            placed_devs=dict(placed_devs),
            solver_used="highspy",
            jogs_eliminated=0,
            locked_mosfets=locked_mosfets,
            node_limit=cfg.milp_node_limit,
            tees_centered=0,
            unlocked_mosfets=unlocked_mosfets,
        )

    updated = dict(placed_devs)
    shifts_applied = 0
    tees_centered = 0
    tee_refs = {ref for ref, _py, _my in tee_targets}
    min_cy_floor = min(symbol_center(s)[1] for s in placed_devs.values())

    for ref in movable_refs:
        k_val = int(round(sol[shift_var[ref]]))
        if k_val == 0:
            continue
        dy = float(k_val * cfg.grid_unit)
        old_sym = updated[ref]
        dev = module.devices[ref]
        old_cy = symbol_center(old_sym)[1]
        if k_val > 0 and old_cy <= min_cy_floor + 10.0 and any(n in all_rails for n in dev.pins.values()):
            continue
        cx = symbol_center(old_sym)[0]
        cy = snap_to_grid(old_cy + dy, cfg.grid_unit)
        if cy < min_cy_floor - 1.0:
            continue
        cand_sym = rerender_shifted_symbol(dev, old_sym, cx, cy)
        overlaps_any = any(
            _bboxes_overlap(cand_sym.bbox, other.bbox)
            for oref, other in updated.items()
            if oref != ref
        )
        if not overlaps_any:
            updated[ref] = cand_sym
            shifts_applied += 1
            if ref in tee_refs:
                tees_centered += 1

    return MilpAlignResult(
        placed_devs=updated,
        solver_used="highspy",
        jogs_eliminated=shifts_applied,
        locked_mosfets=locked_mosfets,
        node_limit=cfg.milp_node_limit,
        tees_centered=tees_centered,
        unlocked_mosfets=unlocked_mosfets,
    )
