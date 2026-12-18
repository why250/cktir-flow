"""Layer C: Direct-shot 0/1-bend orthogonal routing polish and low-fanout stub restraint."""
from __future__ import annotations

from collections.abc import Sequence

from .ortho_router import (
    _count_perp_crossings,
    _is_bias_or_control_net,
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


def try_direct_or_l_route(
    pins: Sequence[tuple[float, float]],
    obstacles: Sequence[tuple[float, float, float, float]],
    prior_hv: tuple[list[tuple[float, float, float]], list[tuple[float, float, float]]],
    other_pins: Sequence[tuple[float, float]] | set[tuple[int, int]],
    *,
    crossing_penalty: float = 12.0,
    aux_obstacles: Sequence[tuple[float, float, float, float]] = (),
    prior_segs: Sequence[tuple[float, float, float, float]] = (),
) -> list[tuple[float, float, float, float]] | None:
    """Attempt a clean 0-bend straight shot or 1-bend L-route for 2-pin or collinear 3-pin nets.

    Unlike the legacy diagonal ``hits_direct`` guard, each orthogonal L-elbow is tested
    independently against obstacles, unrelated pins, and prior collinear wires, avoiding
    unnecessary 3-segment trunk detours whenever a clean 0/1-bend path exists.
    """
    if len(pins) not in (2, 3):
        return None
    opins = _normalize_other_pins(other_pins)
    ph, pv = prior_hv
    max_xings = 2 if crossing_penalty >= 16.0 else 3

    if len(pins) == 2:
        (x1, y1), (x2, y2) = pins
        # 1. 0-bend collinear straight shot
        if abs(x1 - x2) < 0.5 or abs(y1 - y2) < 0.5:
            direct = [(x1, y1, x2, y2)]
            if _segs_clear(direct, obstacles, aux_obstacles, opins, prior_segs) and _count_perp_crossings(direct, ph, pv) <= max_xings:
                return direct
            return None

        # 2. Evaluate both 1-bend L-elbows independently (no diagonal obstacle false reject)
        vh = [(x1, y1, x1, y2), (x1, y2, x2, y2)]
        hv = [(x1, y1, x2, y1), (x2, y1, x2, y2)]
        candidates: list[tuple[int, int, list[tuple[float, float, float, float]]]] = []
        if _segs_clear(vh, obstacles, aux_obstacles, opins, prior_segs):
            candidates.append((_count_perp_crossings(vh, ph, pv), 0, vh))
        if _segs_clear(hv, obstacles, aux_obstacles, opins, prior_segs):
            candidates.append((_count_perp_crossings(hv, ph, pv), 1, hv))
        if not candidates:
            return None
        candidates.sort(key=lambda item: (item[0], item[1]))
        best_x, _, best_segs = candidates[0]
        return best_segs if best_x <= max_xings else None

    # 3-pin fast path: two pins share Y (horizontal spine) or share X (vertical spine)
    p0, p1, p2 = pins
    for a, b, c in ((p0, p1, p2), (p0, p2, p1), (p1, p2, p0)):
        if abs(a[1] - b[1]) < 0.5:
            y_spine = a[1]
            x_lo, x_hi = min(a[0], b[0], c[0]), max(a[0], b[0], c[0])
            segs = [(x_lo, y_spine, x_hi, y_spine)]
            if abs(c[1] - y_spine) >= 0.5:
                segs.append((c[0], c[1], c[0], y_spine))
            if _segs_clear(segs, obstacles, aux_obstacles, opins, prior_segs) and _count_perp_crossings(segs, ph, pv) <= 2:
                return segs
        elif abs(a[0] - b[0]) < 0.5:
            x_spine = a[0]
            y_lo, y_hi = min(a[1], b[1], c[1]), max(a[1], b[1], c[1])
            segs = [(x_spine, y_lo, x_spine, y_hi)]
            if abs(c[0] - x_spine) >= 0.5:
                segs.append((c[0], c[1], x_spine, c[1]))
            if _segs_clear(segs, obstacles, aux_obstacles, opins, prior_segs) and _count_perp_crossings(segs, ph, pv) <= 2:
                return segs
    return None


def should_promote_signal_stub(
    net_name: str,
    pin_coords: Sequence[tuple[float, float]],
    span_x: float,
    crossings: int,
    *,
    span_threshold: float,
) -> bool:
    """Restrain low-fanout short signal nets from being broken into floating stub pills."""
    if span_threshold <= 0.0 or len(pin_coords) < 2:
        return False
    if not _is_bias_or_control_net(net_name):
        return False
    if len(pin_coords) < 3 and span_x < span_threshold and crossings < 5:
        return False
    return crossings >= 4 and (span_x >= span_threshold * 0.65 or crossings >= 5)


def _project_point_to_ortho_seg(
    pt: tuple[float, float],
    seg: tuple[float, float, float, float],
) -> tuple[float, float, bool]:
    """Return (proj_x, proj_y, is_strict_interior) of ``pt`` onto an orthogonal segment."""
    px, py = pt
    x1, y1, x2, y2 = seg
    if abs(y1 - y2) <= 0.5:
        lo, hi = (x1, x2) if x1 <= x2 else (x2, x1)
        qx = min(hi, max(lo, px))
        return qx, y1, (lo + 0.5 < qx < hi - 0.5)
    if abs(x1 - x2) <= 0.5:
        lo, hi = (y1, y2) if y1 <= y2 else (y2, y1)
        qy = min(hi, max(lo, py))
        return x1, qy, (lo + 0.5 < qy < hi - 0.5)
    d1 = abs(px - x1) + abs(py - y1)
    d2 = abs(px - x2) + abs(py - y2)
    return (x1, y1, False) if d1 <= d2 else (x2, y2, False)


def try_best_steiner_direct_tap(
    connected_pts: Sequence[tuple[float, float]],
    tree_segs: Sequence[tuple[float, float, float, float]],
    remaining_pts: Sequence[tuple[float, float]],
    obstacles: Sequence[tuple[float, float, float, float]],
    prior_hv: tuple[list[tuple[float, float, float]], list[tuple[float, float, float]]],
    other_pins: Sequence[tuple[float, float]] | set[tuple[int, int]],
    *,
    crossing_penalty: float = 12.0,
    aux_obstacles: Sequence[tuple[float, float, float, float]] = (),
    prior_segs: Sequence[tuple[float, float, float, float]] = (),
) -> tuple[tuple[float, float], tuple[float, float], list[tuple[float, float]], bool] | None:
    """Find the shortest clear 0-bend perpendicular T-drop or 1-bend L-tap from any remaining pin to the routed tree."""
    opins = _normalize_other_pins(other_pins)
    ph, pv = prior_hv
    max_xings = 1 if crossing_penalty >= 16.0 else 2
    # Pad device boxes slightly on the right/bottom where device value labels sit,
    # while skipping boxes that own either endpoint of the candidate tap.
    def _tap_clear(
        cand_segs: Sequence[tuple[float, float, float, float]],
        end_a: tuple[float, float],
        end_b: tuple[float, float],
    ) -> bool:
        if not _segs_clear(cand_segs, obstacles, aux_obstacles, opins, prior_segs):
            return False
        label_boxes = [
            (bx1 - 2.0, by1 - 2.0, bx2 + 28.0, by2 + 12.0)
            for (bx1, by1, bx2, by2) in obstacles
            if not (bx1 - 6.0 <= end_a[0] <= bx2 + 6.0 and by1 - 6.0 <= end_a[1] <= by2 + 6.0)
            and not (bx1 - 6.0 <= end_b[0] <= bx2 + 6.0 and by1 - 6.0 <= end_b[1] <= by2 + 6.0)
        ]
        return all(
            not _segment_hits_any_obstacle(x1, y1, x2, y2, (), label_boxes)
            for x1, y1, x2, y2 in cand_segs
            if abs(x2 - x1) >= 0.5 or abs(y2 - y1) >= 0.5
        )

    best: tuple[int, float, int, tuple[float, float], tuple[float, float], list[tuple[float, float]], bool] | None = None

    for dst in remaining_pts:
        dx, dy = dst
        # 1. Pure 0-bend perpendicular T-drops onto existing tree segments (adds 0 bends!)
        for seg in tree_segs:
            qx, qy, interior = _project_point_to_ortho_seg(dst, seg)
            if abs(qx - dx) < 0.5 and abs(qy - dy) < 0.5:
                continue
            if abs(qx - dx) < 0.5 or abs(qy - dy) < 0.5:
                s = [(qx, qy, dx, dy)]
                if _tap_clear(s, (qx, qy), dst):
                    xings = _count_perp_crossings(s, ph, pv)
                    if xings <= max_xings:
                        dist = abs(qx - dx) + abs(qy - dy)
                        cand = (0, dist + xings * 40.0, xings, (qx, qy), dst, [(qx, qy), dst], interior)
                        if best is None or cand < best:
                            best = cand
        # 2. Clean 0-bend or 1-bend tap to existing tree vertices
        for src in connected_pts:
            sx, sy = src
            dist = abs(sx - dx) + abs(sy - dy)
            if abs(sx - dx) < 0.5 or abs(sy - dy) < 0.5:
                s = [(sx, sy, dx, dy)]
                if _tap_clear(s, src, dst):
                    xings = _count_perp_crossings(s, ph, pv)
                    if xings <= max_xings:
                        cand = (0, dist + xings * 40.0, xings, src, dst, [src, dst], False)
                        if best is None or cand < best:
                            best = cand
            elif dist <= 260.0:
                for mid in ((sx, dy), (dx, sy)):
                    s = [(sx, sy, mid[0], mid[1]), (mid[0], mid[1], dx, dy)]
                    if _tap_clear(s, src, dst):
                        xings = _count_perp_crossings(s, ph, pv)
                        if xings == 0:
                            cand = (1, dist, 0, src, dst, [src, mid, dst], False)
                            if best is None or cand < best:
                                best = cand
    if best is None:
        return None
    return best[3], best[4], best[5], best[6]
