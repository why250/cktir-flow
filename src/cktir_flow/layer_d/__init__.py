"""Layer D exports: 8-dimensional zero-defect metrics, hard-gate SVG audits, and 3-tier scorer."""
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
from .scorer import (
    AUDITED_METRICS,
    TieredScoreReport,
    apply_score_to_metrics,
    audit_page,
    compute_tiered_score,
    count_missing_visible_pins,
    evaluate_compiled_schematic,
)

__all__ = [
    "AUDITED_METRICS",
    "DefectVector",
    "HardGateViolations",
    "TieredScoreReport",
    "apply_score_to_metrics",
    "audit_devices_above_vdd",
    "audit_page",
    "audit_svg_viewbox_clipping",
    "audit_text_crossings",
    "audit_vdd_label_crossings",
    "compute_tiered_score",
    "count_missing_visible_pins",
    "evaluate_compiled_schematic",
    "extract_svg_device_bboxes",
    "extract_symbol_text_obstacles",
    "text_crossing_details",
]
