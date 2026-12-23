"""Layer B — P7: Three-tier collision-free annotation, DC OP overlay, SVG assembly, and Layer D full audit."""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import fields
from html import escape

from cktir.model import Module
from cktir.schematic import CompiledSchematic, LayoutMetrics

from ..config import FlowConfig
from ..layer_a.primitives import SymbolRender, compute_compactness_metrics, count_overlaps
from ..layer_a.theme import SchematicTheme, get_theme
from ..layer_c.ortho_router import count_wire_crossings, segment_hits_box
from ..layer_d import apply_score_to_metrics, evaluate_compiled_schematic
from .p4_parallel_fold import apply_compact_labels, expand_viewbox_for_texts, reflow_collided_device_labels
from .snapshot import PassSnapshot

_HAS_TIER1_STUB_METRIC = "tier1_distant_stubs" in {f.name for f in fields(LayoutMetrics)}
_HEADER_SCORE_RE = re.compile(
    r'(<text\b[^>]*class="schematic-header-meta"[^>]*>[^<]*?score:\s*)-?\d+(?:\.\d+)?(</text>)'
)


def _format_dc_op_value(key: str, val: float) -> str:
    """Format a DC operating point entry with concise engineering units."""
    kl = key.lower()
    is_curr = kl.startswith(("i(", "id(", "ib(", "ic(", "ie(", "i_"))
    unit = "A" if is_curr else "V"
    av = abs(val)
    if av == 0.0:
        return f"0{unit}"
    if av >= 1.0:
        return f"{val:.3g}{unit}"
    if av >= 1e-3:
        return f"{val * 1e3:.3g}m{unit}"
    if av >= 1e-6:
        return f"{val * 1e6:.3g}u{unit}"
    if av >= 1e-9:
        return f"{val * 1e9:.3g}n{unit}"
    return f"{val:.2e}{unit}"


def _boxes_overlap(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
    pad: float = 2.0,
) -> bool:
    return not (a[2] + pad <= b[0] or b[2] + pad <= a[0] or a[3] + pad <= b[1] or b[3] + pad <= a[1])


