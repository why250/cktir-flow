"""Orthogonal A* routing, obstacle checking, and distant-stub rendering."""
from __future__ import annotations

from collections.abc import Mapping
from html import escape

from cktir.model import Device

from ..layer_a.primitives import bboxes_overlap as _bboxes_overlap

_DISTANT_SPAN_X = 360.0
_DISTANT_MANHATTAN = 520.0
_ASTAR_GRID = 20.0
_ASTAR_MAX_EXPANSIONS = 25000
_ASTAR_STEP_COST = 1.0
_ASTAR_BEND_COST = 3.0
_ASTAR_WIRE_CROSS_COST = 5.0


def _segment_hits_box(
    x1: float, y1: float, x2: float, y2: float, box: tuple[float, float, float, float], *, inset: float = 10.0,
) -> bool:
    """Return True if an orthogonal segment passes through the interior of an obstacle box."""
    ox1, oy1, ox2, oy2 = box
    ix1, iy1, ix2, iy2 = ox1 + inset, oy1 + inset, ox2 - inset, oy2 - inset
    if ix1 >= ix2 or iy1 >= iy2:
        return False
    sx1, sx2 = min(x1, x2), max(x1, x2)
    sy1, sy2 = min(y1, y2), max(y1, y2)
    if abs(y1 - y2) < 0.5:
        return (iy1 < y1 < iy2) and (sx2 > ix1 and sx1 < ix2)
    if abs(x1 - x2) < 0.5:
        return (ix1 < x1 < ix2) and (sy2 > iy1 and sy1 < iy2)
    return False


def _segment_hits_any_obstacle(
    x1: float, y1: float, x2: float, y2: float, obstacles: list[tuple[float, float, float, float]],
    aux_obstacles: list[tuple[float, float, float, float]] | None = None,
) -> bool:
    """Check segment against device/instance bodies (10px inset) and flag/port obstacles (1px inset)."""
    if any(_segment_hits_box(x1, y1, x2, y2, box) for box in obstacles):
        return True
    if aux_obstacles:
        return any(_segment_hits_box(x1, y1, x2, y2, box, inset=1.0) for box in aux_obstacles)
    return False


def _count_wire_crossings(
    segments: list[tuple[float, float, float, float]], obstacles: list[tuple[float, float, float, float]], *,
    aux_obstacles: list[tuple[float, float, float, float]] | None = None,
) -> int:
    crossings = 0
    for x1, y1, x2, y2 in segments:
        if _segment_hits_any_obstacle(x1, y1, x2, y2, obstacles, aux_obstacles):
            crossings += 1
    return crossings


def _segment_hits_other_pin(
    x1: float, y1: float, x2: float, y2: float, other_pins: list[tuple[float, float]], tol: float = 3.5,
) -> bool:
    """Return True if an orthogonal segment passes over or ends on an unrelated pin."""
    if not other_pins:
        return False
    sx1, sx2 = min(x1, x2), max(x1, x2)
    sy1, sy2 = min(y1, y2), max(y1, y2)
    if abs(y1 - y2) < 0.5:
        return any(abs(py - y1) <= tol and (sx1 - tol <= px <= sx2 + tol) for px, py in other_pins)
    if abs(x1 - x2) < 0.5:
        return any(abs(px - x1) <= tol and (sy1 - tol <= py <= sy2 + tol) for px, py in other_pins)
    return False


