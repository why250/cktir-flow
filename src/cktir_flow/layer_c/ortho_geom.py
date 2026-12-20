"""Orthogonal A* routing, obstacle checking, and distant-stub rendering."""
from __future__ import annotations

import re
from collections.abc import Sequence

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
    is_h = abs(y1 - y2) < 0.5
    if not is_h and abs(x1 - x2) >= 0.5:
        return False
    sx1, sx2 = (x1, x2) if x1 <= x2 else (x2, x1)
    sy1, sy2 = (y1, y2) if y1 <= y2 else (y2, y1)
    groups = ((obstacles, 10.0, 20.0), (aux_obstacles, 1.0, 2.0)) if aux_obstacles else ((obstacles, 10.0, 20.0),)
    for boxes, ins, min_span in groups:
        if is_h:
            for ox1, oy1, ox2, oy2 in boxes:
                if oy1 + ins < y1 < oy2 - ins and ox2 - ox1 > min_span and sx2 > ox1 + ins and sx1 < ox2 - ins:
                    return True
        else:
            for ox1, oy1, ox2, oy2 in boxes:
                if ox1 + ins < x1 < ox2 - ins and oy2 - oy1 > min_span and sy2 > oy1 + ins and sy1 < oy2 - ins:
                    return True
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


def _count_perp_crossings(
    segs: list[tuple[float, float, float, float]],
    prior_h: list[tuple[float, float, float]],
    prior_v: list[tuple[float, float, float]],
    tol: float = 1.0,
) -> int:
    """Count strict interior perpendicular crossings of ``segs`` against pre-indexed prior H/V segments."""
    xings = 0
    for x1, y1, x2, y2 in segs:
        if abs(y1 - y2) <= 0.5 and abs(x2 - x1) > 2.0 * tol:
            lo, hi = (x1, x2) if x1 <= x2 else (x2, x1)
            for vx, vy1, vy2 in prior_v:
                if (lo + tol < vx < hi - tol) and (vy1 + tol < y1 < vy2 - tol):
                    xings += 1
        elif abs(x1 - x2) <= 0.5 and abs(y2 - y1) > 2.0 * tol:
            lo, hi = (y1, y2) if y1 <= y2 else (y2, y1)
            for hy, hx1, hx2 in prior_h:
                if (hx1 + tol < x1 < hx2 - tol) and (lo + tol < hy < hi - tol):
                    xings += 1
    return xings


def _index_prior_hv(
    prior_segs: list[tuple[float, float, float, float]],
) -> tuple[list[tuple[float, float, float]], list[tuple[float, float, float]]]:
    prior_h: list[tuple[float, float, float]] = []
    prior_v: list[tuple[float, float, float]] = []
    for ax1, ay1, ax2, ay2 in prior_segs:
        if abs(ay1 - ay2) <= 0.5 and abs(ax2 - ax1) > 2.0:
            prior_h.append((ay1, min(ax1, ax2), max(ax1, ax2)))
        elif abs(ax1 - ax2) <= 0.5 and abs(ay2 - ay1) > 2.0:
            prior_v.append((ax1, min(ay1, ay2), max(ay1, ay2)))
    return prior_h, prior_v


def _pick_clear_trunk_y(
    candidate_y: float, min_x: float, max_x: float, obstacles: list[tuple[float, float, float, float]],
    points: list[tuple[float, float]] | None = None, *, other_pins: list[tuple[float, float]] | None = None,
    prior_segs: list[tuple[float, float, float, float]] | None = None,
    aux_obstacles: list[tuple[float, float, float, float]] | None = None,
    crossing_penalty_weight: float = 12.0,
) -> float:
    """Pick an obstacle-free trunk Y minimizing (prior_wire_crossings * weight) + vertical detour."""
    opins = other_pins or []
    psegs = prior_segs or []
    aobs = aux_obstacles or []
    prior_h, prior_v = _index_prior_hv(psegs)

    def _hits(y: float) -> bool:
        if _segment_hits_other_pin(min_x, y, max_x, y, opins):
            return True
        if _segment_conflicts_prior_wires(min_x, y, max_x, y, psegs):
            return True
        if _segment_hits_any_obstacle(min_x, y, max_x, y, obstacles, aobs):
            return True
        if any(
            _segment_hits_box(min_x, y, max_x, y, b, inset=1.0)
            and not (points and any(abs(py - y) <= 1.5 and b[0] - 2.0 <= px <= b[2] + 2.0 for px, py in points))
            for b in obstacles
        ):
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

    def _score(y: float) -> tuple[float, int, float]:
        segs = [(min_x, y, max_x, y)]
        drops = 0
        if points:
            for px, py in points:
                if abs(py - y) >= 0.5:
                    segs.append((px, py, px, y))
                    drops += 1
        xings = _count_perp_crossings(segs, prior_h, prior_v) if (prior_h or prior_v) else 0
        detour = abs(y - candidate_y)
        return (xings * crossing_penalty_weight + drops * 5.0 + detour * 0.08, xings, detour)

    candidates: list[float] = [
        candidate_y,
        *(sorted({py for _px, py in points}) if points else ()),
        *[candidate_y + d for d in (14.0, -14.0, 24.0, -24.0, 36.0, -36.0, 48.0, -48.0, 64.0, -64.0, 84.0, -84.0, 108.0, -108.0)],
    ]
    if obstacles:
        for b in obstacles:
            if b[2] >= min_x - 2.0 and b[0] <= max_x + 2.0 and abs(0.5 * (b[1] + b[3]) - candidate_y) <= 120.0:
                candidates.extend((b[3] + 10.0, b[1] - 10.0))
        top_y = min(b[1] for b in obstacles)
        bot_y = max(b[3] for b in obstacles)
        for off in (22.0, 34.0, 46.0, 58.0, 72.0):
            candidates.append(top_y - off)
            candidates.append(bot_y + off)

    best_y: float | None = None
    best_key: tuple[float, int, float] | None = None
    for idx, cand in enumerate(dict.fromkeys(round(c, 1) for c in candidates)):
        if _hits(cand):
            continue
        sc = _score(cand)
        if idx == 0 and sc[1] == 0:
            return cand
        if best_key is None or sc < best_key:
            best_key = sc
            best_y = cand
    return best_y if best_y is not None else candidate_y


