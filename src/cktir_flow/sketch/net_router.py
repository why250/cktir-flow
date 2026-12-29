"""Read-only deterministic trunk-and-T-tap multi-pin local net router on Lambda = 10*Z^2."""
from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable, Sequence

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


def _is_backward(a: Point, b: Point, normal: Point | None, *, strict: bool = False) -> bool:
    if normal is None or a == b:
        return False
    ux = 0 if b[0] == a[0] else (1 if b[0] > a[0] else -1)
    uy = 0 if b[1] == a[1] else (1 if b[1] > a[1] else -1)
    return (ux, uy) != normal if strict else (ux, uy) == (-normal[0], -normal[1])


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
    a_strict: bool = False,
    b_strict: bool = False,
) -> tuple[Segment, ...] | None:
    if a == b:
        return ()
    if a[0] == b[0] or a[1] == b[1]:
        if not _is_backward(a, b, a_normal, strict=a_strict) and not _is_backward(b, a, b_normal, strict=b_strict) and is_segment_clear(a, b, obs, net, endpoints):
            return ((a[0], a[1], b[0], b[1]),)
        return None
    fw = [s for wn, s in obs.existing_wires if wn != net]
    best: tuple[int, tuple[Segment, ...]] | None = None
    for mid in ((b[0], a[1]), (a[0], b[1])):
        if _is_backward(a, mid, a_normal, strict=a_strict) or _is_backward(b, mid, b_normal, strict=b_strict):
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
    strict_outward: frozenset[Point] = frozenset(),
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
            is_strict = pt in strict_outward
            if pt[1] == y:
                if is_strict and norm is not None and (norm[1] != 0 or (norm[0] > 0 and max_x <= pt[0]) or (norm[0] < 0 and min_x >= pt[0])):
                    continue
                connected.append((pt, None))
            else:
                tgt = (pt[0], y)
                if not _is_backward(pt, tgt, norm, strict=is_strict) and is_segment_clear(pt, tgt, obs, net, endpoints):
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
            is_strict = pt in strict_outward
            if pt[0] == x:
                if is_strict and norm is not None and (norm[0] != 0 or (norm[1] > 0 and max_y <= pt[1]) or (norm[1] < 0 and min_y >= pt[1])):
                    continue
                connected.append((pt, None))
            else:
                tgt = (x, pt[1])
                if not _is_backward(pt, tgt, norm, strict=is_strict) and is_segment_clear(pt, tgt, obs, net, endpoints):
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



def _route_metrics(segs: Sequence[Segment], foreign_wires: list[Segment]) -> tuple[int, int, int]:
    """Return (crossings, bends, manhattan_len) for tie-breaking crossing-aware detours."""
    cross = sum(_crossing_count((s[0], s[1]), (s[2], s[3]), foreign_wires) for s in segs)
    bends = max(0, len(segs) - 1)
    mlen = sum(abs(s[2] - s[0]) + abs(s[3] - s[1]) for s in segs)
    return (cross, bends, mlen)


def _probe_detour_if_crossing(
    direct: tuple[Segment, ...], a: Point, b: Point, *, obstacles: FrozenObstacles, net: str,
    side: str, pad_grids: int, max_bends: int, src_normal: Point | None, dst_normal: Point | None, crossing_penalty: int,
    strict_src_normal: bool = False, strict_dst_normal: bool = False,
) -> tuple[Segment, ...]:
    fw = [s for wn, s in obstacles.existing_wires if wn != net]
    base_m = _route_metrics(direct, fw)
    if base_m[0] == 0:
        return direct
    cand = route_bounded_corridor(
        a, b, obstacles=obstacles, net=net, side=side, pad_grids=pad_grids,
        max_bends=max_bends, max_expanded_nodes=4_000,
        src_normal=src_normal, dst_normal=dst_normal,
        strict_src_normal=strict_src_normal, strict_dst_normal=strict_dst_normal, crossing_penalty=crossing_penalty,
    )
    if isinstance(cand, GuardViolation) or not cand:
        return direct
    return cand if _route_metrics(cand, fw) < base_m else direct

