"""Layer B — P6 SVG emission helpers: semantic net tagging, power rails, CrossingStyle.BRIDGE, and viewBox."""
from __future__ import annotations

import math
import re
from collections.abc import Sequence
from html import escape

from cktir.schematic.api import parse_svg_path_segments as _parse_svg_path_segments

from ..layer_a.primitives import draw_power_flag
from ..layer_a.primitives import power_flag_bbox as _power_flag_bbox
from ..layer_c.ortho_router import segment_hits_box as _segment_hits_box
from ..layer_d.visual_audit import text_fragment_extents

_ATTR_NUM_RE = re.compile(r'\b(x|y|x1|y1|x2|y2|cx|cy|width|height)="(-?\d+(?:\.\d+)?)"')
_POINTS_RE = re.compile(r'\bpoints="([^"]+)"')
_PATH_D_RE = re.compile(r'\bd="([^"]+)"')
_DATA_NET_RE = re.compile(r'\bdata-net="([^"]+)"')
_CLOCK_NET_RE = re.compile(r"^(?:clk|clock|phi\d*|rst|reset|en_clk|clkp|clkn|clkb)(?:_|\d|$)", re.IGNORECASE)
_BUS_NET_RE = re.compile(r"(?:\[\d+\]|<\d+>|_\d+$|[a-zA-Z]\d+$)")


def classify_net_role(
    net: str,
    *,
    power_rails: set[str],
    ground_rails: set[str],
    bus_nets: set[str] | None = None,
) -> str:
    """Classify a net name into one of: power, ground, clock, bus, or signal."""
    if net in power_rails:
        return "power"
    if net in ground_rails:
        return "ground"
    if _CLOCK_NET_RE.match(net):
        return "clock"
    if bus_nets and net in bus_nets:
        return "bus"
    if len(net) >= 3 and _BUS_NET_RE.search(net) and not net.lower().startswith(("n", "net", "node")):
        return "bus"
    return "signal"


def tag_wire_svg_lines(svg_lines: list[str], net: str, net_class: str) -> list[str]:
    """Attach semantic data-net and data-net-class attributes to emitted wire SVG elements."""
    attr = f' data-net="{escape(net)}" data-net-class="{escape(net_class)}"'
    tagged: list[str] = []
    for line in svg_lines:
        if "data-net=" in line:
            tagged.append(line)
        elif ("<path " in line or "<circle " in line) and "/>" in line:
            tagged.append(line.replace("/>", f"{attr}/>", 1))
        elif "<text " in line:
            tagged.append(line.replace("<text ", f"<text{attr} ", 1))
        else:
            tagged.append(line)
    return tagged


def _box_intersects_any(
    box: tuple[float, float, float, float],
    obstacles: list[tuple[float, float, float, float]],
) -> bool:
    bx1, by1, bx2, by2 = box
    return any(not (bx2 <= ox1 or ox2 <= bx1 or by2 <= oy1 or oy2 <= by1) for ox1, oy1, ox2, oy2 in obstacles)


def _rebuild_path_with_hops(
    segs: list[tuple[float, float, float, float]],
    hops_by_seg: dict[int, list[float]],
    *,
    hop_radius: float = 4.0,
) -> str:
    parts: list[str] = []
    r = hop_radius
    hr = hop_radius * 0.5
    for idx, (x1, y1, x2, y2) in enumerate(segs):
        xs = hops_by_seg.get(idx)
        if not xs or abs(y1 - y2) > 1e-6:
            parts.append(f"M {x1:.1f} {y1:.1f} L {x2:.1f} {y2:.1f}")
            continue
        forward = x2 >= x1
        ordered = sorted(xs) if forward else sorted(xs, reverse=True)
        pts: list[tuple[float, float]] = [(x1, y1)]
        for cx in ordered:
            if forward:
                pts.extend(
                    [
                        (cx - r, y1),
                        (cx - hr, y1 - r),
                        (cx + hr, y1 - r),
                        (cx + r, y1),
                    ]
                )
            else:
                pts.extend(
                    [
                        (cx + r, y1),
                        (cx + hr, y1 - r),
                        (cx - hr, y1 - r),
                        (cx - r, y1),
                    ]
                )
        pts.append((x2, y2))
        seg_str = f"M {pts[0][0]:.1f} {pts[0][1]:.1f}" + "".join(
            f" L {px:.1f} {py:.1f}" for px, py in pts[1:]
        )
        parts.append(seg_str)
    return " ".join(parts)


