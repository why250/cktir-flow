"""Layer D exports: 8-dimensional zero-defect metrics, hard-gate SVG audits, and 3-tier scorer."""
from __future__ import annotations

from .defects import (
    DefectVector,
    HardGateViolations,
    audit_devices_above_vdd,
    audit_svg_viewbox_clipping,
    audit_vdd_label_crossings,
)
from .scorer import (
    TieredScoreReport,
    apply_score_to_metrics,
    compute_tiered_score,
    evaluate_compiled_schematic,
)

__all__ = [
    "DefectVector",
    "HardGateViolations",
    "TieredScoreReport",
    "apply_score_to_metrics",
    "audit_devices_above_vdd",
    "audit_svg_viewbox_clipping",
    "audit_vdd_label_crossings",
    "compute_tiered_score",
    "evaluate_compiled_schematic",
]
