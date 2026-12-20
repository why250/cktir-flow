"""Layer D: Aesthetic, tail-bend, text-crossing, and semantic penalty helpers for tiered scoring."""
from __future__ import annotations

from typing import TYPE_CHECKING

from cktir.model import Module
from cktir.schematic import CompiledSchematic

from .defects import audit_text_crossings
from .micro_geometry_audit import extract_svg_wire_segments
from .routing_aesthetics import audit_routing_aesthetics
from .scene import ParsedSchematicScene, parse_schematic_svg_once
from .semantic_audit import audit_semantic_readability

if TYPE_CHECKING:
    from ..layer_b.snapshot import PassSnapshot


def count_net_tail_bends(
    svg: str,
    *,
    bend_threshold: int = 4,
    scene: ParsedSchematicScene | None = None,
) -> tuple[int, int]:
    """Count excess wire bends above ``bend_threshold`` per net to catch localized spaghetti nets."""
    sc = scene or parse_schematic_svg_once(svg)
    net_bends: dict[str, int] = {}
    for wp in sc.wire_paths:
        if not wp.in_wires_group:
            continue
        segs = wp.segments
        bends = 0
        for i in range(len(segs) - 1):
            a, b = segs[i], segs[i + 1]
            if abs(a[2] - b[0]) <= 0.5 and abs(a[3] - b[1]) <= 0.5:
                ah = abs(a[1] - a[3]) < 0.5
                bh = abs(b[1] - b[3]) < 0.5
                if ah != bh:
                    bends += 1
        net_bends[wp.net] = net_bends.get(wp.net, 0) + bends
    if not net_bends:
        return 0, 0
    excess = sum(max(0, b - bend_threshold) for b in net_bends.values())
    return excess, max(net_bends.values())


def compute_aesthetic_wire_penalties(
    svg: str,
    *,
    routed_nets: int,
    terminal_departures: int,
    bend_threshold: int = 4,
    scene: ParsedSchematicScene | None = None,
) -> tuple[float, dict[str, float]]:
    """Compute wire penalty add-ons from terminal departures, routing aesthetics, and tail bends."""
    sc = scene or parse_schematic_svg_once(svg)
    aes = audit_routing_aesthetics(svg, scene=sc)
    tail_excess, max_net_bends = count_net_tail_bends(svg, bend_threshold=bend_threshold, scene=sc)

    n_jogs = len(aes.short_jog_stubs)
    n_doubles = len(aes.parallel_double_lines)
    n_mutual = len(aes.floating_mutual_boxes)

    penalty = (
        min(15.0, (max(0, terminal_departures) / max(1, routed_nets)) * 4.5)
        + min(12.0, n_jogs * 0.7)
        + min(14.0, n_doubles * 0.6)
        + n_mutual * 4.0
        + min(12.0, tail_excess * 0.45)
    )
    diag = {
        "short_jog_stubs": float(n_jogs),
        "parallel_double_lines": float(n_doubles),
        "floating_mutual_boxes": float(n_mutual),
        "tail_bend_excess": float(tail_excess),
        "max_net_bends": float(max_net_bends),
    }
    return penalty, diag


def compute_text_crossing_penalty(
    svg: str,
    *,
    scene: ParsedSchematicScene | None = None,
) -> tuple[float, dict[str, float]]:
    """Compute text readability penalty for signal wires slicing through text boxes."""
    counts = audit_text_crossings(svg, scene=scene)
    total = sum(counts.values())
    penalty = min(20.0, total * 2.2)
    return penalty, {"text_crossings": float(total)}


def compute_semantic_and_micro_penalties(
    compiled: CompiledSchematic,
    module: Module,
    snapshot: PassSnapshot | None,
    *,
    scene: ParsedSchematicScene | None = None,
    out_align_pairs: set[frozenset[str]] | None = None,
    out_power_pairs: set[frozenset[str]] | None = None,
) -> tuple[float, float, float, float, dict[str, float]]:
    """Compute semantic readability and micro-geometry penalties for align, flow, power, struct."""
    if snapshot is None or not snapshot.placed_devs:
        return (
            0.0,
            0.0,
            0.0,
            0.0,
            {
                "semantic_dc_inversions": 0.0,
                "semantic_input_intrusions": 0.0,
                "semantic_aesthetic_warnings": 0.0,
                "micro_geometry_defects": 0.0,
            },
        )

    placed_devs = dict(snapshot.placed_devs)
    placed_insts = dict(snapshot.placed_insts)
    sym_pairs = [(sp.left_ref, sp.right_ref) for sp in snapshot.symmetry_pairs]
    wire_segs = extract_svg_wire_segments(compiled.svg, scene=scene)
    port_anchors = {
        k[1]: v
        for k, v in (compiled.pin_coords or {}).items()
        if isinstance(k, tuple) and len(k) == 2 and k[0] == "__port__"
    }
    sem = audit_semantic_readability(
        module,
        placed_devs,
        snapshot.power_rails,
        snapshot.ground_rails,
        placed_insts=placed_insts,
        sym_pairs=sym_pairs,
        wire_segments=wire_segs,
        port_anchors=port_anchors,
    )
    micro = sem.micro_geometry
    if out_align_pairs is not None and micro is not None:
        for pair in micro.misaligned_vertical_stacks:
            out_align_pairs.add(frozenset(pair))
    if out_power_pairs is not None:
        for pair in sem.dc_inversions:
            out_power_pairs.add(frozenset(pair))

    fb_cuts = snapshot.feedback_cuts
    active_intrusions = [
        ref
        for ref in sem.input_intrusions
        if not (
            fb_cuts
            and ref in module.devices
            and any(net in fb_cuts for net in module.devices[ref].pins.values())
        )
    ]

    align_extra = min(10.0, len(micro.misaligned_vertical_stacks) * 1.2) if micro is not None else 0.0
    flow_extra = min(14.0, len(active_intrusions) * 1.8) + (
        min(8.0, len(micro.port_immediate_bends) * 1.5) if micro is not None else 0.0
    )
    power_extra = min(16.0, len(sem.dc_inversions) * 3.0)
    struct_extra = (
        min(10.0, len(sem.outward_mirror_gates) * 2.5)
        + min(8.0, len(sem.bridge_span_violations) * 2.0)
        + min(8.0, len(sem.bias_colinearity_violations) * 2.0)
        + min(6.0, len(sem.switch_driver_violations) * 2.0)
        + (min(8.0, len(micro.unbridged_mirror_gates) * 2.0) if micro is not None else 0.0)
        + (min(6.0, len(micro.off_span_shunt_passives) * 1.5) if micro is not None else 0.0)
    )
    diag = {
        "semantic_dc_inversions": float(len(sem.dc_inversions)),
        "semantic_input_intrusions": float(len(active_intrusions)),
        "semantic_aesthetic_warnings": float(sem.aesthetic_warning_count),
        "micro_geometry_defects": float(micro.total_defects if micro is not None else 0),
    }
    return align_extra, flow_extra, power_extra, struct_extra, diag


__all__ = [
    "compute_aesthetic_wire_penalties",
    "compute_semantic_and_micro_penalties",
    "compute_text_crossing_penalty",
    "count_net_tail_bends",
]
