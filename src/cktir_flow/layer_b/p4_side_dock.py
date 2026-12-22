"""Layer B — Unified Side-Dock Isolation (dummy MOS + substrate/well taps) & active-core compaction."""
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
from .p4_parallel_fold import (
    apply_compact_labels,
    expand_viewbox_for_texts,
    reflow_collided_device_labels,
    resize_svg_canvas_frame,
)
from .snapshot import PassSnapshot

_MOS_KINDS: frozenset[str] = frozenset({"nmos", "pmos"})
_TAP_KINDS: frozenset[str] = frozenset({"res", "diode"})
_VB_RE = re.compile(r'viewBox="(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)"')
_NET_PATH_RE = re.compile(r'<path\b[^>]*\bd="([^"]+)"[^>]*\bdata-net="([^"]+)"')
_NET_PATH_ALT_RE = re.compile(r'<path\b[^>]*\bdata-net="([^"]+)"[^>]*\bd="([^"]+)"')
_FIRST_XY_RE = re.compile(r"M\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)")
_ML_COORD_RE = re.compile(r"[ML]\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)")
_RAIL_NAME_RE = re.compile(
    r"^(?:vdd|vcc|vss|gnd|avdd|avss|dvdd|dvss|vpwr|vgnd|vdda|vssa|vdd[a-z0-9_]*|vss[a-z0-9_]*|0)$",
    re.IGNORECASE,
)


def _parse_viewbox(svg: str) -> tuple[float, float, float, float]:
    vb_m = _VB_RE.search(svg)
    if not vb_m:
        return (0.0, 0.0, 720.0, 400.0)
    return (float(vb_m.group(1)), float(vb_m.group(2)), float(vb_m.group(3)), float(vb_m.group(4)))


def _wire_path_svg(
    pts: tuple[tuple[float, float], ...],
    net: str,
    net_class: str = "signal",
    *,
    stroke: str = "#0369a1",
) -> str:
    d_str = " ".join([f"M {pts[0][0]:.1f} {pts[0][1]:.1f}", *(f"L {x:.1f} {y:.1f}" for x, y in pts[1:])])
    return (
        f'    <path d="{d_str}" fill="none" stroke="{stroke}" '
        f'stroke-width="1.8" data-net="{escape(net)}" data-net-class="{net_class}"/>'
    )


def _find_active_wire_anchor(svg: str, net: str) -> tuple[float, float] | None:
    """Find a deterministic point on an existing active-core wire path for ``net``."""
    esc = escape(net)
    for pat, d_idx, n_idx in ((_NET_PATH_RE, 1, 2), (_NET_PATH_ALT_RE, 2, 1)):
        for m in pat.finditer(svg):
            if m.group(n_idx) in (esc, net):
                xy = _FIRST_XY_RE.search(m.group(d_idx))
                if xy:
                    return (float(xy.group(1)), float(xy.group(2)))
    return None


def _extract_foreign_wire_segs(svg: str, own_net: str) -> list[tuple[float, float, float, float]]:
    """Extract orthogonal wire segments belonging to nets other than ``own_net``."""
    esc_own = escape(own_net)
    segs: list[tuple[float, float, float, float]] = []
    seen_spans: set[tuple[int, int]] = set()
    for pat, d_idx, n_idx in ((_NET_PATH_RE, 1, 2), (_NET_PATH_ALT_RE, 2, 1)):
        for m in pat.finditer(svg):
            if m.span() in seen_spans:
                continue
            seen_spans.add(m.span())
            if m.group(n_idx) in (own_net, esc_own):
                continue
            for sub in re.split(r"(?=[Mm])", m.group(d_idx)):
                pts = [(float(x), float(y)) for x, y in _ML_COORD_RE.findall(sub)]
                segs.extend((pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1]) for i in range(len(pts) - 1))
    return segs


def _seg_near_foreign(
    ax: float, ay: float, bx: float, by: float, foreign: list[tuple[float, float, float, float]], tol: float = 4.0
) -> bool:
    """Return True if candidate stub (ax,ay)->(bx,by) approaches within ``tol`` px of any foreign segment."""
    lo_x, hi_x = min(ax, bx) - tol, max(ax, bx) + tol
    lo_y, hi_y = min(ay, by) - tol, max(ay, by) + tol
    return any(
        not (max(x1, x2) < lo_x or min(x1, x2) > hi_x or max(y1, y2) < lo_y or min(y1, y2) > hi_y)
        for x1, y1, x2, y2 in foreign
    )


