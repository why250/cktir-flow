"""Layer C: State-aware orthogonal A* ((gx, gy, incoming_dir)) + multi-pass Rip-up & Reroute."""
from __future__ import annotations

import heapq
from collections import defaultdict
from dataclasses import dataclass

from ..config import CrossingStyle, FlowConfig
from ..layer_a import Direction, GridPoint


@dataclass(frozen=True)
class RoutedNetPath:
    """Routed orthogonal grid path for a single net."""

    net_name: str
    points: tuple[GridPoint, ...]
    segments: tuple[tuple[float, float, float, float], ...]
    bends: int
    crossings: int
    svg_paths: tuple[str, ...]


def _compress_collinear(points: list[GridPoint]) -> list[GridPoint]:
    if len(points) <= 2:
        return points
    out: list[GridPoint] = [points[0]]
    for i in range(1, len(points) - 1):
        p0, p1, p2 = out[-1], points[i], points[i + 1]
        same_x = p0.gx == p1.gx == p2.gx
        same_y = p0.gy == p1.gy == p2.gy
        if not (same_x or same_y):
            out.append(p1)
    out.append(points[-1])
    return out


def _emit_svg_from_points(
    pts: list[GridPoint],
    *,
    grid_unit: int,
    crossing_cells: set[GridPoint],
    crossing_style: CrossingStyle,
    stroke: str = "#0284c7",
) -> tuple[list[tuple[float, float, float, float]], list[str]]:
    """Emit audit-safe pure M/L SVG path segments (with optional micro-polyline bridge hops)."""
    segs: list[tuple[float, float, float, float]] = []
    if len(pts) < 2:
        return segs, []

    if crossing_style is CrossingStyle.PLAIN or not crossing_cells:
        comp = _compress_collinear(pts)
        coords = [p.to_world(grid_unit) for p in comp]
        d_parts = [f"M {coords[0][0]:.1f} {coords[0][1]:.1f}"]
        for i in range(1, len(coords)):
            d_parts.append(f"L {coords[i][0]:.1f} {coords[i][1]:.1f}")
            segs.append((coords[i - 1][0], coords[i - 1][1], coords[i][0], coords[i][1]))
        return segs, [
            f'    <path d="{" ".join(d_parts)}" fill="none" stroke="{stroke}" '
            f'stroke-width="1.8" stroke-linecap="butt" stroke-linejoin="miter"/>'
        ]

    # Micro-polyline bridge hop (pure M/L segments, 100% compatible with _audit.py)
    world_pts: list[tuple[float, float]] = []
    for idx, p in enumerate(pts):
        wx, wy = p.to_world(grid_unit)
        if 0 < idx < len(pts) - 1 and p in crossing_cells:
            prev_p, next_p = pts[idx - 1], pts[idx + 1]
            if prev_p.gy == p.gy == next_p.gy:
                step = 1.0 if next_p.gx > prev_p.gx else -1.0
                world_pts.extend([(wx - 5.0 * step, wy), (wx - 3.0 * step, wy - 4.0), (wx + 3.0 * step, wy - 4.0), (wx + 5.0 * step, wy)])
                continue
        world_pts.append((wx, wy))

    d_parts = [f"M {world_pts[0][0]:.1f} {world_pts[0][1]:.1f}"]
    for i in range(1, len(world_pts)):
        d_parts.append(f"L {world_pts[i][0]:.1f} {world_pts[i][1]:.1f}")
        segs.append((world_pts[i - 1][0], world_pts[i - 1][1], world_pts[i][0], world_pts[i][1]))
    return segs, [
        f'    <path d="{" ".join(d_parts)}" fill="none" stroke="{stroke}" '
        f'stroke-width="1.8" stroke-linecap="butt" stroke-linejoin="miter"/>'
    ]