def _build_dc_op_annotations(
    module: Module,
    snap: PassSnapshot,
    dc_op: Mapping[str, float] | None,
    *,
    all_bboxes: list[tuple[float, float, float, float]],
    used_labels: list[tuple[float, float, float, float]],
    viewbox: tuple[float, float, float, float],
) -> tuple[list[str], list[tuple[float, float, float, float]], tuple[float, float, float, float]]:
    """Build three-tier collision-free DC OP overlays (Tier 1 inline -> Tier 2 offset -> Tier 3 callout table)."""
    if not dc_op:
        return [], [], viewbox

    vx, vy, vw, vh = viewbox
    placed_devs = dict(snap.placed_devs)
    placed_insts = dict(snap.placed_insts)

    net_anchors: dict[str, tuple[float, float]] = {}
    dev_anchors: dict[str, tuple[float, float]] = {}
    for ref in sorted(placed_devs):
        sym = placed_devs[ref]
        bx0, by0, bx1, by1 = sym.bbox
        dev_anchors[ref.lower()] = ((bx0 + bx1) / 2.0, (by0 + by1) / 2.0)
        dev = module.devices[ref]
        for pname, coord in sym.pins.items():
            net = dev.pins.get(pname, "")
            if net and net.lower() not in net_anchors:
                net_anchors[net.lower()] = coord
    for iname in sorted(placed_insts):
        sym = placed_insts[iname]
        inst = module.instances[iname]
        for pname, coord in sym.pins.items():
            net = inst.pin_bindings.get(pname, "")
            if net and net.lower() not in net_anchors:
                net_anchors[net.lower()] = coord

    obstacles = [*all_bboxes, *snap.aux_obstacles]
    placed_label_boxes = list(used_labels)
    wire_segs = list(snap.wire_segments)

    inline_svg: list[str] = []
    added_boxes: list[tuple[float, float, float, float]] = []
    callout_rows: list[tuple[str, str]] = []

    tier_offsets = (
        (10.0, -14.0),
        (10.0, 14.0),
        (-10.0, -24.0),
        (-10.0, 24.0),
        (28.0, -22.0),
        (28.0, 22.0),
        (-74.0, -14.0),
        (-74.0, 14.0),
        (0.0, -32.0),
    )

    for key in sorted(dc_op):
        val = dc_op[key]
        val_str = _format_dc_op_value(key, val)
        kl = key.strip().lower()
        clean_key = kl[2:-1] if (kl.startswith(("v(", "i(")) and kl.endswith(")")) else kl
        anchor = net_anchors.get(clean_key) or dev_anchors.get(clean_key)
        text = f"{key}: {val_str}"
        badge_w = max(56.0, len(text) * 5.6 + 12.0)
        badge_h = 16.0

        placed = False
        if anchor is not None and len(added_boxes) < 6:
            ax, ay = anchor
            for dx, dy in tier_offsets:
                x0 = ax + dx
                y0 = ay + dy
                cand = (x0, y0, x0 + badge_w, y0 + badge_h)
                if cand[0] < vx + 14.0 or cand[2] > vx + vw - 14.0 or cand[1] < vy + 74.0 or cand[3] > vy + vh - 14.0:
                    continue
                if any(_boxes_overlap(cand, ob, pad=3.0) for ob in obstacles):
                    continue
                if any(_boxes_overlap(cand, lb, pad=3.0) for lb in placed_label_boxes):
                    continue
                if any(segment_hits_box(s[0], s[1], s[2], s[3], cand, inset=0.0) for s in wire_segs):
                    continue
                inline_svg.append(
                    f'    <rect x="{x0:.1f}" y="{y0:.1f}" width="{badge_w:.1f}" height="{badge_h:.1f}" '
                    f'rx="4" fill="#fefce8" stroke="#ca8a04" stroke-width="0.9"/>'
                )
                inline_svg.append(
                    f'    <text x="{x0 + 6.0:.1f}" y="{y0 + 11.5:.1f}" font-size="9.5" '
                    f'font-weight="600" fill="#854d0e">{escape(text)}</text>'
                )
                placed_label_boxes.append(cand)
                added_boxes.append(cand)
                placed = True
                break

        if not placed:
            callout_rows.append((key, val_str))

    if callout_rows:
        max_chars = max(len(f"{k}  {v}") for k, v in callout_rows)
        box_w = max(168.0, max_chars * 6.0 + 24.0)
        row_h = 16.0
        box_h = 28.0 + len(callout_rows) * row_h + 8.0
        bx = vx + vw - 12.0
        by = vy + 80.0
        inline_svg.append(
            f'    <rect x="{bx:.1f}" y="{by:.1f}" width="{box_w:.1f}" height="{box_h:.1f}" '
            f'rx="6" fill="#fffbeb" stroke="#d97706" stroke-width="1.1"/>'
        )
        inline_svg.append(
            f'    <text x="{bx + 10.0:.1f}" y="{by + 18.0:.1f}" font-size="10.5" '
            f'font-weight="700" fill="#92400e">DC Operating Point</text>'
        )
        for idx, (k, v) in enumerate(callout_rows):
            ry = by + 34.0 + idx * row_h
            inline_svg.append(
                f'    <text x="{bx + 10.0:.1f}" y="{ry:.1f}" font-size="9.5" fill="#78350f">{escape(k)}</text>'
            )
            inline_svg.append(
                f'    <text x="{bx + box_w - 10.0:.1f}" y="{ry:.1f}" text-anchor="end" '
                f'font-size="9.5" font-weight="600" fill="#92400e">{escape(v)}</text>'
            )
        vw = max(vw, (bx + box_w + 24.0) - vx)
        vh = max(vh, (by + box_h + 24.0) - vy)

    svg_group = ['  <g class="dc-op-annotations">', *inline_svg, "  </g>"] if inline_svg else []
    return svg_group, added_boxes, (vx, vy, vw, vh)


