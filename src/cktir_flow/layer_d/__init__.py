"""Layer D exports: pure-SVG zero-defect audits, scene parser, and layout metrics."""
from __future__ import annotations

from .defects import (
    audit_devices_above_vdd,
    audit_page,
    audit_svg_text_clipping,
    audit_svg_viewbox_clipping,
    audit_vdd_label_crossings,
)
from .micro_geometry_audit import MicroGeometryAuditReport, audit_micro_geometry, extract_svg_wire_segments
from .routing_aesthetics import (
    ParallelDoubleLine,
    RoutingAestheticsReport,
    ShortJogStub,
    audit_routing_aesthetics,
    detect_parallel_double_lines,
    detect_short_jog_stubs,
)
from .scene import ParsedSchematicScene, TextEntry, WirePathEntry, parse_schematic_svg_once
from .semantic_audit import (
    SemanticReadabilityReport,
    audit_bridge_chord_spans,
    audit_common_gate_bias_colinearity,
    audit_dc_flow_monotonicity,
    audit_input_signal_intrusion,
    audit_semantic_readability,
    audit_switch_driver_adjacency,
    find_passive_bridge_chains,
)

__all__ = [
    "MicroGeometryAuditReport", "ParsedSchematicScene",
    "ParallelDoubleLine", "RoutingAestheticsReport", "SemanticReadabilityReport",
    "ShortJogStub", "TextEntry", "WirePathEntry",
    "audit_bridge_chord_spans", "audit_common_gate_bias_colinearity", "audit_dc_flow_monotonicity",
    "audit_devices_above_vdd", "audit_input_signal_intrusion", "audit_micro_geometry",
    "audit_page", "audit_routing_aesthetics", "audit_semantic_readability",
    "audit_svg_text_clipping", "audit_svg_viewbox_clipping", "audit_switch_driver_adjacency",
    "audit_vdd_label_crossings", "detect_parallel_double_lines", "detect_short_jog_stubs",
    "extract_svg_wire_segments", "find_passive_bridge_chains",
    "parse_schematic_svg_once",
]
