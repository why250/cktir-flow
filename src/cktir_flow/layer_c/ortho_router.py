"""Orthogonal A* routing, obstacle checking, and distant-stub rendering."""
from __future__ import annotations

import re
from collections.abc import Mapping
from html import escape

from ..layer_a.primitives import bboxes_overlap as _bboxes_overlap  # noqa: F401
from .ortho_geom import (  # noqa: F401
    _ASTAR_BEND_COST,
    _ASTAR_GRID,
    _ASTAR_MAX_EXPANSIONS,
    _ASTAR_STEP_COST,
    _ASTAR_WIRE_CROSS_COST,
    _DISTANT_MANHATTAN,
    _DISTANT_SPAN_X,
    _channel_axis_dx,
    _count_perp_crossings,
    _count_wire_crossings,
    _index_prior_hv,
    _pick_clear_trunk_y,
    _place_label_clear,
    _segment_conflicts_prior_wires,
    _segment_hits_any_obstacle,
    _segment_hits_box,
    _segment_hits_other_pin,
)
from .stubs import _render_distant_stubs  # noqa: E402, F401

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
    crossing_penalty_weight: float = 12.0,
    signal_stub_span_threshold: float = 0.0,
    signal_stub_min_crossings: int = 4,
    force_local_stub: bool = False,
    preferred_cells: Mapping[tuple[int, int], float] | None = None,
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

    if force_local_stub or (allow_distant_stubs and (len(uniq) >= 3 or span_x > min_stub_span_x * 1.6) and (span_x > min_stub_span_x * 1.15 or manhattan > min_stub_span_x * 1.65)):
        stub_svg, stub_len, stub_bends, segs = _render_distant_stubs(
            net, uniq, stroke=stroke, dc_val=dc_val, obstacles=obs, used_labels=ulabels, other_pins=opins, prior_segs=psegs, aux_obstacles=aobs
        )
        return stub_svg, stub_len, stub_bends, True, segs

    subpaths: list[str] = []
    junction_dots: list[tuple[float, float]] = []
    segs: list[tuple[float, float, float, float]] = []

    from .route_polish import (
        try_best_steiner_direct_tap,
        try_clean_u_detour_tap,
        try_collinear_spine_route,
        try_direct_or_l_route,
    )

    fast_segs = (
        try_direct_or_l_route(
            uniq, obs, _index_prior_hv(psegs), opins,
            crossing_penalty=crossing_penalty_weight, aux_obstacles=aobs, prior_segs=psegs,
        )
        if len(uniq) in (2, 3) and not preferred_cells
        else None
    )
    if fast_segs is not None:
        if len(fast_segs) == 2 and abs(fast_segs[0][2] - fast_segs[1][0]) < 0.5 and abs(fast_segs[0][3] - fast_segs[1][1]) < 0.5:
            a, b = fast_segs
            subpaths.append(f"M {a[0]:.1f} {a[1]:.1f} L {a[2]:.1f} {a[3]:.1f} L {b[2]:.1f} {b[3]:.1f}")
            bends += 1
        else:
            for sx1, sy1, sx2, sy2 in fast_segs:
                subpaths.append(f"M {sx1:.1f} {sy1:.1f} L {sx2:.1f} {sy2:.1f}")
            if len(fast_segs) >= 2:
                bends += 1
                if len(uniq) == 3:
                    a, b = fast_segs[0], fast_segs[1]
                    jx, jy = b[2], b[3]
                    if (min(a[0], a[2]) + 0.5 < jx < max(a[0], a[2]) - 0.5) or (min(a[1], a[3]) + 0.5 < jy < max(a[1], a[3]) - 0.5):
                        junction_dots.append((jx, jy))
        segs.extend(fast_segs)
        wire_len += sum(abs(sx2 - sx1) + abs(sy2 - sy1) for sx1, sy1, sx2, sy2 in fast_segs)
        lx, ly = (fast_segs[0][0] + fast_segs[0][2]) / 2, (fast_segs[0][1] + fast_segs[0][3]) / 2
    elif (
        3 <= len(uniq) <= 8
        and not preferred_cells
        and (spine_pack := try_collinear_spine_route(
            uniq, obs, _index_prior_hv(psegs), opins,
            crossing_penalty=crossing_penalty_weight, aux_obstacles=aobs, prior_segs=psegs,
        ))
        is not None
    ):
        sp_segs, sp_juncs = spine_pack
        for sx1, sy1, sx2, sy2 in sp_segs:
            subpaths.append(f"M {sx1:.1f} {sy1:.1f} L {sx2:.1f} {sy2:.1f}")
        segs.extend(sp_segs)
        junction_dots.extend(sp_juncs)
        wire_len += sum(abs(sx2 - sx1) + abs(sy2 - sy1) for sx1, sy1, sx2, sy2 in sp_segs)
        bends += max(0, len(sp_segs) - 1)
        lx, ly = (sp_segs[0][0] + sp_segs[0][2]) / 2, (sp_segs[0][1] + sp_segs[0][3]) / 2
    elif len(uniq) == 2:
        (x1, y1), (x2, y2) = uniq
        trunk_y = _pick_clear_trunk_y(
            (y1 + y2) / 2.0, min_x, max_x, obs, uniq,
            other_pins=opins, prior_segs=psegs, aux_obstacles=aobs,
            crossing_penalty_weight=crossing_penalty_weight,
        )
        subpaths.append(f"M {x1:.1f} {y1:.1f} L {x1:.1f} {trunk_y:.1f} L {x2:.1f} {trunk_y:.1f} L {x2:.1f} {y2:.1f}")
        segs.extend([(x1, y1, x1, trunk_y), (x1, trunk_y, x2, trunk_y), (x2, trunk_y, x2, y2)])
        wire_len += abs(trunk_y - y1) + abs(x2 - x1) + abs(y2 - trunk_y)
        bends += 2
        lx, ly = (x1 + x2) / 2, trunk_y
    else:
        sorted_ys = sorted(ys)
        cand_y = (min(b[1] for b in obs) - 22.0) if (prefer_outer_lane and obs) else sorted_ys[len(sorted_ys) // 2]
        from .trunk_bus import _build_h_trunk_with_bridges

        trunk_y = _pick_clear_trunk_y(cand_y, min_x, max_x, obs, uniq, other_pins=opins, prior_segs=psegs, aux_obstacles=aobs, crossing_penalty_weight=crossing_penalty_weight)
        b_segs, b_juncs, b_len, b_bends, _n_br = _build_h_trunk_with_bridges(
            uniq, trunk_y, obs, aobs, list(opins), psegs
        )
        for sx1, sy1, sx2, sy2 in b_segs:
            subpaths.append(f"M {sx1:.1f} {sy1:.1f} L {sx2:.1f} {sy2:.1f}")
        segs.extend(b_segs)
        junction_dots.extend(b_juncs)
        wire_len += b_len
        bends += b_bends
        lx, ly = (min_x + max_x) / 2, trunk_y

    def _segs_have_conflict(cand_segs: list[tuple[float, float, float, float]]) -> bool:
        if _count_wire_crossings(cand_segs, obs, aux_obstacles=aobs) > 0:
            return True
        return any(
            _segment_hits_other_pin(x1, y1, x2, y2, opins) or _segment_conflicts_prior_wires(x1, y1, x2, y2, psegs)
            for x1, y1, x2, y2 in cand_segs
        )

    # P6 Escalation: invoke A* on conflict, or opportunistically when trunk crosses >= 2 prior wires
    _has_conflict = _segs_have_conflict(segs)
    _has_pref = bool(preferred_cells)
    _ph_cur, _pv_cur = _index_prior_hv(psegs) if (not _has_conflict and crossing_penalty_weight > 0 and len(uniq) <= 6 and psegs) else ([], [])
    _trunk_xings = _count_perp_crossings(segs, _ph_cur, _pv_cur) if (_ph_cur or _pv_cur) else 0
    if _has_conflict or _has_pref or (fast_segs is None and _trunk_xings >= 3):
        bounds = (
            min([min_x] + [b[0] for b in obs]) - 100.0, min([min_y] + [b[1] for b in obs]) - 100.0,
            max([max_x] + [b[2] for b in obs]) + 100.0, max([max_y] + [b[3] for b in obs]) + 100.0,
        )
        astar_subpaths: list[str] = []
        astar_segs: list[tuple[float, float, float, float]] = []
        astar_junctions: list[tuple[float, float]] = []
        astar_len = 0.0
        astar_bends = 0
        astar_ok = True
        connected = [uniq[0]]
        remaining = list(uniq[1:])
        _tap_hv = _index_prior_hv(psegs)
        while remaining:
            direct_tap = (
                try_best_steiner_direct_tap(
                    connected, astar_segs, remaining, obs, _tap_hv, opins,
                    crossing_penalty=crossing_penalty_weight, aux_obstacles=aobs, prior_segs=psegs,
                )
                if not preferred_cells
                else None
            )
            if direct_tap is not None:
                src_pt, dst_pt, path, is_interior = direct_tap
            else:
                best_pair = min(
                    ((abs(a[0] - b[0]) + abs(a[1] - b[1]), a, b) for a in connected for b in remaining),
                    key=lambda item: item[0],
                )
                _dist, src_pt, dst_pt = best_pair
                is_interior = False
                path = None if preferred_cells else try_clean_u_detour_tap(src_pt, dst_pt, obs, _tap_hv, opins, crossing_penalty=crossing_penalty_weight, aux_obstacles=aobs, prior_segs=psegs)
                if path is None:
                    path = _astar_pair_orthogonal(src_pt, dst_pt, obs, occ, bounds, other_pins=opins, prior_segs=psegs, aux_obstacles=aobs, history_cost=history_cost, max_expansions=max_expansions, crossing_penalty_weight=crossing_penalty_weight, preferred_cells=preferred_cells)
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
            if is_interior:
                astar_junctions.append(src_pt)
            astar_len += sum(abs(x2 - x1) + abs(y2 - y1) for x1, y1, x2, y2 in pair_segs)
            astar_bends += max(0, len(pair_segs) - 1)
            connected.append(dst_pt)
            remaining.remove(dst_pt)

        _adopt_astar = astar_ok and bool(astar_segs)
        if _adopt_astar and not _has_conflict and not _has_pref:
            _astar_xings = _count_perp_crossings(astar_segs, _ph_cur, _pv_cur)
            _adopt_astar = _astar_xings < _trunk_xings and astar_bends <= bends + 1 and astar_len <= wire_len * 1.6 + 80.0
        if _adopt_astar:
            subpaths = astar_subpaths
            segs = astar_segs
            wire_len = astar_len
            bends = astar_bends
            junction_dots = astar_junctions
            mid_seg = segs[len(segs) // 2]
            lx, ly = (mid_seg[0] + mid_seg[2]) / 2.0, (mid_seg[1] + mid_seg[3]) / 2.0
        elif _has_conflict:
            stub_svg, stub_len, stub_bends, stub_segs = _render_distant_stubs(
                net, uniq, stroke=stroke, dc_val=dc_val, obstacles=obs, used_labels=ulabels, other_pins=opins, prior_segs=psegs, aux_obstacles=aobs
            )
            return stub_svg, stub_len, stub_bends, True, stub_segs

    if signal_stub_span_threshold > 0.0 and psegs and _is_bias_or_control_net(net):
        _ph_f, _pv_f = _index_prior_hv(psegs)
        _final_xings = _count_perp_crossings(segs, _ph_f, _pv_f) if (_ph_f or _pv_f) else 0
        _high_span = span_x >= signal_stub_span_threshold * 0.45 or manhattan >= signal_stub_span_threshold * 0.65
        if _final_xings >= signal_stub_min_crossings and (_high_span or _final_xings >= signal_stub_min_crossings + 2):
            stub_svg, stub_len, stub_bends, stub_segs = _render_distant_stubs(
                net, uniq, stroke=stroke, dc_val=dc_val, obstacles=obs, used_labels=ulabels, other_pins=opins, prior_segs=psegs, aux_obstacles=aobs
            )
            return stub_svg, stub_len, stub_bends, True, stub_segs

    svg.append(f'    <path d="{" ".join(subpaths)}" fill="none" stroke="{stroke}" stroke-width="1.8" stroke-linecap="butt" stroke-linejoin="miter"/>')
    for jx, jy in junction_dots:
        svg.append(f'    <circle cx="{jx:.1f}" cy="{jy:.1f}" r="3.2" fill="{stroke}"/>')

    nlx, nly, _lbox = _place_label_clear(lx, ly, net, obs + aobs, ulabels, wire_segs=segs)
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
