"""Layer C: Multi-instance bus bundle corridor routing (eliminates scattered stubs on SAR_ADC_8B_TOP)."""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass

from cktir.model import Module
from cktir.symbols import SymbolRender

_BUS_NET_RE = re.compile(r"^([A-Za-z_]+?)(\d+)$")


@dataclass(frozen=True)
class BusCorridorResult:
    """Bundled bus wires routed cleanly in a dedicated top/bottom corridor."""

    routed_nets: frozenset[str]
    svg_paths: tuple[str, ...]
    segments: tuple[tuple[float, float, float, float], ...]
    total_length: float
    total_bends: int


def route_multi_instance_bus_corridors(
    module: Module,
    placed_insts: dict[str, SymbolRender],
    all_rails: set[str],
    *,
    min_bus_width: int = 4,
    track_pitch: float = 10.0,
) -> BusCorridorResult:
    """Detect indexed multi-bit buses (>= 4 bits) between two instances and route as a clean corridor bundle."""
    if len(placed_insts) < 2 or module.devices:
        return BusCorridorResult(frozenset(), (), (), 0.0, 0)

    # Map each net to its list of (inst_name, px, py) pins
    net_endpoints: dict[str, list[tuple[str, float, float]]] = defaultdict(list)
    for iname in sorted(placed_insts):
        inst = module.instances[iname]
        sym = placed_insts[iname]
        for pname, (px, py) in sym.pins.items():
            net = inst.pin_bindings.get(pname)
            if net and net not in all_rails:
                net_endpoints[net].append((iname, px, py))

    # Group 2-endpoint internal indexed nets by (inst_pair, prefix)
    bundles: dict[tuple[tuple[str, str], str], list[tuple[int, str, tuple[float, float], tuple[float, float]]]] = defaultdict(list)
    for net in sorted(net_endpoints):
        if net in module.ports:
            continue
        eps = net_endpoints[net]
        if len(eps) != 2 or eps[0][0] == eps[1][0]:
            continue
        m = _BUS_NET_RE.match(net)
        if not m:
            continue
        prefix, bit_idx = m.group(1), int(m.group(2))
        e0, e1 = sorted(eps, key=lambda item: item[0])
        bundles[((e0[0], e1[0]), prefix)].append((bit_idx, net, (e0[1], e0[2]), (e1[1], e1[2])))

    # Compute overall bounding box of all instances so the corridor runs cleanly outside them
    max_y = max(sym.bbox[3] for sym in placed_insts.values())
    base_corridor_y = max_y + 44.0

    routed_nets: set[str] = set()
    svg_paths: list[str] = []
    segments: list[tuple[float, float, float, float]] = []
    total_len = 0.0
    total_bends = 0

    track_idx = 0
    side_lane_count: dict[tuple[str, str], int] = defaultdict(int)
    for key in sorted(bundles):
        entries = sorted(bundles[key], key=lambda item: item[0])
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
            side_lane_count[(inst_a, side_a)] += 1
            lb = side_lane_count[(inst_b, side_b)]
            side_lane_count[(inst_b, side_b)] += 1

            if direct_channel:
                lane_x = (
                    (bbox_a[2] + 18.0 + la * 6.0)
                    if facing_ab
                    else (bbox_b[2] + 18.0 + lb * 6.0)
                )
                if abs(y1 - y2) <= 1.0:
                    pts = [(x1, y1), (x2, y2)]
                    bends = 0
                else:
                    pts = [(x1, y1), (lane_x, y1), (lane_x, y2), (x2, y2)]
                    bends = 2
            else:
                lane_y = base_corridor_y + track_idx * track_pitch
                track_idx += 1
                out_x1 = (bbox_a[0] - 14.0 - la * 6.0) if side_a == "L" else (bbox_a[2] + 14.0 + la * 6.0)
                out_x2 = (bbox_b[0] - 14.0 - lb * 6.0) if side_b == "L" else (bbox_b[2] + 14.0 + lb * 6.0)
                pts = [
                    (x1, y1),
                    (out_x1, y1),
                    (out_x1, lane_y),
                    (out_x2, lane_y),
                    (out_x2, y2),
                    (x2, y2),
                ]
                bends = 4

            d_str = f"M {pts[0][0]:.1f} {pts[0][1]:.1f} " + " ".join(f"L {px:.1f} {py:.1f}" for px, py in pts[1:])
            svg_paths.append(
                f'    <path d="{d_str}" fill="none" stroke="#0369a1" stroke-width="1.4" '
                f'stroke-linecap="butt" stroke-linejoin="miter"/>'
            )
            for k in range(len(pts) - 1):
                p0, p1 = pts[k], pts[k + 1]
                if abs(p0[0] - p1[0]) > 1e-6 or abs(p0[1] - p1[1]) > 1e-6:
                    segments.append((p0[0], p0[1], p1[0], p1[1]))
                    total_len += abs(p1[0] - p0[0]) + abs(p1[1] - p0[1])
            total_bends += bends
            routed_nets.add(net)

    return BusCorridorResult(
        routed_nets=frozenset(routed_nets),
        svg_paths=tuple(svg_paths),
        segments=tuple(segments),
        total_length=total_len,
        total_bends=total_bends,
    )
