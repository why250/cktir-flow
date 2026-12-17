"""Layer C: McMurchie-Ebeling (1995) PathFinder negotiated-congestion orthogonal router."""
from __future__ import annotations

import heapq
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ..config import GRID_UNIT


@dataclass(frozen=True)
class PathFinderConfig:
    """Deterministic hyperparameters for PathFinder negotiated-congestion routing."""

    max_iterations: int = 8
    base_cost: float = 1.0
    bend_cost: float = 1.5
    present_factor_init: float = 1.0
    present_factor_mult: float = 1.5
    history_factor: float = 1.0
    crossing_cost: float = 4.0
    max_expansions: int = 6000
    cell_capacity: int = 1


@dataclass(frozen=True)
class PathFinderNetRoute:
    """Routed grid cells and world segments for a single net."""

    net_name: str
    cells: tuple[tuple[int, int], ...]
    segments: tuple[tuple[float, float, float, float], ...]
    wirelength: float
    bends: int


@dataclass(frozen=True)
class PathFinderResult:
    """Outcome of PathFinder negotiated-congestion routing with congestion heatmap."""

    routes: dict[str, PathFinderNetRoute]
    congestion_map: dict[tuple[int, int], float]  # (gx, gy) -> accumulated congestion score
    iterations: int
    remaining_overuse: int
    total_wirelength: float
    total_bends: int


def _world_to_grid(x: float, y: float, grid_unit: int) -> tuple[int, int]:
    return (int(round(x / grid_unit)), int(round(y / grid_unit)))


def _grid_to_world(gx: int, gy: int, grid_unit: int) -> tuple[float, float]:
    return (float(gx * grid_unit), float(gy * grid_unit))


def _compress_grid_path(cells: Sequence[tuple[int, int]]) -> list[tuple[int, int]]:
    if len(cells) <= 2:
        return list(cells)
    out: list[tuple[int, int]] = [cells[0]]
    for i in range(1, len(cells) - 1):
        p0, p1, p2 = out[-1], cells[i], cells[i + 1]
        if (p0[0] == p1[0] == p2[0]) or (p0[1] == p1[1] == p2[1]):
            continue
        out.append(p1)
    out.append(cells[-1])
    return out


def _cells_to_segments(
    cells: Sequence[tuple[int, int]],
    grid_unit: int,
) -> tuple[tuple[tuple[float, float, float, float], ...], float, int]:
    if len(cells) < 2:
        return (), 0.0, 0
    comp = _compress_grid_path(cells)
    segs: list[tuple[float, float, float, float]] = []
    total_len = 0.0
    for i in range(len(comp) - 1):
        x1, y1 = _grid_to_world(comp[i][0], comp[i][1], grid_unit)
        x2, y2 = _grid_to_world(comp[i + 1][0], comp[i + 1][1], grid_unit)
        segs.append((x1, y1, x2, y2))
        total_len += abs(x2 - x1) + abs(y2 - y1)
    bends = max(0, len(segs) - 1)
    return tuple(segs), round(total_len, 4), bends


