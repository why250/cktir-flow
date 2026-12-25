"""Layer D exports: 8-dimensional zero-defect metrics, hard-gate SVG audits, 3-tier scorer, and golden calibration."""
from __future__ import annotations

from .defects import (
    DefectVector,
    HardGateViolations,
    audit_devices_above_vdd,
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
from .scorer import (
    AUDITED_METRICS,
    TieredScoreReport,
    apply_score_to_metrics,
    audit_page,
    compute_tiered_score,
    count_missing_visible_pins,
    evaluate_compiled_schematic,
)
from .scorer_penalties import count_net_tail_bends
from .semantic_audit import (
    SemanticReadabilityReport,
    audit_bridge_chord_spans,
    audit_common_gate_bias_colinearity,
    audit_dc_flow_monotonicity,
    audit_input_signal_intrusion,
    audit_mirror_gate_orientation,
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
    "AUDITED_METRICS", "CalibrationReport", "CorpusPriors", "DEFAULT_CALIBRATION_WEIGHTS", "DefectVector",
    "HardGateViolations", "LayoutFeatureVector", "MicroGeometryAuditReport", "ParsedSchematicScene",
    "SemanticReadabilityReport", "PairwiseAuditEntry", "TextEntry", "TieredScoreReport", "WirePathEntry",
    "apply_score_to_metrics", "audit_devices_above_vdd", "audit_bridge_chord_spans",
    "audit_common_gate_bias_colinearity", "audit_dc_flow_monotonicity", "audit_input_signal_intrusion",
    "ParallelDoubleLine", "RoutingAestheticsReport", "ShortJogStub", "audit_micro_geometry",
    "audit_routing_aesthetics", "detect_parallel_double_lines", "detect_short_jog_stubs",
    "audit_mirror_gate_orientation", "audit_page", "audit_semantic_readability", "audit_switch_driver_adjacency",
    "find_passive_bridge_chains", "audit_svg_text_clipping", "audit_svg_text_overlaps",
    "audit_svg_viewbox_clipping", "audit_terminal_departures", "audit_text_crossings", "audit_vdd_label_crossings",
    "audit_wire_wire_crossings", "compute_tiered_score", "count_missing_visible_pins", "count_net_tail_bends",
    "estimate_text_bbox", "evaluate_calibration_pairs", "evaluate_compiled_schematic", "extract_corpus_priors",
    "extract_layout_features", "extract_svg_wire_segments", "extract_svg_device_bboxes", "extract_svg_text_boxes",
    "extract_symbol_text_obstacles", "fit_bradley_terry_weights", "parse_schematic_svg_once",
    "render_visual_diff_png", "score_feature_vector", "text_crossing_details", "text_fragment_extents",
    "write_calibration_reports",
]