def _place_label_clear(
    lx: float, ly: float, text: str, obstacles: list[tuple[float, float, float, float]],
    used_labels: list[tuple[float, float, float, float]],
    wire_segs: list[tuple[float, float, float, float]] | None = None,
) -> tuple[float, float, tuple[float, float, float, float]]:
    """Find a non-overlapping position for a net label clearing obstacles and wires."""
    w, h = max(22.0, len(text) * 5.6 + 6.0), 12.0
    dxs = (0.0, w * 0.5 + 6.0, -(w * 0.5 + 6.0), 28.0, -28.0, 56.0, -56.0)
    for dy in (-6.0, 14.0, -18.0, 26.0, -30.0, 38.0):
        for dx in dxs:
            cx, cy = lx + dx, ly + dy
            box = (cx - w / 2.0, cy - h + 2.0, cx + w / 2.0, cy + 2.0)
            if any(_bboxes_overlap(box, ob) for ob in obstacles) or any(_bboxes_overlap(box, lb) for lb in used_labels):
                continue
            if wire_segs and any(_segment_hits_box(s[0], s[1], s[2], s[3], box, inset=0.0) for s in wire_segs):
                continue
            used_labels.append(box)
            return cx, cy, box
    box = (lx - w / 2.0, ly - h - 4.0, lx + w / 2.0, ly - 4.0)
    used_labels.append(box)
    return lx, ly - 6.0, box



def _normalize_other_pins(
    other_pins: Sequence[tuple[float, float]] | set[tuple[int, int]],
) -> list[tuple[float, float]]:
    """Normalize integer or float pin tuples into float (x, y) pairs."""
    return [(float(p[0]), float(p[1])) for p in other_pins]


def _segs_clear(
    segs: Sequence[tuple[float, float, float, float]],
    obstacles: Sequence[tuple[float, float, float, float]],
    aux_obstacles: Sequence[tuple[float, float, float, float]],
    other_pins: Sequence[tuple[float, float]],
    prior_segs: Sequence[tuple[float, float, float, float]],
) -> bool:
    """Return True if all orthogonal segments clear obstacles, foreign pins, and prior wires."""
    obs_list = list(obstacles)
    aux_list = list(aux_obstacles)
    opins_list = list(other_pins)
    psegs_list = list(prior_segs)
    for x1, y1, x2, y2 in segs:
        if abs(x2 - x1) < 0.5 and abs(y2 - y1) < 0.5:
            continue
        if _segment_hits_any_obstacle(x1, y1, x2, y2, obs_list, aux_list):
            return False
        if _segment_hits_other_pin(x1, y1, x2, y2, opins_list):
            return False
        if _segment_conflicts_prior_wires(x1, y1, x2, y2, psegs_list):
            return False
    return True


def _has_foreign_t_touch(
    segs: Sequence[tuple[float, float, float, float]],
    prior_segs: Sequence[tuple[float, float, float, float]],
    tol: float = 1.6,
) -> bool:
    """Return True if any segment endpoint touches a foreign prior wire (or vice versa)."""
    for x1, y1, x2, y2 in segs:
        for px1, py1, px2, py2 in prior_segs:
            for ex, ey in ((x1, y1), (x2, y2)):
                if abs(py1 - py2) < 0.5 and abs(ey - py1) <= tol and min(px1, px2) - tol <= ex <= max(px1, px2) + tol:
                    return True
                if abs(px1 - px2) < 0.5 and abs(ex - px1) <= tol and min(py1, py2) - tol <= ey <= max(py1, py2) + tol:
                    return True
            for ex, ey in ((px1, py1), (px2, py2)):
                if abs(y1 - y2) < 0.5 and abs(ey - y1) <= tol and min(x1, x2) - tol <= ex <= max(x1, x2) + tol:
                    return True
                if abs(x1 - x2) < 0.5 and abs(ex - x1) <= tol and min(y1, y2) - tol <= ey <= max(y1, y2) + tol:
                    return True
    return False