def _astar_pathfinder_segment(
    start: tuple[int, int],
    goal: tuple[int, int],
    *,
    blocked: set[tuple[int, int]],
    occupancy: Mapping[tuple[int, int], int],
    history: Mapping[tuple[int, int], float],
    present_fac: float,
    bounds: tuple[int, int, int, int],
    cfg: PathFinderConfig,
) -> list[tuple[int, int]]:
    """Find minimum negotiated-congestion orthogonal path between two grid cells."""
    if start == goal:
        return [start]

    min_gx, min_gy, max_gx, max_gy = bounds
    # Directions: 0=NONE, 1=E, 2=W, 3=S, 4=N
    moves = ((1, 0, 1), (-1, 0, 2), (0, 1, 3), (0, -1, 4))
    h0 = float(abs(start[0] - goal[0]) + abs(start[1] - goal[1]))
    pq: list[tuple[float, float, int, int, int]] = [(h0, 0.0, start[0], start[1], 0)]
    best_g: dict[tuple[int, int, int], float] = {(start[0], start[1], 0): 0.0}
    parent: dict[tuple[int, int, int], tuple[int, int, int]] = {}

    expansions = 0
    best_end: tuple[int, int, int] | None = None

    while pq and expansions < cfg.max_expansions:
        _f, g, gx, gy, prev_d = heapq.heappop(pq)
        state = (gx, gy, prev_d)
        if g > best_g.get(state, float("inf")) + 1e-9:
            continue
        if (gx, gy) == goal:
            best_end = state
            break
        expansions += 1

        for dx, dy, d_id in moves:
            nx, ny = gx + dx, gy + dy
            if not (min_gx <= nx <= max_gx and min_gy <= ny <= max_gy):
                continue
            nxt_pt = (nx, ny)
            if nxt_pt in blocked and nxt_pt != goal and nxt_pt != start:
                continue

            # McMurchie-Ebeling negotiated congestion cell cost: (b(n) + h(n)) * p(n)
            occ = occupancy.get(nxt_pt, 0)
            overuse = max(0, (occ + 1) - cfg.cell_capacity)
            p_n = 1.0 + present_fac * float(overuse)
            h_n = history.get(nxt_pt, 0.0)
            turn_pen = cfg.bend_cost if (prev_d != 0 and prev_d != d_id) else 0.0
            step_cost = (cfg.base_cost + h_n) * p_n + turn_pen
            ng = g + step_cost

            nxt_state = (nx, ny, d_id)
            if ng < best_g.get(nxt_state, float("inf")) - 1e-9:
                best_g[nxt_state] = ng
                parent[nxt_state] = state
                heur = float(abs(nx - goal[0]) + abs(ny - goal[1])) * cfg.base_cost
                heapq.heappush(pq, (ng + heur, ng, nx, ny, d_id))

    if best_end is None:
        # Deterministic L-fallback when search budget exhausted
        return [start, (goal[0], start[1]), goal]

    path: list[tuple[int, int]] = []
    cur: tuple[int, int, int] | None = best_end
    while cur is not None:
        path.append((cur[0], cur[1]))
        cur = parent.get(cur)
    path.reverse()
    return path


