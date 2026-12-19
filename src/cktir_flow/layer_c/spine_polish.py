"""Layer C: Collinear spine routing polish for multi-pin same-axis nets."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence

from .ortho_geom import (
    _count_perp_crossings,
    _segment_conflicts_prior_wires,
    _segment_hits_any_obstacle,
    _segment_hits_other_pin,
)


def _segs_clear(
    segs: Sequence[tuple[float, float, float, float]],
    obstacles: Sequence[tuple[float, float, float, float]],
    aux_obstacles: Sequence[tuple[float, float, float, float]],
    other_pins: Sequence[tuple[float, float]],
    prior_segs: Sequence[tuple[float, float, float, float]],
) -> bool:
    for x1, y1, x2, y2 in segs:
        if abs(x2 - x1) < 0.5 and abs(y2 - y1) < 0.5:
            continue
        if _segment_hits_any_obstacle(x1, y1, x2, y2, obstacles, aux_obstacles):
            return False
        if _segment_hits_other_pin(x1, y1, x2, y2, other_pins):
            return False
        if _segment_conflicts_prior_wires(x1, y1, x2, y2, prior_segs):
            return False
    return True


def _normalize_other_pins(
    other_pins: Sequence[tuple[float, float]] | set[tuple[int, int]],
) -> list[tuple[float, float]]:
    return [(float(p[0]), float(p[1])) for p in other_pins]


def try_collinear_spine_route(
    pins: Sequence[tuple[float, float]],
    obstacles: Sequence[tuple[float, float, float, float]],
    prior_hv: tuple[list[tuple[float, float, float]], list[tuple[float, float, float]]],
    other_pins: Sequence[tuple[float, float]] | set[tuple[int, int]],
    *,
    crossing_penalty: float = 12.0,
    aux_obstacles: Sequence[tuple[float, float, float, float]] = (),
    prior_segs: Sequence[tuple[float, float, float, float]] = (),
) -> tuple[list[tuple[float, float, float, float]], list[tuple[float, float]]] | None:
    """Route a 3..8 pin net around an obstacle-free horizontal collinear pin spine (e.g. current-mirror gates).

    Connects collinear horizontal pins with a 0-bend spine, links collinear vertical/horizontal
    off-spine pins directly, and taps each remaining off-spine branch cleanly into the spine.
    Returns ``(segments, junction_dots)`` when completely obstacle-clear with minimal crossings.
    """
    if not (3 <= len(pins) <= 8):
        return None
    opins = _normalize_other_pins(other_pins)
    ph, pv = prior_hv
    max_xings = 1 if crossing_penalty >= 16.0 else 2

    # Group pins by y-level (within 0.5 px)
    levels: list[list[tuple[float, float]]] = []
    for pt in pins:
        placed = False
        for grp in levels:
            if abs(pt[1] - grp[0][1]) < 0.5:
                grp.append(pt)
                placed = True
                break
        if not placed:
            levels.append([pt])

    # Evaluate candidate horizontal spines with >= 2 collinear pins and >= 1 off-spine pin
    best_res: tuple[tuple[int, int, float], list[tuple[float, float, float, float]], list[tuple[float, float]]] | None = None
    for grp in levels:
        if len(grp) < 2 or len(grp) == len(pins):
            continue
        spine_pts = sorted(grp, key=lambda p: p[0])
        spine_y = spine_pts[0][1]
        sx_lo, sx_hi = spine_pts[0][0], spine_pts[-1][0]
        if sx_hi - sx_lo < 10.0:
            continue
        spine_seg = (sx_lo, spine_y, sx_hi, spine_y)
        if not _segs_clear([spine_seg], obstacles, aux_obstacles, opins, prior_segs):
            continue
        if _count_perp_crossings([spine_seg], ph, pv) > max_xings:
            continue

        off_pts = [p for p in pins if abs(p[1] - spine_y) >= 0.5]
        # Prefer spines whose off-spine pins sit on the same side or outside the spine interior
        segs: list[tuple[float, float, float, float]] = [spine_seg]
        juncs: list[tuple[float, float]] = []
        # Any interior spine pins get a junction dot if a branch joins them; start with interior spine pts
        for sp in spine_pts[1:-1]:
            juncs.append(sp)

        # Group off-spine pins that can link directly with 0-bend vertical or horizontal segments
        n_off = len(off_pts)
        parent = list(range(n_off))

        def _find(i: int, par: list[int] = parent) -> int:
            while par[i] != i:
                par[i] = par[par[i]]
                i = par[i]
            return i

        # 1) Direct 0-bend vertical stacks (e.g., aligned XM3.D - XM1.D)
        off_segs: list[tuple[float, float, float, float]] = []
        for i in range(n_off):
            for j in range(i + 1, n_off):
                if _find(i) == _find(j):
                    continue
                p1, p2 = off_pts[i], off_pts[j]
                if abs(p1[0] - p2[0]) < 0.5:
                    cand = (p1[0], p1[1], p2[0], p2[1])
                    if _segs_clear([cand], obstacles, aux_obstacles, opins, prior_segs):
                        off_segs.append(cand)
                        parent[_find(i)] = _find(j)
        # 2) Direct 0-bend horizontal links (e.g., port:ibias - XM6.D)
        for i in range(n_off):
            for j in range(i + 1, n_off):
                if _find(i) == _find(j):
                    continue
                p1, p2 = off_pts[i], off_pts[j]
                if abs(p1[1] - p2[1]) < 0.5:
                    cand = (p1[0], p1[1], p2[0], p2[1])
                    if _segs_clear([cand], obstacles, aux_obstacles, opins, prior_segs):
                        off_segs.append(cand)
                        parent[_find(i)] = _find(j)

        segs.extend(off_segs)

        # 3) Tap each off-spine component into the horizontal spine
        comps: dict[int, list[tuple[float, float]]] = defaultdict(list)
        for i, pt in enumerate(off_pts):
            comps[_find(i)].append(pt)

        ok = True
        for comp_pts in comps.values():
            best_tap: tuple[tuple[int, int, int, float], list[tuple[float, float, float, float]], list[tuple[float, float]]] | None = None
            # Candidate anchor points on this component: component pins + offset tap points along vertical stack segments
            tap_origins: list[tuple[tuple[float, float], bool]] = [(pt, False) for pt in comp_pts]
            for seg in off_segs:
                x1, y1, x2, y2 = seg
                if abs(x1 - x2) < 0.5 and any(abs(x1 - pt[0]) < 0.5 and min(y1, y2) - 0.5 <= pt[1] <= max(y1, y2) + 0.5 for pt in comp_pts):
                    ylo, yhi = (y1, y2) if y1 < y2 else (y2, y1)
                    # Near the end closest to spine_y (e.g. 20 px below XM3.D along XM3.D-XM1.D)
                    if spine_y < ylo and ylo + 20.0 < yhi - 8.0:
                        tap_origins.append(((x1, ylo + 20.0), True))
                    elif spine_y > yhi and yhi - 20.0 > ylo + 8.0:
                        tap_origins.append(((x1, yhi - 20.0), True))

            # Candidate x positions along the spine for L-taps (endpoints, midpoint, and clear offsets near endpoints)
            span = sx_hi - sx_lo
            tap_xs: list[float] = [round((sx_lo + sx_hi) * 0.5, 1)]
            if span >= 40.0:
                tap_xs.extend([round(sx_lo + 20.0, 1), round(sx_hi - 20.0, 1)])
            tap_xs.extend([sx_lo, sx_hi])

            for orig, is_interior_orig in tap_origins:
                ox, oy = orig
                # Option A: 0-bend perpendicular drop directly into spine if sx_lo <= ox <= sx_hi
                if sx_lo - 0.5 <= ox <= sx_hi + 0.5:
                    cseg = [(ox, oy, ox, spine_y)]
                    if _segs_clear(cseg, obstacles, aux_obstacles, opins, prior_segs):
                        xings = _count_perp_crossings(cseg, ph, pv)
                        if xings <= max_xings:
                            tj: list[tuple[float, float]] = []
                            if sx_lo + 0.5 < ox < sx_hi - 0.5:
                                tj.append((ox, spine_y))
                            if is_interior_orig:
                                tj.append(orig)
                            key = (xings, 0, 0, abs(spine_y - oy))
                            if best_tap is None or key < best_tap[0]:
                                best_tap = (key, cseg, tj)
                # Option B: 1-bend L-tap: horizontal from orig to (tx, oy), then vertical to (tx, spine_y)
                for tx in tap_xs:
                    if abs(tx - ox) < 0.5:
                        continue
                    cseg = [(ox, oy, tx, oy), (tx, oy, tx, spine_y)]
                    if _segs_clear(cseg, obstacles, aux_obstacles, opins, prior_segs):
                        xings = _count_perp_crossings(cseg, ph, pv)
                        if xings <= max_xings:
                            tj = []
                            if sx_lo + 0.5 < tx < sx_hi - 0.5:
                                tj.append((tx, spine_y))
                            if is_interior_orig or any(
                                abs(s[1] - s[3]) < 0.5 and abs(s[1] - oy) < 0.5 and (abs(s[0] - ox) < 0.5 or abs(s[2] - ox) < 0.5)
                                for s in off_segs
                            ):
                                tj.append(orig)
                            is_mid_tap = sx_lo + 0.5 < tx < sx_hi - 0.5
                            tlen = abs(tx - ox) + abs(spine_y - oy)
                            key = (xings, 1, 0 if is_mid_tap else 1, tlen)
                            if best_tap is None or key < best_tap[0]:
                                best_tap = (key, cseg, tj)

            if best_tap is None:
                ok = False
                break
            segs.extend(best_tap[1])
            juncs.extend(best_tap[2])

        if not ok:
            continue
        tot_xings = _count_perp_crossings(segs, ph, pv)
        if tot_xings > max_xings + 1:
            continue
        tot_len = sum(abs(x2 - x1) + abs(y2 - y1) for x1, y1, x2, y2 in segs)
        score = (tot_xings, len(segs), tot_len)
        if best_res is None or score < best_res[0]:
            best_res = (score, segs, juncs)

    if best_res is None:
        return None
    return best_res[1], best_res[2]

