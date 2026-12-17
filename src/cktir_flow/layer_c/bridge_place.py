"""Layer C — SPQR-style passive bridge chord placement above/below interior anchor stages."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection

from cktir.model import Module

from ..config import GRID_UNIT
from ..layer_a.primitives import SymbolRender, count_overlaps, render_device_symbol
from ..layer_d.semantic_audit import find_passive_bridge_chains

_TWO_TERM_PASSIVE_KINDS: frozenset[str] = frozenset({"res", "cap", "ind", "diode"})


def _snap(val: float, grid_unit: int = GRID_UNIT) -> float:
    return float(int(round(val / grid_unit) * grid_unit))


def _center_xy(sym: SymbolRender) -> tuple[float, float]:
    x1, y1, x2, y2 = sym.bbox
    return (0.5 * (x1 + x2), 0.5 * (y1 + y2))


def _chain_hpwl(
    state: dict[str, SymbolRender],
    chain_refs: tuple[str, ...],
    pts_a: list[tuple[float, float]],
    pts_b: list[tuple[float, float]],
) -> float:
    cxs = [_center_xy(state[r])[0] for r in chain_refs]
    cys = [_center_xy(state[r])[1] for r in chain_refs]
    ax = [p[0] for p in pts_a] + [p[0] for p in pts_b] + cxs
    ay = [p[1] for p in pts_a] + [p[1] for p in pts_b] + cys
    return (max(ax) - min(ax)) + (max(ay) - min(ay))


def align_passive_bridge_chords(
    module: Module,
    placed_devs: dict[str, SymbolRender],
    power_rails: Collection[str],
    ground_rails: Collection[str],
    *,
    grid_unit: int = GRID_UNIT,
) -> tuple[dict[str, SymbolRender], int]:
    """Reposition interior 2-terminal passive bridge chains horizontally within their anchor stage span [x_u, x_v].

    Only commits a bridge reposition when it strictly reduces horizontal drift outside ``[x_u, x_v]``
    with zero symbol bounding-box overlaps.
    """
    if not placed_devs:
        return dict(placed_devs), 0

    all_rails = set(power_rails) | set(ground_rails)
    chains = find_passive_bridge_chains(module, all_rails)
    if not chains:
        return dict(placed_devs), 0

    result = dict(placed_devs)
    net_anchors: dict[str, list[tuple[float, float]]] = defaultdict(list)
    active_top_ys: list[float] = []
    for ref, sym in result.items():
        dev = module.devices.get(ref)
        if dev is None or dev.kind.lower() in _TWO_TERM_PASSIVE_KINDS:
            continue
        active_top_ys.append(sym.bbox[1])
        cx, cy = _center_xy(sym)
        for net in dev.pins.values():
            if net and net not in all_rails:
                net_anchors[net].append((cx, cy))
    min_ceiling_y = min(active_top_ys) if (power_rails and active_top_ys) else None

    moved_count = 0
    for chain_refs, net_a, net_b in chains:
        if any(r not in result for r in chain_refs):
            continue
        pts_a = net_anchors.get(net_a)
        pts_b = net_anchors.get(net_b)
        if not pts_a or not pts_b:
            continue
        xs_a = [p[0] for p in pts_a]
        xs_b = [p[0] for p in pts_b]
        lo_x = min(min(xs_a), min(xs_b))
        hi_x = max(max(xs_a), max(xs_b))
        if hi_x - lo_x < 100.0:
            continue

        # Only reposition chains that currently drift outside [lo_x - 60, hi_x + 60]
        cur_xs = [_center_xy(result[r])[0] for r in chain_refs]
        if all(lo_x - 60.0 <= x <= hi_x + 60.0 for x in cur_xs):
            continue

        mid_x = _snap(0.5 * (lo_x + hi_x), grid_unit)
        anchor_ys = [p[1] for p in pts_a] + [p[1] for p in pts_b]
        avg_y = sum(anchor_ys) / len(anchor_ys)
        min_y = min(anchor_ys)
        max_y = max(anchor_ys)

        # Keep bridge chords at or below the topmost active tier so they never float above VDD.
        top_active_y = min(
            (_center_xy(sym)[1] for r, sym in result.items() if module.devices.get(r) and module.devices[r].kind.lower() not in _TWO_TERM_PASSIVE_KINDS),
            default=120.0,
        )
        # Try clean horizontal corridors: middle between anchors, below anchors, above anchors (clamped to top_active_y)
        cand_ys = [
            _snap(avg_y, grid_unit),
            _snap(max_y + 100.0, grid_unit),
            _snap(max(top_active_y, min_y - 100.0), grid_unit),
            _snap(max_y + 160.0, grid_unit),
        ]
        step_x = 120.0
        n_chain = len(chain_refs)
        start_x = _snap(mid_x - 0.5 * (n_chain - 1) * step_x, grid_unit)

        old_hpwl = _chain_hpwl(result, chain_refs, pts_a, pts_b)
        best_trial: dict[str, SymbolRender] | None = None
        best_hpwl = old_hpwl - 40.0
        for cy in cand_ys:
            trial = dict(result)
            for idx, ref in enumerate(chain_refs):
                cx = _snap(start_x + idx * step_x, grid_unit)
                trial[ref] = render_device_symbol(
                    module.devices[ref],
                    cx,
                    cy,
                    flip_x=False,
                    horizontal=True,
                )
            if min_ceiling_y is not None and any(trial[r].bbox[1] < min_ceiling_y for r in chain_refs):
                continue
            if count_overlaps([sr.bbox for sr in trial.values()]) == 0:
                cand_hpwl = _chain_hpwl(trial, chain_refs, pts_a, pts_b)
                if cand_hpwl < best_hpwl:
                    best_hpwl = cand_hpwl
                    best_trial = trial
        if best_trial is not None:
            result = best_trial
            moved_count += n_chain

    return result, moved_count


__all__ = ["align_passive_bridge_chords"]
