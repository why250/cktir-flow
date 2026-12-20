"""cktir-flow: Industrial-grade deterministic schematic compiler plugin for CktIR."""
from __future__ import annotations

from .compiler import FlowSchematicCompiler, ModuleGeometryPlan, PlacedSymbolPlan
from .config import GRID_UNIT, MILP_NODE_LIMIT, CrossingStyle, FlowConfig
from .export import (
    DEFAULT_SYMBOL_MAP,
    FlowCanvasJsonBackend,
    FlowRnlBackend,
    build_static_html,
    export_design_canvas_json,
    export_eda_source_v3,
    export_snapshot_canvas_json,
    export_snapshot_rnl,
)
from .layer_b.legalizer import legalize_override_placements
from .layer_b.semantic_plan import (
    SEMANTIC_PLAN_SCHEMA,
    SEMANTIC_PLAN_V2_SCHEMA,
    SEMANTIC_PLAN_V3_SCHEMA,
    SemanticDeviceSlot,
    SemanticLayoutPlan,
    SemanticPlanError,
    SemanticRails,
    parse_semantic_plan,
)
from .layer_b.semantics_bridge import seed_plan_from_semantics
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
    "ModuleGeometryPlan",
    "PlacedSymbolPlan",
    "SEMANTIC_PLAN_SCHEMA",
    "SEMANTIC_PLAN_V2_SCHEMA",
    "SEMANTIC_PLAN_V3_SCHEMA",
    "legalize_override_placements",
    "SemanticDeviceSlot",
    "SemanticLayoutPlan",
    "SemanticPlanError",
    "SemanticRails",
    "GRID_UNIT",
    "HighsMilpPlacementSolver",
    "MILP_NODE_LIMIT",
    "SimulatedAnnealingPlacementSolver",
    "__version__",
    "seed_plan_from_semantics",
    "build_static_html",
    "build_viewer_html",
    "export_design_canvas_json",
    "export_eda_source_v3",
    "export_snapshot_canvas_json",
    "export_snapshot_rnl",
    "parse_semantic_plan",
    "serve_web_viewer",
]