def _build_svg(
    module: Module,
    snap: PassSnapshot,
    *,
    render_devs: Mapping[str, SymbolRender],
    placed_insts: Mapping[str, SymbolRender],
    mutual_svg: Sequence[str],
    dc_op_svg: Sequence[str],
    viewbox: tuple[float, float, float, float],
    theme: SchematicTheme,
    cfg: FlowConfig,
    motif_summary: str,
    subtitle: str,
    utilization: float,
    score_val: float = 100.0,
) -> str:
    """Assemble final SVG once and run compact-label, collision reflow, and viewBox expansion."""
    vx, vy, vw, vh = viewbox
    header_x = vx + 24.0
    header_y = vy + 34.0
    meta_txt = f"flow · motifs: {motif_summary} · util: {utilization:.0%} · score: {score_val:.1f}"
    title_w = (len(module.name) + len(module.kind) + 3) * 17.0 * 0.56
    meta_w = len(meta_txt) * 10.5 * 0.56
    eff_vw = vw if cfg.minimal_frame else max(vw, float(int(title_w + meta_w + 84.0)))
    svg_lines: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" data-theme="{escape(theme.name)}" '
        f'width="{int(eff_vw)}" height="{int(vh)}" '
        f'viewBox="{int(vx)} {int(vy)} {int(eff_vw)} {int(vh)}" '
        f'font-family="{escape(theme.font_family)}">',
    ]
    if theme.name != "classic":
        svg_lines.append(theme.to_svg_style_block())
    if cfg.minimal_frame:
        svg_lines.append(
            f'  <rect class="schematic-bg" x="{vx:.1f}" y="{vy:.1f}" width="{vw:.1f}" height="{vh:.1f}" '
            f'fill="{theme.canvas_bg}" stroke="none"/>'
        )
    else:
        svg_lines.extend(
            [
                f'  <rect class="schematic-bg" x="{vx + 0.5:.1f}" y="{vy + 0.5:.1f}" width="{eff_vw - 1:.1f}" height="{vh - 1:.1f}" '
                f'fill="{theme.canvas_bg}" stroke="{theme.canvas_border}" stroke-width="1" rx="10"/>',
                f'  <line class="schematic-header-divider" x1="{vx + 20:.1f}" y1="{vy + 68:.1f}" x2="{vx + eff_vw - 20:.1f}" y2="{vy + 68:.1f}" '
                f'stroke="{theme.header_divider}" stroke-width="1.2"/>',
                f'  <text class="schematic-header-title" x="{header_x:.1f}" y="{header_y:.1f}" font-size="17" font-weight="700" fill="{theme.header_title}">'
                f'{escape(module.name)} <tspan font-size="13" font-weight="500" fill="{theme.header_kind}">({escape(module.kind)})</tspan></text>',
                f'  <text class="schematic-header-subtitle" x="{header_x:.1f}" y="{vy + 54:.1f}" font-size="11.5" fill="{theme.header_subtitle}">{escape(subtitle)}</text>',
                f'  <text class="schematic-header-meta" x="{vx + eff_vw - 24:.1f}" y="{header_y:.1f}" text-anchor="end" font-size="10.5" fill="{theme.header_meta}">'
                f"flow · motifs: {escape(motif_summary)} · util: {utilization:.0%} · score: {score_val:.1f}</text>",
            ]
        )
    svg_lines.extend(
        [
            *snap.wires_svg,
            *snap.rail_flags_svg,
            *snap.port_badges_svg,
            *(sym.svg for sym in render_devs.values()),
            *(sym.svg for sym in placed_insts.values()),
            *mutual_svg,
            *dc_op_svg,
            "</svg>",
        ]
    )
    return expand_viewbox_for_texts(
        reflow_collided_device_labels(apply_compact_labels("\n".join(svg_lines) + "\n", label_style=cfg.label_style))
    )


def _patch_header_score(svg: str, score_val: float) -> str:
    """Update the rendered header score text in place without rebuilding or reflowing the SVG."""
    return _HEADER_SCORE_RE.sub(rf"\g<1>{score_val:.1f}\2", svg, count=1)


