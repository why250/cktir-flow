"""Layer B — Topological Substrate/Well Tap Dock & active-core compaction."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import replace
from html import escape

from cktir.model import Module
from cktir.schematic import CompiledSchematic

from ..config import FlowConfig
from ..layer_a.primitives import (
    SymbolRender,
    compute_compactness_metrics,
    draw_ground_flag,
    draw_port_badge,
    draw_power_flag,
    render_device_symbol,
)
from ..layer_d import apply_score_to_metrics, evaluate_compiled_schematic
from .p1_topology import classify_rails
from .p4_dummy_dock import _emit_stub_pill
from .p4_parallel_fold import apply_compact_labels, expand_viewbox_for_texts, reflow_collided_device_labels
from .snapshot import PassSnapshot

_TAP_KINDS: frozenset[str] = frozenset({"res", "diode"})
_VB_RE = re.compile(r'viewBox="(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)"')


def _visible_pin_pair(kind: str) -> tuple[str, str]:
    return ("A", "K") if kind.lower() == "diode" else ("P", "N")


def detect_tap_devices(module: Module) -> tuple[frozenset[str], frozenset[str]]:
    """Topologically detect rail-to-substrate/well tap devices and tap-only bulk ports.

    A 2-terminal ``res`` or ``diode`` qualifies iff:
    1. One terminal sits on a power or ground rail and the other sits on a non-rail net ``w_net``.
    2. ``w_net`` has zero non-tap visible device/instance pins anywhere in ``module``.
    3. All candidate taps on ``w_net`` share the same rail polarity (no power-to-ground dividers).
    4. ``w_net`` either feeds implicit bulk/substrate pins (``B`` / ``SUB``) or is a
       redundant/global substrate port tie.
    """
    if len(module.devices) < 2:
        return (frozenset(), frozenset())

    pwr_rails, gnd_rails = classify_rails(module)
    rails = pwr_rails | gnd_rails
    if not rails:
        return (frozenset(), frozenset())

    implicit_bulk_nets: set[str] = set()
    for dev in module.devices.values():
        for pname in ("B", "SUB"):
            net = dev.pins.get(pname, "")
            if net and net not in rails:
                implicit_bulk_nets.add(net)

    candidates: dict[str, tuple[str, str]] = {}
    cand_by_wnet: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for ref, dev in sorted(module.devices.items()):
        if dev.kind.lower() not in _TAP_KINDS or "CTRL" in dev.pins:
            continue
        pa, pb = _visible_pin_pair(dev.kind)
        na, nb = dev.pins.get(pa, ""), dev.pins.get(pb, "")
        if not na or not nb or na == nb:
            continue
        a_rail, b_rail = na in rails, nb in rails
        if a_rail == b_rail:
            continue
        r_net, w_net = (na, nb) if a_rail else (nb, na)
        candidates[ref] = (r_net, w_net)
        cand_by_wnet[w_net].append((ref, r_net))

    if not candidates:
        return (frozenset(), frozenset())

    other_visible: dict[str, int] = defaultdict(int)
    for ref, dev in module.devices.items():
        if ref in candidates:
            continue
        for pname, net in dev.pins.items():
            if not net or pname in ("B", "SUB"):
                continue
            other_visible[net] += 1
    for inst in module.instances.values():
        for net in inst.pin_bindings.values():
            if net:
                other_visible[net] += 1

    tap_refs: set[str] = set()
    tap_wnets: set[str] = set()
    for w_net, entries in cand_by_wnet.items():
        if other_visible.get(w_net, 0) > 0:
            continue
        all_pwr = all(r in pwr_rails for _, r in entries)
        all_gnd = all(r in gnd_rails for _, r in entries)
        if not (all_pwr or all_gnd):
            continue
        has_bulk_evidence = w_net in implicit_bulk_nets
        has_port_tie = w_net in module.ports and (len(entries) >= 2 or w_net.endswith("!"))
        if not (has_bulk_evidence or has_port_tie):
            continue
        tap_wnets.add(w_net)
        for ref, _r in entries:
            tap_refs.add(ref)

    if not tap_refs or len(tap_refs) >= len(module.devices):
        return (frozenset(), frozenset())

    tap_only_ports = frozenset(p for p in module.ports if p in tap_wnets)
    return (frozenset(tap_refs), tap_only_ports)


def build_core_without_taps(
    module: Module,
    tap_refs: frozenset[str],
    tap_only_ports: frozenset[str],
) -> Module:
    """Return a reduced Module excluding isolated substrate/well taps and tap-only bulk ports."""
    if not tap_refs and not tap_only_ports:
        return module
    kept_devs = {r: d for r, d in sorted(module.devices.items()) if r not in tap_refs}
    kept_ports = {p: v for p, v in module.ports.items() if p not in tap_only_ports}
    return replace(module, devices=kept_devs, ports=kept_ports)


def attach_tap_dock(
    full_work_module: Module,
    tap_refs: frozenset[str],
    tap_only_ports: frozenset[str],
    snapshot: PassSnapshot,
    compiled: CompiledSchematic,
    *,
    config: FlowConfig | None = None,
) -> tuple[PassSnapshot, CompiledSchematic]:
    """Place isolated substrate/well tap devices in a structured bottom dock."""
    if not tap_refs:
        return snapshot, compiled

    cfg = config or FlowConfig()
    active_devs = dict(snapshot.placed_devs)
    active_insts = dict(snapshot.placed_insts)
    all_active_bboxes = [s.bbox for s in active_devs.values()] + [s.bbox for s in active_insts.values()]
    if not all_active_bboxes:
        return snapshot, compiled

    power_rails = set(snapshot.power_rails)
    ground_rails = set(snapshot.ground_rails)
    rails = power_rails | ground_rails

    # Prepare ordered tap descriptors grouped cleanly by polarity -> well net -> ref
    tap_entries: list[tuple[int, str, str, str, str, str]] = []
    w_counts: dict[str, int] = defaultdict(int)
    for ref in sorted(tap_refs):
        dev = full_work_module.devices.get(ref)
        if dev is None:
            continue
        pa, pb = _visible_pin_pair(dev.kind)
        na, nb = dev.pins.get(pa, ""), dev.pins.get(pb, "")
        r_pin, r_net, w_pin, w_net = (pa, na, pb, nb) if na in rails else (pb, nb, pa, na)
        is_gnd = 1 if r_net in ground_rails else 0
        w_counts[w_net] += 1
        tap_entries.append((is_gnd, w_net, ref, r_pin, r_net, w_pin))
    tap_entries.sort()
    if not tap_entries:
        return snapshot, compiled

    vb_m = _VB_RE.search(compiled.svg)
    vx = float(vb_m.group(1)) if vb_m else 0.0
    vy = float(vb_m.group(2)) if vb_m else 0.0
    vw = float(vb_m.group(3)) if vb_m else 720.0
    vh = float(vb_m.group(4)) if vb_m else 400.0

    min_ax = min(b[0] for b in all_active_bboxes)
    max_ax = max(b[2] for b in all_active_bboxes)
    max_ay = max(b[3] for b in all_active_bboxes)
    active_w = max(240.0, max_ax - min_ax)

    max_lbl_len = max(len(e[1]) for e in tap_entries)
    max_left_ext = 16.0 + max(81.0 if tap_only_ports else 26.0, max_lbl_len * 5.6 + 16.0)
    pitch_x = max(176.0, math.ceil((88.0 + max_left_ext) / 8.0) * 8.0)
    pitch_y = 144.0
    cols = max(1, min(len(tap_entries), max(3, int(active_w // pitch_x))))

    dock_left = math.ceil(max(vx + 24.0 + max_left_ext, min_ax) / 8.0) * 8.0
    max_wire_y = max((max(y1, y2) for _, y1, _, y2 in snapshot.wire_segments), default=max_ay)
    dock_top = math.ceil((max(max_ay, max_wire_y) + 40.0) / cfg.grid_unit) * cfg.grid_unit

    dock_syms: dict[str, SymbolRender] = {}
    dock_wire_lines: list[str] = ['  <g class="wires">']
    dock_rail_lines: list[str] = []
    dock_extra_segments: list[tuple[float, float, float, float]] = []
    emitted_ports: set[str] = set()
    ext_xs: list[float] = []
    ext_ys: list[float] = []

    for idx, (is_gnd, w_net, ref, r_pin, r_net, w_pin) in enumerate(tap_entries):
        row = idx // cols
        col = idx % cols
        cx = dock_left + col * pitch_x
        cy = dock_top + 48.0 + row * pitch_y
        dev = full_work_module.devices[ref]
        swap_pn = False
        if dev.kind.lower() == "res":
            swap_pn = (r_pin == "N") if not is_gnd else (r_pin == "P")
        sym = render_device_symbol(dev, cx, cy, flip_x=False, horizontal=False, swap_pn=swap_pn)
        dock_syms[ref] = sym
        ext_xs.extend((sym.bbox[0], sym.bbox[2]))
        ext_ys.extend((sym.bbox[1], sym.bbox[3]))

        rx_p, ry_p = sym.pins[r_pin]
        wx_p, wy_p = sym.pins[w_pin]
        if is_gnd:
            dock_rail_lines.append(draw_ground_flag(rx_p, ry_p, r_net))
            ext_ys.append(ry_p + 38.0)
        else:
            dock_rail_lines.append(draw_power_flag(rx_p, ry_p, r_net))
            ext_ys.append(ry_p - 30.0)

        esc_w = escape(w_net)
        if w_net in tap_only_ports and w_net not in emitted_ports:
            emitted_ports.add(w_net)
            tip_x = wx_p - 16.0
            dock_wire_lines.append(
                f'    <path d="M {wx_p:.1f} {wy_p:.1f} L {tip_x:.1f} {wy_p:.1f}" '
                f'fill="none" stroke="#0369a1" stroke-width="1.8" data-net="{esc_w}" data-net-class="signal"/>'
            )
            dock_extra_segments.append((wx_p, wy_p, tip_x, wy_p))
            dock_rail_lines.append(draw_port_badge(tip_x, wy_p, w_net, side="left"))
            body_w = max(46.0, min(72.0, len(w_net) * 7.0 + 16.0))
            ext_xs.append(tip_x - 9.0 - body_w)
            if w_counts[w_net] >= 2:
                rtip_x = wx_p + 16.0
                dock_wire_lines.append(
                    f'    <path d="M {wx_p:.1f} {wy_p:.1f} L {rtip_x:.1f} {wy_p:.1f}" '
                    f'fill="none" stroke="#0369a1" stroke-width="1.8" data-net="{esc_w}" data-net-class="signal"/>'
                )
                dock_extra_segments.append((wx_p, wy_p, rtip_x, wy_p))
                dock_wire_lines.extend(_emit_stub_pill(rtip_x, wy_p, w_net, side="right"))
                ext_xs.append(rtip_x + max(26.0, len(w_net) * 5.2 + 8.0))
        else:
            tip_x = wx_p - 16.0
            dock_wire_lines.append(
                f'    <path d="M {wx_p:.1f} {wy_p:.1f} L {tip_x:.1f} {wy_p:.1f}" '
                f'fill="none" stroke="#0369a1" stroke-width="1.8" data-net="{esc_w}" data-net-class="signal"/>'
            )
            dock_extra_segments.append((wx_p, wy_p, tip_x, wy_p))
            dock_wire_lines.extend(_emit_stub_pill(tip_x, wy_p, w_net, side="left"))
            ext_xs.append(tip_x - max(26.0, len(w_net) * 5.2 + 8.0))

    dock_wire_lines.append("  </g>")
    fx1 = min(ext_xs) - 16.0
    fy1 = min(ext_ys) - 22.0
    fx2 = max(ext_xs) + 24.0
    fy2 = max(ext_ys) + 14.0
    frame_svg = [
        '  <g class="tap-dock">',
        f'    <rect x="{fx1:.1f}" y="{fy1:.1f}" width="{fx2 - fx1:.1f}" height="{fy2 - fy1:.1f}" '
        f'rx="6" fill="none" stroke="#94a3b8" stroke-width="1" stroke-dasharray="4 3"/>',
        f'    <text x="{fx1 + 8.0:.1f}" y="{fy1 + 13.0:.1f}" font-size="9.5" font-weight="600" '
        f'fill="#64748b">Substrate &amp; Well Ties</text>',
        *(sym.svg for sym in dock_syms.values()),
        "  </g>",
    ]

    inject = "\n".join([*frame_svg, *dock_wire_lines, *dock_rail_lines]) + "\n"
    merged_svg = compiled.svg.replace("</svg>", inject + "</svg>", 1)

    new_vx = min(vx, math.floor(fx1 - 24.0))
    new_vy = vy
    new_vx2 = max(vx + vw, math.ceil(fx2 + 24.0))
    new_vy2 = max(vy + vh, math.ceil(fy2 + 24.0))
    new_vw = new_vx2 - new_vx
    new_vh = new_vy2 - new_vy
    merged_svg = _VB_RE.sub(f'viewBox="{int(new_vx)} {int(new_vy)} {int(new_vw)} {int(new_vh)}"', merged_svg, count=1)
    merged_svg = re.sub(r'(<svg\b[^>]*\bwidth=")\d+(")', rf"\g<1>{int(new_vw)}\2", merged_svg, count=1)
    merged_svg = re.sub(r'(<svg\b[^>]*\bheight=")\d+(")', rf"\g<1>{int(new_vh)}\2", merged_svg, count=1)
    merged_svg = re.sub(
        r'(<rect\s+class="schematic-bg"[^>]*\bx=")-?\d+(?:\.\d+)?("\s+y=")-?\d+(?:\.\d+)?("\s+width=")-?\d+(?:\.\d+)?("\s+height=")-?\d+(?:\.\d+)?(")',
        rf"\g<1>{new_vx + 0.5:.1f}\g<2>{new_vy + 0.5:.1f}\g<3>{new_vw - 1.0:.1f}\g<4>{new_vh - 1.0:.1f}\g<5>",
        merged_svg,
        count=1,
    )
    merged_svg = re.sub(
        r'(<line\s+class="schematic-header-divider"[^>]*\bx2=")-?\d+(?:\.\d+)?(")',
        rf"\g<1>{new_vx + new_vw - 20.0:.1f}\2",
        merged_svg,
        count=1,
    )
    merged_svg = re.sub(
        r'(<text\s+class="schematic-header-meta"[^>]*\bx=")-?\d+(?:\.\d+)?(")',
        rf"\g<1>{new_vx + new_vw - 24.0:.1f}\2",
        merged_svg,
        count=1,
    )
    merged_svg = expand_viewbox_for_texts(
        reflow_collided_device_labels(apply_compact_labels(merged_svg, label_style=cfg.label_style))
    )

    merged_devs = {**active_devs, **dock_syms}
    merged_pins = dict(compiled.pin_coords)
    for ref, sym in dock_syms.items():
        for pname, coord in sym.pins.items():
            merged_pins[(ref, pname)] = coord

    all_bboxes = [s.bbox for s in merged_devs.values()] + [s.bbox for s in active_insts.values()]
    utilization, aspect_ratio = compute_compactness_metrics(all_bboxes)
    new_metrics = replace(
        compiled.metrics,
        device_count=len(merged_devs),
        area_utilization=utilization,
        aspect_ratio=aspect_ratio,
    )
    prelim = replace(compiled, svg=merged_svg, pin_coords=merged_pins, metrics=new_metrics)
    merged_snap = replace(
        snapshot,
        placed_devs=tuple(sorted(merged_devs.items())),
        wire_segments=tuple([*snapshot.wire_segments, *dock_extra_segments]),
        viewbox=(new_vx, new_vy, new_vw, new_vh),
        svg=merged_svg,
    )
    report = evaluate_compiled_schematic(
        prelim,
        full_work_module,
        device_bboxes=[s.bbox for s in merged_devs.values()],
        config=cfg,
        snapshot=merged_snap,
    )
    final_metrics = apply_score_to_metrics(prelim.metrics, report)
    final_svg = re.sub(r"(score:\s*)-?\d+\.\d+", rf"\g<1>{final_metrics.layout_score:.1f}", merged_svg, count=1)
    final_svg = re.sub(r"(util:\s*)\d+%", rf"\g<1>{final_metrics.area_utilization:.0%}", final_svg, count=1)
    return replace(merged_snap, svg=final_svg, score_report=report), replace(prelim, svg=final_svg, metrics=final_metrics)