def apply_bridge_hops_to_wires(
    wires_svg: list[str],
    *,
    obstacles: list[tuple[float, float, float, float]],
    clearance: float = 10.0,
    hop_radius: float = 4.0,
) -> list[str]:
    """Rewrite safe orthogonal non-connecting wire crossings into M/L micro-bridge hops."""
    parsed: list[tuple[int, str, list[tuple[float, float, float, float]]]] = []
    vert_segs: list[tuple[str, float, float, float]] = []

    for line_idx, line in enumerate(wires_svg):
        if "<path " not in line:
            continue
        d_m = _PATH_D_RE.search(line)
        if not d_m:
            continue
        n_m = _DATA_NET_RE.search(line)
        net = n_m.group(1) if n_m else f"__anon_{line_idx}"
        segs = _parse_svg_path_segments(d_m.group(1))
        parsed.append((line_idx, net, segs))
        for x1, y1, x2, y2 in segs:
            if abs(x1 - x2) < 1e-6 and abs(y1 - y2) >= 2.0 * clearance:
                lo_y, hi_y = (y1, y2) if y1 <= y2 else (y2, y1)
                vert_segs.append((net, x1, lo_y, hi_y))

    if not vert_segs:
        return wires_svg

    out = list(wires_svg)
    for line_idx, net, segs in parsed:
        hops_by_seg: dict[int, list[float]] = {}
        for s_idx, (x1, y1, x2, y2) in enumerate(segs):
            if abs(y1 - y2) > 1e-6:
                continue
            lo_x, hi_x = (x1, x2) if x1 <= x2 else (x2, x1)
            if hi_x - lo_x < 2.0 * clearance:
                continue
            cand_xs: list[float] = []
            for v_net, vx, vy1, vy2 in vert_segs:
                if v_net == net:
                    continue
                if not (lo_x + clearance <= vx <= hi_x - clearance):
                    continue
                if not (vy1 + clearance <= y1 <= vy2 - clearance):
                    continue
                hop_box = (vx - hop_radius - 1.5, y1 - hop_radius - 1.5, vx + hop_radius + 1.5, y1 + 1.5)
                if _box_intersects_any(hop_box, obstacles):
                    continue
                cand_xs.append(vx)
            if cand_xs:
                # Filter out crossings too close to each other to avoid overlapping hops
                accepted: list[float] = []
                for vx in sorted(set(round(x, 2) for x in cand_xs)):
                    if not accepted or vx - accepted[-1] >= 2.0 * hop_radius + 4.0:
                        accepted.append(vx)
                if accepted:
                    hops_by_seg[s_idx] = accepted
        if hops_by_seg:
            new_d = _rebuild_path_with_hops(segs, hops_by_seg, hop_radius=hop_radius)
            out[line_idx] = _PATH_D_RE.sub(f'd="{new_d}"', out[line_idx], count=1)
    return out


