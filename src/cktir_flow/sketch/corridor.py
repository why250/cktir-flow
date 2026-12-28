"""Bounded read-only single-net orthogonal A* corridor router on Lambda = 10*Z^2."""
from __future__ import annotations

import heapq
from dataclasses import dataclass

from .types import GRID_STEP, BBox, GuardViolation, Point, Segment


@dataclass(frozen=True)
class FrozenObstacles:
    """Immutable snapshot of placed keepouts, foreign pins, existing wires, and marker T-bars."""

    keepouts: tuple[tuple[str, BBox], ...] = ()
    foreign_pins: tuple[tuple[str, Point], ...] = ()
    existing_wires: tuple[tuple[str, Segment], ...] = ()
    marker_bars: tuple[tuple[str, Segment], ...] = ()


def _pt_in_box_strict(px: int, py: int, box: BBox) -> bool:
    return box[0] < px < box[2] and box[1] < py < box[3]


def _step_hits_keepout(a: Point, b: Point, box: BBox, endpoints: set[Point]) -> bool:
    if a in endpoints or b in endpoints:
        return False
    x1, y1, x2, y2 = min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])
    if x1 == x2:
        return box[0] < x1 < box[2] and y1 < box[3] and box[1] < y2
    return box[1] < y1 < box[3] and x1 < box[2] and box[0] < x2


def _colinear_overlap_foreign(a: Point, b: Point, seg: Segment) -> bool:
    ax1, ay1, ax2, ay2 = min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])
    bx1, by1, bx2, by2 = min(seg[0], seg[2]), min(seg[1], seg[3]), max(seg[0], seg[2]), max(seg[1], seg[3])
    if ay1 == ay2 and by1 == by2 and ay1 == by1:
        return ax1 < bx2 and bx1 < ax2
    if ax1 == ax2 and bx1 == bx2 and ax1 == bx1:
        return ay1 < by2 and by1 < ay2
    return False


def _ortho_crossing(a: Point, b: Point, seg: Segment) -> bool:
    ax1, ay1, ax2, ay2 = min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])
    bx1, by1, bx2, by2 = min(seg[0], seg[2]), min(seg[1], seg[3]), max(seg[0], seg[2]), max(seg[1], seg[3])
    if ay1 == ay2 and bx1 == bx2:
        hit_x = (ax1 < bx1 <= ax2) if b[0] > a[0] else (ax1 <= bx1 < ax2)
        return hit_x and by1 < ay1 < by2
    if ax1 == ax2 and by1 == by2:
        hit_y = (ay1 < by1 <= ay2) if b[1] > a[1] else (ay1 <= by1 < ay2)
        return hit_y and bx1 < ax1 < bx2
    return False


def _hits_marker_bar(a: Point, b: Point, bar: Segment) -> bool:
    ax1, ay1, ax2, ay2 = min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])
    bx1, by1, bx2, by2 = min(bar[0], bar[2]), min(bar[1], bar[3]), max(bar[0], bar[2]), max(bar[1], bar[3])
    if ay1 == ay2 and by1 == by2:
        return ay1 == by1 and ax1 < bx2 and bx1 < ax2
    if ax1 == ax2 and by1 == by2:
        return bx1 < ax1 < bx2 and ay1 <= by1 <= ay2
    if ax1 == ax2 and bx1 == bx2:
        return ax1 == bx1 and ay1 < by2 and by1 < ay2
    if ay1 == ay2 and bx1 == bx2:
        return by1 < ay1 < by2 and ax1 <= bx1 <= ax2
    return False


def _nearest_blocker_ref(src: Point, dst: Point, keepouts: tuple[tuple[str, BBox], ...]) -> str | None:
    if not keepouts:
        return None
    mx, my = (src[0] + dst[0]) // 2, (src[1] + dst[1]) // 2
    return min(
        keepouts,
        key=lambda item: (
            (item[1][0] - mx if mx < item[1][0] else (mx - item[1][2] if mx > item[1][2] else 0))
            + (item[1][1] - my if my < item[1][1] else (my - item[1][3] if my > item[1][3] else 0)),
            item[0],
        ),
    )[0]


