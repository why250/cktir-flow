"""Layer B — Parallel Multi-Finger Schematic Folding (×M) for PDK/PEX netlists."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import replace
from html import escape

from cktir.model import Module
from cktir.schematic import CompiledSchematic

from ..config import FlowConfig
from ..layer_d import apply_score_to_metrics, evaluate_compiled_schematic
from ..layer_d.visual_audit import estimate_text_bbox, extract_svg_text_boxes
from .snapshot import ParallelFoldGroup, PassSnapshot

FOLDABLE_KINDS: frozenset[str] = frozenset({"nmos", "pmos", "npn", "pnp", "res", "cap", "diode"})

_VB_RE = re.compile(r'viewBox="(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)"')
_TEXT_LINE_RE = re.compile(r'(<text\b[^>]*\bclass="(?:device-ref|device-value)"[^>]*>)([^<]*)(</text>)')
_X_ATTR_RE = re.compile(r'\bx="(-?\d+(?:\.\d+)?)"')
_Y_ATTR_RE = re.compile(r'\by="(-?\d+(?:\.\d+)?)"')
_FS_ATTR_RE = re.compile(r'\bfont-size="(-?\d+(?:\.\d+)?)"')
_ANCHOR_ATTR_RE = re.compile(r'\btext-anchor="([^"]+)"')


def _overlaps(a: tuple[float, float, float, float], b: tuple[float, float, float, float], pad: float = -0.5) -> bool:
    return (a[0] + pad < b[2] and b[0] + pad < a[2]) and (a[1] + pad < b[3] and b[1] + pad < a[3])



_DUMMY_REF_RE = re.compile(r"^X?([MRCLQ])([A-Za-z0-9]+?)_dummy(?:_([A-Za-z0-9]+))?(.*)$", re.IGNORECASE)
_FOLDED_XM_RE = re.compile(r"^X(M\d+\s+\(×\d+\))$")


def _compact_ref_text(txt: str) -> str:
    m = _DUMMY_REF_RE.match(txt.strip())
    if m:
        kind, idx, sub, tail = m.group(1).upper(), m.group(2), m.group(3) or "", m.group(4)
        return f"{kind}{idx}d{sub}{tail}"
    fm = _FOLDED_XM_RE.match(txt.strip())
    if fm:
        return fm.group(1)
    return txt


def apply_compact_labels(svg: str, *, label_style: str = "compact") -> str:
    """Apply textbook compact device labels (preserving exact data-ref / data-folded-refs)."""
    if label_style != "compact":
        return svg
    lines = svg.splitlines()
    out: list[str] = []
    in_folded = False
    dock_depth = 0
    for line in lines:
        if ('class="dummy-dock"' in line) or ('class="tap-dock"' in line):
            dock_depth = 1
        elif dock_depth > 0 and "<g " in line and "</g>" not in line:
            dock_depth += 1
        if "<g " in line and 'data-folded-refs="' in line:
            in_folded = True
        if "</g>" in line:
            if in_folded:
                in_folded = False
            if dock_depth > 0 and line.strip() == "</g>":
                dock_depth = max(0, dock_depth - 1)
        if (in_folded or dock_depth > 0) and 'class="device-value"' in line:
            continue
        if 'class="device-ref"' in line:
            line = _TEXT_LINE_RE.sub(
                lambda m: f"{m.group(1)}{_compact_ref_text(m.group(2))}{m.group(3)}",
                line,
                count=1,
            )
        out.append(line)
    return "\n".join(out) + ("\n" if svg.endswith("\n") else "")


def reflow_collided_device_labels(svg: str) -> str:
    """Nudge collided ``device-ref`` / ``device-value`` labels into the nearest clear slot."""
    all_boxes = extract_svg_text_boxes(svg)
    if len(all_boxes) < 2:
        return svg

    # Keep fixed (non-device-label) text boxes as immutable obstacles first
    placed: list[tuple[float, float, float, float]] = []
    lines = svg.splitlines()
    def _movable_net(ln: str, prev: str) -> bool:
        return "<text " in ln and 'fill="#0f766e"' in ln and 'fill="#ecfeff"' not in prev and 'class="device-' not in ln
    for idx_l, line in enumerate(lines):
        prev_l = lines[idx_l - 1] if idx_l > 0 else ""
        if "<text " in line and 'class="device-ref"' not in line and 'class="device-value"' not in line and not _movable_net(line, prev_l):
            for _t, b in extract_svg_text_boxes(f"<svg>{line}</svg>"):
                placed.append(b)

    import xml.etree.ElementTree as ET

    from ..layer_d.defects import _parse_path_segments, _segment_intersects_bbox, _tag

    wire_segs: list[tuple[float, float, float, float]] = []
    try:
        svg_root = ET.fromstring(svg)
        for el in svg_root:
            if _tag(el) == "g" and el.attrib.get("class") == "wires":
                for ch in el:
                    if _tag(ch) == "path":
                        wire_segs.extend(_parse_path_segments(ch.attrib.get("d", "")))
    except ET.ParseError:
        wire_segs = []
    offsets = (
        (0.0, 0.0), (0.0, -13.0), (0.0, 13.0), (0.0, -24.0), (0.0, 24.0),
        (20.0, -13.0), (-20.0, -13.0), (20.0, 13.0), (-20.0, 13.0),
        (-36.0, 0.0), (36.0, 0.0), (0.0, -36.0), (0.0, 36.0),
    )

    _ANY_TEXT_RE = re.compile(r'(<text\b[^>]*>)([^<]*)(</text>)')
    out_lines: list[str] = []
    for idx_l, line in enumerate(lines):
        prev_l = lines[idx_l - 1] if idx_l > 0 else ""
        m = _TEXT_LINE_RE.search(line) or (_ANY_TEXT_RE.search(line) if _movable_net(line, prev_l) else None)
        if not m:
            out_lines.append(line)
            continue
        open_tag, content, close_tag = m.group(1), m.group(2), m.group(3)
        xm = _X_ATTR_RE.search(open_tag)
        ym = _Y_ATTR_RE.search(open_tag)
        if not xm or not ym:
            out_lines.append(line)
            continue
        x0, y0 = float(xm.group(1)), float(ym.group(1))
        fsm = _FS_ATTR_RE.search(open_tag)
        fs = float(fsm.group(1)) if fsm else 10.0
        am = _ANCHOR_ATTR_RE.search(open_tag)
        anchor = am.group(1) if am else "start"

        best_x, best_y = x0, y0
        best_box = estimate_text_bbox(x0, y0, content, fs, anchor)
        text_hits0 = sum(1 for pb in placed if _overlaps(best_box, pb))
        wire_hits0 = sum(1 for seg in wire_segs if _segment_intersects_bbox(*seg, best_box))
        if text_hits0 > 0 or wire_hits0 > 0:
            best_score = (text_hits0 + wire_hits0, text_hits0, wire_hits0)
            for dx, dy in offsets[1:]:
                cx, cy = x0 + dx, y0 + dy
                cbox = estimate_text_bbox(cx, cy, content, fs, anchor)
                th = sum(1 for pb in placed if _overlaps(cbox, pb))
                wh = sum(1 for seg in wire_segs if _segment_intersects_bbox(*seg, cbox))
                sc = (th + wh, th, wh)
                if sc < best_score:
                    best_score = sc
                    best_x, best_y = cx, cy
                    best_box = cbox
                    if th == 0 and wh == 0:
                        break
        placed.append(best_box)
        if best_x != x0 or best_y != y0:
            new_tag = _X_ATTR_RE.sub(f'x="{best_x:.1f}"', open_tag, count=1)
            new_tag = _Y_ATTR_RE.sub(f'y="{best_y:.1f}"', new_tag, count=1)
            line = line[: m.start()] + new_tag + content + close_tag + line[m.end() :]
        out_lines.append(line)
    return "\n".join(out_lines) + ("\n" if svg.endswith("\n") else "")


def resize_svg_canvas_frame(
    svg: str,
    new_vx: float,
    new_vy: float,
    new_vw: float,
    new_vh: float,
) -> str:
    """Update SVG viewBox, width/height, background rect, header divider, and meta anchor."""
    out = re.sub(
        r'viewBox="[^"]+"',
        f'viewBox="{int(new_vx)} {int(new_vy)} {int(new_vw)} {int(new_vh)}"',
        svg,
        count=1,
    )
    out = re.sub(r'(<svg\b[^>]*\bwidth=")\d+(")', rf"\g<1>{int(new_vw)}\2", out, count=1)
    out = re.sub(r'(<svg\b[^>]*\bheight=")\d+(")', rf"\g<1>{int(new_vh)}\2", out, count=1)
    out = re.sub(
        r'(<rect\s+class="schematic-bg"[^>]*\bx=")-?\d+(?:\.\d+)?("\s+y=")-?\d+(?:\.\d+)?("\s+width=")-?\d+(?:\.\d+)?("\s+height=")-?\d+(?:\.\d+)?(")',
        rf"\g<1>{new_vx + 0.5:.1f}\g<2>{new_vy + 0.5:.1f}\g<3>{new_vw - 1.0:.1f}\g<4>{new_vh - 1.0:.1f}\g<5>",
        out,
        count=1,
    )
    out = re.sub(
        r'(<line\s+class="schematic-header-divider"[^>]*\bx2=")-?\d+(?:\.\d+)?(")',
        rf"\g<1>{new_vx + new_vw - 20.0:.1f}\2",
        out,
        count=1,
    )
    out = re.sub(
        r'(<text\s+class="schematic-header-meta"[^>]*\bx=")-?\d+(?:\.\d+)?(")',
        rf"\g<1>{new_vx + new_vw - 24.0:.1f}\2",
        out,
        count=1,
    )
    return out


def expand_viewbox_for_texts(svg: str, *, margin: float = 20.0) -> str:
    """Expand SVG viewBox/background frame if any ``<text>`` element extends beyond current bounds."""
    vb_m = _VB_RE.search(svg)
    if not vb_m:
        return svg
    vx, vy, vw, vh = (float(vb_m.group(i)) for i in range(1, 5))
    vx2, vy2 = vx + vw, vy + vh

    boxes = extract_svg_text_boxes(svg)
    if not boxes:
        return svg
    min_tx = min(b[0] for _, b in boxes)
    min_ty = min(b[1] for _, b in boxes)
    max_tx = max(b[2] for _, b in boxes)
    max_ty = max(b[3] for _, b in boxes)

    new_vx = min(vx, math.floor(min_tx - margin))
    new_vy = min(vy, math.floor(min_ty - margin))
    new_vx2 = max(vx2, math.ceil(max_tx + margin))
    new_vy2 = max(vy2, math.ceil(max_ty + margin))
    if new_vx == vx and new_vy == vy and new_vx2 == vx2 and new_vy2 == vy2:
        return svg

    new_vw = new_vx2 - new_vx
    new_vh = new_vy2 - new_vy
    return resize_svg_canvas_frame(svg, new_vx, new_vy, new_vw, new_vh)


def detect_parallel_fold_groups(
    module: Module,
    *,
    min_count: int = 2,
) -> tuple[ParallelFoldGroup, ...]:
    """Detect deterministic groups of parallel devices sharing identical kind and pin-to-net bindings."""
    threshold = max(2, int(min_count))
    buckets: dict[tuple[str, tuple[tuple[str, str], ...]], list[str]] = defaultdict(list)
    for ref in sorted(module.devices):
        dev = module.devices[ref]
        klow = dev.kind.lower()
        if klow not in FOLDABLE_KINDS:
            continue
        sig = (klow, tuple(sorted(dev.pins.items())))
        buckets[sig].append(ref)

    groups: list[ParallelFoldGroup] = []
    for (klow, _pin_sig), refs in buckets.items():
        if len(refs) < threshold:
            continue
        ordered = tuple(sorted(refs))
        leader = ordered[0]
        groups.append(
            ParallelFoldGroup(
                group_id=f"pfold:{leader}",
                leader_ref=leader,
                member_refs=ordered,
                device_kind=klow,
            )
        )
    groups.sort(key=lambda g: g.leader_ref)
    return tuple(groups)


def build_folded_module(
    module: Module,
    groups: tuple[ParallelFoldGroup, ...],
) -> Module:
    """Return a reduced CktIR Module keeping only each parallel fold group's deterministic leader."""
    if not groups:
        return module
    dropped: set[str] = set()
    for grp in groups:
        dropped.update(grp.member_refs[1:])
    kept_devices = {ref: dev for ref, dev in sorted(module.devices.items()) if ref not in dropped}
    return Module(
        name=module.name,
        kind=module.kind,
        desc=module.desc,
        params=dict(module.params),
        imports=dict(module.imports),
        ports=dict(module.ports),
        devices=kept_devices,
        instances=dict(module.instances),
        constraints=module.constraints,
        hints=module.hints,
        sim=module.sim,
        source_path=module.source_path,
    )


