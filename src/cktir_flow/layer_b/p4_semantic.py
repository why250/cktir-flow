"""Layer B — P4 Semantic Layout Plan compiler with deterministic lattice pitch-stepping & Level 2 legalizer."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass, field

from cktir.model import Module

from ..config import GRID_UNIT, FlowConfig
from ..layer_a.primitives import SymbolRender, count_overlaps, draw_subckt_block, render_device_symbol
from ..layer_a.subckt_symbol import SubcktPinLayout, classify_subckt_pins
from .legalizer import legalize_override_placements
from .p4_orient import (
    _align_shunt_vertical_passives,
    _align_vertical_channel_pins,
    _auto_orient_two_terminal_passives,
)
from .plan_overrides import enforce_plan_align_x, resolve_density_pitches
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




def _compute_group_col_offsets(
    plan: SemanticLayoutPlan,
    slot_map: dict[str, object],
) -> dict[str, float]:
    """Insert inter-stage horizontal spacing only between horizontally disjoint group bands.

    Groups whose declared ``col`` intervals overlap (e.g. vertically stacked tiers) are merged
    into a single horizontal band so they share the same offset and preserve vertical column
    alignment instead of shearing into a diagonal staircase.
    """
    if not plan.groups:
        return {}
    distinct_orders = {g.order for g in plan.groups}
    if len(distinct_orders) < 2:
        return {}

    intervals: list[tuple[float, float, int, object]] = []
    for grp in plan.groups:
        cols = [slot_map[ref].col for ref in grp.refs if ref in slot_map]  # type: ignore[attr-defined]
        if not cols:
            continue
        intervals.append((min(cols), max(cols), grp.order, grp))
    if len(intervals) < 2:
        return {}

    intervals.sort(key=lambda item: (item[0], item[1], item[2]))
    bands: list[tuple[float, float, list[object], set[int]]] = []
    for lo, hi, order_val, grp in intervals:
        if bands and lo <= bands[-1][1] + 1e-6:
            prev_lo, prev_hi, prev_grps, prev_orders = bands[-1]
            prev_grps.append(grp)
            prev_orders.add(order_val)
            bands[-1] = (prev_lo, max(prev_hi, hi), prev_grps, prev_orders)
        else:
            bands.append((lo, hi, [grp], {order_val}))

    if len(bands) < 2:
        return {}

    offsets: dict[str, float] = {}
    rank = 0
    prev_orders: set[int] | None = None
    for _, _, band_grps, band_orders in bands:
        if prev_orders is not None and not (len(prev_orders) == 1 and prev_orders == band_orders):
            rank += 1
        off = rank * 0.6
        for grp in band_grps:
            for ref in grp.refs:  # type: ignore[attr-defined]
                offsets[ref] = off
        prev_orders = band_orders
    return offsets


def _snap_to_grid(val: float, grid_unit: int = GRID_UNIT) -> int:
    return int(round(val / grid_unit) * grid_unit)


def _classify_inst_pins_semantic(
    inst_pins: dict[str, str],
    module_name: str,
    module_ports: dict[str, object],
    power_rails: set[str],
    ground_rails: set[str],
) -> SubcktPinLayout:
    """Assign hierarchical instance pins using strict semantic fixed sides (no column overrides)."""
    return classify_subckt_pins(
        inst_pins,
        module_name=module_name,
        power_rails=power_rails,
        ground_rails=ground_rails,
        module_ports=module_ports,
    )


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
    slot_map = {s.ref: s for s in plan.placements}
    group_col_offset = _compute_group_col_offsets(plan, slot_map)
    eff_cols: dict[str, float] = {s.ref: s.col + group_col_offset.get(s.ref, 0.0) for s in plan.placements}
    min_col = min(eff_cols.values())
    min_tier = min(s.tier for s in plan.placements)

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
    inst_layouts: dict[str, SubcktPinLayout] = {}
    inst_half_h: dict[str, float] = {}
    max_inst_w = 0.0
    max_inst_h = 0.0
    if has_insts:
        for slot in plan.placements:
            is_inst = slot.is_instance or (slot.ref not in module.devices and slot.ref in module.instances)
            if is_inst:
                inst = module.instances[slot.ref]
                layout = _classify_inst_pins_semantic(
                    dict(inst.pin_bindings),
                    inst.module_name,
                    module.ports,
                    p_rails,
                    g_rails,
                )
                inst_layouts[slot.ref] = layout
                probe = draw_subckt_block(
                    0.0,
                    0.0,
                    name=slot.ref,
                    module_name=inst.module_name,
                    ports=list(inst.pin_bindings.keys()),
                    left_ports=list(layout.left_inputs),
                    left_controls=list(layout.left_controls),
                    right_ports=list(layout.right_outputs),
                    top_ports=list(layout.top_power),
                    bottom_ports=list(layout.bottom_ground_neg),
                    shape=layout.shape,
                )
                probe_w = probe.bbox[2] - probe.bbox[0]
                probe_h = probe.bbox[3] - probe.bbox[1]
                inst_half_h[slot.ref] = probe_h / 2.0
                max_inst_w = max(max_inst_w, probe_w)
                max_inst_h = max(max_inst_h, probe_h)

    origin_x = _ORIGIN_X
    base_col_pitch, base_row_pitch = resolve_density_pitches(
        plan.density, int(cfg.semantic_plan_col_pitch), int(cfg.semantic_plan_row_pitch)
    )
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
                        layout = inst_layouts[slot.ref]
                        half_h = inst_half_h[slot.ref]
                        min_cy = _snap_to_grid(cur_bottom + 72.0 + half_h, grid_u)
                        cy = target_cy if slot.grid_xy is not None else max(target_cy, min_cy)
                        sym = draw_subckt_block(
                            cx,
                            cy,
                            name=slot.ref,
                            module_name=inst.module_name,
                            ports=list(inst.pin_bindings.keys()),
                            left_ports=list(layout.left_inputs),
                            left_controls=list(layout.left_controls),
                            right_ports=list(layout.right_outputs),
                            top_ports=list(layout.top_power),
                            bottom_ports=list(layout.bottom_ground_neg),
                            shape=layout.shape,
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

        locked_snapshot = {
            ref: placed_devs[ref]
            for ref, s in slot_map.items()
            if s.is_override_locked() and ref in placed_devs
        }
        _align_vertical_channel_pins(
            module,
            placed_devs,
            placed_insts,
            slot_map,
            p_rails,
            g_rails,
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
        _align_shunt_vertical_passives(
            module,
            placed_devs,
            placed_insts,
            slot_map,
            p_rails,
            g_rails,
            locked_refs=frozenset(locked_snapshot),
        )
        for ref, locked_sym in locked_snapshot.items():
            placed_devs[ref] = locked_sym
        if plan.align_x:
            enforce_plan_align_x(
                placed_devs,
                placed_insts,
                plan.align_x,
                module,
                slot_map=slot_map,
                grid_unit=grid_u,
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
