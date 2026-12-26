"""Stdlib-only placement solver entry-point shims preserving cktir.placement_solvers registration."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from cktir.model import Module

from .config import MILP_NODE_LIMIT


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
    ) -> Any:
        del motifs, boxes, power_rails, ground_rails, col_map, quotient_boxes, enable_general_flow_backbone
        from .compiler import FlowSchematicCompiler

        return FlowSchematicCompiler().compile_geometry(module)


class SimulatedAnnealingPlacementSolver(_SketchPlacementShim):
    """Compatibility entry-point shim ('sa') backed by the deterministic 10*Z^2 sketch kernel."""

    name: str = "sa"

    def __init__(self, *, seed: int = 42, iterations: int = 120) -> None:
        self.seed = seed
        self.iterations = max(0, iterations)


class HighsMilpPlacementSolver(_SketchPlacementShim):
    """Compatibility entry-point shim ('milp') backed by the deterministic 10*Z^2 sketch kernel."""

    name: str = "milp"

    def __init__(self, *, node_limit: int = MILP_NODE_LIMIT) -> None:
        self.node_limit = max(1, int(node_limit))


__all__ = ["HighsMilpPlacementSolver", "SimulatedAnnealingPlacementSolver"]