def render_vdd_safe_power_rails(
    power_pins: dict[str, list[tuple[float, float]]],
    *,
    obstacles: list[tuple[float, float, float, float]],
    other_pins: list[tuple[float, float]],
    flag_bboxes: list[tuple[float, float, float, float]],
    vdd_label_boxes: list[tuple[float, float, float, float]],
    min_active_y: float | None,
    local_rail_span_threshold: float = 420.0,
    max_power_rail_drop: float = 0.0,
    text_obstacles: list[tuple[float, float, float, float]] = (),
) -> list[str]:
    """Render unified power rails with semantic data-net/data-net-class tags and record label obstacles."""
    lines: list[str] = []
    for net, pts in sorted(power_pins.items()):
        uniq = list(dict.fromkeys(pts))
        if len(uniq) >= 2:
            rail_y = min(p[1] for p in uniq) - 24.0
            if min_active_y is not None:
                rail_y = min(rail_y, min_active_y - 16.0)
            bus_pts: list[tuple[float, float]] = []
            flag_pts: list[tuple[float, float]] = []
            for px, py in uniq:
                hits_obs = any(
                    _segment_hits_box(
                        px,
                        py,
                        px,
                        rail_y,
                        b,
                        inset=(10.0 if (b[0] - 2.0 <= px <= b[2] + 2.0 and b[1] - 2.0 <= py <= b[3] + 2.0) else 1.0),
                    )
                    for b in obstacles
                )
                hits_text = any(
                    _segment_hits_box(px, py, px, rail_y, tb, inset=0.0)
                    for tb in text_obstacles
                    if not (tb[0] - 2.0 <= px <= tb[2] + 2.0 and tb[1] - 2.0 <= py <= tb[3] + 2.0)
                )
                hits_pin = any(
                    abs(ox - px) <= 1.5
                    and (min(py, rail_y) - 1.5 <= oy <= max(py, rail_y) + 1.5)
                    and math.hypot(ox - px, oy - py) > 1.5
                    for ox, oy in other_pins
                )
                too_far = max_power_rail_drop > 0.0 and (py - rail_y) > max_power_rail_drop
                if hits_obs or hits_text or hits_pin or too_far:
                    flag_pts.append((px, py))
                else:
                    bus_pts.append((px, py))
            if len(bus_pts) >= 2:
                sorted_bus = sorted(bus_pts, key=lambda p: p[0])
                clusters: list[list[tuple[float, float]]] = [[sorted_bus[0]]]
                for pt in sorted_bus[1:]:
                    if pt[0] - clusters[-1][-1][0] > local_rail_span_threshold:
                        clusters.append([pt])
                    else:
                        clusters[-1].append(pt)
                for cl in clusters:
                    if len(cl) < 2:
                        flag_pts.extend(cl)
                        continue
                    min_x = min(p[0] for p in cl) - 18.0
                    max_x = max(p[0] for p in cl) + 18.0
                    mid_x = (min_x + max_x) / 2.0
                    subpaths = [f"M {min_x:.1f} {rail_y:.1f} L {max_x:.1f} {rail_y:.1f}"]
                    for px, py in cl:
                        subpaths.append(f"M {px:.1f} {py:.1f} L {px:.1f} {rail_y:.1f}")
                    lines.append(
                        f'    <path d="{" ".join(subpaths)}" data-net="{escape(net)}" data-net-class="power" '
                        f'fill="none" stroke="#dc2626" stroke-width="2.2" stroke-linecap="butt" stroke-linejoin="miter"/>'
                    )
                    text_y = rail_y - 7.0
                    lines.append(
                        f'    <text data-net="{escape(net)}" data-net-class="power" x="{mid_x:.1f}" y="{text_y:.1f}" '
                        f'text-anchor="middle" font-size="11" font-weight="bold" fill="#dc2626">{escape(net)}</text>'
                    )
                    half_w = max(18.0, len(net) * 4.5 + 8.0)
                    vdd_label_boxes.append((mid_x - half_w, text_y - 14.0, mid_x + half_w, rail_y + 2.0))
            else:
                flag_pts.extend(bus_pts)
            for px, py in flag_pts:
                lines.append(draw_power_flag(px, py, net))
                fb = _power_flag_bbox(px, py)
                flag_bboxes.append(fb)
                vdd_label_boxes.append((fb[0] - 8.0, fb[1] - 8.0, fb[2] + 8.0, fb[3] + 4.0))
        elif uniq:
            px, py = uniq[0]
            lines.append(draw_power_flag(px, py, net))
            fb = _power_flag_bbox(px, py)
            flag_bboxes.append(fb)
            vdd_label_boxes.append((fb[0] - 8.0, fb[1] - 8.0, fb[2] + 8.0, fb[3] + 4.0))
    return lines