def run_p7_annotate(
    module: Module,
    snap: PassSnapshot,
    *,
    dc_op: Mapping[str, float] | None = None,
    config: FlowConfig | None = None,
) -> tuple[PassSnapshot, CompiledSchematic]:
    """Execute P7: assemble final SVG once with 3-tier DC OP overlay, full-extrema viewBox, and Layer D audit."""
    cfg = config or FlowConfig()
    from ..layer_a.primitives import _device_subtitle_simple
    from ..layer_a.symbols_rf import draw_mutual_coupling_arc, resolve_coupled_mutual_refs

    placed_devs = dict(snap.placed_devs)
    placed_insts = dict(snap.placed_insts)
    coupled_mutuals = resolve_coupled_mutual_refs(module, placed_devs)
    mutual_svg: list[str] = []
    mutual_boxes: list[tuple[float, float, float, float]] = []
    for m_ref, (l1_ref, l2_ref) in coupled_mutuals.items():
        m_dev = module.devices[m_ref]
        arc_svg, arc_box = draw_mutual_coupling_arc(
            placed_devs[l1_ref],
            placed_devs[l2_ref],
            ref=m_ref,
            title=f"{m_dev.ref} ({m_dev.kind}.{m_dev.variant})",
            subtitle=_device_subtitle_simple(m_dev),
        )
        mutual_svg.append(arc_svg)
        mutual_boxes.append(arc_box)
    render_devs = {r: s for r, s in placed_devs.items() if r not in coupled_mutuals}
    all_bboxes = [s.bbox for s in render_devs.values()] + [s.bbox for s in placed_insts.values()]

    pin_coords: dict[tuple[str, str], tuple[float, float]] = {}
    for ref, sym in placed_devs.items():
        for pname, coord in sym.pins.items():
            pin_coords[(ref, pname)] = coord
    for iname, sym in placed_insts.items():
        for pname, coord in sym.pins.items():
            pin_coords[(f"inst:{iname}", pname)] = coord

    dc_op_svg, dc_op_boxes, final_vb = _build_dc_op_annotations(
        module,
        snap,
        dc_op,
        all_bboxes=all_bboxes,
        used_labels=list(snap.used_labels),
        viewbox=snap.viewbox,
    )

    overlaps = count_overlaps(all_bboxes)
    crossings = count_wire_crossings(
        list(snap.wire_segments),
        all_bboxes,
        aux_obstacles=list(snap.aux_obstacles),
    )
    label_collisions = count_overlaps([*snap.used_labels, *dc_op_boxes])
    utilization, aspect_ratio = compute_compactness_metrics(all_bboxes)

    vx, vy, vw, vh = final_vb
    theme = get_theme(cfg.theme)
    if cfg.minimal_frame:
        ys_top: list[float] = [b[1] for b in all_bboxes]
        ys_top.extend(ob[1] for ob in snap.aux_obstacles)
        ys_top.extend(b[1] for b in dc_op_boxes)
        for seg in snap.wire_segments:
            ys_top.extend((seg[1], seg[3]))
        if ys_top:
            tight_vy = max(vy, min(ys_top) - 28.0)
            if tight_vy > vy:
                vh = max(120.0, vh - (tight_vy - vy))
                vy = tight_vy
                final_vb = (vx, vy, vw, vh)

    motif_summary = ", ".join(sorted({m.kind for m in snap.motifs})) or (
        "folded_array" if snap.folded_arrays else "general"
    )
    subtitle = module.desc or f"CktIR Flow Schematic ({motif_summary})"

    tier1_kwargs = (
        {
            "tier1_distant_stubs": (
                sum(1 for n in snap.stubbed_nets if n in snap.tier1_signal_nets)
                if snap.tier1_signal_nets
                else len(snap.stubbed_nets)
            )
        }
        if _HAS_TIER1_STUB_METRIC
        else {}
    )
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
        **tier1_kwargs,
    )
    assembled_svg = _build_svg(
        module,
        snap,
        render_devs=render_devs,
        placed_insts=placed_insts,
        mutual_svg=mutual_svg,
        dc_op_svg=dc_op_svg,
        viewbox=final_vb,
        theme=theme,
        cfg=cfg,
        motif_summary=motif_summary,
        subtitle=subtitle,
        utilization=utilization,
        score_val=100.0,
    )
    compiled = CompiledSchematic(
        svg=assembled_svg,
        motifs=list(snap.motifs),
        metrics=prelim_metrics,
        boxes=list(snap.cktir_boxes),
        pin_coords=pin_coords,
        solver_used=snap.placement_strategy or "flow",
        fallback_reason=snap.fallback_reason,
    )
    report = evaluate_compiled_schematic(
        compiled,
        module,
        device_bboxes=[s.bbox for s in render_devs.values()],
        config=cfg,
        snapshot=snap,
    )
    compiled.metrics = apply_score_to_metrics(compiled.metrics, report)
    if not cfg.minimal_frame:
        compiled.svg = _patch_header_score(compiled.svg, compiled.metrics.layout_score)

    final_snap = snap.evolve("P7", viewbox=final_vb, svg=compiled.svg, score_report=report)
    return final_snap, compiled