def _pick_safe_anchor_stub(svg: str, snet: str, ax: float, ay: float) -> tuple[float, float, str]:
    """Choose a 6px stub direction from (ax, ay) that stays clear of foreign active-core wires."""
    foreign = _extract_foreign_wire_segs(svg, snet)
    for dx, dy, side in ((0.0, -6.0, "right"), (0.0, 6.0, "right"), (6.0, 0.0, "right"), (-6.0, 0.0, "left")):
        tx, ty = ax + dx, ay + dy
        if not _seg_near_foreign(ax, ay, tx, ty, foreign):
            return tx, ty, side
    return ax, ay - 6.0, "right"


def _emit_stub_pill(tip_x: float, tip_y: float, net: str, *, side: str = "left") -> list[str]:
    """Emit a compact SVS-compatible named net stub pill (<rect> + <text>) anchored at (tip_x, tip_y)."""
    esc = escape(net)
    pw = max(26.0, len(net) * 5.2 + 8.0)
    ph = 14.0
    rx = tip_x - pw if side == "left" else tip_x
    ry = tip_y - ph * 0.5
    return [
        f'    <rect x="{rx:.1f}" y="{ry:.1f}" width="{pw:.1f}" height="{ph:.1f}" rx="3" '
        f'fill="#ecfeff" stroke="#0f766e" stroke-width="1"/>',
        f'    <text data-net="{esc}" data-net-class="signal" x="{rx + pw * 0.5:.1f}" y="{tip_y + 3.0:.1f}" '
        f'text-anchor="middle" font-size="8.5" font-weight="bold" fill="#0f766e">{esc}</text>',
    ]


def _finalize_dock(
    full_work_module: Module,
    snapshot: PassSnapshot,
    compiled: CompiledSchematic,
    cfg: FlowConfig,
    *,
    active_devs: dict[str, SymbolRender],
    active_insts: dict[str, SymbolRender],
    dock_syms: dict[str, SymbolRender],
    dock_wire_lines: list[str],
    dock_rail_lines: list[str],
    dock_extra_segments: list[tuple[float, float, float, float]],
    frame_box: tuple[float, float, float, float],
    viewbox: tuple[float, float, float, float],
    g_class: str,
    title: str,
    title_dy: float,
    bottom_pad: float,
) -> tuple[PassSnapshot, CompiledSchematic]:
    """Inject a dock frame/wires/rails into SVG, expand viewBox, and re-score the merged schematic."""
    fx1, fy1, fx2, fy2 = frame_box
    vx, vy, vw, vh = viewbox
    frame_svg = [
        f'  <g class="{g_class}">',
        f'    <rect x="{fx1:.1f}" y="{fy1:.1f}" width="{fx2 - fx1:.1f}" height="{fy2 - fy1:.1f}" '
        f'rx="6" fill="none" stroke="#94a3b8" stroke-width="1" stroke-dasharray="4 3"/>',
        f'    <text x="{fx1 + 8.0:.1f}" y="{fy1 + title_dy:.1f}" font-size="9.5" font-weight="600" '
        f'fill="#64748b">{title}</text>',
        *(sym.svg for sym in dock_syms.values()),
        "  </g>",
    ]
    merged_svg = compiled.svg.replace("</svg>", "\n".join([*frame_svg, *dock_wire_lines, *dock_rail_lines]) + "\n</svg>", 1)

    new_vx, new_vy = min(vx, math.floor(fx1 - 24.0)), vy
    new_vw = max(vx + vw, math.ceil(fx2 + 24.0)) - new_vx
    new_vh = max(vy + vh, math.ceil(fy2 + bottom_pad)) - new_vy
    merged_svg = resize_svg_canvas_frame(merged_svg, new_vx, new_vy, new_vw, new_vh)
    merged_svg = expand_viewbox_for_texts(
        reflow_collided_device_labels(apply_compact_labels(merged_svg, label_style=cfg.label_style))
    )

    merged_devs = {**active_devs, **dock_syms}
    merged_pins = {**compiled.pin_coords, **{(ref, p): c for ref, s in dock_syms.items() for p, c in s.pins.items()}}
    all_bboxes = [s.bbox for s in merged_devs.values()] + [s.bbox for s in active_insts.values()]
    utilization, aspect_ratio = compute_compactness_metrics(all_bboxes)
    new_metrics = replace(compiled.metrics, device_count=len(merged_devs), area_utilization=utilization, aspect_ratio=aspect_ratio)
    prelim = replace(compiled, svg=merged_svg, pin_coords=merged_pins, metrics=new_metrics)
    merged_snap = replace(
        snapshot,
        placed_devs=tuple(sorted(merged_devs.items())),
        wire_segments=tuple([*snapshot.wire_segments, *dock_extra_segments]),
        viewbox=(new_vx, new_vy, new_vw, new_vh),
        svg=merged_svg,
    )
    report = evaluate_compiled_schematic(
        prelim, full_work_module, device_bboxes=[s.bbox for s in merged_devs.values()], config=cfg, snapshot=merged_snap
    )
    final_metrics = apply_score_to_metrics(prelim.metrics, report)
    final_svg = re.sub(r"(score:\s*)-?\d+\.\d+", rf"\g<1>{final_metrics.layout_score:.1f}", merged_svg, count=1)
    final_svg = re.sub(r"(util:\s*)\d+%", rf"\g<1>{final_metrics.area_utilization:.0%}", final_svg, count=1)
    return replace(merged_snap, svg=final_svg, score_report=report), replace(prelim, svg=final_svg, metrics=final_metrics)


