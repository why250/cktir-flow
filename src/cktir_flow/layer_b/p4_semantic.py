"""Layer B — P4 Semantic Layout Plan compiler with deterministic lattice pitch-stepping."""
from __future__ import annotations

from dataclasses import dataclass

from cktir.model import Module

from ..config import GRID_UNIT, FlowConfig
from ..layer_a.primitives import SymbolRender, count_overlaps, render_device_symbol
from .semantic_plan import SemanticLayoutPlan

_ORIGIN_X: int = 180
_ORIGIN_Y: int = 140


@dataclass(frozen=True)
class SemanticPlacementResult:
    """Deterministic output of mapping a SemanticLayoutPlan onto the Layer A integer lattice."""

    placed_devs: dict[str, SymbolRender]
    col_map: dict[str, int]
    applied_step: int
    col_pitch: int
    row_pitch: int
    overlaps: int


def _snap_to_grid(val: float, grid_unit: int = GRID_UNIT) -> int:
    return int(round(val / grid_unit) * grid_unit)


def place_from_semantic_plan(
    module: Module,
    plan: SemanticLayoutPlan,
    config: FlowConfig | None = None,
    *,
    start_step: int = 0,
) -> SemanticPlacementResult:
    """Map a validated SemanticLayoutPlan onto ``GRID_UNIT`` coordinates with deterministic overlap stepping.

    Shifts normalized ``(col, tier)`` coordinates so ``min(col) == 0`` and ``min(tier) == 0``,
    snaps every device center to ``cfg.grid_unit``, and increments ``col_pitch`` and ``row_pitch``
    by ``cfg.grid_unit`` up to ``cfg.semantic_plan_max_pitch_steps`` until ``count_overlaps == 0``.
    """
    cfg = config or FlowConfig()
    grid_u = int(cfg.grid_unit)
    min_col = min(s.col for s in plan.placements)
    min_tier = min(s.tier for s in plan.placements)

    base_step = max(0, int(start_step))
    max_step = max(base_step, int(cfg.semantic_plan_max_pitch_steps))

    best_result: SemanticPlacementResult | None = None
    for step in range(base_step, max_step + 1):
        col_pitch = int(cfg.semantic_plan_col_pitch) + step * grid_u
        row_pitch = int(cfg.semantic_plan_row_pitch) + step * grid_u
        placed: dict[str, SymbolRender] = {}
        col_map: dict[str, int] = {}

        for slot in plan.placements:
            dev = module.devices[slot.ref]
            cx = _snap_to_grid(_ORIGIN_X + (slot.col - min_col) * col_pitch, grid_u)
            cy = _snap_to_grid(_ORIGIN_Y + (slot.tier - min_tier) * row_pitch, grid_u)
            placed[slot.ref] = render_device_symbol(
                dev,
                cx,
                cy,
                flip_x=slot.flip_x,
                horizontal=slot.horizontal,
            )
            col_map[slot.ref] = int(round(slot.col - min_col))

        overlaps = count_overlaps([sr.bbox for sr in placed.values()])
        result = SemanticPlacementResult(
            placed_devs=placed,
            col_map=col_map,
            applied_step=step,
            col_pitch=col_pitch,
            row_pitch=row_pitch,
            overlaps=overlaps,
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
