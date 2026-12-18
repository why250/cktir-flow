"""Layer B — P4 Semantic Layout Plan compiler with deterministic lattice pitch-stepping & Level 2 legalizer."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass, field

from cktir.model import Module

from ..config import GRID_UNIT, FlowConfig
from ..layer_a.primitives import SymbolRender, count_overlaps, draw_subckt_block, render_device_symbol
from .legalizer import legalize_override_placements
from .semantic_plan import SemanticLayoutPlan

_ORIGIN_X: int = 180
_ORIGIN_Y: int = 140
_MAX_OVERRIDE_SPAN_PX: float = 6000.0


@dataclass(frozen=True)
class SemanticPlacementResult:
    """Deterministic output of mapping a SemanticLayoutPlan onto the Layer A integer lattice."""

    placed_devs: dict[str, SymbolRender]
    col_map: dict[str, int]
    applied_step: int
    col_pitch: int
    row_pitch: int
    overlaps: int
    placed_insts: dict[str, SymbolRender] = field(default_factory=dict)
    legalizer_l1_steps: int = 0



def _auto_orient_two_terminal_passives(
    module: Module,
    placed_devs: dict[str, SymbolRender],
    placed_insts: dict[str, SymbolRender],
    slot_map: dict[str, object],
    port_sides: dict[str, tuple[str, ...]],
    power_rails: set[str],
    ground_rails: set[str],
) -> None:
    """Align symmetric two-terminal passives (res/cap/ind) so P/N pins face their connected neighbors.

    Ensures VDD-connected vertical passives put the rail pin on top, VSS-connected ones put the
    rail pin on bottom, and signal-path horizontal/vertical passives avoid unnecessary wrap-around
    detours without changing symbol geometry or device polarity of diodes/sources.
    """
    if not placed_devs:
        return

    net_pts: dict[str, list[tuple[float, float, str]]] = defaultdict(list)
    all_xs: list[float] = []
    all_ys: list[float] = []
    for ref, sym in placed_devs.items():
        dev = module.devices.get(ref)
        if dev is None:
            continue
        for pname, pt in sym.pins.items():
            net = dev.pins.get(pname)
            if net:
                net_pts[net].append((pt[0], pt[1], ref))
                all_xs.append(pt[0])
                all_ys.append(pt[1])
    for name, sym in placed_insts.items():
        inst = module.instances.get(name)
        if inst is None:
            continue
        for pname, pt in sym.pins.items():
            net = inst.pin_bindings.get(pname)
            if net:
                net_pts[net].append((pt[0], pt[1], f"inst:{name}"))
                all_xs.append(pt[0])
                all_ys.append(pt[1])

    if not all_xs:
        return
    min_x, max_x = min(all_xs), max(all_xs)
    min_y, max_y = min(all_ys), max(all_ys)

    side_by_port: dict[str, str] = {}
    for side, ports in port_sides.items():
        for port in ports:
            side_by_port[port] = side

    for ref, sym in list(placed_devs.items()):
        dev = module.devices.get(ref)
        if dev is None or dev.kind not in ("res", "cap", "ind"):
            continue
        if "P" not in sym.pins or "N" not in sym.pins:
            continue
        p_net = dev.pins.get("P", "")
        n_net = dev.pins.get("N", "")
        if not p_net or not n_net or p_net == n_net:
            continue

        p_pt = sym.pins["P"]
        n_pt = sym.pins["N"]
        cx = (p_pt[0] + n_pt[0]) * 0.5
        cy = (p_pt[1] + n_pt[1]) * 0.5
        is_horiz = abs(p_pt[1] - n_pt[1]) < 1.0
        want_swap: bool | None = None

        if not is_horiz:
            # Rail-anchored vertical passives: power always up, ground always down
            if (p_net in ground_rails and n_net not in ground_rails) or (
                n_net in power_rails and p_net not in power_rails
            ):
                want_swap = True
            elif (p_net in power_rails and n_net not in power_rails) or (
                n_net in ground_rails and p_net not in ground_rails
            ):
                want_swap = False
            else:
                p_ys = [pt[1] for pt in net_pts.get(p_net, ()) if pt[2] != ref]
                n_ys = [pt[1] for pt in net_pts.get(n_net, ()) if pt[2] != ref]
                if p_net in side_by_port:
                    if side_by_port[p_net] == "top":
                        p_ys.append(min_y - 200.0)
                    elif side_by_port[p_net] == "bottom":
                        p_ys.append(max_y + 200.0)
                if n_net in side_by_port:
                    if side_by_port[n_net] == "top":
                        n_ys.append(min_y - 200.0)
                    elif side_by_port[n_net] == "bottom":
                        n_ys.append(max_y + 200.0)
                if p_ys and n_ys:
                    avg_p_y = sum(p_ys) / len(p_ys)
                    avg_n_y = sum(n_ys) / len(n_ys)
                    if avg_p_y > avg_n_y + 8.0:
                        want_swap = True
                    elif avg_n_y > avg_p_y + 8.0:
                        want_swap = False
        else:
            p_xs = [pt[0] for pt in net_pts.get(p_net, ()) if pt[2] != ref]
            n_xs = [pt[0] for pt in net_pts.get(n_net, ()) if pt[2] != ref]
            if p_net in side_by_port:
                if side_by_port[p_net] == "left":
                    p_xs.append(min_x - 200.0)
                elif side_by_port[p_net] == "right":
                    p_xs.append(max_x + 200.0)
            if n_net in side_by_port:
                if side_by_port[n_net] == "left":
                    n_xs.append(min_x - 200.0)
                elif side_by_port[n_net] == "right":
                    n_xs.append(max_x + 200.0)
            if p_xs and n_xs:
                avg_p_x = sum(p_xs) / len(p_xs)
                avg_n_x = sum(n_xs) / len(n_xs)
                if avg_p_x > avg_n_x + 8.0:
                    want_swap = True
                elif avg_n_x > avg_p_x + 8.0:
                    want_swap = False

        if want_swap is None:
            continue
        # Only re-render when current pin order differs from desired order
        cur_swapped = (p_pt[0] > n_pt[0]) if is_horiz else (p_pt[1] > n_pt[1])
        if want_swap != cur_swapped:
            slot = slot_map.get(ref)
            placed_devs[ref] = render_device_symbol(
                dev,
                cx,
                cy,
                flip_x=getattr(slot, "flip_x", False),
                horizontal=is_horiz,
                swap_pn=want_swap,
            )


def _snap_to_grid(val: float, grid_unit: int = GRID_UNIT) -> int:
    return int(round(val / grid_unit) * grid_unit)


def _classify_inst_pins_for_column(
    inst_pins: dict[str, str],
    col_idx: int,
    max_col_idx: int,
    net_cols: dict[str, set[int]],
    module_ports: Collection[str],
    power_rails: set[str],
    ground_rails: set[str],
) -> tuple[list[str], list[str], list[str], list[str]]:
    """Assign hierarchical instance pins to left/right/top/bottom facing connected neighbor columns."""
    top_p: list[str] = []
    bot_p: list[str] = []
    left_p: list[str] = []
    right_p: list[str] = []
    mod_ports = set(module_ports)
    for pname, net in inst_pins.items():
        up = pname.upper()
        if net in power_rails or up in {"VDD", "AVDD", "DVDD", "VCC", "VPWR"}:
            top_p.append(pname)
            continue
        if net in ground_rails or up in {"VSS", "AVSS", "DVSS", "GND", "VGND"}:
            bot_p.append(pname)
            continue
        other_cols = net_cols.get(net, set()) - {col_idx}
        if other_cols and all(oc > col_idx for oc in other_cols):
            right_p.append(pname)
        elif other_cols and all(oc < col_idx for oc in other_cols) or net in mod_ports and col_idx == 0:
            left_p.append(pname)
        elif net in mod_ports and col_idx == max_col_idx or any(tok in up for tok in ("OUT", "VOP", "VON", "Q", "Y", "EOC", "RDY", "DONE")):
            right_p.append(pname)
        else:
            left_p.append(pname)
    return left_p, right_p, top_p, bot_p


def place_from_semantic_plan(
    module: Module,
    plan: SemanticLayoutPlan,
    config: FlowConfig | None = None,
    *,
    start_step: int = 0,
    power_rails: Collection[str] = (),
    ground_rails: Collection[str] = (),
) -> SemanticPlacementResult:
    """Map a validated SemanticLayoutPlan onto ``GRID_UNIT`` coordinates with deterministic overlap stepping.

    Supports flat device modules, pure hierarchical instance modules, and mixed device+instance modules.
    Honors optional Level 2 overrides (``grid_dx``/``grid_dy`` or ``grid_xy``) and invokes the minimal-L1
    legalizer whenever overrides introduce overlaps.
    """
    cfg = config or FlowConfig()
    grid_u = int(cfg.grid_unit)
    p_rails = set(power_rails)
    g_rails = set(ground_rails)
    all_rails = p_rails | g_rails
    group_col_offset: dict[str, float] = {}
    if plan.groups:
        distinct_orders = sorted({g.order for g in plan.groups})
        if len(distinct_orders) >= 2:
            rank_map = {ord_val: idx for idx, ord_val in enumerate(distinct_orders)}
            for grp in plan.groups:
                off = rank_map[grp.order] * 0.6
                for ref in grp.refs:
                    group_col_offset[ref] = off
    eff_cols: dict[str, float] = {s.ref: s.col + group_col_offset.get(s.ref, 0.0) for s in plan.placements}
    min_col = min(eff_cols.values())
    min_tier = min(s.tier for s in plan.placements)
    slot_map = {s.ref: s for s in plan.placements}

    has_grid_overrides = any(
        s.grid_xy is not None or s.grid_dx != 0 or s.grid_dy != 0 for s in plan.placements
    )
    grid_xy_slots = [s for s in plan.placements if s.grid_xy is not None]
    min_gxy_x = min((s.grid_xy[0] for s in grid_xy_slots if s.grid_xy is not None), default=0)
    min_gxy_y = min((s.grid_xy[1] for s in grid_xy_slots if s.grid_xy is not None), default=0)
    gxy_shift_x = -min_gxy_x if min_gxy_x < 0 else 0
    gxy_shift_y = -min_gxy_y if min_gxy_y < 0 else 0

    has_insts = any(
        s.is_instance or (s.ref not in module.devices and s.ref in module.instances)
        for s in plan.placements
    )
    slot_col_idx: dict[str, int] = {s.ref: int(round(s.col - min_col)) for s in plan.placements}
    max_col_idx = max(slot_col_idx.values(), default=0)
    net_cols: dict[str, set[int]] = defaultdict(set)
    for slot in plan.placements:
        c_idx = slot_col_idx[slot.ref]
        is_inst = slot.is_instance or (slot.ref not in module.devices and slot.ref in module.instances)
        pins = module.instances[slot.ref].pin_bindings if is_inst else module.devices[slot.ref].pins
        for net in pins.values():
            if net and net not in all_rails:
                net_cols[net].add(c_idx)

    inst_port_sides: dict[str, tuple[list[str], list[str], list[str], list[str]]] = {}
    max_inst_w = 0.0
    max_inst_h = 0.0
    if has_insts:
        for slot in plan.placements:
            is_inst = slot.is_instance or (slot.ref not in module.devices and slot.ref in module.instances)
            if is_inst:
                inst = module.instances[slot.ref]
                l_p, r_p, t_p, b_p = _classify_inst_pins_for_column(
                    dict(inst.pin_bindings),
                    slot_col_idx[slot.ref],
                    max_col_idx,
                    net_cols,
                    module.ports.keys(),
                    p_rails,
                    g_rails,
                )
                inst_port_sides[slot.ref] = (l_p, r_p, t_p, b_p)
                probe = draw_subckt_block(
                    0.0,
                    0.0,
                    name=slot.ref,
                    module_name=inst.module_name,
                    ports=list(inst.pin_bindings.keys()),
                    left_ports=l_p,
                    right_ports=r_p,
                    top_ports=t_p,
                    bottom_ports=b_p,
                )
                max_inst_w = max(max_inst_w, probe.bbox[2] - probe.bbox[0])
                max_inst_h = max(max_inst_h, probe.bbox[3] - probe.bbox[1])

    origin_x = _ORIGIN_X
    base_col_pitch = int(cfg.semantic_plan_col_pitch)
    base_row_pitch = int(cfg.semantic_plan_row_pitch)
    if has_insts:
        non_rail_ports = [pn for pn in module.ports if pn not in all_rails]
        max_lbl_w = max((max(28.0, len(pn) * 6.0 + 8.0) for pn in non_rail_ports), default=0.0)
        min_start_x = 209.0 + 2.0 * max_lbl_w if len(non_rail_ports) >= 8 else 260.0
        origin_x = _snap_to_grid(max(260.0, min_start_x), grid_u)
        base_col_pitch = max(base_col_pitch, 420, _snap_to_grid(max_inst_w + 220.0, grid_u))
        base_row_pitch = max(base_row_pitch, _snap_to_grid(min(max_inst_h, 240.0) + 80.0, grid_u))

    base_step = max(0, int(start_step))
    max_step = max(base_step, int(cfg.semantic_plan_max_pitch_steps))

    best_result: SemanticPlacementResult | None = None
    for step in range(base_step, max_step + 1):
        col_pitch = base_col_pitch + step * grid_u
        row_pitch = base_row_pitch + step * grid_u
        placed_devs: dict[str, SymbolRender] = {}
        placed_insts: dict[str, SymbolRender] = {}
        col_map: dict[str, int] = {}

        if has_insts:
            by_col: dict[float, list] = defaultdict(list)
            for slot in plan.placements:
                by_col[eff_cols[slot.ref]].append(slot)
            for col_val in sorted(by_col):
                base_cx = _snap_to_grid(origin_x + (col_val - min_col) * col_pitch, grid_u)
                cur_bottom = float(_ORIGIN_Y - 40)
                for slot in sorted(by_col[col_val], key=lambda s: (s.tier, s.ref)):
                    target_cy = _snap_to_grid(_ORIGIN_Y + (slot.tier - min_tier) * row_pitch, grid_u)
                    cx = base_cx + slot.grid_dx * grid_u
                    if slot.grid_xy is not None:
                        cx = origin_x + (slot.grid_xy[0] + gxy_shift_x) * grid_u
                        target_cy = _ORIGIN_Y + (slot.grid_xy[1] + gxy_shift_y) * grid_u
                    else:
                        target_cy = target_cy + slot.grid_dy * grid_u
                    is_inst = slot.is_instance or (slot.ref not in module.devices and slot.ref in module.instances)
                    if is_inst:
                        inst = module.instances[slot.ref]
                        l_p, r_p, t_p, b_p = inst_port_sides[slot.ref]
                        rows = max(len(l_p), len(r_p), 1)
                        half_h = max(86.0, 26.0 + rows * 22.0) / 2.0
                        min_cy = _snap_to_grid(cur_bottom + 72.0 + half_h, grid_u)
                        cy = target_cy if slot.grid_xy is not None else max(target_cy, min_cy)
                        sym = draw_subckt_block(
                            cx,
                            cy,
                            name=slot.ref,
                            module_name=inst.module_name,
                            ports=list(inst.pin_bindings.keys()),
                            left_ports=l_p,
                            right_ports=r_p,
                            top_ports=t_p,
                            bottom_ports=b_p,
                        )
                        placed_insts[slot.ref] = sym
                        col_map[f"inst:{slot.ref}"] = int(round(slot.col - min_col))
                        cur_bottom = sym.bbox[3]
                    else:
                        dev = module.devices[slot.ref]
                        min_cy = _snap_to_grid(cur_bottom + 80.0, grid_u)
                        cy = target_cy if slot.grid_xy is not None else max(target_cy, min_cy)
                        sym = render_device_symbol(
                            dev,
                            cx,
                            cy,
                            flip_x=slot.flip_x,
                            horizontal=slot.horizontal,
                        )
                        placed_devs[slot.ref] = sym
                        col_map[slot.ref] = int(round(slot.col - min_col))
                        cur_bottom = sym.bbox[3]
        else:
            for slot in plan.placements:
                if slot.grid_xy is not None:
                    cx = origin_x + (slot.grid_xy[0] + gxy_shift_x) * grid_u
                    cy = _ORIGIN_Y + (slot.grid_xy[1] + gxy_shift_y) * grid_u
                else:
                    cx = _snap_to_grid(origin_x + (eff_cols[slot.ref] - min_col) * col_pitch, grid_u) + slot.grid_dx * grid_u
                    cy = _snap_to_grid(_ORIGIN_Y + (slot.tier - min_tier) * row_pitch, grid_u) + slot.grid_dy * grid_u
                dev = module.devices[slot.ref]
                placed_devs[slot.ref] = render_device_symbol(
                    dev,
                    cx,
                    cy,
                    flip_x=slot.flip_x,
                    horizontal=slot.horizontal,
                )
                col_map[slot.ref] = int(round(slot.col - min_col))

        legalizer_steps = 0
        if has_grid_overrides and placed_devs and not placed_insts:
            xs = [b for sr in placed_devs.values() for b in (sr.bbox[0], sr.bbox[2])]
            ys = [b for sr in placed_devs.values() for b in (sr.bbox[1], sr.bbox[3])]
            scatter_exceeded = (
                (max(xs) - min(xs) > _MAX_OVERRIDE_SPAN_PX)
                or (max(ys) - min(ys) > _MAX_OVERRIDE_SPAN_PX)
            )
            if scatter_exceeded:
                # Guard against wildly scattered grid_xy: fall back to clean pitch-stepped slots
                for slot in plan.placements:
                    cx = _snap_to_grid(origin_x + (eff_cols[slot.ref] - min_col) * col_pitch, grid_u)
                    cy = _snap_to_grid(_ORIGIN_Y + (slot.tier - min_tier) * row_pitch, grid_u)
                    placed_devs[slot.ref] = render_device_symbol(
                        module.devices[slot.ref], cx, cy, flip_x=slot.flip_x, horizontal=slot.horizontal,
                    )
            else:
                overlaps_pre = count_overlaps([sr.bbox for sr in placed_devs.values()])
                if overlaps_pre > 0 or min(xs) < 60.0 or min(ys) < 60.0:
                    placed_devs, legalizer_steps = legalize_override_placements(
                        placed_devs,
                        module=module,
                        slot_map=slot_map,
                        grid_unit=grid_u,
                        min_clearance=grid_u,
                    )

        _auto_orient_two_terminal_passives(
            module,
            placed_devs,
            placed_insts,
            slot_map,
            plan.port_sides_map(),
            p_rails,
            g_rails,
        )
        all_bboxes = [sr.bbox for sr in placed_devs.values()] + [sr.bbox for sr in placed_insts.values()]
        overlaps = count_overlaps(all_bboxes)
        result = SemanticPlacementResult(
            placed_devs=placed_devs,
            placed_insts=placed_insts,
            col_map=col_map,
            applied_step=step,
            col_pitch=col_pitch,
            row_pitch=row_pitch,
            overlaps=overlaps,
            legalizer_l1_steps=legalizer_steps,
        )
        if best_result is None or overlaps < best_result.overlaps:
            best_result = result
        if overlaps == 0:
            return result

    assert best_result is not None
    return best_result


__all__ = [
    "SemanticPlacementResult",
    "place_from_semantic_plan",
]
