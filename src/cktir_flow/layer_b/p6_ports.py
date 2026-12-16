"""Layer B — P6 Ports: Port badge placement, local port stubs, and anchor registration."""
from __future__ import annotations

from dataclasses import dataclass
from html import escape

from cktir.model import Module

from ..layer_a.primitives import (
    draw_port_badge,
)
from ..layer_a.primitives import (
    port_badge_bbox as _port_badge_bbox,
)
from ..layer_c.bus_corridor import BusCorridorResult
from ..layer_c.ortho_router import stagger_y as _stagger_y
from .p6_svg_emit import classify_net_role, is_output_port_name
from .snapshot import PassSnapshot


@dataclass(frozen=True)
class PortBadgePlacement:
    """Result of P6 port badge placement and direct local port wire generation."""

    port_badges_svg: list[str]
    port_badge_boxes: list[tuple[float, float, float, float]]
    extra_direct_wires: list[str]
    extra_wire_segs: list[tuple[float, float, float, float]]
    extra_wire_len: float
    port_anchors: dict[str, tuple[float, float]]


def place_port_badges(
    module: Module,
    snap: PassSnapshot,
    *,
    all_bboxes: list[tuple[float, float, float, float]],
    all_pin_pts: list[tuple[float, float]],
    net_points: dict[str, list[tuple[float, float]]],
    power_rails: set[str],
    ground_rails: set[str],
    folded_common_nets: set[str],
    bus_nets: set[str],
    bus_res: BusCorridorResult | None,
) -> PortBadgePlacement:
    """Place left/right port badges, emit direct local port wires, and register anchors."""
    all_rails = power_rails | ground_rails
    local_left = dict(snap.local_left_ports)
    local_right = dict(snap.local_right_ports)
    prelim_width = max(720.0, max((b[2] for b in all_bboxes), default=500.0) + 140.0)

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
        p_cls = classify_net_role(port.name, power_rails=power_rails, ground_rails=ground_rails, bus_nets=bus_nets)
        p_attr = f'data-net="{escape(port.name)}" data-net-class="{escape(p_cls)}"'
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
                        f'fill="none" {p_attr} stroke="#0284c7" stroke-width="1.8" stroke-linecap="round"/>'
                    )
                    extra_wire_segs.append((bx, sy, sx, sy))
                    extra_wire_len += abs(sx - bx)
                else:
                    extra_direct_wires.append(
                        f'    <path d="M {bx:.1f} {by:.1f} L {sx:.1f} {by:.1f} L {sx:.1f} {sy:.1f}" '
                        f'fill="none" {p_attr} stroke="#0284c7" stroke-width="1.8" stroke-linecap="round"/>'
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
                    f'fill="none" {p_attr} stroke="#0284c7" stroke-width="1.8" stroke-linecap="round"/>'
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
                drop_y = gy + 16.0
                bx = gx - 16.0
                port_badges_svg.append(draw_port_badge(bx, drop_y, port.name, side="left"))
                port_badge_boxes.append(_port_badge_bbox(bx, drop_y, port.name, side="left"))
                extra_direct_wires.append(
                    f'    <path d="M {gx:.1f} {gy:.1f} L {gx:.1f} {drop_y:.1f} L {bx:.1f} {drop_y:.1f}" '
                    f'fill="none" {p_attr} stroke="#0284c7" stroke-width="1.8" stroke-linecap="round"/>'
                )
                extra_wire_segs.extend([(gx, gy, gx, drop_y), (gx, drop_y, bx, drop_y)])
                extra_wire_len += abs(drop_y - gy) + abs(gx - bx)
                net_points.pop(port.name, None)
                continue
            bx = max(82.0, gx - 64.0)
            cand_bb = _port_badge_bbox(bx, gy, port.name, side="left")
            if not any(
                not (
                    cand_bb[2] + 4.0 <= b[0]
                    or b[2] + 4.0 <= cand_bb[0]
                    or cand_bb[3] + 4.0 <= b[1]
                    or b[3] + 4.0 <= cand_bb[1]
                )
                for b in all_bboxes
            ):
                port_badges_svg.append(draw_port_badge(bx, gy, port.name, side="left"))
                port_badge_boxes.append(cand_bb)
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
                    f'fill="none" {p_attr} stroke="#0284c7" stroke-width="1.8" stroke-linecap="round"/>'
                )
                extra_wire_segs.extend([(gx, gy, gx, drop_y), (gx, drop_y, bx, drop_y)])
                extra_wire_len += abs(drop_y - gy) + abs(bx - gx)
                net_points.pop(port.name, None)
                continue
            bx = gx + (64.0 if port.direction == "out" else 36.0)
            cand_bb = _port_badge_bbox(bx, gy, port.name, side="right")
            if not any(
                not (
                    cand_bb[2] + 4.0 <= b[0]
                    or b[2] + 4.0 <= cand_bb[0]
                    or cand_bb[3] + 4.0 <= b[1]
                    or b[3] + 4.0 <= cand_bb[1]
                )
                for b in all_bboxes
            ):
                port_badges_svg.append(draw_port_badge(bx, gy, port.name, side="right"))
                port_badge_boxes.append(cand_bb)
                net_points[port.name].append((bx, gy))
                used_right_y.append(gy)
                continue

        avg_y = sum(p[1] for p in pts) / len(pts)
        if port.direction == "out" or (port.direction == "inout" and is_output_port_name(port.name)):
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

    return PortBadgePlacement(
        port_badges_svg=port_badges_svg,
        port_badge_boxes=port_badge_boxes,
        extra_direct_wires=extra_direct_wires,
        extra_wire_segs=extra_wire_segs,
        extra_wire_len=extra_wire_len,
        port_anchors=port_anchors,
    )
