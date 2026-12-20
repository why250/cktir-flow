"""Layer C: Port-bundle outer corridor routing extracted from bus_corridor.py."""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from html import escape

from cktir.model import Module

from ..layer_a.bus import split_bus_bit
from ..layer_a.primitives import SymbolRender
from .ortho_geom import _find_clear_vertical_x, _validate_candidate_segments


@dataclass(frozen=True)
class BusCorridorResult:
    """Bundled bus wires routed cleanly in a dedicated top/bottom corridor."""

    routed_nets: frozenset[str]
    svg_paths: tuple[str, ...]
    segments: tuple[tuple[float, float, float, float], ...]
    total_length: float
    total_bends: int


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
