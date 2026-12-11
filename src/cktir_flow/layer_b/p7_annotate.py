"""Layer B — P7: Three-tier collision-free annotation, SVG assembly, and Layer D full audit."""
from __future__ import annotations

from html import escape

from cktir.model import Module
from cktir.schematic._metrics import (
    CompiledSchematic,
    LayoutMetrics,
    _compute_compactness_metrics,
    _count_overlaps,
)
from cktir.schematic._routing import _count_wire_crossings

from ..config import FlowConfig
from ..layer_d import apply_score_to_metrics, evaluate_compiled_schematic
from .snapshot import PassSnapshot


def run_p7_annotate(
    module: Module,
    snap: PassSnapshot,
    *,
    config: FlowConfig | None = None,
) -> tuple[PassSnapshot, CompiledSchematic]:
    """Execute P7: assemble final SVG with full-extrema viewBox, compute metrics, and run zero-trust audit."""
    cfg = config or FlowConfig()
    placed_devs = dict(snap.placed_devs)
    placed_insts = dict(snap.placed_insts)
    all_bboxes = [s.bbox for s in placed_devs.values()] + [s.bbox for s in placed_insts.values()]

    pin_coords: dict[tuple[str, str], tuple[float, float]] = {}
    for ref, sym in placed_devs.items():
        for pname, coord in sym.pins.items():
            pin_coords[(ref, pname)] = coord
    for iname, sym in placed_insts.items():
        for pname, coord in sym.pins.items():
            pin_coords[(f"inst:{iname}", pname)] = coord

    overlaps = _count_overlaps(all_bboxes)
    crossings = _count_wire_crossings(
        list(snap.wire_segments),
        all_bboxes,
        aux_obstacles=list(snap.aux_obstacles),
    )
    label_collisions = _count_overlaps(list(snap.used_labels))
    utilization, aspect_ratio = _compute_compactness_metrics(all_bboxes)

    vx, vy, vw, vh = snap.viewbox
    motif_summary = ", ".join(sorted({m.kind for m in snap.motifs})) or (
        "folded_array" if snap.folded_arrays else "general"
    )
    subtitle = module.desc or f"CktIR Flow Schematic ({motif_summary})"

    def _build_svg(score_val: float) -> str:
        header_x = vx + 24.0
        header_y = vy + 34.0
        svg_lines: list[str] = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{int(vw)}" height="{int(vh)}" '
            f'viewBox="{int(vx)} {int(vy)} {int(vw)} {int(vh)}" '
            f'font-family="Inter, -apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif">',
            f'  <rect x="{vx + 0.5:.1f}" y="{vy + 0.5:.1f}" width="{vw - 1:.1f}" height="{vh - 1:.1f}" '
            f'fill="#ffffff" stroke="#e2e8f0" stroke-width="1" rx="10"/>',
            f'  <line x1="{vx + 20:.1f}" y1="{vy + 68:.1f}" x2="{vx + vw - 20:.1f}" y2="{vy + 68:.1f}" '
            f'stroke="#f1f5f9" stroke-width="1.2"/>',
            f'  <text x="{header_x:.1f}" y="{header_y:.1f}" font-size="17" font-weight="700" fill="#0f172a">'
            f'{escape(module.name)} <tspan font-size="13" font-weight="500" fill="#64748b">({escape(module.kind)})</tspan></text>',
            f'  <text x="{header_x:.1f}" y="{vy + 54:.1f}" font-size="11.5" fill="#475569">{escape(subtitle)}</text>',
            f'  <text x="{vx + vw - 24:.1f}" y="{header_y:.1f}" text-anchor="end" font-size="10.5" fill="#64748b">'
            f"flow · motifs: {escape(motif_summary)} · util: {utilization:.0%} · score: {score_val:.1f}</text>",
            *snap.wires_svg,
            *snap.rail_flags_svg,
            *snap.port_badges_svg,
            *(sym.svg for sym in placed_devs.values()),
            *(sym.svg for sym in placed_insts.values()),
            "</svg>",
        ]
        return "\n".join(svg_lines) + "\n"

    prelim_metrics = LayoutMetrics(
        device_count=len(placed_devs),
        instance_count=len(placed_insts),
        motif_count=len(snap.motifs),
        device_overlaps=overlaps,
        total_wire_length=snap.total_wire_length,
        wire_bends=snap.wire_bends,
        layout_score=100.0,
        area_utilization=utilization,
        aspect_ratio=aspect_ratio,
        distant_net_stubs=len(snap.stubbed_nets),
        wire_device_crossings=crossings,
        label_collisions=label_collisions,
    )
    compiled = CompiledSchematic(
        svg=_build_svg(100.0),
        motifs=list(snap.motifs),
        metrics=prelim_metrics,
        boxes=list(snap.cktir_boxes),
        pin_coords=pin_coords,
    )
    report = evaluate_compiled_schematic(
        compiled,
        module,
        device_bboxes=[s.bbox for s in placed_devs.values()],
        config=cfg,
    )
    compiled.metrics = apply_score_to_metrics(compiled.metrics, report)
    compiled.svg = _build_svg(compiled.metrics.layout_score)

    final_snap = snap.evolve("P7", svg=compiled.svg)
    return final_snap, compiled