def annotate_folded_svg(svg: str, groups: tuple[ParallelFoldGroup, ...], *, label_style: str = "compact") -> str:
    """Inject ``data-folded-refs`` and ``(×M)`` badges, reflow collided labels, and expand viewBox."""
    out = svg
    for grp in groups:
        m_count = len(grp.member_refs)
        if m_count < 2:
            continue
        esc_leader = escape(grp.leader_ref)
        refs_csv = escape(",".join(grp.member_refs))
        g_pat = re.compile(rf'(<g\b[^>]*\bdata-ref="{re.escape(esc_leader)}")([^>]*>)')
        out, _ = g_pat.subn(rf'\1 data-folded-refs="{refs_csv}"\2', out, count=1)

        compact_leader = escape(_compact_ref_text(grp.leader_ref))
        label_pat = re.compile(
            rf'(<text\b[^>]*\bclass="device-ref"[^>]*>)(?:{re.escape(esc_leader)}|{re.escape(compact_leader)})(</text>)'
        )
        out, _ = label_pat.subn(rf"\1{esc_leader} (×{m_count})\2", out, count=1)
    out = apply_compact_labels(out, label_style=label_style)
    out = reflow_collided_device_labels(out)
    return expand_viewbox_for_texts(out)


_NET_PATH_RE = re.compile(r'<path\b[^>]*\bd="([^"]+)"[^>]*\bdata-net="([^"]+)"')
_NET_PATH_ALT_RE = re.compile(r'<path\b[^>]*\bdata-net="([^"]+)"[^>]*\bd="([^"]+)"')
_PILL_RECT_RE = re.compile(
    r'<rect\b[^>]*\bx="(-?\d+(?:\.\d+)?)"[^>]*\by="(-?\d+(?:\.\d+)?)"[^>]*\bwidth="(-?\d+(?:\.\d+)?)"'
    r'[^>]*\bheight="(-?\d+(?:\.\d+)?)"[^>]*fill="#ecfeff"[^>]*/>\s*<text\b[^>]*data-net="([^"]+)"'
)
_ML_PT_RE = re.compile(r"[ML]\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)")