def _corridor_with_fallback(
    src: Point, dst: Point, *, obstacles: FrozenObstacles, net: str, side: str, pad_grids: int, max_bends: int,
    src_normal: Point | None, dst_normal: Point | None, strict_src: bool, strict_dst: bool, crossing_penalty: int = 120,
) -> tuple[Segment, ...] | GuardViolation:
    res = route_bounded_corridor(
        src, dst, obstacles=obstacles, net=net, side=side, pad_grids=pad_grids, max_bends=max_bends,
        max_expanded_nodes=12_000, src_normal=src_normal, dst_normal=dst_normal,
        strict_src_normal=strict_src, strict_dst_normal=strict_dst, crossing_penalty=crossing_penalty,
    )
    if isinstance(res, GuardViolation) and (strict_src or strict_dst):
        return route_bounded_corridor(
            src, dst, obstacles=obstacles, net=net, side=side, pad_grids=pad_grids, max_bends=max_bends,
            max_expanded_nodes=12_000, src_normal=src_normal, dst_normal=dst_normal, crossing_penalty=crossing_penalty,
        )
    return res


def route_auto_net(
    taps: Sequence[tuple[Point, Point | None]],
    *,
    obstacles: FrozenObstacles,
    net: str,
    side: str = "auto",
    pad_grids: int = 4,
    max_bends: int = 4,
    crossing_penalty: int = 200,
    strict_outward: frozenset[Point] = frozenset(),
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
        s1, s2 = p1 in strict_outward, p2 in strict_outward
        direct = _try_l_route(p1, p2, obstacles, net, endpoints, a_normal=n1, b_normal=n2, a_strict=s1, b_strict=s2)
        if direct is not None:
            return _probe_detour_if_crossing(
                direct, p1, p2, obstacles=obstacles, net=net, side=side, pad_grids=pad_grids,
                max_bends=max_bends, src_normal=n1, dst_normal=n2, crossing_penalty=crossing_penalty,
                strict_src_normal=s1, strict_dst_normal=s2,
            )
        return _corridor_with_fallback(
            p1, p2, obstacles=obstacles, net=net, side=side, pad_grids=pad_grids, max_bends=max_bends,
            src_normal=n1, dst_normal=n2, strict_src=s1, strict_dst=s2, crossing_penalty=crossing_penalty,
        )

    tree_segs: list[Segment] = []
    connected: set[Point] = set()
    trunk = _select_best_trunk(ordered, obstacles, net, endpoints, strict_outward)
    if trunk is not None:
        tree_segs, connected = trunk
    else:
        (p1, n1), (p2, n2) = ordered[0], ordered[1]
        s1, s2 = p1 in strict_outward, p2 in strict_outward
        seed = _try_l_route(p1, p2, obstacles, net, endpoints, a_normal=n1, b_normal=n2, a_strict=s1, b_strict=s2)
        if seed is None:
            res = _corridor_with_fallback(
                p1, p2, obstacles=obstacles, net=net, side=side, pad_grids=pad_grids, max_bends=max_bends,
                src_normal=n1, dst_normal=n2, strict_src=s1, strict_dst=s2,
            )
            if isinstance(res, GuardViolation):
                return res
            seed = res
        tree_segs.extend(seed)
        connected.update((p1, p2))

    norm_by_pt = {pt: n for pt, n in ordered if n is not None}
    for pt, norm in ordered:
        if pt in connected or any(_point_on_seg(pt, s) for s in tree_segs):
            connected.add(pt)
            continue
        anchor = _nearest_tree_anchor(pt, tree_segs)
        sp, sa = pt in strict_outward, anchor in strict_outward
        anorm = norm_by_pt.get(anchor) if sa else None
        # (a) 0-bend or 1-bend L-tap directly to nearest tree anchor (detour if crossing)
        branch = _try_l_route(pt, anchor, obstacles, net, endpoints | {anchor}, a_normal=norm, b_normal=anorm, a_strict=sp, b_strict=sa)
        if branch is not None:
            branch = _probe_detour_if_crossing(
                branch, pt, anchor, obstacles=obstacles, net=net, side=side, pad_grids=pad_grids,
                max_bends=max_bends, src_normal=norm, dst_normal=anorm, crossing_penalty=crossing_penalty,
                strict_src_normal=sp,
            )
        # (b) Outward 10-unit departure step + 1-bend L-route
        if branch is None and norm is not None:
            dep = (pt[0] + norm[0] * GRID_STEP, pt[1] + norm[1] * GRID_STEP)
            if is_segment_clear(pt, dep, obstacles, net, endpoints | {dep}):
                tail = _try_l_route(dep, anchor, obstacles, net, endpoints | {dep, anchor}, a_normal=norm, b_normal=anorm, b_strict=sa)
                if tail is not None:
                    branch = ((pt[0], pt[1], dep[0], dep[1]), *tail)
        # (c) Bounded corridor fallback
        if branch is None:
            res = _corridor_with_fallback(
                pt, anchor, obstacles=obstacles, net=net, side=side, pad_grids=pad_grids, max_bends=max_bends,
                src_normal=norm, dst_normal=anorm, strict_src=sp, strict_dst=sa,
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


def _total_wire_crossings(wires: dict[str, list[Segment]]) -> tuple[int, dict[str, int]]:
    horiz = [(wn, y1, min(x1, x2), max(x1, x2)) for wn, segs in wires.items() for x1, y1, x2, y2 in segs if y1 == y2 and x1 != x2]
    vert = [(wn, x1, min(y1, y2), max(y1, y2)) for wn, segs in wires.items() for x1, y1, x2, y2 in segs if x1 == x2 and y1 != y2]
    per_net: dict[str, int] = {}
    total = 0
    for hn, hy, hx1, hx2 in horiz:
        for vn, vx, vy1, vy2 in vert:
            if hn != vn and hx1 < vx < hx2 and vy1 < hy < vy2:
                total += 1
                per_net[hn] = per_net.get(hn, 0) + 1
                per_net[vn] = per_net.get(vn, 0) + 1
    return total, per_net


def reroute_high_crossing_auto_nets(
    auto_records: Sequence[tuple[str, Sequence[tuple[Point, Point | None]], str, int, int, list[Segment]]],
    wires: dict[str, list[Segment]], build_obs: Callable[[], FrozenObstacles], *,
    max_passes: int = 2, top_k: int = 6, crossing_penalty: int = 240, time_budget_ms: float = 15.0,
    strict_outward: frozenset[Point] = frozenset(),
) -> int:
    """Bounded deterministic Rip-Up-and-Reroute over top-K crossing auto_net routes (<15 ms)."""
    if len(auto_records) < 2:
        return 0
    t0 = time.perf_counter()
    start_total, _ = _total_wire_crossings(wires)
    cur_total = start_total
    if cur_total == 0:
        return 0

    records = [list(rec) for rec in auto_records]
    for _ in range(max_passes):
        if (time.perf_counter() - t0) * 1000.0 >= time_budget_ms:
            break
        cur_total, per_net = _total_wire_crossings(wires)
        if cur_total == 0:
            break
        cands = sorted(
            (r for r in records if per_net.get(r[0], 0) > 0),
            key=lambda r: (-per_net.get(r[0], 0), r[0]),
        )[:top_k]
        improved = False
        for rec in cands:
            if (time.perf_counter() - t0) * 1000.0 >= time_budget_ms:
                break
            net, taps, side, pad_grids, max_bends, old_segs = rec
            orig_net_segs = list(wires[net])
            remaining = list(orig_net_segs)
            for s in old_segs:
                if s in remaining:
                    remaining.remove(s)
            wires[net] = remaining
            res = route_auto_net(
                taps, obstacles=build_obs(), net=net, side=side,
                pad_grids=pad_grids, max_bends=max_bends, crossing_penalty=crossing_penalty,
                strict_outward=strict_outward,
            )
            if isinstance(res, GuardViolation) or not res:
                wires[net] = orig_net_segs
                continue
            wires[net] = [*remaining, *res]
            new_total, _ = _total_wire_crossings(wires)
            if new_total < cur_total:
                rec[5] = list(res)
                cur_total = new_total
                improved = True
            else:
                wires[net] = orig_net_segs
        if not improved:
            break
    return max(0, start_total - cur_total)
