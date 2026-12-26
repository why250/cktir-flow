"""Honest audited LayoutMetrics bridge for compiled 10*Z^2 SketchGeometryLock."""
from __future__ import annotations

from collections import defaultdict

from cktir.model import Module
from cktir.schematic import LayoutMetrics

from ..layer_a.bus import fold_module_arrays
from .guard import _NON_DEV_KINDS, audit_sketch_lock, compute_sketch_area_utilization, find_tier1_signal_stub_abuse
from .types import LabelPlacement, Point, SketchGeometryLock

SKETCH_AUDITED_METRICS: tuple[str, ...] = (
    "connectivity_opens",
    "connectivity_shorts",
    "floating_ports",
    "device_overlaps",
    "wire_device_crossings",
    "label_collisions",
)


def compute_sketch_layout_metrics(
    module: Module,
    lock: SketchGeometryLock,
    *,
    labels: tuple[LabelPlacement, ...] | None = None,
    viewbox: tuple[int, int, int, int] | None = None,
) -> LayoutMetrics:
    """Compute honest audited LayoutMetrics for a compiled 10*Z^2 SketchGeometryLock."""
    from .labels import count_label_collisions, solve_cohort_labels

    folded = fold_module_arrays(module)
    viols = audit_sketch_lock(folded, lock, check_port_terminals=True)
    overlaps = sum(1 for v in viols if v.code == "KEEP_OUT_COLLISION")
    crossings = sum(1 for v in viols if v.code == "FOREIGN_BODY_OR_PIN_CROSSING")
    opens = sum(1 for v in viols if v.code == "SVS_NET_DIFF" and v.message.startswith("Open net"))
    shorts = sum(
        1 for v in viols
        if v.code == "UNDECLARED_WIRE_SHORT_OR_TAP" or (v.code == "SVS_NET_DIFF" and v.message.startswith("Shorted nets"))
    )
    floating = sum(1 for v in viols if v.code == "MISSING_PORT_TERMINAL")

    port_nets = frozenset(folded.ports)
    resolved_labels = labels if labels is not None else (lock.labels or solve_cohort_labels(lock, port_nets=port_nets))
    ll_ov, lw_hit = count_label_collisions(lock, resolved_labels, port_nets=port_nets, min_gap=0)
    lbl_cols = ll_ov + lw_hit

    dev_cnt = sum(1 for e in lock.elements if not e.is_instance and e.kind.lower() not in _NON_DEV_KINDS)
    inst_cnt = sum(1 for e in lock.elements if e.is_instance)

    wire_len = 0.0
    bends = 0
    for _, segs in lock.wires:
        for x1, y1, x2, y2 in segs:
            wire_len += abs(x2 - x1) + abs(y2 - y1)
        end_orient: dict[Point, set[str]] = defaultdict(set)
        for x1, y1, x2, y2 in segs:
            o = "h" if y1 == y2 else ("v" if x1 == x2 else "d")
            end_orient[(x1, y1)].add(o)
            end_orient[(x2, y2)].add(o)
        bends += sum(1 for os_ in end_orient.values() if "h" in os_ and "v" in os_)
    for _, a, b in lock.stubs:
        wire_len += abs(b[0] - a[0]) + abs(b[1] - a[1])
    for m in lock.markers:
        wire_len += abs(m.tip[0] - m.anchor[0]) + abs(m.tip[1] - m.anchor[1])
    for r in lock.rails:
        wire_len += abs(r.x_span[1] - r.x_span[0])

    if viewbox is not None and viewbox[2] > 0 and viewbox[3] > 0:
        vw, vh = float(viewbox[2]), float(viewbox[3])
    elif lock.viewbox[2] > 0 and lock.viewbox[3] > 0:
        vw, vh = float(lock.viewbox[2]), float(lock.viewbox[3])
    elif lock.elements:
        vw = float(max(e.keepout[2] for e in lock.elements) - min(e.keepout[0] for e in lock.elements) + 48)
        vh = float(max(e.keepout[3] for e in lock.elements) - min(e.keepout[1] for e in lock.elements) + 48)
    else:
        vw, vh = 200.0, 200.0
    aspect = round(max(vw, vh) / max(1.0, min(vw, vh)), 3)
    area_util = compute_sketch_area_utilization(lock)
    hard_pen = 25.0 * (overlaps + crossings + opens + shorts + floating) + 5.0 * lbl_cols
    soft_pen = max(0.0, (aspect - 4.0) * 2.0)
    score = round(max(0.0, min(100.0, 100.0 - hard_pen - soft_pen)), 2)

    return LayoutMetrics(
        device_count=dev_cnt,
        instance_count=inst_cnt,
        motif_count=0,
        device_overlaps=overlaps,
        total_wire_length=round(wire_len, 2),
        wire_bends=bends,
        layout_score=score,
        area_utilization=area_util,
        aspect_ratio=aspect,
        distant_net_stubs=len(lock.stubs),
        tier1_distant_stubs=len(find_tier1_signal_stub_abuse(folded, lock)),
        wire_device_crossings=crossings,
        label_collisions=lbl_cols,
        connectivity_opens=opens,
        connectivity_shorts=shorts,
        floating_ports=floating,
        audited_metrics=SKETCH_AUDITED_METRICS,
    )