def _extract_net_segments_and_pills(
    svg: str,
) -> tuple[dict[str, list[tuple[float, float, float, float]]], dict[str, list[tuple[float, float, float, float]]]]:
    """Parse orthogonal wire segments and stub pill bboxes grouped by unescaped/escaped net key."""
    segs_by_net: dict[str, list[tuple[float, float, float, float]]] = defaultdict(list)
    seen_spans: set[tuple[int, int]] = set()
    for pat, d_idx, n_idx in ((_NET_PATH_RE, 1, 2), (_NET_PATH_ALT_RE, 2, 1)):
        for m in pat.finditer(svg):
            if m.span() in seen_spans:
                continue
            seen_spans.add(m.span())
            net_attr = m.group(n_idx)
            for sub in re.split(r"(?=[Mm])", m.group(d_idx)):
                pts = [(float(x), float(y)) for x, y in _ML_PT_RE.findall(sub)]
                for i in range(len(pts) - 1):
                    segs_by_net[net_attr].append((pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1]))
    pills_by_net: dict[str, list[tuple[float, float, float, float]]] = defaultdict(list)
    for m in _PILL_RECT_RE.finditer(svg):
        x, y, w, h = float(m.group(1)), float(m.group(2)), float(m.group(3)), float(m.group(4))
        pills_by_net[m.group(5)].append((x, y, x + w, y + h))
    return segs_by_net, pills_by_net


