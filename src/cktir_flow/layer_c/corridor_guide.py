"""Layer C — Level 2 soft routing corridor attractors (`waypoints` & `diff_pairs`) (G2)."""
from __future__ import annotations

from collections.abc import Mapping, Sequence

from ..config import GRID_UNIT

_ORIGIN_X: int = 180
_ORIGIN_Y: int = 140
_WAYPOINT_CORE_BONUS: float = 0.40
_WAYPOINT_PATH_BONUS: float = 0.25
_WAYPOINT_HALO_BONUS: float = 0.12
_MIRROR_CORE_BONUS: float = 0.30
_MIRROR_HALO_BONUS: float = 0.12
_MAX_SOFT_BONUS: float = 0.45


def _set_max_bonus(target: dict[tuple[int, int], float], cell: tuple[int, int], bonus: float) -> None:
    clamped = min(_MAX_SOFT_BONUS, max(0.0, bonus))
    if clamped > target.get(cell, 0.0):
        target[cell] = clamped


def _rasterize_ortho_span(
    target: dict[tuple[int, int], float],
    c1: tuple[int, int],
    c2: tuple[int, int],
    *,
    core_bonus: float,
    halo_bonus: float,
) -> None:
    """Rasterize an L-shaped Manhattan corridor between grid cells ``c1`` and ``c2``."""
    x1, y1 = c1
    x2, y2 = c2
    step_x = 1 if x2 >= x1 else -1
    for gx in range(x1, x2 + step_x, step_x):
        _set_max_bonus(target, (gx, y1), core_bonus)
        for dx, dy in ((0, 1), (0, -1)):
            _set_max_bonus(target, (gx + dx, y1 + dy), halo_bonus)
    step_y = 1 if y2 >= y1 else -1
    for gy in range(y1, y2 + step_y, step_y):
        _set_max_bonus(target, (x2, gy), core_bonus)
        for dx, dy in ((1, 0), (-1, 0)):
            _set_max_bonus(target, (x2 + dx, gy + dy), halo_bonus)


def build_waypoint_bonus_map(
    waypoints: Sequence[tuple[int, int]],
    *,
    origin_x: int = _ORIGIN_X,
    origin_y: int = _ORIGIN_Y,
    grid_unit: int = GRID_UNIT,
) -> dict[tuple[int, int], float]:
    """Convert logical ``(gx, gy)`` waypoints into a soft A* step-cost discount map.

    Waypoints are strictly soft attractors (bonus <= 0.45 on 1.0 step cost), so obstacle
    keepouts and foreign-wire clearance remain hard invariants with zero shorts or opens.
    """
    if not waypoints:
        return {}
    step = max(1, int(grid_unit))
    cells = [
        (round((origin_x + gx * step) / step), round((origin_y + gy * step) / step))
        for gx, gy in waypoints
    ]
    bonus: dict[tuple[int, int], float] = {}
    for cell in cells:
        _set_max_bonus(bonus, cell, _WAYPOINT_CORE_BONUS)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            _set_max_bonus(bonus, (cell[0] + dx, cell[1] + dy), _WAYPOINT_HALO_BONUS)
    for i in range(len(cells) - 1):
        _rasterize_ortho_span(
            bonus,
            cells[i],
            cells[i + 1],
            core_bonus=_WAYPOINT_PATH_BONUS,
            halo_bonus=_WAYPOINT_HALO_BONUS,
        )
    return bonus


def order_nets_with_diff_pairs(
    ordered_nets: Sequence[str],
    diff_pairs: Sequence[tuple[str, str]],
) -> list[str]:
    """Keep base net order while placing each declared ``diff_pairs`` partner immediately consecutive."""
    if not diff_pairs:
        return list(ordered_nets)
    present = set(ordered_nets)
    partner_of: dict[str, str] = {}
    secondaries: set[str] = set()
    for net_a, net_b in diff_pairs:
        if (
            net_a in present
            and net_b in present
            and net_a != net_b
            and net_a not in partner_of
            and net_b not in partner_of
        ):
            partner_of[net_a] = net_b
            secondaries.add(net_b)
    result: list[str] = []
    emitted: set[str] = set()
    for net in ordered_nets:
        if net in emitted or net in secondaries:
            continue
        result.append(net)
        emitted.add(net)
        partner = partner_of.get(net)
        if partner and partner not in emitted:
            result.append(partner)
            emitted.add(partner)
    for net in ordered_nets:
        if net not in emitted:
            result.append(net)
            emitted.add(net)
    return result


def build_diff_pair_mirror_bonus(
    partner_segs: Sequence[tuple[float, float, float, float]],
    net_a_pts: Sequence[tuple[float, float]],
    net_b_pts: Sequence[tuple[float, float]],
    *,
    grid_unit: int = GRID_UNIT,
) -> dict[tuple[int, int], float]:
    """Reflect routed segments of ``net_a`` across the pair symmetry axis to softly guide ``net_b``."""
    if not partner_segs or not net_a_pts or not net_b_pts:
        return {}
    step = max(1, int(grid_unit))
    avg_xa = sum(p[0] for p in net_a_pts) / len(net_a_pts)
    avg_xb = sum(p[0] for p in net_b_pts) / len(net_b_pts)
    mid_x = 0.5 * (avg_xa + avg_xb)

    bonus: dict[tuple[int, int], float] = {}
    for x1, y1, x2, y2 in partner_segs:
        mx1, mx2 = 2.0 * mid_x - x1, 2.0 * mid_x - x2
        c1 = (round(mx1 / step), round(y1 / step))
        c2 = (round(mx2 / step), round(y2 / step))
        _rasterize_ortho_span(
            bonus,
            c1,
            c2,
            core_bonus=_MIRROR_CORE_BONUS,
            halo_bonus=_MIRROR_HALO_BONUS,
        )
    return bonus


def merge_bonus_maps(
    *maps: Mapping[tuple[int, int], float] | None,
) -> dict[tuple[int, int], float]:
    """Merge multiple soft attractor maps by taking the per-cell maximum (capped at 0.45)."""
    merged: dict[tuple[int, int], float] = {}
    for mp in maps:
        if not mp:
            continue
        for cell, val in mp.items():
            _set_max_bonus(merged, cell, val)
    return merged


__all__ = [
    "build_diff_pair_mirror_bonus",
    "build_waypoint_bonus_map",
    "merge_bonus_maps",
    "order_nets_with_diff_pairs",
]