_BIAS_CTRL_NET_RE = re.compile(
    r"^(?:vb|ib|bias|vref|iref|vcm|en|enb|rst|reset|clk|clkb|pd|pdb|ctrl|sel|sw|phi|sample|comp|done|ready|valid|start|sar)[a-z0-9_\[\]]*$",
    re.IGNORECASE,
)
_DIFF_SIGNAL_RE = re.compile(
    r"^(?:in|out|vin|vout|vip|vinn|vop|von|inp|inn|outp|outn|out_p|out_n|d_in|d_out)[0-9_]*[pn]?$",
    re.IGNORECASE,
)


def _is_bias_or_control_net(net: str) -> bool:
    """Return True for non-differential bias/control/clock nets eligible for local stub promotion."""
    n = net.strip()
    if not n or _DIFF_SIGNAL_RE.match(n):
        return False
    return bool(_BIAS_CTRL_NET_RE.match(n))


def _pt_on_ortho_seg(px: float, py: float, seg: tuple[float, float, float, float], tol: float = 1.6) -> bool:
    x1, y1, x2, y2 = seg
    if abs(y1 - y2) < 0.5:
        return abs(py - y1) <= tol and (min(x1, x2) - tol <= px <= max(x1, x2) + tol)
    if abs(x1 - x2) < 0.5:
        return abs(px - x1) <= tol and (min(y1, y2) - tol <= py <= max(y1, y2) + tol)
    return False


def _segs_collinear_overlap(
    s1: tuple[float, float, float, float],
    s2: tuple[float, float, float, float],
    tol: float = 1.6,
) -> bool:
    x1a, y1a, x1b, y1b = s1
    x2a, y2a, x2b, y2b = s2
    h1 = abs(y1a - y1b) < 0.5
    h2 = abs(y2a - y2b) < 0.5
    if h1 and h2 and abs(y1a - y2a) <= tol:
        return max(min(x1a, x1b), min(x2a, x2b)) <= min(max(x1a, x1b), max(x2a, x2b)) + tol
    v1 = abs(x1a - x1b) < 0.5
    v2 = abs(x2a - x2b) < 0.5
    if v1 and v2 and abs(x1a - x2a) <= tol:
        return max(min(y1a, y1b), min(y2a, y2b)) <= min(max(y1a, y1b), max(y2a, y2b)) + tol
    return False


def _seg_endpoint_touches_seg(
    s1: tuple[float, float, float, float],
    s2: tuple[float, float, float, float],
    tol: float = 1.6,
) -> bool:
    return (
        _pt_on_ortho_seg(s1[0], s1[1], s2, tol=tol)
        or _pt_on_ortho_seg(s1[2], s1[3], s2, tol=tol)
        or _pt_on_ortho_seg(s2[0], s2[1], s1, tol=tol)
        or _pt_on_ortho_seg(s2[2], s2[3], s1, tol=tol)
    )


def _validate_candidate_segments(
    cand_segs: list[tuple[float, float, float, float]],
    *,
    obstacles: list[tuple[float, float, float, float]],
    foreign_pins: list[tuple[float, float]],
    prior_segs: list[tuple[float, float, float, float]],
    aux_obstacles: list[tuple[float, float, float, float]] | None = None,
) -> bool:
    """Validate that candidate segments hit zero obstacles, zero aux obstacles, zero foreign pins, and zero foreign wire contacts."""
    aux_obs = aux_obstacles or ()
    for seg in cand_segs:
        x1, y1, x2, y2 = seg
        if any(_segment_hits_box(x1, y1, x2, y2, b, inset=4.0) for b in obstacles):
            return False
        if any(_segment_hits_box(x1, y1, x2, y2, b, inset=0.0) for b in aux_obs):
            return False
        if any(_pt_on_ortho_seg(fx, fy, seg, tol=1.6) for fx, fy in foreign_pins):
            return False
        for ps in prior_segs:
            if _segs_collinear_overlap(seg, ps, tol=1.6) or _seg_endpoint_touches_seg(seg, ps, tol=1.6):
                return False
    return True


def _find_clear_vertical_x(
    pin_pt: tuple[float, float],
    lane_y: float,
    start_x: float,
    step_dx: float,
    *,
    obstacles: list[tuple[float, float, float, float]],
    foreign_pins: list[tuple[float, float]],
    prior_segs: list[tuple[float, float, float, float]],
    aux_obstacles: list[tuple[float, float, float, float]] | None = None,
    max_steps: int = 24,
) -> float | None:
    """Find a clear vertical drop lane x near start_x within a fixed search bound."""
    px, py = pin_pt
    for k in range(max_steps):
        cx = start_x + k * step_dx
        segs: list[tuple[float, float, float, float]] = []
        if abs(cx - px) > 1e-6:
            segs.append((px, py, cx, py))
        if abs(lane_y - py) > 1e-6:
            segs.append((cx, py, cx, lane_y))
        if _validate_candidate_segments(
            segs, obstacles=obstacles, foreign_pins=foreign_pins, prior_segs=prior_segs, aux_obstacles=aux_obstacles
        ):
            return cx
    return None
