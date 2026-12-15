"""Layer C: Multi-instance and port-bundle bus corridor routing."""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from html import escape

from cktir.model import Module

from ..layer_a.bus import split_bus_bit
from ..layer_a.primitives import SymbolRender
from .ortho_router import segment_hits_box as _segment_hits_box


@dataclass(frozen=True)
class BusCorridorResult:
    """Bundled bus wires routed cleanly in a dedicated top/bottom corridor."""

    routed_nets: frozenset[str]
    svg_paths: tuple[str, ...]
    segments: tuple[tuple[float, float, float, float], ...]
    total_length: float
    total_bends: int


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


def route_multi_instance_bus_corridors(
    module: Module,
    placed_insts: dict[str, SymbolRender],
    all_rails: set[str],
    *,
    min_bus_width: int = 4,
    track_pitch: float = 10.0,
) -> BusCorridorResult:
    """Detect indexed multi-bit buses (>= 4 bits) between instances and route as a clean corridor bundle."""
    if len(placed_insts) < 2 or module.devices:
        return BusCorridorResult(frozenset(), (), (), 0.0, 0)

    # Map each net to its list of (inst_name, px, py) pins
    net_endpoints: dict[str, list[tuple[str, float, float]]] = defaultdict(list)
    all_inst_pins: list[tuple[float, float]] = []
    for iname in sorted(placed_insts):
        inst = module.instances[iname]
        sym = placed_insts[iname]
        for pname, (px, py) in sym.pins.items():
            all_inst_pins.append((px, py))
            net = inst.pin_bindings.get(pname)
            if net and net not in all_rails:
                net_endpoints[net].append((iname, px, py))

    # Group 2-endpoint internal indexed nets by (inst_pair, stem, syntax)
    pair_bundles: dict[tuple[tuple[str, str], tuple[str, str]], list[tuple[int, str, tuple[float, float], tuple[float, float]]]] = defaultdict(list)
    internal_two_ep: list[tuple[tuple[str, str], int, str, tuple[str, float, float], tuple[str, float, float]]] = []
    for net in sorted(net_endpoints):
        if net in module.ports:
            continue
        eps = net_endpoints[net]
        if len(eps) != 2 or eps[0][0] == eps[1][0]:
            continue
        parsed = split_bus_bit(net)
        if parsed is None:
            continue
        stem, bit_idx, syntax = parsed
        group_key = (stem, syntax)
        e0, e1 = sorted(eps, key=lambda item: item[0])
        pair_bundles[((e0[0], e1[0]), group_key)].append((bit_idx, net, (e0[1], e0[2]), (e1[1], e1[2])))
        internal_two_ep.append((group_key, bit_idx, net, e0, e1))

    # Compute overall bounding box of all instances so the corridor runs cleanly outside them
    obstacles = [sym.bbox for sym in placed_insts.values()]
    max_y = max(sym.bbox[3] for sym in placed_insts.values())
    base_corridor_y = max_y + 44.0

    routed_nets: set[str] = set()
    svg_paths: list[str] = []
    segments: list[tuple[float, float, float, float]] = []
    total_len = 0.0
    total_bends = 0

    track_idx = 0
    side_lane_count: dict[tuple[str, str], int] = defaultdict(int)
    for key in sorted(pair_bundles):
        entries = sorted(pair_bundles[key], key=lambda item: item[0])
        if len(entries) < min_bus_width:
            continue
        (inst_a, inst_b), _ = key
        bbox_a = placed_insts[inst_a].bbox
        bbox_b = placed_insts[inst_b].bbox

        # Check if all bundle pins directly face each other across a clear inter-column gap
        sample_x1, _ = entries[0][2]
        sample_x2, _ = entries[0][3]
        side_a0 = "L" if sample_x1 <= (bbox_a[0] + bbox_a[2]) / 2.0 else "R"
        side_b0 = "L" if sample_x2 <= (bbox_b[0] + bbox_b[2]) / 2.0 else "R"
        facing_ab = side_a0 == "R" and side_b0 == "L" and bbox_a[2] + 36.0 < bbox_b[0]
        facing_ba = side_b0 == "R" and side_a0 == "L" and bbox_b[2] + 36.0 < bbox_a[0]

        direct_channel = False
        if facing_ab or facing_ba:
            gap_l = (bbox_a[2] if facing_ab else bbox_b[2]) + 14.0
            gap_r = (bbox_b[0] if facing_ab else bbox_a[0]) - 14.0
            all_ys = [y for _, _, (_, y1), (_, y2) in entries for y in (y1, y2)]
            y_lo, y_hi = min(all_ys) - 8.0, max(all_ys) + 8.0
            blocked = any(
                other not in (inst_a, inst_b)
                and not (
                    sym.bbox[2] < gap_l
                    or sym.bbox[0] > gap_r
                    or sym.bbox[3] < y_lo
                    or sym.bbox[1] > y_hi
                )
                for other, sym in placed_insts.items()
            )
            if not blocked and (gap_r - gap_l) >= max(24.0, len(entries) * 5.0):
                direct_channel = True

        for _, net, (x1, y1), (x2, y2) in entries:
            side_a = "L" if x1 <= (bbox_a[0] + bbox_a[2]) / 2.0 else "R"
            side_b = "L" if x2 <= (bbox_b[0] + bbox_b[2]) / 2.0 else "R"
            la = side_lane_count[(inst_a, side_a)]
            lb = side_lane_count[(inst_b, side_b)]
            foreign_pins = [
                pt
                for pt in all_inst_pins
                if math.hypot(pt[0] - x1, pt[1] - y1) > 1.2 and math.hypot(pt[0] - x2, pt[1] - y2) > 1.2
            ]

            pts: list[tuple[float, float]] | None = None
            used_corridor_track = False
            if direct_channel:
                lane_x = (
                    (bbox_a[2] + 18.0 + la * 6.0)
                    if facing_ab
                    else (bbox_b[2] + 18.0 + lb * 6.0)
                )
                cand_pts = (
                    [(x1, y1), (x2, y2)]
                    if abs(y1 - y2) <= 1.0
                    else [(x1, y1), (lane_x, y1), (lane_x, y2), (x2, y2)]
                )
                cand_segs = [
                    (cand_pts[k][0], cand_pts[k][1], cand_pts[k + 1][0], cand_pts[k + 1][1])
                    for k in range(len(cand_pts) - 1)
                    if abs(cand_pts[k][0] - cand_pts[k + 1][0]) > 1e-6
                    or abs(cand_pts[k][1] - cand_pts[k + 1][1]) > 1e-6
                ]
                if _validate_candidate_segments(
                    cand_segs, obstacles=obstacles, foreign_pins=foreign_pins, prior_segs=segments
                ):
                    pts = cand_pts

            if pts is None:
                lane_y = base_corridor_y + track_idx * track_pitch
                start_xa = (bbox_a[0] - 14.0 - la * 6.0) if side_a == "L" else (bbox_a[2] + 14.0 + la * 6.0)
                step_a = -6.0 if side_a == "L" else 6.0
                out_x1 = _find_clear_vertical_x(
                    (x1, y1),
                    lane_y,
                    start_xa,
                    step_a,
                    obstacles=obstacles,
                    foreign_pins=foreign_pins,
                    prior_segs=segments,
                )
                if out_x1 is None:
                    continue
                start_xb = (bbox_b[0] - 14.0 - lb * 6.0) if side_b == "L" else (bbox_b[2] + 14.0 + lb * 6.0)
                step_b = -6.0 if side_b == "L" else 6.0
                out_x2 = _find_clear_vertical_x(
                    (x2, y2),
                    lane_y,
                    start_xb,
                    step_b,
                    obstacles=obstacles,
                    foreign_pins=foreign_pins,
                    prior_segs=segments,
                )
                if out_x2 is None:
                    continue
                cand_pts = [
                    (x1, y1),
                    (out_x1, y1),
                    (out_x1, lane_y),
                    (out_x2, lane_y),
                    (out_x2, y2),
                    (x2, y2),
                ]
                cand_segs = [
                    (cand_pts[k][0], cand_pts[k][1], cand_pts[k + 1][0], cand_pts[k + 1][1])
                    for k in range(len(cand_pts) - 1)
                    if abs(cand_pts[k][0] - cand_pts[k + 1][0]) > 1e-6
                    or abs(cand_pts[k][1] - cand_pts[k + 1][1]) > 1e-6
                ]
                if not _validate_candidate_segments(
                    cand_segs, obstacles=obstacles, foreign_pins=foreign_pins, prior_segs=segments
                ):
                    continue
                pts = cand_pts
                used_corridor_track = True

            d_str = f"M {pts[0][0]:.1f} {pts[0][1]:.1f} " + " ".join(f"L {px:.1f} {py:.1f}" for px, py in pts[1:])
            svg_paths.append(
                f'    <path d="{d_str}" data-net="{escape(net)}" data-net-class="bus" fill="none" stroke="#0369a1" stroke-width="1.4" '
                f'stroke-linecap="butt" stroke-linejoin="miter"/>'
            )
            seg_count = 0
            for k in range(len(pts) - 1):
                p0, p1 = pts[k], pts[k + 1]
                if abs(p0[0] - p1[0]) > 1e-6 or abs(p0[1] - p1[1]) > 1e-6:
                    segments.append((p0[0], p0[1], p1[0], p1[1]))
                    total_len += abs(p1[0] - p0[0]) + abs(p1[1] - p0[1])
                    seg_count += 1
            total_bends += max(0, seg_count - 1)
            routed_nets.add(net)
            if used_corridor_track:
                track_idx += 1
            side_lane_count[(inst_a, side_a)] += 1
            side_lane_count[(inst_b, side_b)] += 1

    # Also detect hub-to-family 2-terminal indexed buses (e.g., CN_0..CN_10 from one DAC hub to N bit-slices)
    hub_groups: dict[tuple[str, str], list[tuple[int, str, tuple[str, float, float], tuple[str, float, float]]]] = defaultdict(list)
    for prefix, bit_idx, net, e0, e1 in internal_two_ep:
        if net in routed_nets:
            continue
        hub_groups[(e0[0], prefix)].append((bit_idx, net, e0, e1))
        hub_groups[(e1[0], prefix)].append((bit_idx, net, e1, e0))

    # Pick hub groups with >= min_bus_width nets (preferring largest groups deterministically)
    for (_hub, _pref), entries in sorted(hub_groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        if len(entries) < min_bus_width:
            continue
        for _, net, ep_a, ep_b in sorted(entries, key=lambda item: (item[0], item[1])):
            if net in routed_nets:
                continue
            inst_a, x1, y1 = ep_a
            inst_b, x2, y2 = ep_b
            bbox_a = placed_insts[inst_a].bbox
            bbox_b = placed_insts[inst_b].bbox
            side_a = "L" if x1 <= (bbox_a[0] + bbox_a[2]) / 2.0 else "R"
            side_b = "L" if x2 <= (bbox_b[0] + bbox_b[2]) / 2.0 else "R"
            lane_y = base_corridor_y + track_idx * track_pitch
            foreign_pins = [
                pt
                for pt in all_inst_pins
                if math.hypot(pt[0] - x1, pt[1] - y1) > 1.2 and math.hypot(pt[0] - x2, pt[1] - y2) > 1.2
            ]
            la = side_lane_count[(inst_a, side_a)]
            lb = side_lane_count[(inst_b, side_b)]
            start_xa = (bbox_a[0] - 14.0 - la * 6.0) if side_a == "L" else (bbox_a[2] + 14.0 + la * 6.0)
            step_a = -6.0 if side_a == "L" else 6.0
            out_x1 = _find_clear_vertical_x(
                (x1, y1),
                lane_y,
                start_xa,
                step_a,
                obstacles=obstacles,
                foreign_pins=foreign_pins,
                prior_segs=segments,
            )
            if out_x1 is None:
                continue
            start_xb = (bbox_b[0] - 14.0 - lb * 6.0) if side_b == "L" else (bbox_b[2] + 14.0 + lb * 6.0)
            step_b = -6.0 if side_b == "L" else 6.0
            out_x2 = _find_clear_vertical_x(
                (x2, y2),
                lane_y,
                start_xb,
                step_b,
                obstacles=obstacles,
                foreign_pins=foreign_pins,
                prior_segs=segments,
            )
            if out_x2 is None:
                continue
            pts = [
                (x1, y1),
                (out_x1, y1),
                (out_x1, lane_y),
                (out_x2, lane_y),
                (out_x2, y2),
                (x2, y2),
            ]
            cand_segs = [
                (pts[k][0], pts[k][1], pts[k + 1][0], pts[k + 1][1])
                for k in range(len(pts) - 1)
                if abs(pts[k][0] - pts[k + 1][0]) > 1e-6 or abs(pts[k][1] - pts[k + 1][1]) > 1e-6
            ]
            if not _validate_candidate_segments(
                cand_segs, obstacles=obstacles, foreign_pins=foreign_pins, prior_segs=segments
            ):
                continue
            d_str = f"M {pts[0][0]:.1f} {pts[0][1]:.1f} " + " ".join(f"L {px:.1f} {py:.1f}" for px, py in pts[1:])
            svg_paths.append(
                f'    <path d="{d_str}" data-net="{escape(net)}" data-net-class="bus" fill="none" stroke="#0369a1" stroke-width="1.4" '
                f'stroke-linecap="butt" stroke-linejoin="miter"/>'
            )
            segments.extend(cand_segs)
            total_len += sum(abs(s[2] - s[0]) + abs(s[3] - s[1]) for s in cand_segs)
            total_bends += max(0, len(cand_segs) - 1)
            routed_nets.add(net)
            track_idx += 1
            side_lane_count[(inst_a, side_a)] += 1
            side_lane_count[(inst_b, side_b)] += 1

    return BusCorridorResult(
        routed_nets=frozenset(routed_nets),
        svg_paths=tuple(svg_paths),
        segments=tuple(segments),
        total_length=total_len,
        total_bends=total_bends,
    )


def route_port_bundles(
    module: Module,
    placed_insts: dict[str, SymbolRender],
    port_anchors: dict[str, tuple[float, float]],
    *,
    min_bus_width: int = 4,
    prior_segments: list[tuple[float, float, float, float]] | None = None,
    aux_obstacles: list[tuple[float, float, float, float]] | None = None,
    track_pitch: float = 10.0,
) -> BusCorridorResult:
    """Route indexed multi-bit port bundles (>= min_bus_width bits) in bit-ordered outer corridors.

    Distinguishes compact 2-3 terminal port bundles from high-fanout control/reference nets,
    validates every segment against instance obstacles and foreign pins, and marks only
    completely connected nets as routed.
    """
    if not placed_insts or not port_anchors or module.devices:
        return BusCorridorResult(frozenset(), (), (), 0.0, 0)

    # Collect instance pin endpoints per net and all pin coordinates for foreign-pin protection
    net_inst_eps: dict[str, list[tuple[str, float, float]]] = defaultdict(list)
    all_pins: list[tuple[float, float]] = list(port_anchors.values())
    for iname in sorted(placed_insts):
        inst = module.instances[iname]
        sym = placed_insts[iname]
        for pname, (px, py) in sym.pins.items():
            all_pins.append((px, py))
            net = inst.pin_bindings.get(pname)
            if net:
                net_inst_eps[net].append((iname, px, py))

    # Group indexed port nets by (stem, syntax) with numeric sorting
    port_bundles: dict[tuple[str, str], list[tuple[int, str]]] = defaultdict(list)
    for pname in sorted(port_anchors):
        parsed = split_bus_bit(pname)
        if parsed is None:
            continue
        stem, bit_idx, syntax = parsed
        eps = net_inst_eps.get(pname, [])
        # Distinguish compact bundles (1..3 instance pins + port) from high-fanout global control nets
        if 1 <= len(eps) <= 3:
            port_bundles[(stem, syntax)].append((bit_idx, pname))

    obstacles = [sym.bbox for sym in placed_insts.values()]
    prior = list(prior_segments or [])
    max_y = max(sym.bbox[3] for sym in placed_insts.values())
    if prior:
        max_y = max(max_y, max(max(s[1], s[3]) for s in prior))
    base_corridor_y = max_y + 20.0

    min_inst_x = min(sym.bbox[0] for sym in placed_insts.values())
    max_inst_x = max(sym.bbox[2] for sym in placed_insts.values())
    mid_x = (min_inst_x + max_inst_x) * 0.5

    routed_nets: set[str] = set()
    svg_paths: list[str] = []
    segments: list[tuple[float, float, float, float]] = []
    total_len = 0.0
    total_bends = 0

    track_idx = 0
    side_lane_count: dict[tuple[str, str], int] = defaultdict(int)
    port_lane_count: dict[str, int] = defaultdict(int)

    for _prefix, entries in sorted(port_bundles.items()):
        if len(entries) < min_bus_width:
            continue
        for _bit_idx, net in sorted(entries, key=lambda item: (item[0], item[1])):
            ax, ay = port_anchors[net]
            inst_eps = net_inst_eps[net]
            net_pin_pts = [(ax, ay), *((px, py) for _, px, py in inst_eps)]
            foreign_pins = [
                pt
                for pt in all_pins
                if not any(math.hypot(pt[0] - np[0], pt[1] - np[1]) <= 1.2 for np in net_pin_pts)
            ]

            lane_y = base_corridor_y + track_idx * track_pitch
            cur_prior = prior + segments

            # Find clear drop lane for the port anchor
            port_side = "L" if ax <= mid_x else "R"
            pl = port_lane_count[port_side]
            p_start_x = (ax + 12.0 + pl * 6.0) if port_side == "L" else (ax - 12.0 - pl * 6.0)
            p_step = 6.0 if port_side == "L" else -6.0
            # Exclude the current port's own badge box when checking its exit stub
            net_aux_obs = [
                b for b in (aux_obstacles or ()) if not (b[0] - 2.0 <= ax <= b[2] + 2.0 and b[1] - 2.0 <= ay <= b[3] + 2.0)
            ]
            port_drop_x = _find_clear_vertical_x(
                (ax, ay),
                lane_y,
                p_start_x,
                p_step,
                obstacles=obstacles,
                foreign_pins=foreign_pins,
                prior_segs=cur_prior,
                aux_obstacles=net_aux_obs,
            )
            if port_drop_x is None:
                continue

            # Find clear drop lane for each instance pin
            drops: list[tuple[tuple[float, float], float, str, str]] = []
            all_ok = True
            for iname, px, py in inst_eps:
                bbox = placed_insts[iname].bbox
                side = "L" if px <= (bbox[0] + bbox[2]) * 0.5 else "R"
                lc = side_lane_count[(iname, side)]
                start_x = (bbox[0] - 14.0 - lc * 6.0) if side == "L" else (bbox[2] + 14.0 + lc * 6.0)
                step_dx = -6.0 if side == "L" else 6.0
                dx_clear = _find_clear_vertical_x(
                    (px, py),
                    lane_y,
                    start_x,
                    step_dx,
                    obstacles=obstacles,
                    foreign_pins=foreign_pins,
                    prior_segs=cur_prior,
                    aux_obstacles=net_aux_obs,
                )
                if dx_clear is None:
                    all_ok = False
                    break
                drops.append(((px, py), dx_clear, iname, side))
            if not all_ok:
                continue

            # Build all branch segments + horizontal trunk at lane_y
            cand_segs: list[tuple[float, float, float, float]] = []
            net_svg: list[str] = []
            trunk_xs: list[float] = [port_drop_x]

            # Port branch
            p_pts = [(ax, ay), (port_drop_x, ay), (port_drop_x, lane_y)]
            for k in range(len(p_pts) - 1):
                if abs(p_pts[k][0] - p_pts[k + 1][0]) > 1e-6 or abs(p_pts[k][1] - p_pts[k + 1][1]) > 1e-6:
                    cand_segs.append((p_pts[k][0], p_pts[k][1], p_pts[k + 1][0], p_pts[k + 1][1]))
            net_svg.append(
                f'    <path d="M {ax:.1f} {ay:.1f} L {port_drop_x:.1f} {ay:.1f} L {port_drop_x:.1f} {lane_y:.1f}" data-net="{escape(net)}" data-net-class="bus" '
                f'fill="none" stroke="#0369a1" stroke-width="1.4" stroke-linecap="butt" stroke-linejoin="miter"/>'
            )

            for (px, py), drop_x, _iname, _side in drops:
                trunk_xs.append(drop_x)
                b_pts = [(px, py), (drop_x, py), (drop_x, lane_y)]
                for k in range(len(b_pts) - 1):
                    if abs(b_pts[k][0] - b_pts[k + 1][0]) > 1e-6 or abs(b_pts[k][1] - b_pts[k + 1][1]) > 1e-6:
                        cand_segs.append((b_pts[k][0], b_pts[k][1], b_pts[k + 1][0], b_pts[k + 1][1]))
                net_svg.append(
                    f'    <path d="M {px:.1f} {py:.1f} L {drop_x:.1f} {py:.1f} L {drop_x:.1f} {lane_y:.1f}" data-net="{escape(net)}" data-net-class="bus" '
                    f'fill="none" stroke="#0369a1" stroke-width="1.4" stroke-linecap="butt" stroke-linejoin="miter"/>'
                )

            min_tx, max_tx = min(trunk_xs), max(trunk_xs)
            if abs(max_tx - min_tx) > 1e-6:
                cand_segs.append((min_tx, lane_y, max_tx, lane_y))
                net_svg.append(
                    f'    <path d="M {min_tx:.1f} {lane_y:.1f} L {max_tx:.1f} {lane_y:.1f}" data-net="{escape(net)}" data-net-class="bus" '
                    f'fill="none" stroke="#0369a1" stroke-width="1.4" stroke-linecap="butt" stroke-linejoin="miter"/>'
                )
            # Explicit junction dots for interior T-taps on 3+ terminal bundles
            for tx in sorted(set(trunk_xs)):
                if min_tx + 0.5 < tx < max_tx - 0.5:
                    net_svg.append(f'    <circle cx="{tx:.1f}" cy="{lane_y:.1f}" r="2.6" fill="#0369a1"/>')

            if not _validate_candidate_segments(
                cand_segs, obstacles=obstacles, foreign_pins=foreign_pins, prior_segs=cur_prior, aux_obstacles=net_aux_obs
            ):
                continue

            svg_paths.extend(net_svg)
            segments.extend(cand_segs)
            total_len += sum(abs(s[2] - s[0]) + abs(s[3] - s[1]) for s in cand_segs)
            total_bends += max(0, len(cand_segs) - 1)
            routed_nets.add(net)
            track_idx += 1
            port_lane_count[port_side] += 1
            for _, _, iname, side in drops:
                side_lane_count[(iname, side)] += 1

    return BusCorridorResult(
        routed_nets=frozenset(routed_nets),
        svg_paths=tuple(svg_paths),
        segments=tuple(segments),
        total_length=total_len,
        total_bends=total_bends,
    )