def _pt_touches_net_geometry(
    px: float,
    py: float,
    segs: list[tuple[float, float, float, float]],
    pills: list[tuple[float, float, float, float]],
) -> bool:
    for x1, y1, x2, y2 in segs:
        if min(x1, x2) - 2.5 <= px <= max(x1, x2) + 2.5 and min(y1, y2) - 2.5 <= py <= max(y1, y2) + 2.5:
            if abs(x1 - x2) < 0.5 and abs(px - x1) <= 2.5:
                return True
            if abs(y1 - y2) < 0.5 and abs(py - y1) <= 2.5:
                return True
            if math.hypot(px - x1, py - y1) <= 2.5 or math.hypot(px - x2, py - y2) <= 2.5:
                return True
    return any(bx1 - 4.0 <= px <= bx2 + 4.0 and by1 - 4.0 <= py <= by2 + 4.0 for bx1, by1, bx2, by2 in pills)


def _ensure_folded_pin_closure(
    original_module: Module,
    snapshot: PassSnapshot,
    svg: str,
    groups: tuple[ParallelFoldGroup, ...],
) -> tuple[str, tuple[tuple[float, float, float, float], ...]]:
    """Close single-pin non-rail nets on folded leaders so expanded peers have zero SVS opens."""
    rails = set(snapshot.power_rails) | set(snapshot.ground_rails)
    placed_dev_map = dict(snapshot.placed_devs)
    placed_boxes = [sym.bbox for sym in placed_dev_map.values()] + [sym.bbox for _, sym in snapshot.placed_insts]
    segs_by_net, pills_by_net = _extract_net_segments_and_pills(svg)

    extra_wire_lines: list[str] = []
    extra_segs: list[tuple[float, float, float, float]] = []
    handled: set[tuple[float, float, str]] = set()
    all_foreign_segs = [s for segs in segs_by_net.values() for s in segs]

    for grp in groups:
        if len(grp.member_refs) < 2:
            continue
        leader_sym = placed_dev_map.get(grp.leader_ref)
        leader_dev = original_module.devices.get(grp.leader_ref)
        if leader_sym is None or leader_dev is None:
            continue
        for pname, net in sorted(leader_dev.pins.items()):
            if not net or net in rails or pname not in leader_sym.pins:
                continue
            px, py = leader_sym.pins[pname]
            key = (round(px, 1), round(py, 1), net)
            if key in handled:
                continue
            handled.add(key)
            esc = escape(net)
            net_segs = segs_by_net.get(net, []) + (segs_by_net.get(esc, []) if esc != net else [])
            net_pills = pills_by_net.get(net, []) + (pills_by_net.get(esc, []) if esc != net else [])
            if _pt_touches_net_geometry(px, py, net_segs, net_pills):
                continue

            pw = max(26.0, len(net) * 5.2 + 8.0)
            chosen: tuple[float, float, str] | None = None
            for dx, dy, side in ((16.0, 0.0, "right"), (-16.0, 0.0, "left"), (0.0, -16.0, "right"), (0.0, 16.0, "right")):
                tx, ty = px + dx, py + dy
                rx = tx - pw if side == "left" else tx
                pbox = (rx, ty - 7.0, rx + pw, ty + 7.0)
                if any(_overlaps(pbox, b, pad=0.0) for b in placed_boxes):
                    continue
                if any(
                    max(x1, x2) >= min(px, tx) - 2.0
                    and min(x1, x2) <= max(px, tx) + 2.0
                    and max(y1, y2) >= min(py, ty) - 2.0
                    and min(y1, y2) <= max(py, ty) + 2.0
                    for x1, y1, x2, y2 in all_foreign_segs
                ):
                    continue
                chosen = (tx, ty, side)
                break
            if chosen is None:
                chosen = (px + 16.0, py, "right")
            tx, ty, side = chosen
            rx = tx - pw if side == "left" else tx
            ry = ty - 7.0
            extra_wire_lines.extend(
                [
                    f'    <path d="M {px:.1f} {py:.1f} L {tx:.1f} {ty:.1f}" '
                    f'fill="none" stroke="#0369a1" stroke-width="1.8" data-net="{esc}" data-net-class="signal"/>',
                    f'    <rect x="{rx:.1f}" y="{ry:.1f}" width="{pw:.1f}" height="14.0" rx="3" '
                    f'fill="#ecfeff" stroke="#0f766e" stroke-width="1"/>',
                    f'    <text data-net="{esc}" data-net-class="signal" x="{rx + pw * 0.5:.1f}" y="{ty + 3.0:.1f}" '
                    f'text-anchor="middle" font-size="8.5" font-weight="bold" fill="#0f766e">{esc}</text>',
                ]
            )
            extra_segs.append((px, py, tx, ty))
            pills_by_net[net].append((rx, ry, rx + pw, ry + 14.0))

    if not extra_wire_lines:
        return svg, ()
    inject = "\n".join(['  <g class="wires">', *extra_wire_lines, "  </g>"]) + "\n"
    out = expand_viewbox_for_texts(svg.replace("</svg>", inject + "</svg>", 1))
    return out, tuple(extra_segs)


