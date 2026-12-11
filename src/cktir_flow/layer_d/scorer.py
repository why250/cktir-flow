"""Layer D: Three-tier asymmetric gating scorer and cktir.LayoutMetrics bridge."""
from __future__ import annotations

from dataclasses import dataclass, replace

from cktir.model import Module
from cktir.schematic import CompiledSchematic, LayoutMetrics, audit_svg_connectivity

from ..config import FlowConfig
from .defects import (
    DefectVector,
    HardGateViolations,
    audit_devices_above_vdd,
    audit_svg_viewbox_clipping,
    audit_vdd_label_crossings,
)


@dataclass(frozen=True)
class TieredScoreReport:
    """Complete Layer D quality evaluation with 3-tier asymmetric gating."""

    hard_gates: HardGateViolations
    defects: DefectVector
    aspect_ratio: float
    area_utilization: float
    tier: int  # 0 = hard-gate fail (0.0), 1 = aspect/scale plateau, 2 = continuous aesthetic optimization
    score: float


def compute_tiered_score(
    hard_gates: HardGateViolations,
    defects: DefectVector,
    *,
    aspect_ratio: float = 1.0,
    area_utilization: float = 0.4,
    config: FlowConfig | None = None,
) -> TieredScoreReport:
    """Evaluate 3-tier asymmetric gated score in [0.0, 100.0].

    - Tier 0 (Hard Gate): Any critical geometric/connectivity violation forces score == 0.0.
    - Tier 1 (Aspect/Scale Plateau): Aspect ratio exceeding ``aspect_ratio_hard_max`` caps
      the score at a plateau (max 60.0) with progressive penalty so flat single-row strips
      cannot masquerade as publication layouts.
    - Tier 2 (Continuous Aesthetic): ``100.0 - sum(defects)`` clamped to ``[0.0, 100.0]``,
      with zero defects yielding exactly ``100.0``.
    """
    cfg = config or FlowConfig()
    if not hard_gates.passed:
        return TieredScoreReport(
            hard_gates=hard_gates,
            defects=defects,
            aspect_ratio=aspect_ratio,
            area_utilization=area_utilization,
            tier=0,
            score=0.0,
        )

    raw_defect_penalty = defects.total_weighted()
    continuous_score = max(0.0, min(100.0, 100.0 - raw_defect_penalty))

    if aspect_ratio > cfg.aspect_ratio_hard_max:
        excess = aspect_ratio - cfg.aspect_ratio_hard_max
        plateau_cap = max(0.0, 60.0 - excess * 4.0)
        final_score = round(min(continuous_score, plateau_cap), 1)
        return TieredScoreReport(
            hard_gates=hard_gates,
            defects=defects,
            aspect_ratio=aspect_ratio,
            area_utilization=area_utilization,
            tier=1,
            score=final_score,
        )

    return TieredScoreReport(
        hard_gates=hard_gates,
        defects=defects,
        aspect_ratio=aspect_ratio,
        area_utilization=area_utilization,
        tier=2,
        score=round(continuous_score, 1),
    )


def evaluate_compiled_schematic(
    compiled: CompiledSchematic,
    module: Module,
    *,
    device_bboxes: list[tuple[float, float, float, float]] | None = None,
    config: FlowConfig | None = None,
) -> TieredScoreReport:
    """Run full Layer D zero-trust audit and 8-dimensional defect scoring over a CompiledSchematic."""
    cfg = config or FlowConfig()
    audit = audit_svg_connectivity(compiled, module)
    clipping = audit_svg_viewbox_clipping(compiled.svg)
    vdd_cross = audit_vdd_label_crossings(compiled.svg)
    above_vdd = audit_devices_above_vdd(compiled.svg, device_bboxes or [])

    m = compiled.metrics
    hard_gates = HardGateViolations(
        connectivity_opens=len(audit.opens),
        connectivity_shorts=len(audit.shorts),
        floating_ports=len(audit.floating_ports),
        device_overlaps=m.device_overlaps,
        wire_device_crossings=m.wire_device_crossings,
        label_collisions=m.label_collisions,
        vdd_label_crossings=vdd_cross,
        inverted_above_vdd=above_vdd,
        viewbox_clipping=clipping,
    )

    total_items = max(1, m.device_count + m.instance_count)
    wire_defect = (
        (m.wire_bends / total_items) * 2.0
        + (m.total_wire_length / total_items) * 0.006
        + m.distant_net_stubs * 3.5
    )
    space_defect = max(0.0, (m.aspect_ratio - cfg.aspect_ratio_ideal_max) * 4.0)
    if m.area_utilization < 0.20:
        space_defect += (0.20 - m.area_utilization) * 20.0
    elif m.area_utilization > 0.65:
        space_defect += (m.area_utilization - 0.65) * 20.0

    defects = DefectVector(
        wire=round(max(0.0, wire_defect), 3),
        align=0.0,
        flow=0.0,
        power=0.0,
        struct=0.0,
        space=round(max(0.0, space_defect), 3),
        text=0.0,
        conv=0.0,
    )
    return compute_tiered_score(
        hard_gates,
        defects,
        aspect_ratio=m.aspect_ratio,
        area_utilization=m.area_utilization,
        config=cfg,
    )


def apply_score_to_metrics(metrics: LayoutMetrics, report: TieredScoreReport) -> LayoutMetrics:
    """Project a Layer D TieredScoreReport back onto cktir.schematic.LayoutMetrics."""
    hg = report.hard_gates
    return replace(
        metrics,
        layout_score=report.score,
        connectivity_opens=hg.connectivity_opens,
        connectivity_shorts=hg.connectivity_shorts,
        floating_ports=hg.floating_ports,
        label_collisions=hg.label_collisions + hg.vdd_label_crossings,
    )