def route_point_to_point_state_astar(
    net_name: str,
    start: GridPoint,
    goal: GridPoint,
    *,
    blocked_cells: set[GridPoint],
    foreign_horiz: set[GridPoint],
    foreign_vert: set[GridPoint],
    history_cost: dict[GridPoint, float] | None = None,
    bounds: tuple[int, int, int, int] = (-40, -40, 240, 240),
    max_expansions: int = 8000,
    config: FlowConfig | None = None,
) -> RoutedNetPath | None:
    """State-aware orthogonal A* over (gx, gy, incoming_dir).

    Key invariant:
    - Entering a cell occupied by a perpendicular foreign wire is legal ONLY when continuing
      straight through that cell (turning or T-tapping on a pass-through cell is FORBIDDEN).
    """
    cfg = config or FlowConfig()
    hist = history_cost or {}
    min_gx, min_gy, max_gx, max_gy = bounds

    # State: (gx, gy, dir_index) where dir_index in {0:NONE, 1:LEFT, 2:RIGHT, 3:UP, 4:DOWN}
    dirs = (Direction.LEFT, Direction.RIGHT, Direction.UP, Direction.DOWN)
    dir_to_id = {d: i + 1 for i, d in enumerate(dirs)}

    # Priority queue: (f_score, g_score, gx, gy, dir_id)
    pq: list[tuple[float, float, int, int, int]] = [(float(start.manhattan(goal)), 0.0, start.gx, start.gy, 0)]
    best_g: dict[tuple[int, int, int], float] = {(start.gx, start.gy, 0): 0.0}
    came_from: dict[tuple[int, int, int], tuple[int, int, int]] = {}

    expansions = 0
    found_state: tuple[int, int, int] | None = None

    while pq and expansions < max_expansions:
        _, g_cur, cx, cy, cdir = heapq.heappop(pq)
        if (cx, cy) == (goal.gx, goal.gy):
            found_state = (cx, cy, cdir)
            break
        if g_cur > best_g.get((cx, cy, cdir), float("inf")) + 1e-9:
            continue
        expansions += 1

        cur_pt = GridPoint(cx, cy)
        # Enforce strict straight-through invariant when currently standing on a foreign crossing cell
        on_foreign_h = cur_pt in foreign_horiz and cur_pt != start
        on_foreign_v = cur_pt in foreign_vert and cur_pt != start

        for d in dirs:
            ndir = dir_to_id[d]
            is_horiz = d in (Direction.LEFT, Direction.RIGHT)
            # Forbid 180-degree reversal
            if cdir != 0 and dirs[cdir - 1].opposite() is d:
                continue
            # If currently on a foreign crossing cell, MUST continue straight (no turning / T-tap!)
            if (on_foreign_h or on_foreign_v) and cdir != 0 and ndir != cdir:
                continue

            nx, ny = cx + d.dx, cy + d.dy
            if nx < min_gx or nx > max_gx or ny < min_gy or ny > max_gy:
                continue
            npt = GridPoint(nx, ny)
            if npt != goal and npt in blocked_cells:
                continue

            # Check foreign wire collinearity vs perpendicular pass-through
            cross_pen = 0.0
            if npt != goal:
                if is_horiz and npt in foreign_horiz:
                    continue  # Collinear overlap with foreign wire forbidden
                if (not is_horiz) and npt in foreign_vert:
                    continue
                if is_horiz and npt in foreign_vert:
                    cross_pen = 6.0  # Legal perpendicular pass-through (straight only on next step)
                elif (not is_horiz) and npt in foreign_horiz:
                    cross_pen = 6.0

            bend_pen = 2.5 if (cdir != 0 and ndir != cdir) else 0.0
            step_cost = 1.0 + bend_pen + cross_pen + hist.get(npt, 0.0)
            ng = g_cur + step_cost
            nstate = (nx, ny, ndir)
            if ng < best_g.get(nstate, float("inf")):
                best_g[nstate] = ng
                came_from[nstate] = (cx, cy, cdir)
                nf = ng + float(npt.manhattan(goal))
                heapq.heappush(pq, (nf, ng, nx, ny, ndir))

    if found_state is None:
        return None

    # Reconstruct path
    rev_pts: list[GridPoint] = []
    cur: tuple[int, int, int] | None = found_state
    while cur is not None:
        rev_pts.append(GridPoint(cur[0], cur[1]))
        cur = came_from.get(cur)
    pts = list(reversed(rev_pts))

    crossing_cells = {
        p for p in pts[1:-1] if p in foreign_horiz or p in foreign_vert
    }
    comp = _compress_collinear(pts)
    bends = max(0, len(comp) - 2)
    segs, svg_paths = _emit_svg_from_points(
        pts,
        grid_unit=cfg.grid_unit,
        crossing_cells=crossing_cells,
        crossing_style=cfg.crossing_style,
    )
    return RoutedNetPath(
        net_name=net_name,
        points=tuple(pts),
        segments=tuple(segs),
        bends=bends,
        crossings=len(crossing_cells),
        svg_paths=tuple(svg_paths),
    )


def negotiate_ripup_reroute(
    nets: list[tuple[str, GridPoint, GridPoint]],
    *,
    blocked_cells: set[GridPoint],
    max_passes: int = 3,
    config: FlowConfig | None = None,
    history_out: dict[GridPoint, float] | None = None,
) -> dict[str, RoutedNetPath]:
    """Multi-pass congestion-negotiated Rip-up & Reroute over state-aware orthogonal A*."""
    cfg = config or FlowConfig()
    passes = max(2, max_passes)
    history: dict[GridPoint, float] = defaultdict(float)

    best_solution: dict[str, RoutedNetPath] = {}
    best_cost: tuple[int, int, int] = (10**9, 10**9, 10**9)

    net_order = sorted(nets, key=lambda item: (item[1].manhattan(item[2]), item[0]))

    for _pass_idx in range(passes):
        f_horiz: set[GridPoint] = set()
        f_vert: set[GridPoint] = set()
        cell_usage: dict[GridPoint, int] = defaultdict(int)
        cur_sol: dict[str, RoutedNetPath] = {}
        failed: list[tuple[str, GridPoint, GridPoint]] = []

        for net_name, start, goal in net_order:
            res = route_point_to_point_state_astar(
                net_name,
                start,
                goal,
                blocked_cells=blocked_cells,
                foreign_horiz=f_horiz,
                foreign_vert=f_vert,
                history_cost=history,
                config=cfg,
            )
            if res is None:
                failed.append((net_name, start, goal))
                continue
            cur_sol[net_name] = res
            pts = res.points
            for i in range(len(pts) - 1):
                p0, p1 = pts[i], pts[i + 1]
                cell_usage[p0] += 1
                if p0.gy == p1.gy:
                    f_horiz.add(p0)
                    f_horiz.add(p1)
                else:
                    f_vert.add(p0)
                    f_vert.add(p1)

        total_cross = sum(r.crossings for r in cur_sol.values())
        total_bends = sum(r.bends for r in cur_sol.values())
        cost_tuple = (len(failed), total_cross, total_bends)
        if cost_tuple < best_cost:
            best_cost = cost_tuple
            best_solution = cur_sol
        if len(failed) == 0 and total_cross == 0:
            break

        # Update congestion history and prioritize previously failed nets
        for pt, cnt in cell_usage.items():
            if cnt >= 2:
                history[pt] += 3.0 * (cnt - 1)
        failed_names = {f[0] for f in failed}
        net_order = failed + [n for n in net_order if n[0] not in failed_names]

    if history_out is not None:
        history_out.clear()
        history_out.update(history)
    return best_solution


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
