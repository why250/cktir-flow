"""Layer D: Three-tier asymmetric gating scorer and cktir.LayoutMetrics bridge."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from cktir.model import Module
from cktir.schematic import CompiledSchematic, LayoutMetrics, audit_svg_connectivity

from ..config import FlowConfig
from .defects import (
    DefectVector,
    HardGateViolations,
    _parse_path_segments,
    _tag,
    audit_devices_above_vdd,
    audit_svg_viewbox_clipping,
    audit_vdd_label_crossings,
    extract_svg_device_bboxes,
)
from .scorer_penalties import (
    compute_aesthetic_wire_penalties,
    compute_semantic_and_micro_penalties,
    compute_text_crossing_penalty,
)
from .visual_audit import audit_terminal_departures, audit_wire_wire_crossings

if TYPE_CHECKING:
    from ..layer_b.snapshot import PassSnapshot

_DRIVER_PINS = frozenset({"D", "OUT", "OUTP", "OUTN", "Q", "QB", "Y", "C", "E", "VOUT"})
_RECEIVER_PINS = frozenset({"G", "IN", "INP", "INN", "B", "CLK", "D_IN", "VIN", "VIP", "VINN"})

# Standard schematic symbols omit implicit bulk/substrate terminals (MOSFET B, PDK passive/BJT SUB).
_IMPLICIT_BULK_PINS: dict[str, frozenset[str]] = {
    "nmos": frozenset({"B", "SUB"}),
    "pmos": frozenset({"B", "SUB"}),
    "npn": frozenset({"SUB", "S"}),
    "pnp": frozenset({"SUB", "S"}),
    "res": frozenset({"SUB", "B"}),
    "cap": frozenset({"SUB", "B"}),
    "ind": frozenset({"SUB", "B"}),
}

AUDITED_METRICS: tuple[str, ...] = (
    "connectivity_opens",
    "connectivity_shorts",
    "floating_ports",
    "device_overlaps",
    "wire_device_crossings",
    "label_collisions",
    "vdd_label_crossings",
    "inverted_above_vdd",
    "viewbox_clipping",
    "missing_visible_pins",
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
    diagnostics: tuple[tuple[str, float], ...] = ()


def compute_tiered_score(
    hard_gates: HardGateViolations,
    defects: DefectVector,
    *,
    aspect_ratio: float = 1.0,
    area_utilization: float = 0.4,
    config: FlowConfig | None = None,
    diagnostics: tuple[tuple[str, float], ...] = (),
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
            diagnostics=diagnostics,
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
            diagnostics=diagnostics,
        )

    return TieredScoreReport(
        hard_gates=hard_gates,
        defects=defects,
        aspect_ratio=aspect_ratio,
        area_utilization=area_utilization,
        tier=2,
        score=round(continuous_score, 1),
        diagnostics=diagnostics,
    )


def _bbox_center(bbox: tuple[float, float, float, float]) -> tuple[float, float]:
    return ((bbox[0] + bbox[2]) * 0.5, (bbox[1] + bbox[3]) * 0.5)


def _extract_svg_wire_segments(svg: str) -> list[tuple[float, float, float, float]]:
    root = ET.fromstring(svg)
    segs: list[tuple[float, float, float, float]] = []
    for elem in root.iter():
        if _tag(elem) == "g" and elem.attrib.get("class") == "wires":
            for child in elem:
                if _tag(child) == "path":
                    segs.extend(_parse_path_segments(child.attrib.get("d", "")))
    return segs


def _extract_svg_text_boxes(svg: str) -> list[tuple[float, float, float, float]]:
    root = ET.fromstring(svg)
    boxes: list[tuple[float, float, float, float]] = []
    for elem in root.iter():
        if _tag(elem) == "text":
            txt = (elem.text or "").strip()
            if not txt:
                continue
            tx = float(elem.attrib.get("x", "0"))
            ty = float(elem.attrib.get("y", "0"))
            fs = float(elem.attrib.get("font-size", "10"))
            w = max(12.0, len(txt) * fs * 0.55)
            anchor = elem.attrib.get("text-anchor", "start")
            if anchor == "middle":
                x1, x2 = tx - w * 0.5, tx + w * 0.5
            elif anchor == "end":
                x1, x2 = tx - w, tx
            else:
                x1, x2 = tx, tx + w
            boxes.append((x1, ty - fs, x2, ty + 2.0))
    return boxes


def _boxes_touch_or_overlap(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
    *,
    margin: float = 0.0,
) -> bool:
    return (
        a[0] - margin < b[2]
        and a[2] + margin > b[0]
        and a[1] - margin < b[3]
        and a[3] + margin > b[1]
    )


def _compute_geometry_defects(
    compiled: CompiledSchematic,
    module: Module,
    snapshot: PassSnapshot | None,
) -> tuple[float, float, float, float, float, float, dict[str, float]]:
    """Compute align, flow, power, struct, text, and conv defects + raw diagnostics."""
    diag: dict[str, float] = {}

    placed_devs = dict(snapshot.placed_devs) if snapshot is not None else {}
    placed_insts = dict(snapshot.placed_insts) if snapshot is not None else {}
    power_rails = snapshot.power_rails if snapshot is not None else frozenset()
    ground_rails = snapshot.ground_rails if snapshot is not None else frozenset()
    rail_nets = power_rails | ground_rails
    feedback_cuts = snapshot.feedback_cuts if snapshot is not None else frozenset()

    folded_refs: set[str] = set()
    folded_nets: set[str] = set()
    if snapshot is not None:
        for grp in snapshot.folded_arrays:
            for bank in grp.banks:
                folded_refs.update(bank.member_refs)
                folded_nets.add(bank.common_net)

    sym_pair_set: set[frozenset[str]] = set()
    if snapshot is not None:
        for sp in snapshot.symmetry_pairs:
            sym_pair_set.add(frozenset((sp.left_ref, sp.right_ref)))

    # Net -> list of (ref, pin_name, kind, is_instance)
    net_members: dict[str, list[tuple[str, str, str, bool]]] = {}
    for ref, dev in module.devices.items():
        for pin_name, net in dev.pins.items():
            if net:
                net_members.setdefault(net, []).append((ref, pin_name.upper(), dev.kind.lower(), False))
    for ref, inst in module.instances.items():
        for pin_name, net in inst.pin_bindings.items():
            if net:
                net_members.setdefault(net, []).append((ref, pin_name.upper(), "instance", True))

    # 1. align: X-center alignment across vertically stacked non-folded devices sharing a signal net
    stacked_pairs = 0
    stacked_misaligned = 0.0
    seen_stack_pairs: set[tuple[str, str]] = set()
    for net, members in net_members.items():
        if net in rail_nets:
            continue
        dev_refs = sorted({r for r, _, _, is_inst in members if not is_inst and r in placed_devs and r not in folded_refs})
        for i in range(len(dev_refs)):
            for j in range(i + 1, len(dev_refs)):
                r1, r2 = dev_refs[i], dev_refs[j]
                key = (r1, r2)
                if key in seen_stack_pairs or frozenset(key) in sym_pair_set:
                    continue
                seen_stack_pairs.add(key)
                c1 = _bbox_center(placed_devs[r1].bbox)
                c2 = _bbox_center(placed_devs[r2].bbox)
                dx = abs(c1[0] - c2[0])
                dy = abs(c1[1] - c2[1])
                if dy > dx and dx < 28.0:
                    stacked_pairs += 1
                    if dx > 2.0:
                        stacked_misaligned += (dx - 2.0) / 40.0
    align_defect = (stacked_misaligned / max(1, stacked_pairs)) * 3.5 if stacked_pairs > 0 else 0.0
    diag["stacked_pairs"] = float(stacked_pairs)
    diag["stacked_misaligned"] = round(stacked_misaligned, 3)

    # 2. flow: left-to-right signal flow monotonicity (exempting rails, feedback_cuts, folded_arrays)
    directed_edges = 0
    backward_edges = 0
    pin_coords = compiled.pin_coords or {}
    for net, members in net_members.items():
        if net in rail_nets or net in feedback_cuts or net in folded_nets:
            continue
        driver_xs: list[float] = []
        receiver_xs: list[float] = []
        for ref, pin_name, _, is_inst in members:
            if ref in folded_refs:
                continue
            coord = pin_coords.get((ref, pin_name)) or pin_coords.get(f"{ref}.{pin_name}")
            if coord is None:
                sym = placed_insts.get(ref) if is_inst else placed_devs.get(ref)
                if sym is None:
                    continue
                coord = _bbox_center(sym.bbox)
            if pin_name in _DRIVER_PINS:
                driver_xs.append(coord[0])
            elif pin_name in _RECEIVER_PINS:
                receiver_xs.append(coord[0])
        if driver_xs and receiver_xs:
            directed_edges += 1
            if min(driver_xs) > max(receiver_xs) + 32.0:
                backward_edges += 1
    flow_defect = (backward_edges / max(1, directed_edges)) * 6.0 if directed_edges > 0 else 0.0
    diag["directed_edges"] = float(directed_edges)
    diag["backward_flow_edges"] = float(backward_edges)

    # 3. power: PMOS-above-NMOS vertical polarity ordering across shared signal nets
    pn_pairs = 0
    pn_inversions = 0
    seen_pn: set[tuple[str, str]] = set()
    for net, members in net_members.items():
        if net in rail_nets:
            continue
        pmos_refs = [r for r, _, kind, is_inst in members if not is_inst and kind == "pmos" and r in placed_devs]
        nmos_refs = [r for r, _, kind, is_inst in members if not is_inst and kind == "nmos" and r in placed_devs]
        for pr in pmos_refs:
            for nr in nmos_refs:
                if (pr, nr) in seen_pn:
                    continue
                seen_pn.add((pr, nr))
                pn_pairs += 1
                px, py = _bbox_center(placed_devs[pr].bbox)
                nx, ny = _bbox_center(placed_devs[nr].bbox)
                if abs(px - nx) > 90.0:
                    continue
                if py > ny + 4.0:
                    pn_inversions += 1
    power_defect = (pn_inversions / max(1, pn_pairs)) * 8.0 if pn_pairs > 0 else 0.0
    diag["pmos_nmos_pairs"] = float(pn_pairs)
    diag["power_inversions"] = float(pn_inversions)

    # 4. struct: vertical level symmetry across matched SymmetryPairs
    sym_checked = 0
    sym_err = 0.0
    if snapshot is not None:
        for sp in snapshot.symmetry_pairs:
            s_left = placed_devs.get(sp.left_ref) or placed_insts.get(sp.left_ref)
            s_right = placed_devs.get(sp.right_ref) or placed_insts.get(sp.right_ref)
            if s_left is None or s_right is None:
                continue
            sym_checked += 1
            dy = abs(_bbox_center(s_left.bbox)[1] - _bbox_center(s_right.bbox)[1])
            if dy > 4.0:
                sym_err += (dy - 4.0) / 40.0
    struct_defect = (sym_err / max(1, sym_checked)) * 5.0 if sym_checked > 0 else 0.0
    diag["symmetry_pairs_checked"] = float(sym_checked)
    diag["symmetry_misaligned"] = round(sym_err, 3)

    # 5. text: label near-miss crowding (2px proximity without double-counting hard-gate overlaps)
    label_boxes = list(snapshot.used_labels) if (snapshot is not None and snapshot.used_labels) else _extract_svg_text_boxes(compiled.svg)
    near_misses = 0
    for i in range(len(label_boxes)):
        for j in range(i + 1, len(label_boxes)):
            if (
                not _boxes_touch_or_overlap(label_boxes[i], label_boxes[j], margin=0.0)
                and _boxes_touch_or_overlap(label_boxes[i], label_boxes[j], margin=2.0)
            ):
                near_misses += 1
    text_defect = (near_misses / max(1, len(label_boxes))) * 1.2 if label_boxes else 0.0
    diag["label_count"] = float(len(label_boxes))
    diag["label_near_misses"] = float(near_misses)

    # 6. conv: schematic convention adherence (orthogonal wire segments & half-pixel grid snap)
    segs = list(snapshot.wire_segments) if (snapshot is not None and snapshot.wire_segments) else _extract_svg_wire_segments(compiled.svg)
    non_orth = 0
    off_grid = 0
    for x1, y1, x2, y2 in segs:
        if abs(x2 - x1) > 0.5 and abs(y2 - y1) > 0.5:
            non_orth += 1
        if any(abs(v * 2.0 - round(v * 2.0)) > 0.05 for v in (x1, y1, x2, y2)):
            off_grid += 1
    conv_defect = ((non_orth * 2.0 + off_grid * 0.5) / max(1, len(segs))) * 2.0 if segs else 0.0
    diag["wire_segments"] = float(len(segs))
    diag["non_orthogonal_segs"] = float(non_orth)
    diag["off_grid_segs"] = float(off_grid)

    return align_defect, flow_defect, power_defect, struct_defect, text_defect, conv_defect, diag


def evaluate_compiled_schematic(
    compiled: CompiledSchematic,
    module: Module,
    *,
    device_bboxes: list[tuple[float, float, float, float]] | None = None,
    config: FlowConfig | None = None,
    snapshot: PassSnapshot | None = None,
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

    sig_nets: set[str] = set()
    for dev in module.devices.values():
        sig_nets.update(n for n in dev.pins.values() if n)
    for inst in module.instances.values():
        sig_nets.update(n for n in inst.pin_bindings.values() if n)
    routed_nets = max(1, len(sig_nets))
    wire_crossings = audit_wire_wire_crossings(compiled.svg)
    term_dep = audit_terminal_departures(compiled.svg, compiled.pin_coords or {}, device_bboxes or [])
    declared_stubs = set(getattr(snapshot, "declared_stub_nets", ())) if snapshot is not None else set()
    involuntary_stubs = max(0, m.distant_net_stubs - len(declared_stubs))
    stub_pen = min(involuntary_stubs, 3) * 1.0 + max(0, involuntary_stubs - 3) * 3.0
    aes_wire_pen, aes_wire_diag = compute_aesthetic_wire_penalties(
        compiled.svg, routed_nets=routed_nets, terminal_departures=term_dep
    )
    wire_defect = (
        (m.wire_bends / routed_nets) * 2.4
        + (m.total_wire_length / routed_nets) * 0.008
        + stub_pen
        + max(0.0, (wire_crossings / routed_nets) - 0.25) * 3.5
        + aes_wire_pen
    )
    space_defect = max(0.0, (m.aspect_ratio - cfg.aspect_ratio_ideal_max) * 4.5)
    if m.area_utilization < 0.26 and (m.device_count + m.instance_count) >= 2:
        space_defect += (0.26 - m.area_utilization) * 18.0
    elif m.area_utilization > 0.65:
        space_defect += (m.area_utilization - 0.65) * 20.0

    align_d, flow_d, power_d, struct_d, text_d, conv_d, geom_diag = _compute_geometry_defects(
        compiled, module, snapshot
    )
    txt_cross_pen, txt_cross_diag = compute_text_crossing_penalty(compiled.svg)
    al_x, fl_x, pw_x, st_x, sem_diag = compute_semantic_and_micro_penalties(compiled, module, snapshot)
    align_d += al_x
    flow_d += fl_x
    power_d += pw_x
    struct_d += st_x
    text_d += txt_cross_pen

    geom_diag["routed_nets"] = float(routed_nets)
    geom_diag["wire_bends"] = float(m.wire_bends)
    geom_diag["wire_wire_crossings"] = float(wire_crossings)
    geom_diag["terminal_departure_defects"] = float(term_dep)
    geom_diag.update(aes_wire_diag)
    geom_diag.update(txt_cross_diag)
    geom_diag.update(sem_diag)

    defects = DefectVector(
        wire=round(max(0.0, wire_defect), 3),
        align=round(max(0.0, align_d), 3),
        flow=round(max(0.0, flow_d), 3),
        power=round(max(0.0, power_d), 3),
        struct=round(max(0.0, struct_d), 3),
        space=round(max(0.0, space_defect), 3),
        text=round(max(0.0, text_d), 3),
        conv=round(max(0.0, conv_d), 3),
    )
    return compute_tiered_score(
        hard_gates,
        defects,
        aspect_ratio=m.aspect_ratio,
        area_utilization=m.area_utilization,
        config=cfg,
        diagnostics=tuple(sorted(geom_diag.items())),
    )


def count_missing_visible_pins(compiled: CompiledSchematic, module: Module) -> int:
    """Count expected visible device/instance terminals missing from compiled.pin_coords."""
    pin_coords = compiled.pin_coords or {}
    missing = 0
    for ref, dev in module.devices.items():
        implicit = _IMPLICIT_BULK_PINS.get(dev.kind.lower(), frozenset())
        for pname, net in dev.pins.items():
            if not net or pname.upper() in implicit:
                continue
            if (ref, pname) not in pin_coords:
                missing += 1
    for iname, inst in module.instances.items():
        for pname, net in inst.pin_bindings.items():
            if not net:
                continue
            if (f"inst:{iname}", pname) not in pin_coords:
                missing += 1
    return missing


def audit_page(compiled: CompiledSchematic, module: Module) -> dict[str, int]:
    """Run a single uniform SVG audit over any CompiledSchematic (builtin or flow)."""
    missing_visible_pins = count_missing_visible_pins(compiled, module)
    audit = audit_svg_connectivity(compiled, module)
    outside_points = audit_svg_viewbox_clipping(compiled.svg)
    vdd_cross = audit_vdd_label_crossings(compiled.svg)
    svg_dev_bboxes = extract_svg_device_bboxes(compiled.svg)
    above_vdd = audit_devices_above_vdd(compiled.svg, svg_dev_bboxes)
    return {
        "opens": len(audit.opens),
        "shorts": len(audit.shorts),
        "floating_ports": len(audit.floating_ports),
        "outside_points": outside_points,
        "vdd_label_crossings": vdd_cross,
        "inverted_above_vdd": above_vdd,
        "missing_visible_pins": missing_visible_pins,
    }


def apply_score_to_metrics(metrics: LayoutMetrics, report: TieredScoreReport) -> LayoutMetrics:
    """Project a Layer D TieredScoreReport back onto cktir.schematic.LayoutMetrics."""
    hg = report.hard_gates
    updates: dict[str, object] = {
        "layout_score": report.score,
        "connectivity_opens": hg.connectivity_opens,
        "connectivity_shorts": hg.connectivity_shorts,
        "floating_ports": hg.floating_ports,
        "label_collisions": hg.label_collisions + hg.vdd_label_crossings,
    }
    if hasattr(metrics, "viewbox_clipping"):
        updates["viewbox_clipping"] = hg.viewbox_clipping
    if hasattr(metrics, "inverted_above_vdd"):
        updates["inverted_above_vdd"] = hg.inverted_above_vdd
    if hasattr(metrics, "audited_metrics"):
        updates["audited_metrics"] = AUDITED_METRICS
    return replace(metrics, **updates)
