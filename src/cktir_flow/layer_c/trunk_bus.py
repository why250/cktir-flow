"""Layer C: 2D Orthogonal Trunk-and-Branch Bus Router for high-fanout multi-pin signal nets."""
from __future__ import annotations

from collections.abc import Sequence

from ..config import GRID_UNIT
from .ortho_router import (
    _count_perp_crossings,
    _segment_conflicts_prior_wires,
    _segment_hits_any_obstacle,
    _segment_hits_other_pin,
)


def _has_foreign_t_touch(
    segs: Sequence[tuple[float, float, float, float]],
    prior_segs: Sequence[tuple[float, float, float, float]],
    tol: float = 1.6,
) -> bool:
    """Return True if any segment endpoint touches a foreign prior wire (or vice versa)."""
    for x1, y1, x2, y2 in segs:
        for px1, py1, px2, py2 in prior_segs:
            for ex, ey in ((x1, y1), (x2, y2)):
                if abs(py1 - py2) < 0.5 and abs(ey - py1) <= tol and min(px1, px2) - tol <= ex <= max(px1, px2) + tol:
                    return True
                if abs(px1 - px2) < 0.5 and abs(ex - px1) <= tol and min(py1, py2) - tol <= ey <= max(py1, py2) + tol:
                    return True
            for ex, ey in ((px1, py1), (px2, py2)):
                if abs(y1 - y2) < 0.5 and abs(ey - y1) <= tol and min(x1, x2) - tol <= ex <= max(x1, x2) + tol:
                    return True
                if abs(x1 - x2) < 0.5 and abs(ex - x1) <= tol and min(y1, y2) - tol <= ey <= max(y1, y2) + tol:
                    return True
    return False


def _segs_strictly_clear(
    segs: Sequence[tuple[float, float, float, float]],
    obstacles: Sequence[tuple[float, float, float, float]],
    aux_obstacles: Sequence[tuple[float, float, float, float]],
    other_pins: Sequence[tuple[float, float]],
    prior_segs: Sequence[tuple[float, float, float, float]],
) -> bool:
    obs = list(obstacles)
    aobs = list(aux_obstacles)
    opins = list(other_pins)
    psegs = list(prior_segs)
    for x1, y1, x2, y2 in segs:
        if _segment_hits_any_obstacle(x1, y1, x2, y2, obs, aobs):
            return False
        if opins and _segment_hits_other_pin(x1, y1, x2, y2, opins):
            return False
        if psegs and _segment_conflicts_prior_wires(x1, y1, x2, y2, psegs):
            return False
    return not (psegs and _has_foreign_t_touch(segs, psegs))


def _build_h_trunk(
    uniq: Sequence[tuple[float, float]], trunk_y: float
) -> tuple[list[tuple[float, float, float, float]], list[tuple[float, float]], float, int]:
    """Build horizontal spine at ``trunk_y`` with straight vertical drop-offs to every pin."""
    xs = [p[0] for p in uniq]
    min_x, max_x = min(xs), max(xs)
    segs: list[tuple[float, float, float, float]] = []
    junctions: list[tuple[float, float]] = []
    if max_x - min_x >= 0.5:
        segs.append((min_x, trunk_y, max_x, trunk_y))
    total_len = max(0.0, max_x - min_x)
    bends = 0
    seen_drop_x: dict[float, list[float]] = {}
    for px, py in uniq:
        if abs(py - trunk_y) >= 0.5:
            seen_drop_x.setdefault(round(px, 1), []).append(py)
    for rx, pys in sorted(seen_drop_x.items()):
        lo_y = min(min(pys), trunk_y)
        hi_y = max(max(pys), trunk_y)
        segs.append((rx, lo_y, rx, hi_y))
        total_len += hi_y - lo_y
        bends += 1
        if min_x + 0.5 < rx < max_x - 0.5:
            junctions.append((rx, trunk_y))
    return segs, junctions, total_len, bends


def _build_v_trunk(
    uniq: Sequence[tuple[float, float]], trunk_x: float
) -> tuple[list[tuple[float, float, float, float]], list[tuple[float, float]], float, int]:
    """Build vertical spine at ``trunk_x`` with straight horizontal taps to every pin."""
    ys = [p[1] for p in uniq]
    min_y, max_y = min(ys), max(ys)
    segs: list[tuple[float, float, float, float]] = []
    junctions: list[tuple[float, float]] = []
    if max_y - min_y >= 0.5:
        segs.append((trunk_x, min_y, trunk_x, max_y))
    total_len = max(0.0, max_y - min_y)
    bends = 0
    seen_tap_y: dict[float, list[float]] = {}
    for px, py in uniq:
        if abs(px - trunk_x) >= 0.5:
            seen_tap_y.setdefault(round(py, 1), []).append(px)
    for ry, pxs in sorted(seen_tap_y.items()):
        lo_x = min(min(pxs), trunk_x)
        hi_x = max(max(pxs), trunk_x)
        segs.append((lo_x, ry, hi_x, ry))
        total_len += hi_x - lo_x
        bends += 1
        if min_y + 0.5 < ry < max_y - 0.5:
            junctions.append((trunk_x, ry))
    return segs, junctions, total_len, bends


