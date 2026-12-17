"""Layer B — Dummy-Device Isolation Dock (D == S shorted MOS) & active-core compaction."""
from __future__ import annotations

import math
import re
from dataclasses import replace
from html import escape

from cktir.model import Module
from cktir.schematic import CompiledSchematic

from ..config import FlowConfig
from ..layer_a.primitives import (
    SymbolRender,
    compute_compactness_metrics,
    draw_ground_flag,
    draw_power_flag,
    render_device_symbol,
)
from ..layer_d import apply_score_to_metrics, evaluate_compiled_schematic
from .p4_parallel_fold import apply_compact_labels, expand_viewbox_for_texts, reflow_collided_device_labels
from .snapshot import PassSnapshot

_MOS_KINDS: frozenset[str] = frozenset({"nmos", "pmos"})
_VB_RE = re.compile(r'viewBox="(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)"')
_NET_PATH_RE = re.compile(r'<path\b[^>]*\bd="([^"]+)"[^>]*\bdata-net="([^"]+)"')
_NET_PATH_ALT_RE = re.compile(r'<path\b[^>]*\bdata-net="([^"]+)"[^>]*\bd="([^"]+)"')
_FIRST_XY_RE = re.compile(r"M\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)")


_RAIL_NAME_RE = re.compile(r"^(?:vdd|vcc|vss|gnd|avdd|avss|dvdd|dvss|vpwr|vgnd|vdda|vssa|vdd[a-z0-9_]*|vss[a-z0-9_]*|0)$", re.IGNORECASE)


def detect_dummy_devices(module: Module) -> frozenset[str]:
    """Deterministically detect layout-matching dummy MOS devices with shorted channels (D == S).

    Distinguishes true layout dummies (all-shorted D==S==G, non-rail D==S dummy nets, or explicit
    dummy names) from diode-connected active loads (G == D with D != S) and rail-referenced MOS
    decoupling capacitors (D == S on VDD/VSS with G tied to an active bias node).
    Returns empty set if every device in the module would be isolated.
    """
    dummies: set[str] = set()
    for ref, dev in sorted(module.devices.items()):
        if dev.kind.lower() not in _MOS_KINDS:
            continue
        d_net = dev.pins.get("D", "")
        s_net = dev.pins.get("S", "")
        g_net = dev.pins.get("G", "")
        if not (d_net and s_net and d_net == s_net):
            continue
        is_rail_ds = bool(_RAIL_NAME_RE.match(d_net))
        is_all_tied = bool(g_net and g_net == d_net)
        is_named_dummy = "dummy" in ref.lower() or "dum" in d_net.lower()
        # Exclude rail-tied MOS decoupling capacitors (D==S on VDD/VSS with distinct signal gate)
        if is_rail_ds and not is_all_tied and not is_named_dummy:
            continue
        dummies.add(ref)
    if not dummies or len(dummies) >= len(module.devices):
        return frozenset()
    return frozenset(dummies)


def build_active_core_module(module: Module, dummy_refs: frozenset[str]) -> Module:
    """Return a reduced Module excluding isolated dummy devices for clean active-core placement."""
    if not dummy_refs:
        return module
    kept_devices = {ref: dev for ref, dev in sorted(module.devices.items()) if ref not in dummy_refs}
    return replace(module, devices=kept_devices)


def _find_active_wire_anchor(svg: str, net: str) -> tuple[float, float] | None:
    """Find a deterministic point on an existing active-core wire path for ``net``."""
    esc = escape(net)
    for pat, d_idx, n_idx in ((_NET_PATH_RE, 1, 2), (_NET_PATH_ALT_RE, 2, 1)):
        for m in pat.finditer(svg):
            if m.group(n_idx) == esc or m.group(n_idx) == net:
                xy = _FIRST_XY_RE.search(m.group(d_idx))
                if xy:
                    return (float(xy.group(1)), float(xy.group(2)))
    return None



_ML_COORD_RE = re.compile(r"[ML]\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)")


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
            net_attr = m.group(n_idx)
            if net_attr in (own_net, esc_own):
                continue
            for sub in re.split(r"(?=[Mm])", m.group(d_idx)):
                pts = [(float(x), float(y)) for x, y in _ML_COORD_RE.findall(sub)]
                for i in range(len(pts) - 1):
                    segs.append((pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1]))
    return segs


