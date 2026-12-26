"""Read-only deterministic trunk-and-T-tap multi-pin local net router on Lambda = 10*Z^2."""
from __future__ import annotations

from collections import Counter
from collections.abc import Sequence

from .corridor import (
    FrozenObstacles,
    _ortho_crossing,
    is_segment_clear,
    route_bounded_corridor,
    suggest_clear_via,
)
from .types import GRID_STEP, GuardViolation, Point, Segment


def _point_on_seg(pt: Point, seg: Segment) -> bool:
    px, py = pt
    x1, y1, x2, y2 = seg
    return (y1 == y2 == py and min(x1, x2) <= px <= max(x1, x2)) or (x1 == x2 == px and min(y1, y2) <= py <= max(y1, y2))


def _is_backward(a: Point, b: Point, normal: Point | None) -> bool:
    if normal is None or a == b:
        return False
    ux = 0 if b[0] == a[0] else (1 if b[0] > a[0] else -1)
    uy = 0 if b[1] == a[1] else (1 if b[1] > a[1] else -1)
    return (ux, uy) == (-normal[0], -normal[1])


def _crossing_count(a: Point, b: Point, foreign_wires: list[Segment]) -> int:
    return sum(1 for fw in foreign_wires if _ortho_crossing(a, b, fw))


def _try_l_route(
    a: Point,
    b: Point,
    obs: FrozenObstacles,
    net: str,
    endpoints: set[Point],
    *,
    a_normal: Point | None = None,
    b_normal: Point | None = None,
) -> tuple[Segment, ...] | None:
    if a == b:
        return ()
    if a[0] == b[0] or a[1] == b[1]:
        if not _is_backward(a, b, a_normal) and not _is_backward(b, a, b_normal) and is_segment_clear(a, b, obs, net, endpoints):
            return ((a[0], a[1], b[0], b[1]),)
        return None
    fw = [s for wn, s in obs.existing_wires if wn != net]
    best: tuple[int, tuple[Segment, ...]] | None = None
    for mid in ((b[0], a[1]), (a[0], b[1])):
        if _is_backward(a, mid, a_normal) or _is_backward(b, mid, b_normal):
            continue
        if is_segment_clear(a, mid, obs, net, endpoints) and is_segment_clear(mid, b, obs, net, endpoints):
            cost = _crossing_count(a, mid, fw) + _crossing_count(mid, b, fw)
            segs = ((a[0], a[1], mid[0], mid[1]), (mid[0], mid[1], b[0], b[1]))
            if best is None or cost < best[0]:
                best = (cost, segs)
    return best[1] if best is not None else None


def _nearest_tree_anchor(pt: Point, segs: list[Segment]) -> Point:
    best_pt = (segs[0][0], segs[0][1])
    best_d = 10**9
    for x1, y1, x2, y2 in segs:
        if y1 == y2:
            cx = min(max(pt[0], min(x1, x2)), max(x1, x2))
            cand = (cx, y1)
        else:
            cy = min(max(pt[1], min(y1, y2)), max(y1, y2))
            cand = (x1, cy)
        d = abs(pt[0] - cand[0]) + abs(pt[1] - cand[1])
        if d < best_d:
            best_d, best_pt = d, cand
    return best_pt


def _select_best_trunk(
    taps: list[tuple[Point, Point | None]],
    obs: FrozenObstacles,
    net: str,
    endpoints: set[Point],
) -> tuple[list[Segment], set[Point]] | None:
    pts = [p for p, _ in taps]
    min_x, max_x = min(p[0] for p in pts), max(p[0] for p in pts)
    min_y, max_y = min(p[1] for p in pts), max(p[1] for p in pts)
    fw = [s for wn, s in obs.existing_wires if wn != net]
    y_counts = Counter(p[1] for p in pts)
    x_counts = Counter(p[0] for p in pts)

    best_score: tuple[int, int, int] | None = None
    best_result: tuple[list[Segment], set[Point]] | None = None

    # Candidate horizontal trunks
    cand_ys = sorted(set(y_counts) | set(range(min_y, max_y + 1, GRID_STEP)))
    for y in cand_ys:
        if min_x == max_x:
            continue
        if not is_segment_clear((min_x, y), (max_x, y), obs, net, endpoints):
            continue
        connected: list[tuple[Point, Segment | None]] = []
        cross = _crossing_count((min_x, y), (max_x, y), fw)
        tap_dist = 0
        for pt, norm in taps:
            if pt[1] == y:
                connected.append((pt, None))
            else:
                tgt = (pt[0], y)
                if not _is_backward(pt, tgt, norm) and is_segment_clear(pt, tgt, obs, net, endpoints):
                    connected.append((pt, (pt[0], pt[1], tgt[0], tgt[1])))
                    tap_dist += abs(pt[1] - y)
                    cross += _crossing_count(pt, tgt, fw)
        if len(connected) < 2:
            continue
        xs = [p[0] for p, _ in connected]
        segs: list[Segment] = [(min(xs), y, max(xs), y)] if min(xs) != max(xs) else []
        segs.extend(s for _, s in connected if s is not None)
        score = (-len(connected), -y_counts.get(y, 0), tap_dist + cross * 80)
        if best_score is None or score < best_score:
            best_score = score
            best_result = (segs, {p for p, _ in connected})

    # Candidate vertical trunks
    cand_xs = sorted(set(x_counts) | set(range(min_x, max_x + 1, GRID_STEP)))
    for x in cand_xs:
        if min_y == max_y:
            continue
        if not is_segment_clear((x, min_y), (x, max_y), obs, net, endpoints):
            continue
        connected = []
        cross = _crossing_count((x, min_y), (x, max_y), fw)
        tap_dist = 0
        for pt, norm in taps:
            if pt[0] == x:
                connected.append((pt, None))
            else:
                tgt = (x, pt[1])
                if not _is_backward(pt, tgt, norm) and is_segment_clear(pt, tgt, obs, net, endpoints):
                    connected.append((pt, (pt[0], pt[1], tgt[0], tgt[1])))
                    tap_dist += abs(pt[0] - x)
                    cross += _crossing_count(pt, tgt, fw)
        if len(connected) < 2:
            continue
        ys = [p[1] for p, _ in connected]
        segs = [(x, min(ys), x, max(ys))] if min(ys) != max(ys) else []
        segs.extend(s for _, s in connected if s is not None)
        score = (-len(connected), -x_counts.get(x, 0), tap_dist + cross * 80)
        if best_score is None or score < best_score:
            best_score = score
            best_result = (segs, {p for p, _ in connected})

    return best_result