# --- Dummy MOS isolation dock (D == S shorted layout-matching devices) ---


def detect_dummy_devices(module: Module) -> frozenset[str]:
    """Deterministically detect layout-matching dummy MOS devices with shorted channels (D == S)."""
    dummies: set[str] = set()
    for ref, dev in sorted(module.devices.items()):
        if dev.kind.lower() not in _MOS_KINDS:
            continue
        d_net, s_net, g_net = dev.pins.get("D", ""), dev.pins.get("S", ""), dev.pins.get("G", "")
        if not (d_net and s_net and d_net == s_net):
            continue
        is_rail_ds = bool(_RAIL_NAME_RE.match(d_net))
        is_all_tied = bool(g_net and g_net == d_net)
        is_named_dummy = "dummy" in ref.lower() or "dum" in d_net.lower()
        if is_rail_ds and not is_all_tied and not is_named_dummy:
            continue
        dummies.add(ref)
    return frozenset() if (not dummies or len(dummies) >= len(module.devices)) else frozenset(dummies)


def build_active_core_module(module: Module, dummy_refs: frozenset[str]) -> Module:
    """Return a reduced Module excluding isolated dummy devices for clean active-core placement."""
    if not dummy_refs:
        return module
    return replace(module, devices={ref: dev for ref, dev in sorted(module.devices.items()) if ref not in dummy_refs})