def _seg_near_foreign(
    ax: float, ay: float, bx: float, by: float, foreign: list[tuple[float, float, float, float]], tol: float = 4.0
) -> bool:
    """Return True if candidate stub (ax,ay)->(bx,by) approaches within ``tol`` px of any foreign segment."""
    lo_x, hi_x = min(ax, bx) - tol, max(ax, bx) + tol
    lo_y, hi_y = min(ay, by) - tol, max(ay, by) + tol
    for x1, y1, x2, y2 in foreign:
        if max(x1, x2) < lo_x or min(x1, x2) > hi_x or max(y1, y2) < lo_y or min(y1, y2) > hi_y:
            continue
        return True
    return False


def _pick_safe_anchor_stub(svg: str, snet: str, ax: float, ay: float) -> tuple[float, float, str]:
    """Choose a 6px stub direction from (ax, ay) that stays clear of foreign active-core wires."""
    foreign = _extract_foreign_wire_segs(svg, snet)
    candidates = ((0.0, -6.0, "right"), (0.0, 6.0, "right"), (6.0, 0.0, "right"), (-6.0, 0.0, "left"))
    for dx, dy, side in candidates:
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
    tx = rx + pw * 0.5
    ty = tip_y + 3.0
    return [
        f'    <rect x="{rx:.1f}" y="{ry:.1f}" width="{pw:.1f}" height="{ph:.1f}" rx="3" '
        f'fill="#ecfeff" stroke="#0f766e" stroke-width="1"/>',
        f'    <text data-net="{esc}" data-net-class="signal" x="{tx:.1f}" y="{ty:.1f}" '
        f'text-anchor="middle" font-size="8.5" font-weight="bold" fill="#0f766e">{esc}</text>',
    ]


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
    active_devs = dict(snapshot.placed_devs)
    active_insts = dict(snapshot.placed_insts)
    all_active_bboxes = [s.bbox for s in active_devs.values()] + [s.bbox for s in active_insts.values()]
    if not all_active_bboxes:
        return snapshot, compiled

    power_rails = set(snapshot.power_rails)
    ground_rails = set(snapshot.ground_rails)

    vb_m = _VB_RE.search(compiled.svg)
    vx = float(vb_m.group(1)) if vb_m else 0.0
    vy = float(vb_m.group(2)) if vb_m else 0.0
    vw = float(vb_m.group(3)) if vb_m else 720.0
    vh = float(vb_m.group(4)) if vb_m else 400.0

    min_ax = min(b[0] for b in all_active_bboxes)
    max_ay = max(b[3] for b in all_active_bboxes)

    max_ax = max(b[2] for b in all_active_bboxes)
    active_w = max(220.0, max_ax - min_ax)
    max_lbl_len = max(
        (len(n) for r in ordered_dummies for n in full_work_module.devices[r].pins.values() if n),
        default=4,
    )
    max_pill_w = max(26.0, max_lbl_len * 5.2 + 8.0)
    pitch_x = max(148.0, math.ceil((96.0 + 2.0 * max_pill_w) / 8.0) * 8.0)
    pitch_y = 82.0
    cols = max(1, min(len(ordered_dummies), max(3, int(active_w // pitch_x))))
    dock_left = max(vx + 44.0, min_ax)
    max_wire_y = max((max(y1, y2) for _, y1, _, y2 in snapshot.wire_segments), default=max_ay)
    dock_top = math.ceil((max(max_ay, max_wire_y) + 16.0) / cfg.grid_unit) * cfg.grid_unit
    dock_syms: dict[str, SymbolRender] = {}
    dock_wire_lines: list[str] = ['  <g class="wires">']
    dock_rail_lines: list[str] = []
    dock_extra_segments: list[tuple[float, float, float, float]] = []
    shared_active_nets: set[str] = set()

    for idx, ref in enumerate(ordered_dummies):
        row = idx // cols
        col = idx % cols
        cx = dock_left + 44.0 + col * pitch_x
        cy = dock_top + 42.0 + row * pitch_y
        dev = full_work_module.devices[ref]
        sym = render_device_symbol(dev, cx, cy, flip_x=False)
        dock_syms[ref] = sym

        d_net = dev.pins.get("D", "")
        s_net = dev.pins.get("S", "")
        g_net = dev.pins.get("G", "")
        dx_p, dy_p = sym.pins["D"]
        sx_p, sy_p = sym.pins["S"]
        gx_p, gy_p = sym.pins["G"]

        # Tie shorted D == S locally on the right side of the symbol (or attach rail flags directly)
        if d_net and d_net == s_net:
            if d_net in power_rails:
                # Connect D and S via right tie loop with a single power flag on top-right
                loop_x = max(dx_p, sx_p) + 14.0
                esc_d = escape(d_net)
                dock_wire_lines.append(
                    f'    <path d="M {dx_p:.1f} {dy_p:.1f} L {loop_x:.1f} {dy_p:.1f} '
                    f'L {loop_x:.1f} {sy_p:.1f} L {sx_p:.1f} {sy_p:.1f}" '
                    f'fill="none" stroke="#dc2626" stroke-width="1.8" data-net="{esc_d}" data-net-class="power"/>'
                )
                top_p = (dx_p, dy_p) if dy_p <= sy_p else (sx_p, sy_p)
                dock_rail_lines.append(draw_power_flag(top_p[0], top_p[1], d_net))
            elif d_net in ground_rails:
                loop_x = max(dx_p, sx_p) + 14.0
                esc_d = escape(d_net)
                dock_wire_lines.append(
                    f'    <path d="M {dx_p:.1f} {dy_p:.1f} L {loop_x:.1f} {dy_p:.1f} '
                    f'L {loop_x:.1f} {sy_p:.1f} L {sx_p:.1f} {sy_p:.1f}" '
                    f'fill="none" stroke="#0369a1" stroke-width="1.8" data-net="{esc_d}" data-net-class="ground"/>'
                )
                bot_p = (sx_p, sy_p) if sy_p >= dy_p else (dx_p, dy_p)
                dock_rail_lines.append(draw_ground_flag(bot_p[0], bot_p[1], d_net))
            else:
                loop_x = max(dx_p, sx_p) + 12.0
                esc_d = escape(d_net)
                dock_wire_lines.append(
                    f'    <path d="M {dx_p:.1f} {dy_p:.1f} L {loop_x:.1f} {dy_p:.1f} '
                    f'L {loop_x:.1f} {sy_p:.1f} L {sx_p:.1f} {sy_p:.1f}" '
                    f'fill="none" stroke="#0369a1" stroke-width="1.8" data-net="{esc_d}" data-net-class="signal"/>'
                )
                dock_extra_segments.extend([(dx_p, dy_p, loop_x, dy_p), (loop_x, dy_p, loop_x, sy_p), (loop_x, sy_p, sx_p, sy_p)])
                if _find_active_wire_anchor(compiled.svg, d_net) is not None:
                    shared_active_nets.add(d_net)
                pill_y = (dy_p + sy_p) * 0.5 + 16.0
                dock_wire_lines.extend(_emit_stub_pill(loop_x, pill_y, d_net, side="right"))

        # Gate terminal local flag or named stub
        if g_net:
            if g_net in power_rails:
                dock_rail_lines.append(draw_power_flag(gx_p, gy_p, g_net))
            elif g_net in ground_rails:
                dock_rail_lines.append(draw_ground_flag(gx_p, gy_p, g_net))
            elif g_net == d_net:
                esc_g = escape(g_net)
                stub_x = gx_p - 12.0
                dock_wire_lines.append(
                    f'    <path d="M {gx_p:.1f} {gy_p:.1f} L {stub_x:.1f} {gy_p:.1f}" '
                    f'fill="none" stroke="#0369a1" stroke-width="1.8" data-net="{esc_g}" data-net-class="signal"/>'
                )
                dock_wire_lines.extend(_emit_stub_pill(stub_x, gy_p, g_net, side="left"))
            else:
                shared_active_nets.add(g_net)
                esc_g = escape(g_net)
                stub_x = gx_p - 12.0
                dock_wire_lines.append(
                    f'    <path d="M {gx_p:.1f} {gy_p:.1f} L {stub_x:.1f} {gy_p:.1f}" '
                    f'fill="none" stroke="#0369a1" stroke-width="1.8" data-net="{esc_g}" data-net-class="signal"/>'
                )
                dock_extra_segments.append((gx_p, gy_p, stub_x, gy_p))
                dock_wire_lines.extend(_emit_stub_pill(stub_x, gy_p, g_net, side="left"))

    # Ensure every shared active-core net has a matching stub pill touching its active wire for SVS 0-open closure
    for snet in sorted(shared_active_nets):
        esc_s_chk = escape(snet)
        # Skip if active core already emitted a local stub pill for this net (prevents duplicate adjacent pills)
        if f'data-net="{esc_s_chk}"' in compiled.svg and 'fill="#ecfeff"' in compiled.svg and re.search(
            rf'fill="#ecfeff"[^>]*/>\s*<text[^>]*data-net="{re.escape(esc_s_chk)}"', compiled.svg
        ):
            continue
        anchor = _find_active_wire_anchor(compiled.svg, snet)
        if anchor is not None:
            ax, ay = anchor
            esc_s = escape(snet)
            tip_x, tip_y, stub_side = _pick_safe_anchor_stub(compiled.svg, snet, ax, ay)
            dock_wire_lines.append(
                f'    <path d="M {ax:.1f} {ay:.1f} L {tip_x:.1f} {tip_y:.1f}" '
                f'fill="none" stroke="#0369a1" stroke-width="1.8" data-net="{esc_s}" data-net-class="signal"/>'
            )
            dock_wire_lines.extend(_emit_stub_pill(tip_x, tip_y, snet, side=stub_side))

    dock_wire_lines.append("  </g>")

    dock_bboxes = [s.bbox for s in dock_syms.values()]
    fx1 = min(b[0] for b in dock_bboxes) - 38.0
    fy1 = min(b[1] for b in dock_bboxes) - 24.0
    fx2 = max(b[2] for b in dock_bboxes) + 56.0
    fy2 = max(b[3] for b in dock_bboxes) + 20.0
    frame_svg = [
        '  <g class="dummy-dock">',
        f'    <rect x="{fx1:.1f}" y="{fy1:.1f}" width="{fx2 - fx1:.1f}" height="{fy2 - fy1:.1f}" '
        f'rx="6" fill="none" stroke="#94a3b8" stroke-width="1" stroke-dasharray="4 3"/>',
        f'    <text x="{fx1 + 8.0:.1f}" y="{fy1 + 12.0:.1f}" font-size="9.5" font-weight="600" '
        f'fill="#64748b">Dummy Devices</text>',
        *(sym.svg for sym in dock_syms.values()),
        "  </g>",
    ]

    inject = "\n".join([*frame_svg, *dock_wire_lines, *dock_rail_lines]) + "\n"
    merged_svg = compiled.svg.replace("</svg>", inject + "</svg>", 1)

    # Expand viewBox vertically/horizontally to cover the dock frame and labels
    new_vx = min(vx, math.floor(fx1 - 24.0))
    new_vy = vy
    new_vx2 = max(vx + vw, math.ceil(fx2 + 24.0))
    new_vy2 = max(vy + vh, math.ceil(fy2 + 28.0))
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
    merged_svg = expand_viewbox_for_texts(reflow_collided_device_labels(apply_compact_labels(merged_svg, label_style=cfg.label_style)))

    merged_devs = {**active_devs, **dock_syms}
    merged_pins = dict(compiled.pin_coords)
    for ref, sym in dock_syms.items():
        for pname, coord in sym.pins.items():
            merged_pins[(ref, pname)] = coord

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
    report = evaluate_compiled_schematic(prelim, full_work_module, device_bboxes=[s.bbox for s in merged_devs.values()], config=cfg, snapshot=merged_snap)
    final_metrics = apply_score_to_metrics(prelim.metrics, report)
    final_svg = re.sub(r"(score:\s*)-?\d+\.\d+", rf"\g<1>{final_metrics.layout_score:.1f}", merged_svg, count=1)
    final_svg = re.sub(r"(util:\s*)\d+%", rf"\g<1>{final_metrics.area_utilization:.0%}", final_svg, count=1)
    return replace(merged_snap, svg=final_svg, score_report=report), replace(prelim, svg=final_svg, metrics=final_metrics)
