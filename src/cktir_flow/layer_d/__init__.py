"""Layer D exports: pure-SVG zero-defect audits, scene parser, and golden calibration."""
from __future__ import annotations

from .defects import (
    DefectVector,
    HardGateViolations,
    audit_devices_above_vdd,
    audit_page,
    audit_svg_viewbox_clipping,
    audit_text_crossings,
    audit_vdd_label_crossings,
    extract_svg_device_bboxes,
    extract_symbol_text_obstacles,
    text_crossing_details,
)
from .golden_calibration import (
    DEFAULT_CALIBRATION_WEIGHTS,
    CalibrationReport,
    CorpusPriors,
    PairwiseAuditEntry,
    evaluate_calibration_pairs,
    extract_corpus_priors,
    fit_bradley_terry_weights,
    render_visual_diff_png,
    score_feature_vector,
    write_calibration_reports,
)
from .golden_metrics import LayoutFeatureVector, extract_layout_features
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
from .visual_audit import (
    audit_svg_text_clipping,
    audit_svg_text_overlaps,
    audit_terminal_departures,
    audit_wire_wire_crossings,
    estimate_text_bbox,
    extract_svg_text_boxes,
    text_fragment_extents,
)

__all__ = [
    "CalibrationReport", "CorpusPriors", "DEFAULT_CALIBRATION_WEIGHTS", "DefectVector",
    "HardGateViolations", "LayoutFeatureVector", "MicroGeometryAuditReport", "ParsedSchematicScene",
    "ParallelDoubleLine", "PairwiseAuditEntry", "RoutingAestheticsReport", "SemanticReadabilityReport",
    "ShortJogStub", "TextEntry", "WirePathEntry",
    "audit_bridge_chord_spans", "audit_common_gate_bias_colinearity", "audit_dc_flow_monotonicity",
    "audit_devices_above_vdd", "audit_page", "audit_input_signal_intrusion", "audit_micro_geometry",
    "audit_routing_aesthetics", "audit_semantic_readability", "audit_svg_text_clipping",
    "audit_svg_text_overlaps", "audit_svg_viewbox_clipping", "audit_switch_driver_adjacency",
    "audit_terminal_departures", "audit_text_crossings", "audit_vdd_label_crossings",
    "audit_wire_wire_crossings", "detect_parallel_double_lines", "detect_short_jog_stubs",
    "estimate_text_bbox", "evaluate_calibration_pairs", "extract_corpus_priors",
    "extract_layout_features", "extract_svg_device_bboxes", "extract_svg_text_boxes",
    "extract_svg_wire_segments", "extract_symbol_text_obstacles", "find_passive_bridge_chains",
    "fit_bradley_terry_weights", "parse_schematic_svg_once", "render_visual_diff_png",
    "score_feature_vector", "text_crossing_details", "text_fragment_extents",
    "write_calibration_reports",
]