def route_auto_net(
    taps: Sequence[tuple[Point, Point | None]],
    *,
    obstacles: FrozenObstacles,
    net: str,
    side: str = "auto",
    pad_grids: int = 4,
    max_bends: int = 4,
) -> tuple[Segment, ...] | GuardViolation:
    """Deterministic read-only trunk-and-T-tap multi-pin router on 10*Z^2."""
    dedup: dict[Point, Point | None] = {}
    for pt, norm in taps:
        if any(c % GRID_STEP != 0 for c in pt):
            return GuardViolation("OFF_LATTICE_COORD", f"auto_net tap {pt} for '{net}' off {GRID_STEP}*Z^2", refs=(net,), coords=pt)
        dedup.setdefault(pt, norm)
    ordered = sorted(dedup.items(), key=lambda item: (item[0][0], item[0][1]))
    if len(ordered) <= 1:
        return ()

    endpoints = {pt for pt, _ in ordered}
    if len(ordered) == 2:
        (p1, n1), (p2, n2) = ordered[0], ordered[1]
        direct = _try_l_route(p1, p2, obstacles, net, endpoints, a_normal=n1, b_normal=n2)
        if direct is not None:
            return direct
        return route_bounded_corridor(
            p1, p2, obstacles=obstacles, net=net, side=side, pad_grids=pad_grids, max_bends=max_bends,
            max_expanded_nodes=12_000, src_normal=n1, dst_normal=n2,
        )

    tree_segs: list[Segment] = []
    connected: set[Point] = set()
    trunk = _select_best_trunk(ordered, obstacles, net, endpoints)
    if trunk is not None:
        tree_segs, connected = trunk
    else:
        (p1, n1), (p2, n2) = ordered[0], ordered[1]
        seed = _try_l_route(p1, p2, obstacles, net, endpoints, a_normal=n1, b_normal=n2)
        if seed is None:
            res = route_bounded_corridor(
                p1, p2, obstacles=obstacles, net=net, side=side, pad_grids=pad_grids, max_bends=max_bends,
                max_expanded_nodes=12_000, src_normal=n1, dst_normal=n2,
            )
            if isinstance(res, GuardViolation):
                return res
            seed = res
        tree_segs.extend(seed)
        connected.update((p1, p2))

    for pt, norm in ordered:
        if pt in connected or any(_point_on_seg(pt, s) for s in tree_segs):
            connected.add(pt)
            continue
        anchor = _nearest_tree_anchor(pt, tree_segs)
        # (a) 0-bend or 1-bend L-tap directly to nearest tree anchor
        branch = _try_l_route(pt, anchor, obstacles, net, endpoints | {anchor}, a_normal=norm)
        # (b) Outward 10-unit departure step + 1-bend L-route
        if branch is None and norm is not None:
            dep = (pt[0] + norm[0] * GRID_STEP, pt[1] + norm[1] * GRID_STEP)
            if is_segment_clear(pt, dep, obstacles, net, endpoints | {dep}):
                tail = _try_l_route(dep, anchor, obstacles, net, endpoints | {dep, anchor})
                if tail is not None:
                    branch = ((pt[0], pt[1], dep[0], dep[1]), *tail)
        # (c) Bounded corridor fallback
        if branch is None:
            res = route_bounded_corridor(
                pt, anchor, obstacles=obstacles, net=net, side=side, pad_grids=pad_grids, max_bends=max_bends,
                max_expanded_nodes=12_000, src_normal=norm,
            )
            if isinstance(res, GuardViolation):
                via = suggest_clear_via(pt, anchor, obstacles, net)
                hint = (
                    f"Try ortho via=[[{via[0]}, {via[1]}]] or widen spacing near {pt}"
                    if via is not None
                    else f"Widen spacing around {pt} or split '{net}' with explicit ortho via=[...]"
                )
                return GuardViolation("CORRIDOR_UNROUTABLE", f"auto_net '{net}' could not attach tap {pt} to {anchor}", refs=(net,), coords=(*pt, *anchor), hint=hint)
            branch = res
        tree_segs.extend(branch)
        connected.add(pt)

    return tuple(tree_segs)
