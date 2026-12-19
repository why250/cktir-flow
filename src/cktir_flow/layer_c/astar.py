"""Layer C: Orthogonal A* pairwise pathfinder."""
from __future__ import annotations

import heapq
import math
from collections import defaultdict
from collections.abc import Mapping

from .ortho_router import (
    _ASTAR_BEND_COST,
    _ASTAR_GRID,
    _ASTAR_MAX_EXPANSIONS,
    _ASTAR_STEP_COST,
    _ASTAR_WIRE_CROSS_COST,
    _segment_conflicts_prior_wires,
    _segment_hits_any_obstacle,
    _segment_hits_other_pin,
)

# Layer D -> Layer C routing-aesthetics feedback constants (mirrors layer_d.routing_aesthetics)
_PARALLEL_GAP_MIN = 0.5
_PARALLEL_GAP_MAX = 10.0
_ASTAR_PARALLEL_PROXIMITY_COST = 1.5
_SHORT_JOG_MIN = 2.0
_SHORT_JOG_MAX = 18.0
_ASTAR_SHORT_JOG_PENALTY = 1.5


def _astar_pair_orthogonal(
    start: tuple[float, float], goal: tuple[float, float], obstacles: list[tuple[float, float, float, float]],
    occupancy: dict[tuple[int, int], int], bounds: tuple[float, float, float, float], *,
    other_pins: list[tuple[float, float]] | None = None,
    prior_segs: list[tuple[float, float, float, float]] | None = None,
    aux_obstacles: list[tuple[float, float, float, float]] | None = None,
    history_cost: Mapping[tuple[int, int], float] | None = None, max_expansions: int = _ASTAR_MAX_EXPANSIONS,
    crossing_penalty_weight: float = _ASTAR_WIRE_CROSS_COST,
    preferred_cells: Mapping[tuple[int, int], float] | None = None,
    parallel_proximity_penalty: float | None = None,
) -> list[tuple[float, float]] | None:
    """State-aware orthogonal A* on 20px grid with off-grid pin snap stubs and legal perpendicular wire crossings."""
    step = _ASTAR_GRID
    _congested_retry = bool(history_cost) and max(history_cost.values(), default=0.0) >= 12.0
    par_pen = 0.0 if (parallel_proximity_penalty is None and _congested_retry) else (
        _ASTAR_PARALLEL_PROXIMITY_COST if parallel_proximity_penalty is None else parallel_proximity_penalty
    )
    opins = other_pins or []
    psegs = prior_segs or []
    aobs = aux_obstacles or []
    min_gx = int(bounds[0] // step) - 4
    min_gy = int(bounds[1] // step) - 4
    max_gx = int(bounds[2] // step) + 4
    max_gy = int(bounds[3] // step) + 4

    # Pre-rasterize unrelated pins & prior wire segments onto the 20px grid
    pin_cells: set[tuple[int, int]] = set()
    for px, py in opins:
        gx_p, gy_p = round(px / step), round(py / step)
        if abs(gx_p * step - px) <= 3.5 and abs(gy_p * step - py) <= 3.5:
            pin_cells.add((gx_p, gy_p))

    prior_h_cells: set[tuple[int, int]] = set()
    prior_v_cells: set[tuple[int, int]] = set()
    prior_end_cells: set[tuple[int, int]] = set()
    prior_h_segs: list[tuple[float, float, float]] = []  # (y, min_x, max_x)
    prior_v_segs: list[tuple[float, float, float]] = []  # (x, min_y, max_y)
    for ax1, ay1, ax2, ay2 in psegs:
        for ex, ey in ((ax1, ay1), (ax2, ay2)):
            gxe, gye = round(ex / step), round(ey / step)
            if abs(gxe * step - ex) <= 3.5 and abs(gye * step - ey) <= 3.5:
                prior_end_cells.add((gxe, gye))
        if abs(ay1 - ay2) < 0.5:
            lo_x, hi_x = min(ax1, ax2), max(ax1, ax2)
            prior_h_segs.append((ay1, lo_x, hi_x))
            gy_line = round(ay1 / step)
            if abs(gy_line * step - ay1) <= 3.5:
                for ix in range(math.floor((lo_x - 3.0) / step), math.ceil((hi_x + 3.0) / step) + 1):
                    prior_h_cells.add((ix, gy_line))
        elif abs(ax1 - ax2) < 0.5:
            lo_y, hi_y = min(ay1, ay2), max(ay1, ay2)
            prior_v_segs.append((ax1, lo_y, hi_y))
            gx_line = round(ax1 / step)
            if abs(gx_line * step - ax1) <= 3.5:
                for iy in range(math.floor((lo_y - 3.0) / step), math.ceil((hi_y + 3.0) / step) + 1):
                    prior_v_cells.add((gx_line, iy))

    prior_wire_cells = prior_h_cells | prior_v_cells

    def _stub_valid(pts: list[tuple[float, float]]) -> bool:
        for i in range(len(pts) - 1):
            x1, y1 = pts[i]
            x2, y2 = pts[i + 1]
            if abs(x1 - x2) < 0.5 and abs(y1 - y2) < 0.5:
                continue
            if _segment_hits_any_obstacle(x1, y1, x2, y2, obstacles, aobs):
                return False
            if _segment_hits_other_pin(x1, y1, x2, y2, opins):
                return False
            if _segment_conflicts_prior_wires(x1, y1, x2, y2, psegs):
                return False
        return True

    def _snap_candidates(
        pt: tuple[float, float],
    ) -> list[tuple[tuple[int, int], list[tuple[float, float]], int, float]]:
        """Return conflict-free (grid_cell, ortho_pts_from_pt_to_cell, end_dir, init_cost) candidates."""
        rx, ry = round(pt[0] / step), round(pt[1] / step)
        if abs(pt[0] - rx * step) < 0.5 and abs(pt[1] - ry * step) < 0.5:
            return [((rx, ry), [pt], -1, 0.0)]
        fx, fy = math.floor(pt[0] / step), math.floor(pt[1] / step)
        corners = sorted(
            {(fx, fy), (fx + 1, fy), (fx, fy + 1), (fx + 1, fy + 1)},
            key=lambda c: abs(c[0] * step - pt[0]) + abs(c[1] * step - pt[1]),
        )
        cands: list[tuple[tuple[int, int], list[tuple[float, float]], int, float]] = []
        for gx_c, gy_c in corners:
            if (gx_c, gy_c) in pin_cells or (gx_c, gy_c) in prior_end_cells:
                continue
            gp = (gx_c * step, gy_c * step)
            dist_cost = (abs(gp[0] - pt[0]) + abs(gp[1] - pt[1])) / step
            if abs(pt[0] - gp[0]) < 0.5:
                variants = [([pt, gp], 1, dist_cost)]
            elif abs(pt[1] - gp[1]) < 0.5:
                variants = [([pt, gp], 0, dist_cost)]
            else:
                variants = [
                    ([pt, (gp[0], pt[1]), gp], 1, dist_cost + _ASTAR_BEND_COST),
                    ([pt, (pt[0], gp[1]), gp], 0, dist_cost + _ASTAR_BEND_COST),
                ]
            for seg_pts, end_dir, cost in variants:
                if _stub_valid(seg_pts):
                    jog_pen = 0.0
                    if len(seg_pts) >= 3:
                        for idx in range(len(seg_pts) - 1):
                            seg_len = abs(seg_pts[idx + 1][0] - seg_pts[idx][0]) + abs(seg_pts[idx + 1][1] - seg_pts[idx][1])
                            if _SHORT_JOG_MIN <= seg_len <= _SHORT_JOG_MAX:
                                jog_pen += _ASTAR_SHORT_JOG_PENALTY
                    cands.append(((gx_c, gy_c), seg_pts, end_dir, cost + jog_pen))
        return cands

    start_cands = _snap_candidates(start)
    goal_cands = _snap_candidates(goal)
    if not start_cands or not goal_cands:
        return None

    # Map each goal grid cell to its best snap stub (reversed: grid_cell -> goal)
    goal_map: dict[tuple[int, int], list[tuple[list[tuple[float, float]], int]]] = defaultdict(list)
    for gcell, gpts, gdir, _gcost in sorted(goal_cands, key=lambda item: item[3]):
        # gpts goes goal -> gcell; reversed goes gcell -> goal; first outgoing dir from gcell is gdir
        goal_map[gcell].append((list(reversed(gpts)), gdir))
    goal_cells = list(goal_map.keys())

    pref_map = preferred_cells or {}
    heur_scale = 0.55 if pref_map else 1.0

    def _heur(cx: int, cy: int) -> float:
        return heur_scale * float(min(abs(gx_t - cx) + abs(gy_t - cy) for gx_t, gy_t in goal_cells))

    # Pre-rasterize blocked grid edges & perpendicular crossing counts for O(1) A* expansion
    blocked_h_edges: set[tuple[int, int]] = set()  # (min_gx, gy) for horizontal step (min_gx, gy)-(min_gx+1, gy)
    blocked_v_edges: set[tuple[int, int]] = set()  # (gx, min_gy) for vertical step (gx, min_gy)-(gx, min_gy+1)
    cross_h_edges: dict[tuple[int, int], int] = defaultdict(int)
    cross_v_edges: dict[tuple[int, int], int] = defaultdict(int)
    near_parallel_h_edges: set[tuple[int, int]] = set()
    near_parallel_v_edges: set[tuple[int, int]] = set()

    for box, inset in (*((b, 10.0) for b in obstacles), *((b, 1.0) for b in aobs)):
        ix1, iy1, ix2, iy2 = box[0] + inset, box[1] + inset, box[2] - inset, box[3] - inset
        if ix1 >= ix2 or iy1 >= iy2:
            continue
        gx_lo = max(min_gx, math.floor(ix1 / step))
        gx_hi = min(max_gx, math.ceil(ix2 / step))
        gy_lo = max(min_gy, math.floor(iy1 / step))
        gy_hi = min(max_gy, math.ceil(iy2 / step))
        for gy_i in range(gy_lo, gy_hi + 1):
            yf = gy_i * step
            if iy1 < yf < iy2:
                for gx_i in range(gx_lo, gx_hi):
                    if (gx_i + 1) * step > ix1 and gx_i * step < ix2:
                        blocked_h_edges.add((gx_i, gy_i))
        for gx_i in range(gx_lo, gx_hi + 1):
            xf = gx_i * step
            if ix1 < xf < ix2:
                for gy_i in range(gy_lo, gy_hi):
                    if (gy_i + 1) * step > iy1 and gy_i * step < iy2:
                        blocked_v_edges.add((gx_i, gy_i))

    for px, py in opins:
        gy_n = round(py / step)
        if abs(gy_n * step - py) <= 3.5:
            for gx_i in range(math.floor((px - 3.5) / step), math.floor((px + 3.5) / step) + 1):
                blocked_h_edges.add((gx_i, gy_n))
        gx_n = round(px / step)
        if abs(gx_n * step - px) <= 3.5:
            for gy_i in range(math.floor((py - 3.5) / step), math.floor((py + 3.5) / step) + 1):
                blocked_v_edges.add((gx_n, gy_i))

    for vx, vy1, vy2 in prior_v_segs:
        gx_lo = math.floor((vx - 3.0) / step)
        gx_hi = math.floor((vx + 3.0) / step)
        for ey in (vy1, vy2):
            gy_e = round(ey / step)
            if abs(gy_e * step - ey) <= 3.0:
                for gx_i in range(gx_lo, gx_hi + 1):
                    blocked_h_edges.add((gx_i, gy_e))
        gx_span = math.floor(vx / step)
        if gx_span * step + 0.5 < vx < (gx_span + 1) * step - 0.5:
            for gy_i in range(math.floor(vy1 / step), math.ceil(vy2 / step) + 1):
                if vy1 + 0.5 < gy_i * step < vy2 - 0.5:
                    cross_h_edges[(gx_span, gy_i)] += 1

    for hy, hx1, hx2 in prior_h_segs:
        gy_lo = math.floor((hy - 3.0) / step)
        gy_hi = math.floor((hy + 3.0) / step)
        for ex in (hx1, hx2):
            gx_e = round(ex / step)
            if abs(gx_e * step - ex) <= 3.0:
                for gy_i in range(gy_lo, gy_hi + 1):
                    blocked_v_edges.add((gx_e, gy_i))
        gy_span = math.floor(hy / step)
        if gy_span * step + 0.5 < hy < (gy_span + 1) * step - 0.5:
            for gx_i in range(math.floor(hx1 / step), math.ceil(hx2 / step) + 1):
                if hx1 + 0.5 < gx_i * step < hx2 - 0.5:
                    cross_v_edges[(gx_i, gy_span)] += 1

    if par_pen > 0.0:
        for hy, hx1, hx2 in prior_h_segs:
            if hx2 - hx1 < 2.0 * step - 0.5:
                continue
            gy_lo = max(min_gy, math.floor((hy - _PARALLEL_GAP_MAX) / step))
            gy_hi = min(max_gy, math.ceil((hy + _PARALLEL_GAP_MAX) / step))
            gx_lo = max(min_gx, math.floor((hx1 + 0.5) / step))
            gx_hi = min(max_gx - 1, math.ceil((hx2 - 0.5) / step) - 1)
            for gy_i in range(gy_lo, gy_hi + 1):
                gap = abs(gy_i * step - hy)
                if _PARALLEL_GAP_MIN < gap <= _PARALLEL_GAP_MAX:
                    for gx_i in range(gx_lo, gx_hi + 1):
                        if (gx_i + 1) * step > hx1 + 0.5 and gx_i * step < hx2 - 0.5:
                            near_parallel_h_edges.add((gx_i, gy_i))
        for vx, vy1, vy2 in prior_v_segs:
            if vy2 - vy1 < 2.0 * step - 0.5:
                continue
            gx_lo = max(min_gx, math.floor((vx - _PARALLEL_GAP_MAX) / step))
            gx_hi = min(max_gx, math.ceil((vx + _PARALLEL_GAP_MAX) / step))
            gy_lo = max(min_gy, math.floor((vy1 + 0.5) / step))
            gy_hi = min(max_gy - 1, math.ceil((vy2 - 0.5) / step) - 1)
            for gx_i in range(gx_lo, gx_hi + 1):
                gap = abs(gx_i * step - vx)
                if _PARALLEL_GAP_MIN < gap <= _PARALLEL_GAP_MAX:
                    for gy_i in range(gy_lo, gy_hi + 1):
                        if (gy_i + 1) * step > vy1 + 0.5 and gy_i * step < vy2 - 0.5:
                            near_parallel_v_edges.add((gx_i, gy_i))

    def _seg_blocked_and_cross_cost(ax: int, ay: int, bx: int, by: int, ndir: int) -> tuple[bool, float]:
        if (bx, by) in pin_cells or (bx, by) in prior_end_cells:
            return True, 0.0
        if ndir == 0:
            edge = (ax if ax < bx else bx, ay)
            if edge in blocked_h_edges or ((ax, ay) in prior_h_cells and (bx, by) in prior_h_cells):
                return True, 0.0
            crosses = cross_h_edges.get(edge, 0) + (1 if (bx, by) in prior_v_cells else 0)
            par_cost = par_pen if edge in near_parallel_h_edges else 0.0
            return False, crosses * min(crossing_penalty_weight, 5.0) + par_cost
        edge = (ax, ay if ay < by else by)
        if edge in blocked_v_edges or ((ax, ay) in prior_v_cells and (bx, by) in prior_v_cells):
            return True, 0.0
        crosses = cross_v_edges.get(edge, 0) + (1 if (bx, by) in prior_h_cells else 0)
        par_cost = par_pen if edge in near_parallel_v_edges else 0.0
        return False, crosses * min(crossing_penalty_weight, 5.0) + par_cost

    # Heap entries: (f_score, g_score, x, y, direction) where direction: 0=H, 1=V, -1=start
    open_heap: list[tuple[float, float, int, int, int]] = []
    best_g: dict[tuple[int, int, int], float] = {}
    came_from: dict[tuple[int, int, int], tuple[int, int, int]] = {}
    start_stub_by_state: dict[tuple[int, int, int], list[tuple[float, float]]] = {}

    for (sx, sy), s_pts, s_dir, s_cost in start_cands:
        st = (sx, sy, s_dir)
        if s_cost < best_g.get(st, float("inf")):
            best_g[st] = s_cost
            start_stub_by_state[st] = s_pts
            heapq.heappush(open_heap, (s_cost + _heur(sx, sy), s_cost, sx, sy, s_dir))

    expansions = 0
    goal_state: tuple[int, int, int] | None = None
    chosen_goal_stub: list[tuple[float, float]] = [goal]

    while open_heap and expansions < max_expansions:
        _f, g, cx, cy, cdir = heapq.heappop(open_heap)
        if g > best_g.get((cx, cy, cdir), float("inf")):
            continue
        if (cx, cy) in goal_map:
            matched_stub: list[tuple[float, float]] | None = None
            for g_pts, g_dir in goal_map[(cx, cy)]:
                # Never turn at (cx, cy) on top of a foreign wire cell
                if (
                    cdir != -1
                    and g_dir != -1
                    and g_dir != cdir
                    and ((cx, cy) in prior_wire_cells or occupancy.get((cx, cy), 0) > 0)
                ):
                    continue
                matched_stub = g_pts
                break
            if matched_stub is not None:
                goal_state = (cx, cy, cdir)
                chosen_goal_stub = matched_stub
                break
        expansions += 1

        cur_on_wire = (cx, cy) in prior_wire_cells or occupancy.get((cx, cy), 0) > 0
        for dx, dy, ndir in ((1, 0, 0), (-1, 0, 0), (0, 1, 1), (0, -1, 1)):
            nx, ny = cx + dx, cy + dy
            if nx < min_gx or nx > max_gx or ny < min_gy or ny > max_gy:
                continue
            # Wire pass-through invariant: never turn on top of a foreign-net conductor cell
            if cdir != -1 and ndir != cdir and cur_on_wire:
                continue
            blocked, cross_cost = _seg_blocked_and_cross_cost(cx, cy, nx, ny, ndir)
            if blocked:
                continue
            bend_cost = _ASTAR_BEND_COST if (cdir != -1 and ndir != cdir) else 0.0
            cong_cost = 2.0 * occupancy.get((nx, ny), 0) + (history_cost.get((nx, ny), 0.0) if history_cost else 0.0)
            step_cost = max(0.55, _ASTAR_STEP_COST - pref_map.get((nx, ny), 0.0)) if pref_map else _ASTAR_STEP_COST
            ng = g + step_cost + bend_cost + cross_cost + cong_cost
            nstate = (nx, ny, ndir)
            if ng < best_g.get(nstate, float("inf")):
                best_g[nstate] = ng
                came_from[nstate] = (cx, cy, cdir)
                nf = ng + _heur(nx, ny)
                heapq.heappush(open_heap, (nf, ng, nx, ny, ndir))

    if goal_state is None:
        return None

    # Reconstruct grid path
    raw_grid: list[tuple[int, int]] = []
    cur = goal_state
    while cur in came_from:
        raw_grid.append((cur[0], cur[1]))
        cur = came_from[cur]
    raw_grid.append((cur[0], cur[1]))
    raw_grid.reverse()
    start_stub = start_stub_by_state[cur]

    for pt in raw_grid:
        occupancy[pt] = occupancy.get(pt, 0) + 1

    # Assemble start snap stub + interior grid waypoints + goal snap stub
    pts: list[tuple[float, float]] = list(start_stub)
    for ix, iy in raw_grid[1:-1]:
        pts.append((ix * step, iy * step))
    if len(raw_grid) >= 2:
        pts.append((raw_grid[-1][0] * step, raw_grid[-1][1] * step))
    pts.extend(chosen_goal_stub[1:])

    # Ensure strictly orthogonal transitions & simplify collinear points
    ortho: list[tuple[float, float]] = [pts[0]]
    for pt in pts[1:]:
        prev = ortho[-1]
        if abs(prev[0] - pt[0]) >= 0.5 and abs(prev[1] - pt[1]) >= 0.5:
            ortho.append((pt[0], prev[1]))
        ortho.append(pt)

    simplified: list[tuple[float, float]] = [ortho[0]]
    for pt in ortho[1:]:
        if abs(pt[0] - simplified[-1][0]) < 0.5 and abs(pt[1] - simplified[-1][1]) < 0.5:
            continue
        if len(simplified) >= 2:
            p0, p1 = simplified[-2], simplified[-1]
            if (abs(p0[0] - p1[0]) < 0.5 and abs(p1[0] - pt[0]) < 0.5) or (
                abs(p0[1] - p1[1]) < 0.5 and abs(p1[1] - pt[1]) < 0.5
            ):
                simplified[-1] = pt
                continue
        simplified.append(pt)
    return simplified