def _adjacent_parallel_foreign(a: Point, b: Point, seg: Segment) -> bool:
    ax1, ay1, ax2, ay2 = min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])
    bx1, by1, bx2, by2 = min(seg[0], seg[2]), min(seg[1], seg[3]), max(seg[0], seg[2]), max(seg[1], seg[3])
    if ay1 == ay2 and by1 == by2 and abs(ay1 - by1) == GRID_STEP:
        return ax1 < bx2 and bx1 < ax2
    if ax1 == ax2 and bx1 == bx2 and abs(ax1 - bx1) == GRID_STEP:
        return ay1 < by2 and by1 < ay2
    return False


def _compress_path(pts: list[Point]) -> tuple[Segment, ...]:
    if len(pts) < 2:
        return ()
    segs: list[Segment] = []
    sx, sy = pts[0]
    px, py = pts[1]
    for nx, ny in pts[2:]:
        if (sx == px == nx) or (sy == py == ny):
            px, py = nx, ny
        else:
            segs.append((sx, sy, px, py))
            sx, sy, px, py = px, py, nx, ny
    if (sx, sy) != (px, py):
        segs.append((sx, sy, px, py))
    return tuple(segs)


def is_segment_clear(a: Point, b: Point, obstacles: FrozenObstacles, net: str, endpoints: set[Point]) -> bool:
    """Return True if orthogonal segment ``a -> b`` avoids keepouts, foreign pins, and foreign overlaps."""
    if a == b:
        return True
    if a[0] != b[0] and a[1] != b[1]:
        return False
    x1, y1, x2, y2 = min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])
    for _, kb in obstacles.keepouts:
        if _step_hits_keepout(a, b, kb, endpoints):
            return False
        if (a not in endpoints and _pt_in_box_strict(a[0], a[1], kb)) or (b not in endpoints and _pt_in_box_strict(b[0], b[1], kb)):
            return False
    for pnet, pt in obstacles.foreign_pins:
        if pnet != net and pt not in endpoints and x1 <= pt[0] <= x2 and y1 <= pt[1] <= y2:
            return False
    if any(mnet != net and _hits_marker_bar(a, b, bar) for mnet, bar in obstacles.marker_bars):
        return False
    return all(not (wnet != net and _colinear_overlap_foreign(a, b, seg)) for wnet, seg in obstacles.existing_wires)


