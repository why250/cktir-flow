"""Layer B — P6: Feedback corridor closure, VDD-safe rail trimming, routing, and full-extrema viewBox."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Mapping
from html import escape

from cktir.model import Module
from cktir.schematic.api import parse_svg_path_segments as _parse_svg_path_segments

from ..config import FlowConfig
from ..layer_a.primitives import (
    draw_ground_flag,
    draw_port_badge,
    draw_power_flag,
)
from ..layer_a.primitives import (
    ground_flag_bbox as _ground_flag_bbox,
)
from ..layer_a.primitives import (
    port_badge_bbox as _port_badge_bbox,
)
from ..layer_a.primitives import (
    power_flag_bbox as _power_flag_bbox,
)
from ..layer_c import (
    route_multi_instance_bus_corridors,
    route_port_bundles,
    straighten_u_detours_in_path,
    try_direct_orthogonal_route,
)
from ..layer_c.ortho_router import (
    ASTAR_MAX_EXPANSIONS as _ASTAR_MAX_EXPANSIONS,
)
from ..layer_c.ortho_router import (
    count_wire_crossings as _count_wire_crossings,
)
from ..layer_c.ortho_router import (
    route_net_orthogonal as _route_net_orthogonal,
)
from ..layer_c.ortho_router import (
    segment_hits_box as _segment_hits_box,
)
from ..layer_c.ortho_router import (
    stagger_y as _stagger_y,
)
from ..layer_d import extract_symbol_text_obstacles
from .snapshot import PassSnapshot

_NUM_RE = re.compile(r"-?\d+(?:\.\d+)?")
_ATTR_NUM_RE = re.compile(r'\b(x|y|x1|y1|x2|y2|cx|cy|width|height)="(-?\d+(?:\.\d+)?)"')
_POINTS_RE = re.compile(r'\bpoints="([^"]+)"')
_PATH_D_RE = re.compile(r'\bd="([^"]+)"')


def _render_vdd_safe_power_rails(
    power_pins: dict[str, list[tuple[float, float]]],
    *,
    obstacles: list[tuple[float, float, float, float]],
    other_pins: list[tuple[float, float]],
    flag_bboxes: list[tuple[float, float, float, float]],
    vdd_label_boxes: list[tuple[float, float, float, float]],
    min_active_y: float | None,
) -> list[str]:
    """Render unified power rails and record red VDD label text boxes as routing obstacles."""
    lines: list[str] = []
    for net, pts in sorted(power_pins.items()):
        uniq = list(dict.fromkeys(pts))
        if len(uniq) >= 2:
            rail_y = min(p[1] for p in uniq) - 24.0
            if min_active_y is not None:
                rail_y = max(86.0, min(rail_y, min_active_y - 16.0))
            bus_pts: list[tuple[float, float]] = []
            flag_pts: list[tuple[float, float]] = []
            for px, py in uniq:
                hits_obs = any(_segment_hits_box(px, py, px, rail_y, b) for b in obstacles)
                hits_pin = any(
                    abs(ox - px) <= 1.5
                    and (min(py, rail_y) - 1.5 <= oy <= max(py, rail_y) + 1.5)
                    and math.hypot(ox - px, oy - py) > 1.5
                    for ox, oy in other_pins
                )
                if hits_obs or hits_pin:
                    flag_pts.append((px, py))
                else:
                    bus_pts.append((px, py))
            if len(bus_pts) >= 2:
                min_x = min(p[0] for p in bus_pts) - 18.0
                max_x = max(p[0] for p in bus_pts) + 18.0
                mid_x = (min_x + max_x) / 2.0
                subpaths = [f"M {min_x:.1f} {rail_y:.1f} L {max_x:.1f} {rail_y:.1f}"]
                for px, py in bus_pts:
                    subpaths.append(f"M {px:.1f} {py:.1f} L {px:.1f} {rail_y:.1f}")
                lines.append(
                    f'    <path d="{" ".join(subpaths)}" fill="none" stroke="#dc2626" '
                    f'stroke-width="2.2" stroke-linecap="butt" stroke-linejoin="miter"/>'
                )
                text_y = rail_y - 7.0
                lines.append(
                    f'    <text x="{mid_x:.1f}" y="{text_y:.1f}" text-anchor="middle" '
                    f'font-size="11" font-weight="bold" fill="#dc2626">{escape(net)}</text>'
                )
                half_w = max(18.0, len(net) * 4.5 + 8.0)
                vdd_label_boxes.append((mid_x - half_w, text_y - 14.0, mid_x + half_w, rail_y + 2.0))
            else:
                flag_pts.extend(bus_pts)
            for px, py in flag_pts:
                lines.append(draw_power_flag(px, py, net))
                fb = _power_flag_bbox(px, py)
                flag_bboxes.append(fb)
                vdd_label_boxes.append((fb[0] - 8.0, fb[1] - 8.0, fb[2] + 8.0, fb[3] + 4.0))
        elif uniq:
            px, py = uniq[0]
            lines.append(draw_power_flag(px, py, net))
            fb = _power_flag_bbox(px, py)
            flag_bboxes.append(fb)
            vdd_label_boxes.append((fb[0] - 8.0, fb[1] - 8.0, fb[2] + 8.0, fb[3] + 4.0))
    return lines


def _compute_full_extrema_viewbox(
    svg_fragments: list[str],
    bboxes: list[tuple[float, float, float, float]],
    *,
    margin: float = 40.0,
) -> tuple[float, float, float, float]:
    """Scan every emitted SVG path/line/rect/polygon/symbol bbox to guarantee 0 canvas clipping."""
    xs: list[float] = [0.0]
    ys: list[float] = [0.0]
    for b in bboxes:
        xs.extend((b[0], b[2]))
        ys.extend((b[1], b[3]))

    for frag in svg_fragments:
        for d_match in _PATH_D_RE.finditer(frag):
            for x1, y1, x2, y2 in _parse_svg_path_segments(d_match.group(1)):
                xs.extend((x1, x2))
                ys.extend((y1, y2))
        for p_match in _POINTS_RE.finditer(frag):
            for pair in p_match.group(1).split():
                if "," in pair:
                    px_s, py_s = pair.split(",", 1)
                    xs.append(float(px_s))
                    ys.append(float(py_s))
        attrs = dict(_ATTR_NUM_RE.findall(frag))
        if "x1" in attrs and "y1" in attrs:
            xs.append(float(attrs["x1"]))
            ys.append(float(attrs["y1"]))
        if "x2" in attrs and "y2" in attrs:
            xs.append(float(attrs["x2"]))
            ys.append(float(attrs["y2"]))
        if "x" in attrs and "y" in attrs:
            rx = float(attrs["x"])
            ry = float(attrs["y"])
            rw = float(attrs.get("width", "0"))
            rh = float(attrs.get("height", "0"))
            xs.extend((rx, rx + rw))
            ys.extend((ry, ry + rh))

    min_x = min(0.0, math.floor(min(xs) - margin))
    # Reserve the P7 header band (68px + 16px clearance = 84px) strictly above all routed content
    content_ys = [y for y in ys[1:]] if len(ys) > 1 else ys
    min_content_y = min(content_ys)
    min_y = min(0.0, math.floor(min_content_y - max(margin, 84.0)))
    max_x = max(720.0, math.ceil(max(xs) + margin))
    max_y = max(340.0, math.ceil(max(ys) + margin))
    return (min_x, min_y, max_x - min_x, max_y - min_y)


def run_p6_closure(
    module: Module,
    snap: PassSnapshot,
    *,
    dc_op: Mapping[str, float] | None = None,
    instance_prefix: str = "",
    max_stub_span_x: float | None = None,
    config: FlowConfig | None = None,
    enable_bus_corridors: bool = True,
) -> PassSnapshot:
    """Execute P6: close feedback corridors, route nets avoiding VDD labels, and compute full-extrema viewBox."""
    cfg = config or FlowConfig()
    placed_devs = dict(snap.placed_devs)
    placed_insts = dict(snap.placed_insts)
    power_rails = set(snap.power_rails)
    ground_rails = set(snap.ground_rails)
    all_rails = power_rails | ground_rails
    local_left = dict(snap.local_left_ports)
    local_right = dict(snap.local_right_ports)

    # Only skip common nets that P4 actually routed internally via a folded-array comb bus
    folded_common_nets = set(snap.internally_routed_nets)

    # Layer C: bundle multi-bit inter-instance buses (e.g., B_P0..7, B_N0..7 on SAR_ADC_8B_TOP)
    bus_res = (
        route_multi_instance_bus_corridors(module, placed_insts, all_rails)
        if enable_bus_corridors and placed_insts and not folded_common_nets
        else None
    )
    if bus_res is not None and bus_res.routed_nets:
        folded_common_nets |= set(bus_res.routed_nets)

    net_points: dict[str, list[tuple[float, float]]] = defaultdict(list)
    power_pins: dict[str, list[tuple[float, float]]] = defaultdict(list)
    rail_flags_svg: list[str] = []
    flag_bboxes: list[tuple[float, float, float, float]] = []
    vdd_label_boxes: list[tuple[float, float, float, float]] = []

    internal_box_pins: set[tuple[str, str, str]] = set()
    for net, _ref_a, ref_b in snap.box_routed_pairs:
        if ":" in ref_b:
            tgt_ref, tgt_pin = ref_b.split(":", 1)
            internal_box_pins.add((net, tgt_ref, tgt_pin))
        else:
            internal_box_pins.add((net, ref_b, "G"))

    for ref, sym in placed_devs.items():
        dev = module.devices[ref]
        for pin_name, (px, py) in sym.pins.items():
            net = dev.pins.get(pin_name)
            if not net:
                continue
            if net in power_rails:
                power_pins[net].append((px, py))
            elif net in ground_rails:
                rail_flags_svg.append(draw_ground_flag(px, py, net))
                flag_bboxes.append(_ground_flag_bbox(px, py))
            else:
                if net in folded_common_nets:
                    continue
                if (net, ref, pin_name) in internal_box_pins:
                    continue
                net_points[net].append((px, py))

    for iname, sym in placed_insts.items():
        inst = module.instances[iname]
        for port_name, (px, py) in sym.pins.items():
            net = inst.pin_bindings.get(port_name)
            if not net:
                continue
            if net in power_rails:
                power_pins[net].append((px, py))
            elif net in ground_rails:
                rail_flags_svg.append(draw_ground_flag(px, py, net))
                flag_bboxes.append(_ground_flag_bbox(px, py))
            else:
                if net in folded_common_nets:
                    continue
                net_points[net].append((px, py))

    all_bboxes = [s.bbox for s in placed_devs.values()] + [s.bbox for s in placed_insts.values()]
    all_pin_pts = [
        pt for sym in (*placed_devs.values(), *placed_insts.values()) for pt in sym.pins.values()
    ]
    active_ys = [
        sym.bbox[1]
        for ref, sym in placed_devs.items()
        if module.devices[ref].kind in ("nmos", "pmos", "npn", "pnp")
    ]
    min_active_y = min(active_ys) if active_ys else None

    rail_flags_svg.extend(
        _render_vdd_safe_power_rails(
            power_pins,
            obstacles=all_bboxes,
            other_pins=all_pin_pts,
            flag_bboxes=flag_bboxes,
            vdd_label_boxes=vdd_label_boxes,
            min_active_y=min_active_y,
        )
    )

    prelim_width = max(720.0, max((b[2] for b in all_bboxes), default=500.0) + 140.0)

    # Port badges (local folded-array ports + directional boundary ports)
    port_badges_svg: list[str] = []
    port_badge_boxes: list[tuple[float, float, float, float]] = []
    used_left_y: list[float] = []
    used_right_y: list[float] = []
    pending_left: list[tuple[float, str]] = []
    pending_right: list[tuple[float, str]] = []
    extra_direct_wires: list[str] = list(bus_res.svg_paths) if bus_res is not None else []
    extra_wire_segs: list[tuple[float, float, float, float]] = list(bus_res.segments) if bus_res is not None else []
    extra_wire_len = bus_res.total_length if bus_res is not None else 0.0
    port_anchors: dict[str, tuple[float, float]] = {}

    for port in module.ports.values():
        if port.name in all_rails:
            continue
        if port.name in folded_common_nets:
            if port.name in local_left:
                sx, sy = local_left[port.name]
                by = _stagger_y(sy, used_left_y, min_gap=24.0)
                bx = sx - 24.0
                port_badges_svg.append(draw_port_badge(bx, by, port.name, side="left"))
                port_badge_boxes.append(_port_badge_bbox(bx, by, port.name, side="left"))
                if abs(by - sy) < 0.5:
                    extra_direct_wires.append(
                        f'    <path d="M {bx:.1f} {sy:.1f} L {sx:.1f} {sy:.1f}" '
                        f'fill="none" stroke="#0284c7" stroke-width="1.8" stroke-linecap="round"/>'
                    )
                    extra_wire_segs.append((bx, sy, sx, sy))
                    extra_wire_len += abs(sx - bx)
                else:
                    extra_direct_wires.append(
                        f'    <path d="M {bx:.1f} {by:.1f} L {sx:.1f} {by:.1f} L {sx:.1f} {sy:.1f}" '
                        f'fill="none" stroke="#0284c7" stroke-width="1.8" stroke-linecap="round"/>'
                    )
                    extra_wire_segs.extend([(bx, by, sx, by), (sx, by, sx, sy)])
                    extra_wire_len += abs(sx - bx) + abs(sy - by)
            elif port.name in local_right:
                sx, sy = local_right[port.name]
                bx = sx + 24.0
                port_badges_svg.append(draw_port_badge(bx, sy, port.name, side="right"))
                port_badge_boxes.append(_port_badge_bbox(bx, sy, port.name, side="right"))
                extra_direct_wires.append(
                    f'    <path d="M {sx:.1f} {sy:.1f} L {bx:.1f} {sy:.1f}" '
                    f'fill="none" stroke="#0284c7" stroke-width="1.8" stroke-linecap="round"/>'
                )
                extra_wire_segs.append((sx, sy, bx, sy))
                extra_wire_len += abs(bx - sx)
            continue

        pts = net_points.get(port.name, [])
        if not pts:
            continue
        if port.name in local_left:
            gx, gy = local_left[port.name]
            if snap.folded_arrays and len(pts) == 1:
                # Compact drop-and-side local badge directly under folded-array capacitor pin
                drop_y = gy + 16.0
                bx = gx - 16.0
                port_badges_svg.append(draw_port_badge(bx, drop_y, port.name, side="left"))
                port_badge_boxes.append(_port_badge_bbox(bx, drop_y, port.name, side="left"))
                extra_direct_wires.append(
                    f'    <path d="M {gx:.1f} {gy:.1f} L {gx:.1f} {drop_y:.1f} L {bx:.1f} {drop_y:.1f}" '
                    f'fill="none" stroke="#0284c7" stroke-width="1.8" stroke-linecap="round"/>'
                )
                extra_wire_segs.extend([(gx, gy, gx, drop_y), (gx, drop_y, bx, drop_y)])
                extra_wire_len += abs(drop_y - gy) + abs(gx - bx)
                net_points.pop(port.name, None)
                continue
            bx = max(82.0, gx - 64.0)
            port_badges_svg.append(draw_port_badge(bx, gy, port.name, side="left"))
            port_badge_boxes.append(_port_badge_bbox(bx, gy, port.name, side="left"))
            net_points[port.name].append((bx, gy))
            used_left_y.append(gy)
            continue
        if port.name in local_right and (len(pts) == 1 or port.direction == "out"):
            gx, gy = local_right[port.name]
            if snap.folded_arrays and len(pts) == 1:
                drop_y = gy + 16.0
                bx = gx + 16.0
                port_badges_svg.append(draw_port_badge(bx, drop_y, port.name, side="right"))
                port_badge_boxes.append(_port_badge_bbox(bx, drop_y, port.name, side="right"))
                extra_direct_wires.append(
                    f'    <path d="M {gx:.1f} {gy:.1f} L {gx:.1f} {drop_y:.1f} L {bx:.1f} {drop_y:.1f}" '
                    f'fill="none" stroke="#0284c7" stroke-width="1.8" stroke-linecap="round"/>'
                )
                extra_wire_segs.extend([(gx, gy, gx, drop_y), (gx, drop_y, bx, drop_y)])
                extra_wire_len += abs(drop_y - gy) + abs(bx - gx)
                net_points.pop(port.name, None)
                continue
            bx = gx + (64.0 if port.direction == "out" else 36.0)
            port_badges_svg.append(draw_port_badge(bx, gy, port.name, side="right"))
            port_badge_boxes.append(_port_badge_bbox(bx, gy, port.name, side="right"))
            net_points[port.name].append((bx, gy))
            used_right_y.append(gy)
            continue

        avg_y = sum(p[1] for p in pts) / len(pts)
        if port.direction == "out":
            rightmost_y = max(pts, key=lambda p: p[0])[1]
            target_y = rightmost_y if abs(rightmost_y - avg_y) <= 24.0 else avg_y
            pending_right.append((target_y, port.name))
        else:
            pending_left.append((avg_y, port.name))

    left_iter = sorted(pending_left, key=lambda item: item[0]) if module.instances else pending_left
    for target_y, pname in left_iter:
        by = _stagger_y(target_y, used_left_y)
        bx = 82.0
        port_badges_svg.append(draw_port_badge(bx, by, pname, side="left"))
        port_badge_boxes.append(_port_badge_bbox(bx, by, pname, side="left"))
        net_points[pname].append((bx, by))
        port_anchors[pname] = (bx, by)
    for target_y, pname in sorted(pending_right, key=lambda item: item[0]):
        by = _stagger_y(target_y, used_right_y, min_gap=20.0)
        bx = prelim_width - 82.0
        port_badges_svg.append(draw_port_badge(bx, by, pname, side="right"))
        port_badge_boxes.append(_port_badge_bbox(bx, by, pname, side="right"))
        net_points[pname].append((bx, by))
        port_anchors[pname] = (bx, by)

    for _pname, _ppts in net_points.items():
        if _pname in module.ports and _pname not in all_rails and _ppts:
            all_pin_pts.append(_ppts[-1])

    # Include VDD label boxes, instance-name boxes, and pin-clear device-value boxes as routing obstacles
    inst_name_boxes = extract_symbol_text_obstacles([s.svg for s in placed_insts.values()])
    raw_val_boxes = extract_symbol_text_obstacles(
        [s.svg for s in placed_devs.values()], include_device_values=True
    )
    dev_val_boxes = [
        b
        for b in raw_val_boxes
        if not any(b[0] - 2.0 <= px <= b[2] + 2.0 and b[1] - 2.0 <= py <= b[3] + 2.0 for px, py in all_pin_pts)
    ]
    aux_obstacles = flag_bboxes + port_badge_boxes + vdd_label_boxes + inst_name_boxes + dev_val_boxes

    routing_strategy = "corridor_bus" if (bus_res is not None and bus_res.routed_nets) else "default"
    port_bus_res = (
        route_port_bundles(
            module,
            placed_insts,
            port_anchors,
            min_bus_width=4,
            prior_segments=extra_wire_segs,
            aux_obstacles=aux_obstacles,
        )
        if enable_bus_corridors and placed_insts and not module.devices and port_anchors
        else None
    )

    dc_map: dict[str, float] = {}
    pref = instance_prefix.strip().lower().rstrip(".")
    pref_dot = f"{pref}." if pref else ""
    for k, v in (dc_op or {}).items():
        lk = k.lower()
        dc_map[lk] = v
        if pref_dot and lk.startswith(pref_dot):
            dc_map[lk[len(pref_dot) :]] = v

    base_prior_segs: list[tuple[float, float, float, float]] = list(extra_wire_segs)
    for rline in rail_flags_svg:
        if 'stroke="#dc2626"' in rline and 'd="' in rline:
            d_val = rline.split('d="', 1)[1].split('"', 1)[0]
            base_prior_segs.extend(_parse_svg_path_segments(d_val))

    is_single_page_analog = len(module.devices) <= 40 and len(module.instances) == 0
    if max_stub_span_x is not None:
        allow_stubs = True
        eff_stub_span = max_stub_span_x
    elif is_single_page_analog:
        allow_stubs = False
        eff_stub_span = 900.0
    elif len(module.devices) + len(module.instances) > 25:
        allow_stubs = True
        eff_stub_span = 520.0
    else:
        allow_stubs = True
        eff_stub_span = 1200.0

    def _net_hpwl(net_name: str) -> float:
        pts_n = net_points[net_name]
        if len(pts_n) < 2:
            return 0.0
        xs_n = [p[0] for p in pts_n]
        ys_n = [p[1] for p in pts_n]
        return (max(xs_n) - min(xs_n)) + (max(ys_n) - min(ys_n))

    ordered_nets = sorted(net_points, key=lambda n: (_net_hpwl(n), n))

    def _run_routing_pass(
        net_order: list[str],
        hist_cost: Mapping[tuple[int, int], float] | None = None,
    ) -> tuple[
        list[str],
        float,
        int,
        list[str],
        list[tuple[float, float, float, float]],
        dict[tuple[int, int], int],
        list[tuple[float, float, float, float]],
    ]:
        p_wires: list[str] = ['  <g class="wires">', *snap.box_internal_svg, *extra_direct_wires]
        p_len = extra_wire_len
        p_bends = 0
        p_stubbed: list[str] = []
        p_segs: list[tuple[float, float, float, float]] = list(extra_wire_segs)
        p_occ: dict[tuple[int, int], int] = {}
        p_labels: list[tuple[float, float, float, float]] = list(port_badge_boxes)
        p_prior: list[tuple[float, float, float, float]] = list(base_prior_segs)
        for net in net_order:
            dc_val = dc_map.get(net.lower())
            net_pts_cur = net_points[net]
            other_pin_pts = [
                pt
                for pt in all_pin_pts
                if not any(abs(pt[0] - p[0]) < 1.0 and abs(pt[1] - p[1]) < 1.0 for p in net_pts_cur)
            ]
            direct = (
                try_direct_orthogonal_route(
                    net_pts_cur,
                    obstacles=all_bboxes,
                    aux_obstacles=aux_obstacles,
                    other_pins=other_pin_pts,
                    prior_segs=p_prior,
                )
                if dc_val is None
                else None
            )
            if direct is not None:
                w_lines, w_len, w_bends, segs = direct
                is_stub = False
            else:
                w_lines, w_len, w_bends, is_stub, segs = _route_net_orthogonal(
                    net,
                    net_pts_cur,
                    dc_val=dc_val,
                    obstacles=all_bboxes,
                    occupancy=p_occ,
                    used_labels=p_labels,
                    prefer_outer_lane=(net in snap.feedback_cuts and len(net_pts_cur) >= 3),
                    other_pins=other_pin_pts,
                    prior_segs=p_prior,
                    aux_obstacles=aux_obstacles,
                    allow_distant_stubs=allow_stubs,
                    min_stub_span_x=eff_stub_span,
                    history_cost=hist_cost,
                    max_expansions=(
                        3000
                        if len(module.instances) > 10
                        else (10000 if len(module.instances) >= 2 else _ASTAR_MAX_EXPANSIONS)
                    ),
                )
                if not is_stub and w_bends >= 2:
                    simplified = straighten_u_detours_in_path(
                        w_lines,
                        obstacles=all_bboxes,
                        aux_obstacles=aux_obstacles,
                        other_pins=other_pin_pts,
                        prior_segs=p_prior,
                    )
                    if simplified is not None and simplified[2] < w_bends:
                        w_lines, w_len, w_bends, segs = simplified
            p_wires.extend(w_lines)
            p_len += w_len
            p_bends += w_bends
            p_segs.extend(segs)
            p_prior.extend(segs)
            if is_stub:
                p_stubbed.append(net)
        p_wires.append("  </g>")
        return p_wires, p_len, p_bends, p_stubbed, p_segs, p_occ, p_labels

    wires_svg, total_wire_len, total_bends, stubbed_nets, all_segments, occupancy, used_labels = _run_routing_pass(
        ordered_nets
    )
    if stubbed_nets and len(ordered_nets) <= 80:
        history_cost: dict[tuple[int, int], float] = {
            cell: 3.0 * cnt for cell, cnt in occupancy.items() if cnt >= 1
        }
        stub_set = set(stubbed_nets)
        pass2_order = sorted(stubbed_nets, key=lambda n: (_net_hpwl(n), n)) + [
            n for n in ordered_nets if n not in stub_set
        ]
        p2 = _run_routing_pass(pass2_order, hist_cost=history_cost)
        p1_cross = _count_wire_crossings(all_segments, all_bboxes, aux_obstacles=aux_obstacles)
        p2_cross = _count_wire_crossings(p2[4], all_bboxes, aux_obstacles=aux_obstacles)
        if (p2_cross, len(p2[3]), p2[1]) < (p1_cross, len(stubbed_nets), total_wire_len):
            wires_svg, total_wire_len, total_bends, stubbed_nets, all_segments, occupancy, used_labels = p2
            routing_strategy = f"{routing_strategy}+ripup_pass2" 

    # Bounded candidate comparison with port-bundle corridor routing when unresolved port-bundle stubs exist
    if port_bus_res is not None and port_bus_res.routed_nets and (set(stubbed_nets) & set(port_bus_res.routed_nets)):
        saved_extra_wires = list(extra_direct_wires)
        saved_extra_segs = list(extra_wire_segs)
        saved_extra_len = extra_wire_len
        saved_base_prior = list(base_prior_segs)

        extra_direct_wires.extend(port_bus_res.svg_paths)
        extra_wire_segs.extend(port_bus_res.segments)
        extra_wire_len += port_bus_res.total_length
        base_prior_segs.extend(port_bus_res.segments)
        rem_nets = [n for n in ordered_nets if n not in port_bus_res.routed_nets]
        pb_pass = _run_routing_pass(rem_nets)

        cur_cross = _count_wire_crossings(all_segments, all_bboxes, aux_obstacles=aux_obstacles)
        pb_cross = _count_wire_crossings(pb_pass[4], all_bboxes, aux_obstacles=aux_obstacles)
        if (pb_cross, len(pb_pass[3]), pb_pass[1]) < (cur_cross, len(stubbed_nets), total_wire_len):
            wires_svg, total_wire_len, total_bends, stubbed_nets, all_segments, occupancy, used_labels = pb_pass
            total_bends += port_bus_res.total_bends
            routing_strategy = "corridor_port_bundle"
        else:
            extra_direct_wires[:] = saved_extra_wires
            extra_wire_segs[:] = saved_extra_segs
            extra_wire_len = saved_extra_len
            base_prior_segs[:] = saved_base_prior

    # Force full-extrema viewBox enclosing ALL routed wires, rails, flags, badges, and symbols
    all_fragments = [
        *wires_svg,
        *rail_flags_svg,
        *port_badges_svg,
        *(s.svg for s in placed_devs.values()),
        *(s.svg for s in placed_insts.values()),
    ]
    viewbox = _compute_full_extrema_viewbox(all_fragments, all_bboxes, margin=float(cfg.viewbox_margin))

    return snap.evolve(
        "P6",
        wires_svg=tuple(wires_svg),
        rail_flags_svg=tuple(rail_flags_svg),
        port_badges_svg=tuple(port_badges_svg),
        wire_segments=tuple(all_segments),
        total_wire_length=round(total_wire_len, 1),
        wire_bends=total_bends,
        stubbed_nets=tuple(stubbed_nets),
        routing_strategy=routing_strategy,
        used_labels=tuple(used_labels),
        aux_obstacles=tuple(aux_obstacles),
        viewbox=viewbox,
    )
