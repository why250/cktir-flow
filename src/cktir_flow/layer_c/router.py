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

    from .ortho_geom import _segment_hits_box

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
        from .ortho_geom import _count_perp_crossings, _index_prior_hv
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


def straighten_u_detours_in_path(
    w_lines: list[str],
    *,
    obstacles: list[tuple[float, float, float, float]],
    aux_obstacles: list[tuple[float, float, float, float]],
    other_pins: list[tuple[float, float]],
    prior_segs: list[tuple[float, float, float, float]],
) -> tuple[list[str], float, int, list[tuple[float, float, float, float]]] | None:
    """Collapse redundant 3-segment U-detours (off-grid micro-jogs) in single-path SVG routes."""
    import re

    if not w_lines:
        return None
    path_idxs = [i for i, ln in enumerate(w_lines) if "<path " in ln and ' d="' in ln]
    if len(path_idxs) != 1:
        return None
    idx = path_idxs[0]
    line = w_lines[idx]
    m = re.search(r'd="([^"]+)"', line)
    if not m:
        return None
    d_str = m.group(1)

    # Split into M-subpaths
    raw_subs = [s.strip() for s in re.split(r"(?=M\s)", d_str.strip()) if s.strip()]
    new_subs: list[str] = []
    all_segs: list[tuple[float, float, float, float]] = []
    total_len = 0.0
    total_bends = 0
    changed = False

    parsed_subs: list[list[tuple[float, float]]] = []
    for sub in raw_subs:
        nums = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", sub)]
        if len(nums) < 4 or len(nums) % 2 != 0:
            return None
        parsed_subs.append([(nums[k], nums[k + 1]) for k in range(0, len(nums), 2)])

    # Collect all endpoints across subpaths so T-junction anchors are never displaced
    all_endpoints: list[tuple[float, float]] = [
        pt for sub_pts in parsed_subs for pt in (sub_pts[0], sub_pts[-1])
    ]

    def _has_junction_on_span(span_pts: list[tuple[float, float]], sub_start: tuple[float, float], sub_end: tuple[float, float]) -> bool:
        for ep in all_endpoints:
            if (abs(ep[0] - sub_start[0]) <= 1.0 and abs(ep[1] - sub_start[1]) <= 1.0) or (
                abs(ep[0] - sub_end[0]) <= 1.0 and abs(ep[1] - sub_end[1]) <= 1.0
            ):
                continue
            for idx_s in range(len(span_pts) - 1):
                a, b = span_pts[idx_s], span_pts[idx_s + 1]
                if (
                    min(a[0], b[0]) - 2.0 <= ep[0] <= max(a[0], b[0]) + 2.0
                    and min(a[1], b[1]) - 2.0 <= ep[1] <= max(a[1], b[1]) + 2.0
                ):
                    return True
        return False

    for pts in parsed_subs:
        sub_start, sub_end = pts[0], pts[-1]
        # Iteratively collapse 4-point U-detours (2 bends -> 0) and Z-staircases (2 bends -> 1 L-corner)
        improved = True
        while improved and len(pts) >= 4:
            improved = False
            for k in range(len(pts) - 3):
                if _has_junction_on_span(pts[k : k + 4], sub_start, sub_end):
                    continue
                p0, p3 = pts[k], pts[k + 3]
                if (abs(p0[0] - p3[0]) <= 1.0 or abs(p0[1] - p3[1]) <= 1.0) and _segment_is_clear(
                    p0[0], p0[1], p3[0], p3[1],
                    obstacles=obstacles, aux_obstacles=aux_obstacles,
                    other_pins=other_pins, prior_segs=prior_segs,
                ):
                    pts = [*pts[: k + 1], *pts[k + 3 :]]
                    improved = True
                    changed = True
                    break
                # Z-staircase -> 1-bend L collapse (strictly reduces bend count by 1)
                for cx, cy in ((p3[0], p0[1]), (p0[0], p3[1])):
                    if _corner_hits_prior(cx, cy, prior_segs):
                        continue
                    if _segment_is_clear(
                        p0[0], p0[1], cx, cy,
                        obstacles=obstacles, aux_obstacles=aux_obstacles,
                        other_pins=other_pins, prior_segs=prior_segs,
                    ) and _segment_is_clear(
                        cx, cy, p3[0], p3[1],
                        obstacles=obstacles, aux_obstacles=aux_obstacles,
                        other_pins=other_pins, prior_segs=prior_segs,
                    ):
                        pts = [*pts[: k + 1], (cx, cy), *pts[k + 3 :]]
                        improved = True
                        changed = True
                        break
                if improved:
                    break
        # Also collapse any 3-point collinear redundancy
        comp: list[tuple[float, float]] = [pts[0]]
        for p in pts[1:]:
            if abs(p[0] - comp[-1][0]) <= 1e-3 and abs(p[1] - comp[-1][1]) <= 1e-3:
                continue
            if len(comp) >= 2:
                a, b = comp[-2], comp[-1]
                if (abs(a[0] - b[0]) <= 1e-3 and abs(b[0] - p[0]) <= 1e-3) or (
                    abs(a[1] - b[1]) <= 1e-3 and abs(b[1] - p[1]) <= 1e-3
                ):
                    comp[-1] = p
                    changed = True
                    continue
            comp.append(p)

        sub_d = f"M {comp[0][0]:.1f} {comp[0][1]:.1f} " + " ".join(
            f"L {px:.1f} {py:.1f}" for px, py in comp[1:]
        )
        new_subs.append(sub_d)
        for k in range(len(comp) - 1):
            a, b = comp[k], comp[k + 1]
            all_segs.append((a[0], a[1], b[0], b[1]))
            total_len += abs(b[0] - a[0]) + abs(b[1] - a[1])
        total_bends += max(0, len(comp) - 2)

    if not changed:
        return None
    new_d = " ".join(new_subs)
    new_lines = list(w_lines)
    new_lines[idx] = line[: m.start(1)] + new_d + line[m.end(1) :]
    return new_lines, total_len, total_bends, all_segs