def apply_parallel_fold_postprocess(
    original_module: Module,
    snapshot: PassSnapshot,
    compiled: CompiledSchematic,
    groups: tuple[ParallelFoldGroup, ...],
    *,
    config: FlowConfig | None = None,
) -> tuple[PassSnapshot, CompiledSchematic]:
    """Expand ``pin_coords`` for folded members, annotate SVG badges, and re-audit against original module."""
    if not groups:
        return snapshot, compiled

    cfg = config or FlowConfig()
    annotated_svg = annotate_folded_svg(compiled.svg, groups, label_style=cfg.label_style)
    annotated_svg, extra_segs = _ensure_folded_pin_closure(original_module, snapshot, annotated_svg, groups)
    updated_snap = (
        replace(snapshot, wire_segments=tuple([*snapshot.wire_segments, *extra_segs]))
        if extra_segs
        else snapshot
    )

    expanded_pins: dict[tuple[str, str], tuple[float, float]] = dict(compiled.pin_coords)
    placed_dev_map = dict(snapshot.placed_devs)
    for grp in groups:
        leader_sym = placed_dev_map.get(grp.leader_ref)
        if leader_sym is None:
            continue
        for member_ref in grp.member_refs[1:]:
            for pname, coord in leader_sym.pins.items():
                expanded_pins[(member_ref, pname)] = coord

    prelim = replace(compiled, svg=annotated_svg, pin_coords=expanded_pins)
    report = evaluate_compiled_schematic(
        prelim,
        original_module,
        device_bboxes=[s.bbox for _, s in updated_snap.placed_devs],
        config=cfg,
        snapshot=updated_snap,
    )
    final_metrics = apply_score_to_metrics(prelim.metrics, report)
    final_svg = re.sub(
        r"(score:\s*)-?\d+\.\d+",
        rf"\g<1>{final_metrics.layout_score:.1f}",
        annotated_svg,
        count=1,
    )
    final_compiled = replace(prelim, svg=final_svg, metrics=final_metrics)
    final_snap = replace(
        updated_snap,
        parallel_fold_groups=groups,
        svg=final_svg,
        score_report=report,
    )
    return final_snap, final_compiled
