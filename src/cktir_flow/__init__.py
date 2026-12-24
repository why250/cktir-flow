"""cktir-flow: Industrial-grade deterministic schematic compiler plugin for CktIR."""
from __future__ import annotations

from typing import Any

from .compiler import FlowSchematicCompiler, ModuleGeometryPlan, PlacedSymbolPlan
from .config import GRID_UNIT, MILP_NODE_LIMIT, CrossingStyle, FlowConfig
from .export import _DEPRECATED_EDA_EXPORTS, build_static_html
from .layer_b.semantics_bridge import SemanticHints, seed_hints_from_semantics
from .solvers import HighsMilpPlacementSolver, SimulatedAnnealingPlacementSolver
from .viewer import build_viewer_html, serve_web_viewer

__version__ = "0.28.0"

__all__ = [
    "CrossingStyle",
    "DEFAULT_SYMBOL_MAP",
    "FlowCanvasJsonBackend",
    "FlowConfig",
    "FlowRnlBackend",
    "FlowSchematicCompiler",
    "GRID_UNIT",
    "HighsMilpPlacementSolver",
    "MILP_NODE_LIMIT",
    "ModuleGeometryPlan",
    "PlacedSymbolPlan",
    "SemanticHints",
    "SimulatedAnnealingPlacementSolver",
    "__version__",
    "build_static_html",
    "build_viewer_html",
    "export_design_canvas_json",
    "export_eda_source_v3",
    "export_snapshot_canvas_json",
    "export_snapshot_rnl",
    "seed_hints_from_semantics",
    "serve_web_viewer",
]


def __getattr__(name: str) -> Any:
    if name in _DEPRECATED_EDA_EXPORTS:
        from . import export as _export

        return getattr(_export, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