def _segment_conflicts_prior_wires(
    x1: float, y1: float, x2: float, y2: float, prior_segs: list[tuple[float, float, float, float]], tol: float = 3.0,
) -> bool:
    """Return True if a segment collinearly overlaps or T-taps a segment of a different net."""
    if not prior_segs:
        return False
    is_h = abs(y1 - y2) < 0.5
    is_v = abs(x1 - x2) < 0.5
    sx1, sx2 = min(x1, x2), max(x1, x2)
    sy1, sy2 = min(y1, y2), max(y1, y2)
    for ax1, ay1, ax2, ay2 in prior_segs:
        ah = abs(ay1 - ay2) < 0.5
        av = abs(ax1 - ax2) < 0.5
        asx1, asx2 = min(ax1, ax2), max(ax1, ax2)
        asy1, asy2 = min(ay1, ay2), max(ay1, ay2)
        if is_h and ah:
            if abs(y1 - ay1) <= tol and sx2 >= asx1 - tol and sx1 <= asx2 + tol:
                return True
        elif is_v and av:
            if abs(x1 - ax1) <= tol and sy2 >= asy1 - tol and sy1 <= asy2 + tol:
                return True
        elif is_h and av:
            # Endpoint of H touching V (T-tap) or endpoint of V touching H (T-tap)
            if (abs(x1 - ax1) <= tol or abs(x2 - ax1) <= tol) and (asy1 - tol <= y1 <= asy2 + tol):
                return True
            if (abs(ay1 - y1) <= tol or abs(ay2 - y1) <= tol) and (sx1 - tol <= ax1 <= sx2 + tol):
                return True
        elif is_v and ah:
            if (abs(y1 - ay1) <= tol or abs(y2 - ay1) <= tol) and (asx1 - tol <= x1 <= asx2 + tol):
                return True
            if (abs(ax1 - x1) <= tol or abs(ax2 - x1) <= tol) and (sy1 - tol <= ay1 <= sy2 + tol):
                return True
    return False


def _channel_axis_dx(dev: Device, *, flip_x: bool = False) -> float:
    """Return horizontal offset from symbol center to drain-source / collector-emitter conduction axis."""
    if dev.kind in ("nmos", "pmos", "npn", "pnp"):
        return -16.0 if flip_x else 16.0
    return 0.0


def _pick_clear_trunk_y(
    candidate_y: float, min_x: float, max_x: float, obstacles: list[tuple[float, float, float, float]],
    points: list[tuple[float, float]] | None = None, *, other_pins: list[tuple[float, float]] | None = None,
    prior_segs: list[tuple[float, float, float, float]] | None = None,
    aux_obstacles: list[tuple[float, float, float, float]] | None = None,
) -> float:
    """Shift a horizontal routing trunk Y away from device bodies, flags/ports, unrelated pins, and prior wires."""
    opins = other_pins or []
    psegs = prior_segs or []
    aobs = aux_obstacles or []

    def _hits(y: float) -> bool:
        if _segment_hits_other_pin(min_x, y, max_x, y, opins):
            return True
        if _segment_conflicts_prior_wires(min_x, y, max_x, y, psegs):
            return True
        if _segment_hits_any_obstacle(min_x, y, max_x, y, obstacles, aobs):
            return True
        if points:
            for px, py in points:
                if abs(py - y) >= 0.5:
                    if _segment_hits_any_obstacle(px, py, px, y, obstacles, aobs):
                        return True
                    if _segment_hits_other_pin(px, py, px, y, opins):
                        return True
                    if _segment_conflicts_prior_wires(px, py, px, y, psegs):
                        return True
        return False

    if not _hits(candidate_y):
        return candidate_y
    candidates: list[float] = [
        candidate_y + d
        for d in (14.0, -14.0, 24.0, -24.0, 36.0, -36.0, 48.0, -48.0, 64.0, -64.0, 84.0, -84.0, 108.0, -108.0, 140.0, -140.0)
    ]
    if obstacles:
        top_y = min(b[1] for b in obstacles)
        bot_y = max(b[3] for b in obstacles)
        for off in (22.0, 34.0, 46.0, 58.0):
            candidates.append(top_y - off)
            candidates.append(bot_y + off)
    for cand in candidates:
        if not _hits(cand):
            return cand
    return candidate_y


def _place_label_clear(
    lx: float, ly: float, text: str, obstacles: list[tuple[float, float, float, float]],
    used_labels: list[tuple[float, float, float, float]],
) -> tuple[float, float, tuple[float, float, float, float]]:
    """Find a non-overlapping position for a net label."""
    w = max(22.0, len(text) * 5.6 + 6.0)
    h = 12.0
    for dy in (-6.0, 14.0, -18.0, 26.0, -30.0, 38.0):
        for dx in (0.0, 28.0, -28.0, 56.0, -56.0):
            cx, cy = lx + dx, ly + dy
            box = (cx - w / 2.0, cy - h + 2.0, cx + w / 2.0, cy + 2.0)
            if not any(_bboxes_overlap(box, ob) for ob in obstacles) and not any(
                _bboxes_overlap(box, lb) for lb in used_labels
            ):
                used_labels.append(box)
                return cx, cy, box
    box = (lx - w / 2.0, ly - h - 4.0, lx + w / 2.0, ly - 4.0)
    used_labels.append(box)
    return lx, ly - 6.0, box