def try_orthogonal_trunk_bus_route(
    pins: Sequence[tuple[float, float]],
    obstacles: Sequence[tuple[float, float, float, float]],
    prior_hv: tuple[list[tuple[float, float, float]], list[tuple[float, float, float]]],
    other_pins: Sequence[tuple[float, float]],
    *,
    crossing_penalty: float = 12.0,
    aux_obstacles: Sequence[tuple[float, float, float, float]] = (),
    prior_segs: Sequence[tuple[float, float, float, float]] = (),
    stroke: str = "#0284c7",
    grid_unit: int = GRID_UNIT,
) -> tuple[list[str], float, int, list[tuple[float, float, float, float]]] | None:
    """Route a 3..18 pin high-fanout net via an obstacle-free horizontal OR vertical bus trunk.

    Evaluates both horizontal spines (with vertical drop-offs) and vertical spines (with
    horizontal taps) across pin levels, median axes, and clear outer channels, returning
    the lowest-cost valid bus trunk with exact T-junction dots.
    """
    uniq: list[tuple[float, float]] = []
    for pt in pins:
        if not any(abs(pt[0] - u[0]) < 0.5 and abs(pt[1] - u[1]) < 0.5 for u in uniq):
            uniq.append((round(pt[0], 1), round(pt[1], 1)))
    if not (3 <= len(uniq) <= 18):
        return None

    xs = sorted(p[0] for p in uniq)
    ys = sorted(p[1] for p in uniq)
    med_x = xs[len(xs) // 2]
    med_y = ys[len(ys) // 2]
    step = float(max(10, grid_unit))

    cand_ys: list[float] = [med_y]
    for d in (-step, step, -2 * step, 2 * step, -3 * step, 3 * step):
        cand_ys.append(round((med_y + d) / step) * step)
    cand_ys.extend([ys[0] - step, ys[-1] + step, ys[0] - 2 * step, ys[-1] + 2 * step])
    for py in sorted({p[1] for p in uniq}):
        cand_ys.append(py)
    if obstacles:
        top_y = min(b[1] for b in obstacles)
        bot_y = max(b[3] for b in obstacles)
        cand_ys.extend([top_y - 24.0, bot_y + 24.0, top_y - 44.0, bot_y + 44.0])

    cand_xs: list[float] = [med_x]
    for d in (-step, step, -2 * step, 2 * step, -3 * step, 3 * step):
        cand_xs.append(round((med_x + d) / step) * step)
    cand_xs.extend([xs[0] - step, xs[-1] + step, xs[0] - 2 * step, xs[-1] + 2 * step])
    for px in sorted({p[0] for p in uniq}):
        cand_xs.append(px)
    if obstacles:
        left_x = min(b[0] for b in obstacles)
        right_x = max(b[2] for b in obstacles)
        cand_xs.extend([left_x - 24.0, right_x + 24.0, left_x - 44.0, right_x + 44.0])

    ph, pv = prior_hv
    max_xings = max(3, len(uniq) // 2)
    best_cost: float | None = None
    best_pack: tuple[list[tuple[float, float, float, float]], list[tuple[float, float]], float, int] | None = None

    seen_y: set[float] = set()
    for cy in cand_ys:
        ry = round(cy, 1)
        if ry in seen_y:
            continue
        seen_y.add(ry)
        segs, juncs, tlen, bends = _build_h_trunk(uniq, ry)
        if not segs or not _segs_strictly_clear(segs, obstacles, aux_obstacles, other_pins, prior_segs):
            continue
        xings = _count_perp_crossings(segs, ph, pv) if (ph or pv) else 0
        if xings > max_xings:
            continue
        cost = xings * crossing_penalty + bends * 4.0 + tlen * 0.05
        if best_cost is None or cost < best_cost:
            best_cost = cost
            best_pack = (segs, juncs, tlen, bends)

    seen_x: set[float] = set()
    for cx in cand_xs:
        rx = round(cx, 1)
        if rx in seen_x:
            continue
        seen_x.add(rx)
        segs, juncs, tlen, bends = _build_v_trunk(uniq, rx)
        if not segs or not _segs_strictly_clear(segs, obstacles, aux_obstacles, other_pins, prior_segs):
            continue
        xings = _count_perp_crossings(segs, ph, pv) if (ph or pv) else 0
        if xings > max_xings:
            continue
        cost = xings * crossing_penalty + bends * 4.0 + tlen * 0.05
        if best_cost is None or cost < best_cost:
            best_cost = cost
            best_pack = (segs, juncs, tlen, bends)

    if best_pack is None:
        return None

    segs, juncs, tlen, bends = best_pack
    svg_lines: list[str] = [
        f'    <path d="M {x1:.1f} {y1:.1f} L {x2:.1f} {y2:.1f}" fill="none" stroke="{stroke}" '
        f'stroke-width="1.8" stroke-linecap="butt" stroke-linejoin="miter"/>'
        for x1, y1, x2, y2 in segs
    ]
    for jx, jy in sorted(set(juncs)):
        svg_lines.append(f'    <circle cx="{jx:.1f}" cy="{jy:.1f}" r="2.6" fill="{stroke}"/>')
    return svg_lines, round(tlen, 1), bends, segs


__all__ = ["try_orthogonal_trunk_bus_route"]
