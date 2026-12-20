"""Layer C: Direct orthogonal 0/1-bend routing and segment clearance helpers."""
from __future__ import annotations


def _segments_collinear_overlap(
    s1: tuple[float, float, float, float],
    s2: tuple[float, float, float, float],
    tol: float = 1.5,
) -> bool:
    """Return True if two orthogonal segments overlap along the same line."""
    x1, y1, x2, y2 = s1
    a1, b1, a2, b2 = s2
    h1 = abs(y1 - y2) <= tol
    h2 = abs(b1 - b2) <= tol
    if h1 and h2 and abs(y1 - b1) <= tol:
        lo1, hi1 = min(x1, x2), max(x1, x2)
        lo2, hi2 = min(a1, a2), max(a1, a2)
        return min(hi1, hi2) - max(lo1, lo2) > tol
    v1 = abs(x1 - x2) <= tol
    v2 = abs(a1 - a2) <= tol
    if v1 and v2 and abs(x1 - a1) <= tol:
        lo1, hi1 = min(y1, y2), max(y1, y2)
        lo2, hi2 = min(b1, b2), max(b1, b2)
        return min(hi1, hi2) - max(lo1, lo2) > tol
    return False


def _segment_is_clear(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    *,
    obstacles: list[tuple[float, float, float, float]],
    aux_obstacles: list[tuple[float, float, float, float]],
    other_pins: list[tuple[float, float]],
    prior_segs: list[tuple[float, float, float, float]],
) -> bool:
    """Verify an orthogonal segment clears all device/aux obstacles, foreign pins, and collinear foreign wires."""
    if abs(x1 - x2) <= 1e-6 and abs(y1 - y2) <= 1e-6:
        return True
    min_x, max_x = min(x1, x2), max(x1, x2)
    min_y, max_y = min(y1, y2), max(y1, y2)

    from .ortho_router import segment_hits_box as _segment_hits_box

    for box in obstacles:
        if _segment_hits_box(x1, y1, x2, y2, box, inset=4.0):
            return False
    for box in aux_obstacles:
        if _segment_hits_box(x1, y1, x2, y2, box, inset=0.0):
            return False
    for ox, oy in other_pins:
        if abs(y1 - y2) <= 1.0:
            if abs(oy - y1) <= 2.5 and (min_x - 2.0 <= ox <= max_x + 2.0):
                return False
        elif abs(x1 - x2) <= 1.0 and abs(ox - x1) <= 2.5 and (min_y - 2.0 <= oy <= max_y + 2.0):
            return False
    cand = (x1, y1, x2, y2)
    for ps in prior_segs:
        if _segments_collinear_overlap(cand, ps):
            return False
        # Forbid foreign segment endpoints from touching the candidate segment (T-short)
        a1, b1, a2, b2 = ps
        for fx, fy in ((a1, b1), (a2, b2)):
            if abs(y1 - y2) <= 1.0:
                if abs(fy - y1) <= 2.0 and (min_x - 2.0 <= fx <= max_x + 2.0):
                    return False
            elif abs(x1 - x2) <= 1.0 and abs(fx - x1) <= 2.0 and (min_y - 2.0 <= fy <= max_y + 2.0):
                return False
    return True


def _corner_hits_prior(cx: float, cy: float, prior_segs: list[tuple[float, float, float, float]], tol: float = 2.0) -> bool:
    for a1, b1, a2, b2 in prior_segs:
        if abs(b1 - b2) <= tol:
            if abs(cy - b1) <= tol and (min(a1, a2) - tol <= cx <= max(a1, a2) + tol):
                return True
        elif abs(a1 - a2) <= tol and abs(cx - a1) <= tol and (min(b1, b2) - tol <= cy <= max(b1, b2) + tol):
            return True
    return False