def compute_full_extrema_viewbox(
    svg_fragments: list[str],
    bboxes: list[tuple[float, float, float, float]],
    *,
    margin: float = 40.0,
) -> tuple[float, float, float, float]:
    """Scan every emitted SVG path/line/rect/polygon/symbol bbox to guarantee 0 canvas clipping."""
    xs: list[float] = [0.0]
    ys: list[float] = [0.0]
    for b in bboxes:
        xs.extend((b[0], b[2]))
        ys.extend((b[1], b[3]))

    for frag in svg_fragments:
        for d_match in _PATH_D_RE.finditer(frag):
            for x1, y1, x2, y2 in _parse_svg_path_segments(d_match.group(1)):
                xs.extend((x1, x2))
                ys.extend((y1, y2))
        for p_match in _POINTS_RE.finditer(frag):
            for pair in p_match.group(1).split():
                if "," in pair:
                    px_s, py_s = pair.split(",", 1)
                    xs.append(float(px_s))
                    ys.append(float(py_s))
        attrs = dict(_ATTR_NUM_RE.findall(frag))
        if "x1" in attrs and "y1" in attrs:
            xs.append(float(attrs["x1"]))
            ys.append(float(attrs["y1"]))
        if "x2" in attrs and "y2" in attrs:
            xs.append(float(attrs["x2"]))
            ys.append(float(attrs["y2"]))
        if "x" in attrs and "y" in attrs:
            rx = float(attrs["x"])
            ry = float(attrs["y"])
            rw = float(attrs.get("width", "0"))
            rh = float(attrs.get("height", "0"))
            xs.extend((rx, rx + rw))
            ys.extend((ry, ry + rh))
        for tx1, ty1, tx2, ty2 in text_fragment_extents(frag):
            xs.extend((tx1, tx2))
            ys.extend((ty1, ty2))

    min_x = min(0.0, math.floor(min(xs) - margin))
    content_ys = [y for y in ys[1:]] if len(ys) > 1 else ys
    min_content_y = min(content_ys)
    min_y = min(0.0, math.floor(min_content_y - max(margin, 84.0)))
    max_x = max(720.0, math.ceil(max(xs) + margin))
    max_y = max(340.0, math.ceil(max(ys) + margin))
    return (min_x, min_y, max_x - min_x, max_y - min_y)



def select_crossing_stub_candidates(
    wires_svg: list[str],
    net_points: dict[str, list[tuple[float, float]]],
    stubbed_nets: list[str],
    *,
    span_threshold: float,
    budget: int,
) -> frozenset[str]:
    """Identify top non-differential bias/control or high-fanout (>=4) bus nets adding >=4 crossings."""
    from collections import defaultdict

    from cktir.schematic.api import parse_svg_path_segments as _parse_segs

    from ..layer_c.ortho_router import (
        _DIFF_SIGNAL_RE,
        _count_perp_crossings,
        _index_prior_hv,
        _is_bias_or_control_net,
    )

    if budget <= 0 or span_threshold <= 0.0:
        return frozenset()
    net_segs_map: dict[str, list[tuple[float, float, float, float]]] = defaultdict(list)
    for wl in wires_svg:
        if 'data-net="' in wl and 'd="' in wl:
            n_name = wl.split('data-net="', 1)[1].split('"', 1)[0]
            d_str = wl.split('d="', 1)[1].split('"', 1)[0]
            net_segs_map[n_name].extend(_parse_segs(d_str))

    candidates: list[tuple[int, float, str]] = []
    for n_name, n_segs in net_segs_map.items():
        if not n_segs or n_name in stubbed_nets or _DIFF_SIGNAL_RE.match(n_name.strip()):
            continue
        pts_n = net_points.get(n_name, [])
        if len(pts_n) < 2:
            continue
        # Keep same-row multi-gate bias/current-mirror buses (>=3 collinear pins) continuously routed
        row_counts: dict[int, int] = defaultdict(int)
        for _px, py in pts_n:
            row_counts[round(py / 2.0)] += 1
        if max(row_counts.values(), default=0) >= 3:
            continue
        from ..layer_c.route_polish import should_promote_signal_stub

        if not _is_bias_or_control_net(n_name) and len(pts_n) < 4:
            continue
        other_segs = [s for k_n, seg_l in net_segs_map.items() if k_n != n_name for s in seg_l]
        ph_o, pv_o = _index_prior_hv(other_segs)
        nx = _count_perp_crossings(n_segs, ph_o, pv_o) if (ph_o or pv_o) else 0
        xs_n = [pt[0] for pt in pts_n]
        ys_n = [pt[1] for pt in pts_n]
        span_x_n = max(xs_n) - min(xs_n)
        hpwl_n = span_x_n + (max(ys_n) - min(ys_n))
        if should_promote_signal_stub(n_name, pts_n, span_x_n, nx, span_threshold=span_threshold):
            candidates.append((nx, hpwl_n, n_name))
    candidates.sort(key=lambda item: (-item[0], -item[1], item[2]))
    return frozenset(item[2] for item in candidates[:budget])

