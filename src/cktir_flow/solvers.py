"""Stdlib-only placement solver entry-point shims preserving cktir.placement_solvers registration."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from cktir.model import Module

from .config import MILP_NODE_LIMIT


@dataclass(frozen=True)
class SketchPlacementResult:
    """Compatibility placement result exposing both `placed_devs` and `placements`."""

    placed_devs: dict[str, Any]
    placements: dict[str, Any]
    grid_step: float = 10.0


class _SketchPlacementShim:
    """Base compatibility shim delegating placement to the 10*Z^2 auto-sketch kernel."""

    name: str = "sketch"

    def solve(
        self,
        module: Module,
        motifs: Sequence[Any] = (),
        boxes: Sequence[Any] = (),
        power_rails: set[str] | None = None,
        ground_rails: set[str] | None = None,
        *,
        col_map: Mapping[str, int] | None = None,
        quotient_boxes: Sequence[Any] = (),
        enable_general_flow_backbone: bool = True,
    ) -> SketchPlacementResult:
        del motifs, boxes, power_rails, ground_rails, col_map, quotient_boxes, enable_general_flow_backbone
        from .compiler import FlowSchematicCompiler

        plan = FlowSchematicCompiler().compile_geometry(module)
        devs = {ref: p for ref, p in plan.placements.items() if ref in module.devices}
        return SketchPlacementResult(placed_devs=devs, placements=dict(plan.placements), grid_step=plan.grid_step)


class SimulatedAnnealingPlacementSolver(_SketchPlacementShim):
    """Compatibility entry-point shim ('sa') backed by the deterministic 10*Z^2 sketch kernel."""

    name: str = "sa"

    def __init__(self, *, seed: int = 42, iterations: int = 120) -> None:
        self.seed = seed
        self.iterations = max(0, iterations)


class HighsMilpPlacementSolver(_SketchPlacementShim):
    """Compatibility entry-point shim ('milp') backed by the deterministic 10*Z^2 sketch kernel."""

    name: str = "milp"

    def __init__(self, *, node_limit: int = MILP_NODE_LIMIT, time_limit_s: float = 1.0) -> None:
        self.node_limit = max(1, int(node_limit))
        self.time_limit_s = float(time_limit_s)


__all__ = ["HighsMilpPlacementSolver", "SimulatedAnnealingPlacementSolver", "SketchPlacementResult"]