def suggest_clear_via(src: Point, dst: Point, obstacles: FrozenObstacles, net: str) -> Point | None:
    """Return a clean 10*Z^2 waypoint candidate around obstacles to help recover from CORRIDOR_UNROUTABLE."""
    endpoints = {src, dst}
    kx1 = min((b[0] for _, b in obstacles.keepouts), default=min(src[0], dst[0]))
    ky1 = min((b[1] for _, b in obstacles.keepouts), default=min(src[1], dst[1]))
    kx2 = max((b[2] for _, b in obstacles.keepouts), default=max(src[0], dst[0]))
    ky2 = max((b[3] for _, b in obstacles.keepouts), default=max(src[1], dst[1]))
    top_y = ((ky1 - 20) // GRID_STEP) * GRID_STEP
    bot_y = ((ky2 + 20 + GRID_STEP - 1) // GRID_STEP) * GRID_STEP
    left_x = ((kx1 - 20) // GRID_STEP) * GRID_STEP
    right_x = ((kx2 + 20 + GRID_STEP - 1) // GRID_STEP) * GRID_STEP
    cands: list[Point] = [
        (dst[0], src[1]), (src[0], dst[1]),
        (src[0], top_y), (dst[0], top_y), (src[0], bot_y), (dst[0], bot_y),
        (left_x, src[1]), (left_x, dst[1]), (right_x, src[1]), (right_x, dst[1]),
    ]
    fpins = {pt for pnet, pt in obstacles.foreign_pins if pnet != net and pt not in endpoints}
    kboxes = [b for _, b in obstacles.keepouts]
    best: tuple[int, Point] | None = None
    for pt in cands:
        if pt in endpoints or pt in fpins or any(_pt_in_box_strict(pt[0], pt[1], kb) for kb in kboxes):
            continue
        ok_src = (pt[0] == src[0] or pt[1] == src[1]) and is_segment_clear(src, pt, obstacles, net, endpoints)
        ok_dst = (pt[0] == dst[0] or pt[1] == dst[1]) and is_segment_clear(pt, dst, obstacles, net, endpoints)
        if ok_src or ok_dst:
            score = (0 if (ok_src and ok_dst) else 1000) + abs(pt[0] - src[0]) + abs(pt[1] - src[1]) + abs(pt[0] - dst[0]) + abs(pt[1] - dst[1])
            if best is None or score < best[0]:
                best = (score, pt)
    return best[1] if best is not None else None


def route_bounded_corridor(
    src: Point,
    dst: Point,
    *,
    obstacles: FrozenObstacles,
    net: str,
    side: str = "auto",
    pad_grids: int = 4,
    max_bends: int = 4,
    max_expansions: int = 15_000,
    max_expanded_nodes: int | None = None,
    src_normal: Point | None = None,
    dst_normal: Point | None = None,
    strict_src_normal: bool = False,
    strict_dst_normal: bool = False,
    crossing_penalty: int = 120,
) -> tuple[Segment, ...] | GuardViolation:
    """Deterministic orthogonal A* on 10*Z^2 strictly inside a bounded envelope.

    Treats ``obstacles`` as read-only frozen geometry (zero device/wire mutation).
    """
    if any(c % GRID_STEP != 0 for c in (*src, *dst)):
        return GuardViolation(
            code="OFF_LATTICE_COORD",
            message=f"Corridor endpoints for net '{net}' must lie on {GRID_STEP}*Z^2",
            coords=(*src, *dst),
            hint="Snap src/dst coordinates to multiples of 10",
        )
    if src == dst:
        return ()

    pad = max(1, pad_grids) * GRID_STEP
    min_x, max_x = min(src[0], dst[0]) - pad, max(src[0], dst[0]) + pad
    min_y, max_y = min(src[1], dst[1]) - pad, max(src[1], dst[1]) + pad
    if side in ("top", "bottom", "left", "right") and obstacles.keepouts:
        kx1 = min(b[0] for _, b in obstacles.keepouts)
        ky1 = min(b[1] for _, b in obstacles.keepouts)
        kx2 = max(b[2] for _, b in obstacles.keepouts)
        ky2 = max(b[3] for _, b in obstacles.keepouts)
        band = 40
        if side == "top":
            min_y = min(min_y, ((ky1 - band) // GRID_STEP) * GRID_STEP)
        elif side == "bottom":
            max_y = max(max_y, ((ky2 + band + GRID_STEP - 1) // GRID_STEP) * GRID_STEP)
        elif side == "left":
            min_x = min(min_x, ((kx1 - band) // GRID_STEP) * GRID_STEP)
        elif side == "right":
            max_x = max(max_x, ((kx2 + band + GRID_STEP - 1) // GRID_STEP) * GRID_STEP)

    endpoints = {src, dst}
    foreign_pin_pts = {pt for pnet, pt in obstacles.foreign_pins if pnet != net and pt not in endpoints}
    foreign_wires = [seg for wnet, seg in obstacles.existing_wires if wnet != net]
    foreign_marker_bars = [bar for mnet, bar in obstacles.marker_bars if mnet != net]
    keepout_boxes = [box for _, box in obstacles.keepouts]
    expansion_limit = max_expanded_nodes if max_expanded_nodes is not None else max_expansions

    start_state = (src[0], src[1], 0)
    heap: list[tuple[int, int, int, int, int, int]] = [
        (abs(src[0] - dst[0]) + abs(src[1] - dst[1]), 0, 0, src[0], src[1], 0)
    ]
    best_cost: dict[tuple[int, int, int], tuple[int, int]] = {start_state: (0, 0)}
    came_from: dict[tuple[int, int, int], tuple[int, int, int]] = {}
    expanded = 0

    while heap and expanded < expansion_limit:
        _f, bends, g, x, y, d_idx = heapq.heappop(heap)
        st = (x, y, d_idx)
        if best_cost.get(st, (10**9, 10**9)) < (g, bends):
            continue
        if (x, y) == dst:
            path: list[Point] = [(x, y)]
            cur = st
            while cur in came_from:
                cur = came_from[cur]
                path.append((cur[0], cur[1]))
            path.reverse()
            return _compress_path(path)
        expanded += 1

        for dx, dy, nd in ((GRID_STEP, 0, 1), (-GRID_STEP, 0, 1), (0, GRID_STEP, 2), (0, -GRID_STEP, 2)):
            nx, ny = x + dx, y + dy
            if not (min_x <= nx <= max_x and min_y <= ny <= max_y):
                continue
            nbends = bends + (1 if d_idx != 0 and d_idx != nd else 0)
            if nbends > max_bends:
                continue
            npt = (nx, ny)
            ux, uy = dx // GRID_STEP, dy // GRID_STEP
            if (x, y) == src and src_normal is not None and ((strict_src_normal and (ux, uy) != src_normal) or (ux, uy) == (-src_normal[0], -src_normal[1])):
                continue
            if npt == dst and dst_normal is not None and ((strict_dst_normal and (-ux, -uy) != dst_normal) or (-ux, -uy) == (-dst_normal[0], -dst_normal[1])):
                continue
            if npt in foreign_pin_pts:
                continue
            if any(_pt_in_box_strict(nx, ny, kb) for kb in keepout_boxes) and npt not in endpoints:
                continue
            if any(_step_hits_keepout((x, y), npt, kb, endpoints) for kb in keepout_boxes):
                continue
            if any(_colinear_overlap_foreign((x, y), npt, fw) for fw in foreign_wires):
                continue
            if any(_hits_marker_bar((x, y), npt, bar) for bar in foreign_marker_bars):
                continue

            cross_pen = sum(crossing_penalty for fw in foreign_wires if _ortho_crossing((x, y), npt, fw))
            adj_pen = 4 if any(_adjacent_parallel_foreign((x, y), npt, fw) for fw in foreign_wires) else 0
            dep_pen = 0
            if (x, y) == src and src_normal is not None and (ux, uy) != src_normal:
                dep_pen += 6
            ng = g + GRID_STEP + (5 if nbends > bends else 0) + cross_pen + adj_pen + dep_pen
            nst = (nx, ny, nd)
            if (ng, nbends) < best_cost.get(nst, (10**9, 10**9)):
                best_cost[nst] = (ng, nbends)
                came_from[nst] = st
                h = abs(nx - dst[0]) + abs(ny - dst[1])
                heapq.heappush(heap, (ng + h, nbends, ng, nx, ny, nd))

    via = suggest_clear_via(src, dst, obstacles, net)
    blocker = _nearest_blocker_ref(src, dst, obstacles.keepouts)
    budget_note = f", expansion budget {expansion_limit} exhausted" if expanded >= expansion_limit else ""
    blocker_note = f" (nearest blocker: {blocker})" if blocker else ""
    hint = (
        f"Try ortho via=[[{via[0]}, {via[1]}]] or increase pad_grids/max_bends"
        if via is not None
        else f"Increase pad_grids/max_bends, pick an outer perimeter side, or widen spacing for '{net}'"
    )
    return GuardViolation(
        code="CORRIDOR_UNROUTABLE",
        message=f"No bounded corridor for net '{net}' from {src} to {dst} within pad_grids={pad_grids}, max_bends={max_bends}{budget_note}{blocker_note}",
        refs=(net, blocker) if blocker else (net,),
        coords=(*src, *dst),
        hint=hint,
    )
