"""Layer B — Partial semantic layout plan completion around LLM anchor slots."""
from __future__ import annotations

from collections.abc import Mapping

from cktir.model import Module

from ..config import GRID_UNIT
from ..layer_a.primitives import SymbolRender
from .p4_orient import _infer_symbol_orientation, _symbol_center
from .semantic_plan import SemanticDeviceSlot, SemanticLayoutPlan

_COLLISION_EPS: float = 0.25


def _slot_collides(col: float, tier: float, occupied: list[tuple[float, float]]) -> bool:
    return any(abs(col - oc) < _COLLISION_EPS and abs(tier - ot) < _COLLISION_EPS for oc, ot in occupied)


def _nudge_free_slot(col: float, tier: float, occupied: list[tuple[float, float]]) -> tuple[float, float]:
    """Deterministically find the nearest collision-free ``(col, tier)`` slot."""
    if not _slot_collides(col, tier, occupied):
        return col, tier
    for radius in range(1, 32):
        delta = 0.5 * radius
        for dc, dt in (
            (delta, 0.0),
            (0.0, delta),
            (-delta, 0.0),
            (0.0, -delta),
            (delta, delta),
            (delta, -delta),
            (-delta, delta),
            (-delta, -delta),
        ):
            cand_c = round(col + dc, 2)
            cand_t = round(tier + dt, 2)
            if not _slot_collides(cand_c, cand_t, occupied):
                return cand_c, cand_t
    return round(col + 16.0, 2), round(tier, 2)


def complete_partial_semantic_plan(
    module: Module,
    plan: SemanticLayoutPlan,
    baseline_devs: Mapping[str, SymbolRender],
    baseline_insts: Mapping[str, SymbolRender],
    *,
    col_pitch: int = 160,
    row_pitch: int = 140,
    grid_unit: int = GRID_UNIT,
) -> SemanticLayoutPlan:
    """Complete a ``partial=True`` semantic layout plan using deterministic baseline positions.

    Anchors supplied in ``plan.placements`` are preserved verbatim. Omitted devices and
    instances are projected into the anchor ``(col, tier)`` coordinate frame using the
    baseline deterministic placement, with collision-free slot nudging.
    """
    if not plan.partial:
        return plan

    c_pitch = max(float(grid_unit), float(col_pitch))
    r_pitch = max(float(grid_unit), float(row_pitch))
    anchor_keys = {(s.is_instance, s.ref) for s in plan.placements}

    # Estimate affine translation from baseline (x, y) -> plan (col, tier) using anchored elements.
    col_offsets: list[float] = []
    tier_offsets: list[float] = []
    for slot in plan.placements:
        sym = baseline_insts.get(slot.ref) if slot.is_instance else baseline_devs.get(slot.ref)
        if sym is None:
            continue
        bx, by = _symbol_center(sym)
        col_offsets.append(slot.col - (bx / c_pitch))
        tier_offsets.append(slot.tier - (by / r_pitch))

    if col_offsets and tier_offsets:
        col_offsets.sort()
        tier_offsets.sort()
        col_bias = col_offsets[len(col_offsets) // 2]
        tier_bias = tier_offsets[len(tier_offsets) // 2]
    else:
        all_syms = list(baseline_devs.values()) + list(baseline_insts.values())
        min_bx = min((_symbol_center(s)[0] for s in all_syms), default=0.0)
        min_by = min((_symbol_center(s)[1] for s in all_syms), default=0.0)
        col_bias = -(min_bx / c_pitch)
        tier_bias = -(min_by / r_pitch)

    completed_slots: list[SemanticDeviceSlot] = list(plan.placements)
    occupied: list[tuple[float, float]] = [(s.col, s.tier) for s in plan.placements]

    for ref in sorted(module.devices):
        if (False, ref) in anchor_keys:
            continue
        dev = module.devices[ref]
        sym = baseline_devs.get(ref)
        if sym is not None:
            bx, by = _symbol_center(sym)
            raw_col = round((bx / c_pitch + col_bias) * 2.0) / 2.0
            raw_tier = round((by / r_pitch + tier_bias) * 2.0) / 2.0
            flip_x, horizontal, _ = _infer_symbol_orientation(dev, sym)
        else:
            raw_col = round(max((c for c, _ in occupied), default=0.0) + 1.0, 2)
            raw_tier = 0.0
            flip_x, horizontal = False, False
        col, tier = _nudge_free_slot(raw_col, raw_tier, occupied)
        occupied.append((col, tier))
        completed_slots.append(
            SemanticDeviceSlot(
                ref=ref,
                col=col,
                tier=tier,
                flip_x=flip_x,
                horizontal=horizontal,
                is_instance=False,
            )
        )

    for ref in sorted(module.instances):
        if (True, ref) in anchor_keys:
            continue
        sym = baseline_insts.get(ref)
        if sym is not None:
            bx, by = _symbol_center(sym)
            raw_col = round((bx / c_pitch + col_bias) * 2.0) / 2.0
            raw_tier = round((by / r_pitch + tier_bias) * 2.0) / 2.0
        else:
            raw_col = round(max((c for c, _ in occupied), default=0.0) + 1.0, 2)
            raw_tier = 0.0
        col, tier = _nudge_free_slot(raw_col, raw_tier, occupied)
        occupied.append((col, tier))
        completed_slots.append(
            SemanticDeviceSlot(
                ref=ref,
                col=col,
                tier=tier,
                flip_x=False,
                horizontal=False,
                is_instance=True,
            )
        )

    completed_slots.sort(key=lambda s: (s.col, s.tier, s.is_instance, s.ref))
    return SemanticLayoutPlan(
        placements=tuple(completed_slots),
        symmetry_pairs=plan.symmetry_pairs,
        circuit_role=plan.circuit_role,
        schema=plan.schema,
        groups=plan.groups,
        align_x=plan.align_x,
        net_hints=plan.net_hints,
        port_sides=plan.port_sides,
        port_anchors=plan.port_anchors,
        partial=False,
        density=plan.density,
        rails=plan.rails,
        signal_paths=plan.signal_paths,
    )


__all__ = ["complete_partial_semantic_plan"]