def attach_dummy_dock(
    full_work_module: Module,
    dummy_refs: frozenset[str],
    snapshot: PassSnapshot,
    compiled: CompiledSchematic,
    *,
    config: FlowConfig | None = None,
) -> tuple[PassSnapshot, CompiledSchematic]:
    """Place isolated dummy devices in a labeled bottom dock with local named net stubs."""
    if not dummy_refs:
        return snapshot, compiled
    cfg = config or FlowConfig()
    ordered_dummies = sorted(dummy_refs)
    active_devs, active_insts = dict(snapshot.placed_devs), dict(snapshot.placed_insts)
    all_active_bboxes = [s.bbox for s in active_devs.values()] + [s.bbox for s in active_insts.values()]
    if not all_active_bboxes:
        return snapshot, compiled

    power_rails, ground_rails = set(snapshot.power_rails), set(snapshot.ground_rails)
    vx, vy, vw, vh = _parse_viewbox(compiled.svg)
    min_ax, max_ax, max_ay = min(b[0] for b in all_active_bboxes), max(b[2] for b in all_active_bboxes), max(b[3] for b in all_active_bboxes)
    max_lbl_len = max((len(n) for r in ordered_dummies for n in full_work_module.devices[r].pins.values() if n), default=4)
    pitch_x = max(148.0, math.ceil((96.0 + 2.0 * max(26.0, max_lbl_len * 5.2 + 8.0)) / 8.0) * 8.0)
    cols = max(1, min(len(ordered_dummies), max(3, int(max(220.0, max_ax - min_ax) // pitch_x))))
    dock_left = max(vx + 44.0, min_ax)
    max_wire_y = max((max(y1, y2) for _, y1, _, y2 in snapshot.wire_segments), default=max_ay)
    dock_top = math.ceil((max(max_ay, max_wire_y) + 16.0) / cfg.grid_unit) * cfg.grid_unit

    dock_syms: dict[str, SymbolRender] = {}
    dock_wire_lines: list[str] = ['  <g class="wires">']
    dock_rail_lines: list[str] = []
    dock_extra_segments: list[tuple[float, float, float, float]] = []
    shared_active_nets: set[str] = set()

    for idx, ref in enumerate(ordered_dummies):
        dev = full_work_module.devices[ref]
        sym = render_device_symbol(dev, dock_left + 44.0 + (idx % cols) * pitch_x, dock_top + 42.0 + (idx // cols) * 82.0, flip_x=False)
        dock_syms[ref] = sym
        d_net, s_net, g_net = dev.pins.get("D", ""), dev.pins.get("S", ""), dev.pins.get("G", "")
        (dx_p, dy_p), (sx_p, sy_p), (gx_p, gy_p) = sym.pins["D"], sym.pins["S"], sym.pins["G"]

        if d_net and d_net == s_net:
            if d_net in power_rails:
                loop_x = max(dx_p, sx_p) + 14.0
                dock_wire_lines.append(_wire_path_svg(((dx_p, dy_p), (loop_x, dy_p), (loop_x, sy_p), (sx_p, sy_p)), d_net, "power", stroke="#dc2626"))
                top_p = (dx_p, dy_p) if dy_p <= sy_p else (sx_p, sy_p)
                dock_rail_lines.append(draw_power_flag(top_p[0], top_p[1], d_net))
            elif d_net in ground_rails:
                loop_x = max(dx_p, sx_p) + 14.0
                dock_wire_lines.append(_wire_path_svg(((dx_p, dy_p), (loop_x, dy_p), (loop_x, sy_p), (sx_p, sy_p)), d_net, "ground"))
                bot_p = (sx_p, sy_p) if sy_p >= dy_p else (dx_p, dy_p)
                dock_rail_lines.append(draw_ground_flag(bot_p[0], bot_p[1], d_net))
            else:
                loop_x = max(dx_p, sx_p) + 12.0
                dock_wire_lines.append(_wire_path_svg(((dx_p, dy_p), (loop_x, dy_p), (loop_x, sy_p), (sx_p, sy_p)), d_net))
                dock_extra_segments.extend([(dx_p, dy_p, loop_x, dy_p), (loop_x, dy_p, loop_x, sy_p), (loop_x, sy_p, sx_p, sy_p)])
                if _find_active_wire_anchor(compiled.svg, d_net) is not None:
                    shared_active_nets.add(d_net)
                dock_wire_lines.extend(_emit_stub_pill(loop_x, (dy_p + sy_p) * 0.5 + 16.0, d_net, side="right"))

        if g_net:
            if g_net in power_rails:
                dock_rail_lines.append(draw_power_flag(gx_p, gy_p, g_net))
            elif g_net in ground_rails:
                dock_rail_lines.append(draw_ground_flag(gx_p, gy_p, g_net))
            else:
                stub_x = gx_p - 12.0
                dock_wire_lines.append(_wire_path_svg(((gx_p, gy_p), (stub_x, gy_p)), g_net))
                if g_net != d_net:
                    shared_active_nets.add(g_net)
                    dock_extra_segments.append((gx_p, gy_p, stub_x, gy_p))
                dock_wire_lines.extend(_emit_stub_pill(stub_x, gy_p, g_net, side="left"))

    for snet in sorted(shared_active_nets):
        esc_s_chk = escape(snet)
        if f'data-net="{esc_s_chk}"' in compiled.svg and 'fill="#ecfeff"' in compiled.svg and re.search(
            rf'fill="#ecfeff"[^>]*/>\s*<text[^>]*data-net="{re.escape(esc_s_chk)}"', compiled.svg
        ):
            continue
        anchor = _find_active_wire_anchor(compiled.svg, snet)
        if anchor is not None:
            tip_x, tip_y, stub_side = _pick_safe_anchor_stub(compiled.svg, snet, anchor[0], anchor[1])
            dock_wire_lines.append(_wire_path_svg((anchor, (tip_x, tip_y)), snet))
            dock_wire_lines.extend(_emit_stub_pill(tip_x, tip_y, snet, side=stub_side))

    dock_wire_lines.append("  </g>")
    dock_bboxes = [s.bbox for s in dock_syms.values()]
    frame_box = (
        min(b[0] for b in dock_bboxes) - 38.0,
        min(b[1] for b in dock_bboxes) - 24.0,
        max(b[2] for b in dock_bboxes) + 56.0,
        max(b[3] for b in dock_bboxes) + 20.0,
    )
    return _finalize_dock(
        full_work_module, snapshot, compiled, cfg,
        active_devs=active_devs, active_insts=active_insts, dock_syms=dock_syms,
        dock_wire_lines=dock_wire_lines, dock_rail_lines=dock_rail_lines,
        dock_extra_segments=dock_extra_segments, frame_box=frame_box, viewbox=(vx, vy, vw, vh),
        g_class="dummy-dock", title="Dummy Devices", title_dy=12.0, bottom_pad=28.0,
    )


# --- Substrate / well tap dock (rail-to-substrate res/diode ties) ---


def _visible_pin_pair(kind: str) -> tuple[str, str]:
    return ("A", "K") if kind.lower() == "diode" else ("P", "N")


def detect_tap_devices(module: Module) -> tuple[frozenset[str], frozenset[str]]:
    """Topologically detect rail-to-substrate/well tap devices and tap-only bulk ports."""
    if len(module.devices) < 2:
        return (frozenset(), frozenset())
    pwr_rails, gnd_rails = classify_rails(module)
    rails = pwr_rails | gnd_rails
    if not rails:
        return (frozenset(), frozenset())

    implicit_bulk_nets = {
        dev.pins.get(pname, "")
        for dev in module.devices.values()
        for pname in ("B", "SUB")
        if dev.pins.get(pname, "") and dev.pins.get(pname, "") not in rails
    }
    candidates: dict[str, tuple[str, str]] = {}
    cand_by_wnet: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for ref, dev in sorted(module.devices.items()):
        if dev.kind.lower() not in _TAP_KINDS or "CTRL" in dev.pins:
            continue
        pa, pb = _visible_pin_pair(dev.kind)
        na, nb = dev.pins.get(pa, ""), dev.pins.get(pb, "")
        if not na or not nb or na == nb or (na in rails) == (nb in rails):
            continue
        r_net, w_net = (na, nb) if na in rails else (nb, na)
        candidates[ref] = (r_net, w_net)
        cand_by_wnet[w_net].append((ref, r_net))
    if not candidates:
        return (frozenset(), frozenset())

    other_visible: dict[str, int] = defaultdict(int)
    for ref, dev in module.devices.items():
        if ref not in candidates:
            for pname, net in dev.pins.items():
                if net and pname not in ("B", "SUB"):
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
        if not (all(r in pwr_rails for _, r in entries) or all(r in gnd_rails for _, r in entries)):
            continue
        if not (w_net in implicit_bulk_nets or (w_net in module.ports and (len(entries) >= 2 or w_net.endswith("!")))):
            continue
        tap_wnets.add(w_net)
        tap_refs.update(ref for ref, _r in entries)

    if not tap_refs or len(tap_refs) >= len(module.devices):
        return (frozenset(), frozenset())
    return (frozenset(tap_refs), frozenset(p for p in module.ports if p in tap_wnets))


def build_core_without_taps(module: Module, tap_refs: frozenset[str], tap_only_ports: frozenset[str]) -> Module:
    """Return a reduced Module excluding isolated substrate/well taps and tap-only bulk ports."""
    if not tap_refs and not tap_only_ports:
        return module
    return replace(
        module,
        devices={r: d for r, d in sorted(module.devices.items()) if r not in tap_refs},
        ports={p: v for p, v in module.ports.items() if p not in tap_only_ports},
    )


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
    active_devs, active_insts = dict(snapshot.placed_devs), dict(snapshot.placed_insts)
    all_active_bboxes = [s.bbox for s in active_devs.values()] + [s.bbox for s in active_insts.values()]
    if not all_active_bboxes:
        return snapshot, compiled

    power_rails, ground_rails = set(snapshot.power_rails), set(snapshot.ground_rails)
    rails = power_rails | ground_rails
    tap_entries: list[tuple[int, str, str, str, str, str]] = []
    w_counts: dict[str, int] = defaultdict(int)
    for ref in sorted(tap_refs):
        dev = full_work_module.devices.get(ref)
        if dev is None:
            continue
        pa, pb = _visible_pin_pair(dev.kind)
        na, nb = dev.pins.get(pa, ""), dev.pins.get(pb, "")
        r_pin, r_net, w_pin, w_net = (pa, na, pb, nb) if na in rails else (pb, nb, pa, na)
        w_counts[w_net] += 1
        tap_entries.append((1 if r_net in ground_rails else 0, w_net, ref, r_pin, r_net, w_pin))
    tap_entries.sort()
    if not tap_entries:
        return snapshot, compiled

    vx, vy, vw, vh = _parse_viewbox(compiled.svg)
    min_ax, max_ax, max_ay = min(b[0] for b in all_active_bboxes), max(b[2] for b in all_active_bboxes), max(b[3] for b in all_active_bboxes)
    max_lbl_len = max(len(e[1]) for e in tap_entries)
    max_left_ext = 16.0 + max(81.0 if tap_only_ports else 26.0, max_lbl_len * 5.6 + 16.0)
    pitch_x = max(176.0, math.ceil((88.0 + max_left_ext) / 8.0) * 8.0)
    cols = max(1, min(len(tap_entries), max(3, int(max(240.0, max_ax - min_ax) // pitch_x))))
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
        dev = full_work_module.devices[ref]
        swap_pn = ((r_pin == "N") if not is_gnd else (r_pin == "P")) if dev.kind.lower() == "res" else False
        sym = render_device_symbol(
            dev, dock_left + (idx % cols) * pitch_x, dock_top + 48.0 + (idx // cols) * 144.0,
            flip_x=False, horizontal=False, swap_pn=swap_pn,
        )
        dock_syms[ref] = sym
        ext_xs.extend((sym.bbox[0], sym.bbox[2]))
        ext_ys.extend((sym.bbox[1], sym.bbox[3]))

        (rx_p, ry_p), (wx_p, wy_p) = sym.pins[r_pin], sym.pins[w_pin]
        if is_gnd:
            dock_rail_lines.append(draw_ground_flag(rx_p, ry_p, r_net))
            ext_ys.append(ry_p + 38.0)
        else:
            dock_rail_lines.append(draw_power_flag(rx_p, ry_p, r_net))
            ext_ys.append(ry_p - 30.0)

        tip_x = wx_p - 16.0
        dock_wire_lines.append(_wire_path_svg(((wx_p, wy_p), (tip_x, wy_p)), w_net))
        dock_extra_segments.append((wx_p, wy_p, tip_x, wy_p))
        if w_net in tap_only_ports and w_net not in emitted_ports:
            emitted_ports.add(w_net)
            dock_rail_lines.append(draw_port_badge(tip_x, wy_p, w_net, side="left"))
            ext_xs.append(tip_x - 9.0 - max(46.0, min(72.0, len(w_net) * 7.0 + 16.0)))
            if w_counts[w_net] >= 2:
                rtip_x = wx_p + 16.0
                dock_wire_lines.append(_wire_path_svg(((wx_p, wy_p), (rtip_x, wy_p)), w_net))
                dock_extra_segments.append((wx_p, wy_p, rtip_x, wy_p))
                dock_wire_lines.extend(_emit_stub_pill(rtip_x, wy_p, w_net, side="right"))
                ext_xs.append(rtip_x + max(26.0, len(w_net) * 5.2 + 8.0))
        else:
            dock_wire_lines.extend(_emit_stub_pill(tip_x, wy_p, w_net, side="left"))
            ext_xs.append(tip_x - max(26.0, len(w_net) * 5.2 + 8.0))

    dock_wire_lines.append("  </g>")
    frame_box = (min(ext_xs) - 16.0, min(ext_ys) - 22.0, max(ext_xs) + 24.0, max(ext_ys) + 14.0)
    return _finalize_dock(
        full_work_module, snapshot, compiled, cfg,
        active_devs=active_devs, active_insts=active_insts, dock_syms=dock_syms,
        dock_wire_lines=dock_wire_lines, dock_rail_lines=dock_rail_lines,
        dock_extra_segments=dock_extra_segments, frame_box=frame_box, viewbox=(vx, vy, vw, vh),
        g_class="tap-dock", title="Substrate &amp; Well Ties", title_dy=13.0, bottom_pad=24.0,
    )
