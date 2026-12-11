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

    return best_solution