from .stubs import _render_distant_stubs  # noqa: E402, F401


def _route_net_orthogonal(
    net: str, points: list[tuple[float, float]], *, dc_val: float | None = None,
    obstacles: list[tuple[float, float, float, float]] | None = None,
    occupancy: dict[tuple[int, int], int] | None = None,
    used_labels: list[tuple[float, float, float, float]] | None = None, prefer_outer_lane: bool = False,
    other_pins: list[tuple[float, float]] | None = None,
    prior_segs: list[tuple[float, float, float, float]] | None = None,
    aux_obstacles: list[tuple[float, float, float, float]] | None = None, allow_distant_stubs: bool = True,
    min_stub_span_x: float = 900.0, history_cost: Mapping[tuple[int, int], float] | None = None,
    max_expansions: int = _ASTAR_MAX_EXPANSIONS,
) -> tuple[list[str], float, int, bool, list[tuple[float, float, float, float]]]:
    """Route a multi-terminal net orthogonally, escalating to state-aware A* when obstacles interfere."""
    from .astar import _astar_pair_orthogonal
    if not points:
        return [], 0.0, 0, False, []

    svg: list[str] = []
    wire_len = 0.0
    bends = 0
    stroke = "#0369a1"
    obs = obstacles or []
    aobs = aux_obstacles or []
    opins = other_pins or []
    psegs = prior_segs or []
    occ = occupancy if occupancy is not None else {}
    ulabels = used_labels if used_labels is not None else []

    uniq: list[tuple[float, float]] = []
    for pt in points:
        if not any(abs(pt[0] - u[0]) < 0.5 and abs(pt[1] - u[1]) < 0.5 for u in uniq):
            uniq.append(pt)

    if len(uniq) == 1:
        x, y = uniq[0]
        if dc_val is not None:
            svg.append(
                f'    <text x="{x + 8:.1f}" y="{y - 6:.1f}" font-size="9" font-weight="bold" fill="#15803d">{dc_val:.2f}V</text>'
            )
        return svg, 0.0, 0, False, []

    xs = [p[0] for p in uniq]
    ys = [p[1] for p in uniq]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    span_x = max_x - min_x
    manhattan = span_x + (max_y - min_y)

    if allow_distant_stubs and (span_x > min_stub_span_x or manhattan > min_stub_span_x * 1.45):
        stub_svg, stub_len, stub_bends, segs = _render_distant_stubs(
            net, uniq, stroke=stroke, dc_val=dc_val, obstacles=obs, used_labels=ulabels, other_pins=opins, prior_segs=psegs, aux_obstacles=aobs
        )
        return stub_svg, stub_len, stub_bends, True, segs

    subpaths: list[str] = []
    junction_dots: list[tuple[float, float]] = []
    segs: list[tuple[float, float, float, float]] = []

    if len(uniq) == 2:
        (x1, y1), (x2, y2) = uniq
        hits_direct = _segment_hits_any_obstacle(x1, y1, x2, y2, obs, aobs)
        if not hits_direct and (abs(x1 - x2) < 0.5 or abs(y1 - y2) < 0.5):
            subpaths.append(f"M {x1:.1f} {y1:.1f} L {x2:.1f} {y2:.1f}")
            segs.append((x1, y1, x2, y2))
            wire_len += abs(x2 - x1) + abs(y2 - y1)
            lx, ly = (x1 + x2) / 2, (y1 + y2) / 2
        elif not hits_direct and not (
            _segment_hits_any_obstacle(x1, y1, x1, y2, obs, aobs)
            or _segment_hits_any_obstacle(x1, y2, x2, y2, obs, aobs)
            or _segment_hits_other_pin(x1, y1, x1, y2, opins)
            or _segment_hits_other_pin(x1, y2, x2, y2, opins)
            or _segment_conflicts_prior_wires(x1, y1, x1, y2, psegs)
            or _segment_conflicts_prior_wires(x1, y2, x2, y2, psegs)
        ):
            subpaths.append(f"M {x1:.1f} {y1:.1f} L {x1:.1f} {y2:.1f} L {x2:.1f} {y2:.1f}")
            segs.extend([(x1, y1, x1, y2), (x1, y2, x2, y2)])
            wire_len += abs(y2 - y1) + abs(x2 - x1)
            bends += 1
            lx, ly = (x1 + x2) / 2, y2
        elif not hits_direct and not (
            _segment_hits_any_obstacle(x1, y1, x2, y1, obs, aobs)
            or _segment_hits_any_obstacle(x2, y1, x2, y2, obs, aobs)
            or _segment_hits_other_pin(x1, y1, x2, y1, opins)
            or _segment_hits_other_pin(x2, y1, x2, y2, opins)
            or _segment_conflicts_prior_wires(x1, y1, x2, y1, psegs)
            or _segment_conflicts_prior_wires(x2, y1, x2, y2, psegs)
        ):
            subpaths.append(f"M {x1:.1f} {y1:.1f} L {x2:.1f} {y1:.1f} L {x2:.1f} {y2:.1f}")
            segs.extend([(x1, y1, x2, y1), (x2, y1, x2, y2)])
            wire_len += abs(x2 - x1) + abs(y2 - y1)
            bends += 1
            lx, ly = (x1 + x2) / 2, y1
        else:
            trunk_y = _pick_clear_trunk_y((y1 + y2) / 2.0, min_x, max_x, obs, uniq, other_pins=opins, prior_segs=psegs, aux_obstacles=aobs)
            subpaths.append(f"M {x1:.1f} {y1:.1f} L {x1:.1f} {trunk_y:.1f} L {x2:.1f} {trunk_y:.1f} L {x2:.1f} {y2:.1f}")
            segs.extend([(x1, y1, x1, trunk_y), (x1, trunk_y, x2, trunk_y), (x2, trunk_y, x2, y2)])
            wire_len += abs(trunk_y - y1) + abs(x2 - x1) + abs(y2 - trunk_y)
            bends += 2
            lx, ly = (x1 + x2) / 2, trunk_y
    else:
        sorted_ys = sorted(ys)
        cand_y = (min(b[1] for b in obs) - 22.0) if (prefer_outer_lane and obs) else sorted_ys[len(sorted_ys) // 2]
        trunk_y = _pick_clear_trunk_y(cand_y, min_x, max_x, obs, uniq, other_pins=opins, prior_segs=psegs, aux_obstacles=aobs)
        subpaths.append(f"M {min_x:.1f} {trunk_y:.1f} L {max_x:.1f} {trunk_y:.1f}")
        segs.append((min_x, trunk_y, max_x, trunk_y))
        wire_len += max_x - min_x

        for px, py in uniq:
            if abs(py - trunk_y) >= 0.5:
                subpaths.append(f"M {px:.1f} {py:.1f} L {px:.1f} {trunk_y:.1f}")
                segs.append((px, py, px, trunk_y))
                wire_len += abs(py - trunk_y)
                bends += 1
                if min_x + 0.5 < px < max_x - 0.5:
                    junction_dots.append((px, trunk_y))
        lx, ly = (min_x + max_x) / 2, trunk_y

    def _segs_have_conflict(cand_segs: list[tuple[float, float, float, float]]) -> bool:
        if _count_wire_crossings(cand_segs, obs, aux_obstacles=aobs) > 0:
            return True
        return any(
            _segment_hits_other_pin(x1, y1, x2, y2, opins) or _segment_conflicts_prior_wires(x1, y1, x2, y2, psegs)
            for x1, y1, x2, y2 in cand_segs
        )

    # P6 Escalation: if simple trunk route hits an obstacle, unrelated pin, or prior wire, invoke A*
    if _segs_have_conflict(segs):
        bounds = (
            min([min_x] + [b[0] for b in obs]) - 100.0, min([min_y] + [b[1] for b in obs]) - 100.0,
            max([max_x] + [b[2] for b in obs]) + 100.0, max([max_y] + [b[3] for b in obs]) + 100.0,
        )
        astar_subpaths: list[str] = []
        astar_segs: list[tuple[float, float, float, float]] = []
        astar_len = 0.0
        astar_bends = 0
        astar_ok = True
        connected = [uniq[0]]
        remaining = list(uniq[1:])
        while remaining:
            # Connect nearest remaining terminal to the already-connected set
            best_pair = min(
                ((abs(a[0] - b[0]) + abs(a[1] - b[1]), a, b) for a in connected for b in remaining),
                key=lambda item: item[0],
            )
            _dist, src_pt, dst_pt = best_pair
            path = _astar_pair_orthogonal(src_pt, dst_pt, obs, occ, bounds, other_pins=opins, prior_segs=psegs, aux_obstacles=aobs, history_cost=history_cost, max_expansions=max_expansions)
            if path is None or len(path) < 2:
                astar_ok = False
                break
            pair_segs = [(path[i][0], path[i][1], path[i + 1][0], path[i + 1][1]) for i in range(len(path) - 1)]
            if _segs_have_conflict(pair_segs):
                astar_ok = False
                break
            d_str = "M " + " L ".join(f"{p[0]:.1f} {p[1]:.1f}" for p in path)
            astar_subpaths.append(d_str)
            astar_segs.extend(pair_segs)
            astar_len += sum(abs(x2 - x1) + abs(y2 - y1) for x1, y1, x2, y2 in pair_segs)
            astar_bends += max(0, len(pair_segs) - 1)
            connected.append(dst_pt)
            remaining.remove(dst_pt)

        if astar_ok and astar_segs:
            subpaths = astar_subpaths
            segs = astar_segs
            wire_len = astar_len
            bends = astar_bends
            junction_dots = []
            mid_seg = segs[len(segs) // 2]
            lx, ly = (mid_seg[0] + mid_seg[2]) / 2.0, (mid_seg[1] + mid_seg[3]) / 2.0
        else:
            stub_svg, stub_len, stub_bends, stub_segs = _render_distant_stubs(
                net, uniq, stroke=stroke, dc_val=dc_val, obstacles=obs, used_labels=ulabels, other_pins=opins, prior_segs=psegs, aux_obstacles=aobs
            )
            return stub_svg, stub_len, stub_bends, True, stub_segs

    svg.append(
        f'    <path d="{" ".join(subpaths)}" fill="none" stroke="{stroke}" '
        f'stroke-width="1.8" stroke-linecap="butt" stroke-linejoin="miter"/>'
    )
    for jx, jy in junction_dots:
        svg.append(f'    <circle cx="{jx:.1f}" cy="{jy:.1f}" r="3.2" fill="{stroke}"/>')

    nlx, nly, _lbox = _place_label_clear(lx, ly, net, obs + aobs, ulabels)
    svg.append(
        f'    <text x="{nlx:.1f}" y="{nly:.1f}" text-anchor="middle" font-size="9" fill="#0f766e">{escape(net)}</text>'
    )
    if dc_val is not None:
        svg.append(
            f'    <rect x="{nlx - 22:.1f}" y="{nly + 4:.1f}" width="44" height="14" rx="3" fill="#dcfce7" stroke="#16a34a" stroke-width="0.9"/>'
        )
        svg.append(
            f'    <text x="{nlx:.1f}" y="{nly + 14:.1f}" text-anchor="middle" font-size="9" font-weight="bold" fill="#15803d">{dc_val:.2f}V</text>'
        )

    return svg, wire_len, bends, False, segs


def _stagger_y(target_y: float, used_ys: list[float], min_gap: float = 34.0) -> float:
    y = max(92.0, target_y)
    if all(abs(y - u) >= min_gap for u in used_ys):
        used_ys.append(y)
        return y
    step = max(36.0, min_gap + 2.0)
    for k in range(1, 80):
        for sign in (1.0, -1.0):
            cand = y + sign * k * step
            if cand >= 92.0 and all(abs(cand - u) >= min_gap for u in used_ys):
                used_ys.append(cand)
                return cand
    used_ys.append(y)
    return y


# Public Layer C exports
ASTAR_MAX_EXPANSIONS = _ASTAR_MAX_EXPANSIONS
channel_axis_dx = _channel_axis_dx
count_wire_crossings = _count_wire_crossings
route_net_orthogonal = _route_net_orthogonal
segment_hits_box = _segment_hits_box
stagger_y = _stagger_y
