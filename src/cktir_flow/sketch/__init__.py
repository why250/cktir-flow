"""Clean-room relational schematic sketch micro-kernel (10*Z^2 lattice)."""
from __future__ import annotations

from .agent_loop import run_agentic_sketch_synthesis
from .auto_sketch import build_auto_sketch_spec, compile_auto_sketch
from .compiler import compile_sketch
from .corridor import FrozenObstacles, route_bounded_corridor, suggest_clear_via
from .geom_export import discover_sketch_sidecar, lock_to_geometry_plan
from .geom_table import SymbolGeometry, pin_outward_normal, resolve_subckt_geometry, resolve_symbol_geometry
from .guard import (
    audit_sketch_aesthetics,
    audit_sketch_lock,
    compute_sketch_area_utilization,
    compute_sketch_layout_metrics,
    find_tier1_signal_stub_abuse,
)
from .labels import solve_cohort_labels, split_math_identifier
from .live_synth import load_sketch_prompt_contract, rasterize_svg, run_headless_llm_synthesis
from .mcp_server import serve_stdio
from .net_router import route_auto_net
from .pipeline import (
    apply_label_overrides,
    patch_sketch_spec,
    render_from_lockfile,
    sketch_spec_from_dict,
    synthesize_sketch_loop,
)
from .priors import extract_synthesis_priors
from .render_svg import render_sketch_svg
from .style import SKETCH_THEMES, TEXTBOOK_STYLE, StyleProfile, resolve_style_profile
from .symbols import render_symbol_svg
from .types import (
    GRID_STEP,
    BBox,
    BranchSpec,
    GuardViolation,
    LabelPlacement,
    MarkerSpec,
    MirrorSpec,
    Orient,
    PlacedMarker,
    PlacedSketchElement,
    PlaceSpec,
    Point,
    RailSpec,
    RouteSpec,
    Segment,
    SketchGeometryLock,
    SketchSpec,
    StubSpec,
)
from .virtual_fold import (
    VirtualCellGroup,
    VirtualCellKind,
    VirtualFoldResult,
    detect_virtual_cells,
    fold_virtual_cells,
    verify_virtual_fold_svs,
)

__all__ = [
    "GRID_STEP", "SKETCH_THEMES", "TEXTBOOK_STYLE", "BBox", "BranchSpec", "FrozenObstacles", "GuardViolation",
    "LabelPlacement", "MarkerSpec", "MirrorSpec", "Orient", "PlaceSpec", "PlacedMarker",
    "PlacedSketchElement", "Point", "RailSpec", "RouteSpec", "Segment", "SketchGeometryLock",
    "SketchSpec", "StubSpec", "StyleProfile", "SymbolGeometry", "VirtualCellGroup", "VirtualCellKind",
    "VirtualFoldResult", "apply_label_overrides", "audit_sketch_aesthetics", "audit_sketch_lock",
    "build_auto_sketch_spec", "compile_auto_sketch", "compile_sketch", "compute_sketch_area_utilization",
    "compute_sketch_layout_metrics", "detect_virtual_cells", "discover_sketch_sidecar",
    "extract_synthesis_priors", "find_tier1_signal_stub_abuse", "fold_virtual_cells",
    "load_sketch_prompt_contract", "lock_to_geometry_plan", "patch_sketch_spec", "pin_outward_normal",
    "rasterize_svg", "render_from_lockfile", "render_sketch_svg", "render_symbol_svg",
    "resolve_style_profile", "resolve_subckt_geometry", "resolve_symbol_geometry", "route_auto_net",
    "route_bounded_corridor", "run_agentic_sketch_synthesis", "run_headless_llm_synthesis",
    "serve_stdio", "sketch_spec_from_dict", "solve_cohort_labels", "split_math_identifier",
    "suggest_clear_via", "synthesize_sketch_loop", "verify_virtual_fold_svs",
]