def try_direct_orthogonal_route(
    pts: list[tuple[float, float]],
    *,
    obstacles: list[tuple[float, float, float, float]],
    aux_obstacles: list[tuple[float, float, float, float]],
    other_pins: list[tuple[float, float]],
    prior_segs: list[tuple[float, float, float, float]],
    stroke: str = "#0369a1",
) -> tuple[list[str], float, int, list[tuple[float, float, float, float]]] | None:
    """Attempt a clean 0-bend straight line or 1-bend L-route for 2-pin or collinear nets."""
    uniq = list(dict.fromkeys((round(x, 2), round(y, 2)) for x, y in pts))
    if len(uniq) < 2:
        return None

    # 1. All pins collinear horizontally or vertically -> single 0-bend straight wire
    if all(abs(p[0] - uniq[0][0]) <= 1.0 for p in uniq):
        x = uniq[0][0]
        ys = sorted(p[1] for p in uniq)
        if _segment_is_clear(
            x, ys[0], x, ys[-1],
            obstacles=obstacles, aux_obstacles=aux_obstacles,
            other_pins=other_pins, prior_segs=prior_segs,
        ):
            seg = (x, ys[0], x, ys[-1])
            svg = (
                f'    <path d="M {x:.1f} {ys[0]:.1f} L {x:.1f} {ys[-1]:.1f}" '
                f'fill="none" stroke="{stroke}" stroke-width="1.6" '
                f'stroke-linecap="butt" stroke-linejoin="miter"/>'
            )
            return [svg], abs(ys[-1] - ys[0]), 0, [seg]

    if all(abs(p[1] - uniq[0][1]) <= 1.0 for p in uniq):
        y = uniq[0][1]
        xs = sorted(p[0] for p in uniq)
        if _segment_is_clear(
            xs[0], y, xs[-1], y,
            obstacles=obstacles, aux_obstacles=aux_obstacles,
            other_pins=other_pins, prior_segs=prior_segs,
        ):
            seg = (xs[0], y, xs[-1], y)
            svg = (
                f'    <path d="M {xs[0]:.1f} {y:.1f} L {xs[-1]:.1f} {y:.1f}" '
                f'fill="none" stroke="{stroke}" stroke-width="1.6" '
                f'stroke-linecap="butt" stroke-linejoin="miter"/>'
            )
            return [svg], abs(xs[-1] - xs[0]), 0, [seg]

    # 2. 2-pin net -> pick lowest-crossing clear 1-bend L-route (delegate if >= 2 crossings)
    if len(uniq) == 2:
        from .ortho_router import _count_perp_crossings, _index_prior_hv
        (x1, y1), (x2, y2) = uniq
        ph, pv = _index_prior_hv(prior_segs)
        best: tuple[int, float, float, list[tuple[float, float, float, float]]] | None = None
        for cx, cy in ((x2, y1), (x1, y2)):
            if _corner_hits_prior(cx, cy, prior_segs):
                continue
            if _segment_is_clear(x1, y1, cx, cy, obstacles=obstacles, aux_obstacles=aux_obstacles, other_pins=other_pins, prior_segs=prior_segs) and _segment_is_clear(cx, cy, x2, y2, obstacles=obstacles, aux_obstacles=aux_obstacles, other_pins=other_pins, prior_segs=prior_segs):
                segs = [(x1, y1, cx, cy), (cx, cy, x2, y2)]
                xings = _count_perp_crossings(segs, ph, pv)
                if best is None or xings < best[0]:
                    best = (xings, cx, cy, segs)
        if best is not None:
            _x, cx, cy, segs = best
            length = abs(cx - x1) + abs(cy - y1) + abs(x2 - cx) + abs(y2 - cy)
            svg = f'    <path d="M {x1:.1f} {y1:.1f} L {cx:.1f} {cy:.1f} L {x2:.1f} {y2:.1f}" fill="none" stroke="{stroke}" stroke-width="1.6" stroke-linecap="butt" stroke-linejoin="miter"/>'
            return [svg], length, 1, segs
    return None


from .router_detour import straighten_u_detours_in_path  # noqa: E402, F401
