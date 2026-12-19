"""Layer B — P6 Ports: Port badge placement, explicit port_sides/port_anchors, and anchor registration."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from html import escape

from cktir.model import Module

from ..config import GRID_UNIT
from ..layer_a.primitives import draw_port_badge
from ..layer_a.primitives import port_badge_bbox as _port_badge_bbox
from ..layer_c.bus_corridor import BusCorridorResult
from ..layer_c.ortho_router import stagger_y as _stagger_y
from .p6_svg_emit import classify_net_role, is_output_port_name
from .snapshot import PassSnapshot

_ORIGIN_X: int = 180
_ORIGIN_Y: int = 140


@dataclass(frozen=True)
class PortBadgePlacement:
    """Result of P6 port badge placement and direct local port wire generation."""

    port_badges_svg: list[str]
    port_badge_boxes: list[tuple[float, float, float, float]]
    extra_direct_wires: list[str]
    extra_wire_segs: list[tuple[float, float, float, float]]
    extra_wire_len: float
    port_anchors: dict[str, tuple[float, float]]


def _collect_horiz_exit_pts(module: Module, snap: PassSnapshot) -> set[tuple[int, int]]:
    """Collect pin coordinates whose natural symbol lead exits horizontally."""
    horiz: set[tuple[int, int]] = set()
    for ref, sym in snap.placed_devs:
        dev = module.devices.get(ref)
        if dev is None:
            continue
        if "P" in sym.pins and "N" in sym.pins:
            p_pt = sym.pins["P"]
            n_pt = sym.pins["N"]
            if abs(p_pt[1] - n_pt[1]) < 1.0:
                horiz.add((int(round(p_pt[0])), int(round(p_pt[1]))))
                horiz.add((int(round(n_pt[0])), int(round(n_pt[1]))))
        else:
            for pn in ("G", "B"):
                if pn in sym.pins:
                    pt = sym.pins[pn]
                    horiz.add((int(round(pt[0])), int(round(pt[1]))))
    return horiz


def _best_edge_port_y(
    pts: list[tuple[float, float]],
    *,
    side: str,
    edge_x: float,
    obstacles: list[tuple[float, float, float, float]],
    aux_obstacles: list[tuple[float, float, float, float]] | None = None,
    horiz_exit_pts: set[tuple[int, int]] | None = None,
) -> float:
    """Return the y of the best unobstructed pin facing ``side`` so edge ports connect with 0 bends.

    Unobstructed pins whose symbol leads exit horizontally (e.g. series passives or gates) take
    priority over vertical-exit shunt pins so signal paths run straight to the edge port while
    shunt branches tap perpendicularly.
    """
    avg_y = sum(p[1] for p in pts) / len(pts)
    if len(pts) == 1:
        return pts[0][1]
    from ..layer_c.ortho_router import _segment_hits_any_obstacle, _segment_hits_box

    aobs = aux_obstacles or []

    def _exit_rank(p: tuple[float, float]) -> int:
        if horiz_exit_pts and (int(round(p[0])), int(round(p[1]))) in horiz_exit_pts:
            return 0
        return 1

    ordered = (
        sorted(pts, key=lambda p: (_exit_rank(p), p[0], abs(p[1] - avg_y)))
        if side == "left"
        else sorted(pts, key=lambda p: (_exit_rank(p), -p[0], abs(p[1] - avg_y)))
    )
    for px, py in ordered:
        x1, x2 = (edge_x, px) if side == "left" else (px, edge_x)
        if not _segment_hits_any_obstacle(x1, py, x2, py, obstacles, aobs):
            return py

    # Fallback when every pin's direct ray is blocked by a device body or text label:
    # snap to the nearest clear horizontal corridor just above or below the blocking obstacle(s).
    if obstacles or aobs:
        all_env = obstacles or aobs
        min_obs_y = min(b[1] for b in all_env)
        max_obs_y = max(b[3] for b in all_env)
        ref_y = ordered[0][1] if ordered else avg_y
        near_x = ordered[0][0] if ordered else (min(p[0] for p in pts) if side == "left" else max(p[0] for p in pts))
        reach_x = (min(p[0] for p in pts) + max(p[0] for p in pts)) * 0.5 if len(pts) >= 2 else near_x
        rx1, rx2 = (edge_x, near_x) if side == "left" else (near_x, edge_x)
        blockers = [b for b in obstacles if _segment_hits_box(rx1, ref_y, rx2, ref_y, b)] + [
            b for b in aobs if _segment_hits_box(rx1, ref_y, rx2, ref_y, b, inset=1.0)
        ]
        if blockers:
            cands: list[float] = [
                min(b[1] for b in blockers) - 12.0,
                max(b[3] for b in blockers) + 12.0,
                min(b[1] for b in blockers) - 18.0,
                max(b[3] for b in blockers) + 18.0,
            ]
            valid: list[tuple[float, float]] = []
            cx1, cx2 = (edge_x, reach_x) if side == "left" else (reach_x, edge_x)
            for cy in cands:
                if not (min_obs_y + 4.0 < cy < max_obs_y - 4.0):
                    continue
                if not _segment_hits_any_obstacle(cx1, cy, cx2, cy, obstacles, aobs):
                    valid.append((abs(cy - ref_y), cy))
            if valid:
                valid.sort(key=lambda item: item[0])
                return valid[0][1]
    return avg_y



def _stagger_edge_y(
    target_y: float,
    used_ys: list[float],
    *,
    min_gap: float,
    edge_x: float,
    reach_x: float,
    side: str,
    obstacles: list[tuple[float, float, float, float]],
    aux_obstacles: list[tuple[float, float, float, float]] | None = None,
) -> float:
    """Stagger an edge port badge y while preferring positions with an unobstructed horizontal exit ray."""
    if all(abs(target_y - u) >= min_gap for u in used_ys):
        used_ys.append(target_y)
        return target_y
    from ..layer_c.ortho_router import _segment_hits_any_obstacle

    aobs = aux_obstacles or []
    min_obs_y = min((b[1] for b in obstacles), default=60.0)
    max_obs_y = max((b[3] for b in obstacles), default=10_000.0)
    x1, x2 = (edge_x, reach_x) if side == "left" else (reach_x, edge_x)
    step = 12.0
    for k in range(1, 20):
        for sign in (-1.0, 1.0):
            cand = target_y + sign * k * step
            if not (min_obs_y + 4.0 < cand < max_obs_y - 4.0):
                continue
            if all(abs(cand - u) >= min_gap for u in used_ys) and not _segment_hits_any_obstacle(
                x1, cand, x2, cand, obstacles, aobs
            ):
                used_ys.append(cand)
                return cand
    return _stagger_y(target_y, used_ys, min_gap=min_gap)


def _stagger_x(target_x: float, used_xs: list[float], min_gap: float = 84.0) -> float:
    x = max(120.0, target_x)
    if all(abs(x - u) >= min_gap for u in used_xs):
        used_xs.append(x)
        return x
    step = max(86.0, min_gap + 4.0)
    for k in range(1, 60):
        for sign in (1.0, -1.0):
            cand = x + sign * k * step
            if cand >= 120.0 and all(abs(cand - u) >= min_gap for u in used_xs):
                used_xs.append(cand)
                return cand
    used_xs.append(x)
    return x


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
    preferred_port_sides: Mapping[str, tuple[str, ...]] | None = None,
    preferred_port_anchors: Mapping[str, tuple[int, int]] | None = None,
    aux_obstacles: list[tuple[float, float, float, float]] | None = None,
) -> PortBadgePlacement:
    """Place port badges honoring optional ``port_sides`` / ``port_anchors``, emit local wires, and register anchors."""
    all_rails = power_rails | ground_rails
    local_left = dict(snap.local_left_ports)
    local_right = dict(snap.local_right_ports)
    horiz_exit_pts = _collect_horiz_exit_pts(module, snap)
    prelim_width = max(720.0, max((b[2] for b in all_bboxes), default=500.0) + 140.0)
    left_edge_x = 82.0
    if bus_res is not None and bus_res.segments:
        min_bus_x = min(min(s[0], s[2]) for s in bus_res.segments)
        max_bus_x = max(max(s[0], s[2]) for s in bus_res.segments)
        if min_bus_x <= 96.0:
            left_edge_x = min(82.0, min_bus_x - 18.0)
        prelim_width = max(prelim_width, max_bus_x + 104.0)
    min_box_y = min((b[1] for b in all_bboxes), default=120.0)
    max_box_y = max((b[3] for b in all_bboxes), default=420.0)

    port_side_pref: dict[str, tuple[str, int]] = {}
    if preferred_port_sides:
        for side, plist in preferred_port_sides.items():
            for order_idx, pname in enumerate(plist):
                port_side_pref[pname] = (side, order_idx)
    anchor_pref = dict(preferred_port_anchors or {})

    port_badges_svg: list[str] = []
    port_badge_boxes: list[tuple[float, float, float, float]] = []
    used_left_y: list[float] = []
    used_right_y: list[float] = []
    used_top_x: list[float] = []
    used_bottom_x: list[float] = []
    pending_left: list[tuple[int, float, str]] = []
    pending_right: list[tuple[int, float, str]] = []
    pending_top: list[tuple[int, float, str]] = []
    pending_bottom: list[tuple[int, float, str]] = []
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
                bx = sx - 24.0
                by = _stagger_y(sy, used_left_y, min_gap=24.0)
                cand_bb = _port_badge_bbox(bx, by, port.name, side="left")
                for _ in range(12):
                    if not any(
                        not (
                            cand_bb[2] + 2.0 <= b[0]
                            or b[2] + 2.0 <= cand_bb[0]
                            or cand_bb[3] + 2.0 <= b[1]
                            or b[3] + 2.0 <= cand_bb[1]
                        )
                        for b in port_badge_boxes
                    ):
                        break
                    by = _stagger_y(by + 24.0, used_left_y, min_gap=24.0)
                    cand_bb = _port_badge_bbox(bx, by, port.name, side="left")
                port_badges_svg.append(draw_port_badge(bx, by, port.name, side="left"))
                port_badge_boxes.append(cand_bb)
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

        # Level 2 explicit port_anchors override
        if port.name in anchor_pref:
            gx, gy = anchor_pref[port.name]
            bx = max(82.0, float(_ORIGIN_X + gx * GRID_UNIT))
            by = max(60.0, float(_ORIGIN_Y + gy * GRID_UNIT))
            pref_side = port_side_pref[port.name][0] if port.name in port_side_pref else None
            badge_side = "right" if (pref_side == "right" or (pref_side is None and bx > prelim_width / 2.0)) else "left"
            port_badges_svg.append(draw_port_badge(bx, by, port.name, side=badge_side))
            port_badge_boxes.append(_port_badge_bbox(bx, by, port.name, side=badge_side))
            net_points[port.name].append((bx, by))
            port_anchors[port.name] = (bx, by)
            continue

        # Level 2 explicit port_sides override
        if port.name in port_side_pref:
            req_side, req_order = port_side_pref[port.name]
            avg_x = sum(p[0] for p in pts) / len(pts)
            if req_side == "left":
                best_y = _best_edge_port_y(
                    pts, side="left", edge_x=82.0, obstacles=all_bboxes, aux_obstacles=aux_obstacles, horiz_exit_pts=horiz_exit_pts
                )
                pending_left.append((req_order, best_y, port.name))
            elif req_side == "right":
                best_y = _best_edge_port_y(
                    pts,
                    side="right",
                    edge_x=prelim_width - 70.0,
                    obstacles=all_bboxes,
                    aux_obstacles=aux_obstacles,
                    horiz_exit_pts=horiz_exit_pts,
                )
                pending_right.append((req_order, best_y, port.name))
            elif req_side == "top":
                pending_top.append((req_order, avg_x, port.name))
            else:
                pending_bottom.append((req_order, avg_x, port.name))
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
                for b in (*all_bboxes, *port_badge_boxes)
            ):
                port_badges_svg.append(draw_port_badge(bx, gy, port.name, side="left"))
                port_badge_boxes.append(cand_bb)
                net_points[port.name].append((bx, gy))
                used_left_y.append(gy)
                port_anchors[port.name] = (bx, gy)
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
            chosen_r: tuple[float, tuple[float, float, float, float]] | None = None
            for cand_dx in ((64.0, 28.0) if port.direction == "out" else (36.0, 20.0)):
                cand_bx = gx + cand_dx
                cand_bb = _port_badge_bbox(cand_bx, gy, port.name, side="right")
                if not any(
                    not (
                        cand_bb[2] + 4.0 <= b[0]
                        or b[2] + 4.0 <= cand_bb[0]
                        or cand_bb[3] + 4.0 <= b[1]
                        or b[3] + 4.0 <= cand_bb[1]
                    )
                    for b in (*all_bboxes, *port_badge_boxes)
                ):
                    chosen_r = (cand_bx, cand_bb)
                    break
            if chosen_r is not None:
                bx, cand_bb = chosen_r
                port_badges_svg.append(draw_port_badge(bx, gy, port.name, side="right"))
                port_badge_boxes.append(cand_bb)
                net_points[port.name].append((bx, gy))
                used_right_y.append(gy)
                port_anchors[port.name] = (bx, gy)
                continue

        is_right = port.direction == "out" or (port.direction == "inout" and is_output_port_name(port.name))
        if port.direction == "inout" and all_bboxes:
            min_bx = min(b[0] for b in all_bboxes)
            max_bx = max(b[2] for b in all_bboxes)
            span_bx = max_bx - min_bx
            if span_bx >= 360.0:
                pin_min_x = min(p[0] for p in pts)
                pin_max_x = max(p[0] for p in pts)
                dist_l = max(0.0, pin_min_x - 82.0)
                dist_r = max(0.0, (prelim_width - 70.0) - pin_max_x)
                if not is_right and dist_l > dist_r + 220.0 and pin_min_x > min_bx + span_bx * 0.58:
                    is_right = True
                elif is_right and dist_r > dist_l + 220.0 and pin_max_x < min_bx + span_bx * 0.42:
                    is_right = False
        if is_right:
            target_y = _best_edge_port_y(
                pts,
                side="right",
                edge_x=prelim_width - 70.0,
                obstacles=all_bboxes,
                aux_obstacles=aux_obstacles,
                horiz_exit_pts=horiz_exit_pts,
            )
            pending_right.append((10_000, target_y, port.name))
        else:
            target_y = _best_edge_port_y(
                pts, side="left", edge_x=left_edge_x, obstacles=all_bboxes, aux_obstacles=aux_obstacles, horiz_exit_pts=horiz_exit_pts
            )
            pending_left.append((10_000, target_y, port.name))

    has_explicit_left = any(item[0] < 10_000 for item in pending_left)
    left_iter = (
        sorted(pending_left, key=lambda item: (item[0], item[1]))
        if (has_explicit_left or module.instances)
        else pending_left
    )
    for _ord, target_y, pname in left_iter:
        ppts = net_points.get(pname, [])
        reach_x = (
            (min(p[0] for p in ppts) + max(p[0] for p in ppts)) * 0.5
            if len(ppts) >= 2
            else (ppts[0][0] if ppts else 200.0)
        )
        by = _stagger_edge_y(
            target_y,
            used_left_y,
            min_gap=28.0,
            edge_x=left_edge_x,
            reach_x=reach_x,
            side="left",
            obstacles=all_bboxes,
            aux_obstacles=aux_obstacles,
        )
        bx = left_edge_x
        port_badges_svg.append(draw_port_badge(bx, by, pname, side="left"))
        port_badge_boxes.append(_port_badge_bbox(bx, by, pname, side="left"))
        net_points[pname].append((bx, by))
        port_anchors[pname] = (bx, by)

    for _ord, target_y, pname in sorted(pending_right, key=lambda item: (item[0], item[1])):
        ppts = net_points.get(pname, [])
        reach_x = (
            (min(p[0] for p in ppts) + max(p[0] for p in ppts)) * 0.5
            if len(ppts) >= 2
            else (ppts[0][0] if ppts else prelim_width - 200.0)
        )
        by = _stagger_edge_y(
            target_y,
            used_right_y,
            min_gap=20.0,
            edge_x=prelim_width - 70.0,
            reach_x=reach_x,
            side="right",
            obstacles=all_bboxes,
            aux_obstacles=aux_obstacles,
        )
        bx = prelim_width - 82.0
        port_badges_svg.append(draw_port_badge(bx, by, pname, side="right"))
        port_badge_boxes.append(_port_badge_bbox(bx, by, pname, side="right"))
        net_points[pname].append((bx, by))
        port_anchors[pname] = (bx, by)

    top_y = max(48.0, min_box_y - 44.0)
    for _ord, target_x, pname in sorted(pending_top, key=lambda item: (item[0], item[1])):
        bx = _stagger_x(target_x, used_top_x)
        port_badges_svg.append(draw_port_badge(bx, top_y, pname, side="left"))
        port_badge_boxes.append(_port_badge_bbox(bx, top_y, pname, side="left"))
        net_points[pname].append((bx, top_y))
        port_anchors[pname] = (bx, top_y)

    bot_y = max_box_y + 44.0
    for _ord, target_x, pname in sorted(pending_bottom, key=lambda item: (item[0], item[1])):
        bx = _stagger_x(target_x, used_bottom_x)
        port_badges_svg.append(draw_port_badge(bx, bot_y, pname, side="left"))
        port_badge_boxes.append(_port_badge_bbox(bx, bot_y, pname, side="left"))
        net_points[pname].append((bx, bot_y))
        port_anchors[pname] = (bx, bot_y)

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