_OUTPUT_PORT_RE = re.compile(
    r"^(?:[vi]?_?out(?:[pnb+-]?|[_0-9][a-z0-9_+-]*)?|vo[pn+-]?|io[pn+-]?|"
    r"q|qb|qn|q_?bar|y|zn|zb|dout\d*|cout\d*|c_?out\d*|sout\d*|s_?out\d*|"
    r"sum(?:_?bar|\d*)?|carry(?:_?bar|\d*)?|clk_?out\d*|f_?out\d*|p_?out\d*)$",
    re.IGNORECASE,
)


def is_output_port_name(name: str) -> bool:
    """Return True when an untyped SPICE inout port name denotes a schematic output."""
    return bool(_OUTPUT_PORT_RE.match(name.strip()))


def render_safe_ground_flags(
    ground_pins: Sequence[tuple[float, float, str]],
    *,
    all_bboxes: Sequence[tuple[float, float, float, float]],
    all_pin_pts: Sequence[tuple[float, float]],
    flag_bboxes: list[tuple[float, float, float, float]],
) -> list[str]:
    """Emit ground flags, side-jogging horizontally if a downward flag hits another pin."""
    from ..layer_a.primitives import draw_ground_flag

    out: list[str] = []
    for px, py, net in ground_pins:
        fb = (px - 13.0, py + 6.0, px + 13.0, py + 36.0)
        hits_other_pin = any(
            (abs(ox - px) > 1.0 or abs(oy - py) > 1.0)
            and fb[0] - 2.0 <= ox <= fb[2] + 2.0
            and fb[1] - 2.0 <= oy <= fb[3] + 2.0
            for ox, oy in all_pin_pts
        )
        if not hits_other_pin:
            out.append(draw_ground_flag(px, py, net))
            flag_bboxes.append(fb)
            continue
        chosen_gx = px
        chosen_fb = fb
        for dx in (-36.0, 36.0, -28.0, 28.0, -48.0, 48.0):
            gx = px + dx
            cand_fb = (gx - 13.0, py + 6.0, gx + 13.0, py + 36.0)
            if any(
                (abs(ox - px) > 1.0 or abs(oy - py) > 1.0)
                and cand_fb[0] - 2.0 <= ox <= cand_fb[2] + 2.0
                and cand_fb[1] - 2.0 <= oy <= cand_fb[3] + 2.0
                for ox, oy in all_pin_pts
            ):
                continue
            if any(
                cand_fb[0] < ob[2] and cand_fb[2] > ob[0] and cand_fb[1] < ob[3] and cand_fb[3] > ob[1]
                for ob in (*all_bboxes, *flag_bboxes)
            ):
                continue
            chosen_gx = gx
            chosen_fb = cand_fb
            break
        if abs(chosen_gx - px) > 0.5:
            g_svg = draw_ground_flag(chosen_gx, py, net).replace(
                '  <g class="rail ground">\n',
                f'  <g class="rail ground">\n    <line x1="{px:.1f}" y1="{py:.1f}" x2="{chosen_gx:.1f}" y2="{py:.1f}" stroke="#334155" stroke-width="2"/>\n',
                1,
            )
            out.append(g_svg)
        else:
            out.append(draw_ground_flag(px, py, net))
        flag_bboxes.append(chosen_fb)
    return out