def route_nets_pathfinder(
    net_pins: Mapping[str, Sequence[tuple[float, float]]],
    obstacles: Sequence[tuple[float, float, float, float]] = (),
    *,
    grid_unit: int = GRID_UNIT,
    config: PathFinderConfig | None = None,
) -> PathFinderResult:
    """Route multiple nets using McMurchie-Ebeling PathFinder negotiated congestion.

    In each iteration:
    1. Rip up each net (decrementing its cell occupancy) and re-route its multi-pin tree
       under current ``(b(n) + h(n)) * p(n)`` costs.
    2. After all nets are routed, update historical congestion ``h(n) += h_fac * overuse(n)``
       and escalate ``present_fac *= present_factor_mult``.
    3. Terminate immediately when ``remaining_overuse == 0`` (exact legal convergence) or
       ``max_iterations`` is reached.
    """
    cfg = config or PathFinderConfig()
    grid_nets: dict[str, list[tuple[int, int]]] = {}
    all_pts: list[tuple[int, int]] = []

    for net_name in sorted(net_pins):
        raw_pts = net_pins[net_name]
        uniq = list(dict.fromkeys(_world_to_grid(p[0], p[1], grid_unit) for p in raw_pts))
        if len(uniq) >= 2:
            grid_nets[net_name] = uniq
            all_pts.extend(uniq)

    if not grid_nets:
        return PathFinderResult(
            routes={},
            congestion_map={},
            iterations=0,
            remaining_overuse=0,
            total_wirelength=0.0,
            total_bends=0,
        )

    # Rasterize obstacle boxes onto grid cells
    blocked: set[tuple[int, int]] = set()
    for x1, y1, x2, y2 in obstacles:
        gx1 = int(round((x1 + 2.0) / grid_unit))
        gx2 = int(round((x2 - 2.0) / grid_unit))
        gy1 = int(round((y1 + 2.0) / grid_unit))
        gy2 = int(round((y2 - 2.0) / grid_unit))
        for gx in range(min(gx1, gx2), max(gx1, gx2) + 1):
            for gy in range(min(gy1, gy2), max(gy1, gy2) + 1):
                blocked.add((gx, gy))
                all_pts.append((gx, gy))

    pad = 6
    bounds = (
        min(p[0] for p in all_pts) - pad,
        min(p[1] for p in all_pts) - pad,
        max(p[0] for p in all_pts) + pad,
        max(p[1] for p in all_pts) + pad,
    )

    # Order nets deterministically by ascending HPWL (short local nets first)
    def _net_hpwl(pts: list[tuple[int, int]]) -> int:
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return (max(xs) - min(xs)) + (max(ys) - min(ys))

    net_order = sorted(grid_nets.keys(), key=lambda n: (_net_hpwl(grid_nets[n]), n))

    occupancy: dict[tuple[int, int], int] = defaultdict(int)
    history: dict[tuple[int, int], float] = defaultdict(float)
    net_cell_sets: dict[str, set[tuple[int, int]]] = {}
    net_paths: dict[str, list[tuple[int, int]]] = {}

    present_fac = cfg.present_factor_init
    iterations = 0
    remaining_overuse = 0

    for it in range(1, max(1, cfg.max_iterations) + 1):
        iterations = it
        for net_name in net_order:
            # Rip up previous route of this net
            prev_cells = net_cell_sets.get(net_name)
            if prev_cells:
                for c in prev_cells:
                    occupancy[c] = max(0, occupancy[c] - 1)
                    if occupancy[c] == 0:
                        occupancy.pop(c, None)

            pins = grid_nets[net_name]
            # Connect pins sequentially via Prim-like nearest-connected-pin order
            connected = [pins[0]]
            unconnected = list(pins[1:])
            full_path: list[tuple[int, int]] = [pins[0]]
            used_cells: set[tuple[int, int]] = {pins[0]}

            while unconnected:
                best_pair = min(
                    (
                        (abs(u[0] - v[0]) + abs(u[1] - v[1]), u, v)
                        for u in connected
                        for v in unconnected
                    ),
                    key=lambda item: (item[0], item[1], item[2]),
                )
                _, src, dst = best_pair
                seg_path = _astar_pathfinder_segment(
                    src,
                    dst,
                    blocked=blocked,
                    occupancy=occupancy,
                    history=history,
                    present_fac=present_fac,
                    bounds=bounds,
                    cfg=cfg,
                )
                full_path.extend(seg_path[1:] if full_path and seg_path[0] == full_path[-1] else seg_path)
                used_cells.update(seg_path)
                connected.append(dst)
                unconnected.remove(dst)

            net_paths[net_name] = full_path
            net_cell_sets[net_name] = used_cells
            for c in used_cells:
                occupancy[c] += 1

        # Count overused cells (excluding shared pin endpoints)
        pin_cells = {p for pts in grid_nets.values() for p in pts}
        overused_cells = [
            (cell, occ - cfg.cell_capacity)
            for cell, occ in occupancy.items()
            if occ > cfg.cell_capacity and cell not in pin_cells
        ]
        remaining_overuse = sum(ov for _, ov in overused_cells)

        # Update historical congestion penalty
        for cell, ov in overused_cells:
            history[cell] += cfg.history_factor * float(ov)

        if remaining_overuse == 0:
            break
        present_fac *= cfg.present_factor_mult

    # Build final structured routes and congestion heatmap
    routes: dict[str, PathFinderNetRoute] = {}
    total_wl = 0.0
    total_bends = 0
    for net_name in sorted(net_paths):
        segs, wl, bends = _cells_to_segments(net_paths[net_name], grid_unit)
        total_wl += wl
        total_bends += bends
        routes[net_name] = PathFinderNetRoute(
            net_name=net_name,
            cells=tuple(net_paths[net_name]),
            segments=segs,
            wirelength=wl,
            bends=bends,
        )

    congestion_map: dict[tuple[int, int], float] = {}
    for cell in set(history.keys()) | set(occupancy.keys()):
        score = history.get(cell, 0.0) + max(0, occupancy.get(cell, 0) - cfg.cell_capacity)
        if score > 0.0:
            congestion_map[cell] = round(score, 4)

    return PathFinderResult(
        routes=routes,
        congestion_map=congestion_map,
        iterations=iterations,
        remaining_overuse=remaining_overuse,
        total_wirelength=round(total_wl, 4),
        total_bends=total_bends,
    )


__all__ = [
    "PathFinderConfig",
    "PathFinderNetRoute",
    "PathFinderResult",
    "route_nets_pathfinder",
]
