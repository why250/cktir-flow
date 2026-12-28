"""Monochrome textbook SVG renderer consuming SketchGeometryLock (Lambda = 10*Z^2)."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from xml.sax.saxutils import escape

from cktir.model import Device, Module
from cktir.schematic import CompiledSchematic

from ..layer_a.bus import fold_module_arrays
from .guard import compute_sketch_layout_metrics
from .labels import format_math_text_svg, solve_cohort_labels
from .style import TEXTBOOK_STYLE, StyleProfile, format_plain_text_svg, resolve_style_profile, stroke_attrs
from .symbols import render_symbol_svg
from .types import LabelPlacement, Point, Segment, SketchGeometryLock

_S = TEXTBOOK_STYLE
_PASSIVE_VALUE_KEYS: dict[str, tuple[str, ...]] = {
    "res": ("value", "r"),
    "r": ("value", "r"),
    "cap": ("value", "c"),
    "c": ("value", "c"),
    "ind": ("value", "l"),
    "l": ("value", "l"),
}


def _passive_value_text(dev: Device) -> str:
    """Return compact textbook value string for passive devices (e.g. '2pF', '10kΩ')."""
    k = str(dev.kind).lower()
    keys = _PASSIVE_VALUE_KEYS.get(k)
    if not keys or not dev.params:
        return ""
    params_ci = {str(pk).lower(): str(pv).strip() for pk, pv in dev.params.items()}
    raw = next((params_ci[pk] for pk in keys if params_ci.get(pk)), "")
    if not raw or any(ch in raw for ch in ("{", "}", "=")):
        return ""
    if k in ("res", "r") and not raw.endswith(("Ω", "ohm", "OHM")):
        raw = f"{raw}Ω"
    elif k in ("cap", "c") and not raw.endswith(("F", "f")):
        raw = f"{raw}F"
    elif k in ("ind", "l") and not raw.endswith(("H", "h")):
        raw = f"{raw}H"
    return raw


def _merge_colinear_segments(segs: tuple[Segment, ...]) -> list[Segment]:
    """Merge adjacent/overlapping colinear orthogonal segments into minimal spans."""
    horiz: dict[int, list[tuple[int, int]]] = defaultdict(list)
    vert: dict[int, list[tuple[int, int]]] = defaultdict(list)
    diag: list[Segment] = []
    for x1, y1, x2, y2 in segs:
        if x1 == x2 and y1 == y2:
            continue
        if y1 == y2:
            horiz[y1].append((min(x1, x2), max(x1, x2)))
        elif x1 == x2:
            vert[x1].append((min(y1, y2), max(y1, y2)))
        else:
            diag.append((x1, y1, x2, y2))

    def _coalesce(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
        merged: list[tuple[int, int]] = []
        for lo, hi in sorted(intervals):
            if merged and lo <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
            else:
                merged.append((lo, hi))
        return merged

    out: list[Segment] = []
    for y in sorted(horiz):
        out.extend((lo, y, hi, y) for lo, hi in _coalesce(horiz[y]))
    for x in sorted(vert):
        out.extend((x, lo, x, hi) for lo, hi in _coalesce(vert[x]))
    out.extend(diag)
    return out


def _compute_degree3_junctions(segs: list[Segment], pin_pts: set[Point] | frozenset[Point] = frozenset()) -> set[Point]:
    """Return lattice points with confirmed conductor branch degree >= 3 (including pin leads)."""
    deg: dict[Point, int] = defaultdict(int)
    pts: set[Point] = set(pin_pts)
    for pt in pin_pts:
        deg[pt] += 1
    for x1, y1, x2, y2 in segs:
        deg[(x1, y1)] += 1
        deg[(x2, y2)] += 1
        pts.add((x1, y1))
        pts.add((x2, y2))
    for px, py in pts:
        for x1, y1, x2, y2 in segs:
            if y1 == y2 == py and min(x1, x2) < px < max(x1, x2) or x1 == x2 == px and min(y1, y2) < py < max(y1, y2):
                deg[(px, py)] += 2
    out = {pt for pt, d in deg.items() if d >= 3}
    for hx1, hy1, hx2, hy2 in segs:
        if hy1 != hy2:
            continue
        lo_x, hi_x = min(hx1, hx2), max(hx1, hx2)
        for vx1, vy1, vx2, vy2 in segs:
            if vx1 == vx2 and lo_x < vx1 < hi_x and min(vy1, vy2) < hy1 < max(vy1, vy2):
                out.add((vx1, hy1))
    return out


def _compute_viewbox(lock: SketchGeometryLock, labels: tuple[LabelPlacement, ...]) -> tuple[int, int, int, int]:
    if lock.viewbox != (0, 0, 0, 0):
        return lock.viewbox
    xs: list[int] = []
    ys: list[int] = []
    for e in lock.elements:
        xs.extend((e.keepout[0], e.keepout[2]))
        ys.extend((e.keepout[1], e.keepout[3]))
    for _, segs in lock.wires:
        for x1, y1, x2, y2 in segs:
            xs.extend((x1, x2))
            ys.extend((y1, y2))
    for r in lock.rails:
        xs.extend(r.x_span)
        ys.extend((r.y - 12, r.y + 18))
    for _, a, b in lock.stubs:
        xs.extend((a[0], b[0]))
        ys.extend((a[1], b[1]))
    for m in lock.markers:
        xs.extend((m.anchor[0], m.tip[0] - 9, m.tip[0] + 9))
        ys.extend((m.anchor[1], m.tip[1], m.tip[1] + (12 if m.role == "ground" else 0)))
    for lb in labels:
        if lb.bbox != (0, 0, 0, 0):
            xs.extend((lb.bbox[0], lb.bbox[2]))
            ys.extend((lb.bbox[1], lb.bbox[3]))
    if not xs:
        return (0, 0, 200, 200)
    pad = 24
    return (min(xs) - pad, min(ys) - pad, max(xs) - min(xs) + 2 * pad, max(ys) - min(ys) + 2 * pad)


def _format_dc_voltage(v: float) -> str:
    av = abs(v)
    return "0V" if av == 0.0 else (f"{v * 1e6:.0f}uV" if av < 1e-3 else (f"{v * 1e3:.0f}mV" if av < 1.0 else f"{v:.2f}V"))


def _recolor(svg_frag: str, st: StyleProfile) -> str:
    if st == TEXTBOOK_STYLE:
        return svg_frag
    return svg_frag.replace(TEXTBOOK_STYLE.fg, "\x00FG\x00").replace(TEXTBOOK_STYLE.bg, st.bg).replace("\x00FG\x00", st.fg)


def render_sketch_svg(
    module: Module, lock: SketchGeometryLock, *, dc_op: Mapping[str, float] | None = None, show_values: bool = False,
    style: StyleProfile = TEXTBOOK_STYLE, theme: str | None = None, instance_prefix: str = "",
) -> CompiledSchematic:
    """Render ``lock`` to high-contrast textbook or themed SVG passing zero-trust audit."""
    st = resolve_style_profile(theme) if theme is not None else style
    module = fold_module_arrays(module)
    passive_vals: dict[str, str] = {}
    for e in lock.elements:
        dev = module.devices.get(e.ref)
        if dev is not None and (v := _passive_value_text(dev)):
            passive_vals[e.ref] = v

    port_nets = frozenset(module.ports)
    by_owner: dict[str, LabelPlacement] = {lp.owner: lp for lp in lock.labels}
    ground_nets = {r.net for r in lock.rails if r.role == "ground"} | {m.net for m in lock.markers if m.role == "ground"}
    required = {
        *(e.ref for e in lock.elements if e.kind.lower() not in ("port", "power", "ground", "vdd", "vss", "gnd")),
        *(f"port:{e.ref}" for e in lock.elements if e.kind.lower() == "port"),
        *(f"stub:{i}" for i in range(len(lock.stubs))),
        *(f"route:{i}" for i in range(len(lock.route_labels))),
        *(f"rail:{i}" for i, r in enumerate(lock.rails) if not (r.role == "ground" and len(ground_nets) == 1)),
        *(f"marker:{i}" for i, m in enumerate(lock.markers) if m.role != "no_connect" and not (m.role == "ground" and len(ground_nets) == 1)),
    }
    if not (lock.labels and required <= by_owner.keys()):
        solved = solve_cohort_labels(lock, device_values=passive_vals, port_nets=port_nets)
        by_owner = {lp.owner: lp for lp in solved}
        by_owner.update({lp.owner: lp for lp in lock.labels})
    all_labels = tuple(by_owner.values())
    vx, vy, vw, vh = _compute_viewbox(lock, all_labels)
    implicit_set = {(ref, pin) for ref, pin, _ in lock.implicit_ties}

    pin_coords: dict[tuple[str, str], tuple[float, float]] = {}
    elem_by_ref = {e.ref: e for e in lock.elements}
    for e in lock.elements:
        if e.kind.lower() in ("port", "power", "ground", "vdd", "vss", "gnd"):
            continue
        owner_key = f"inst:{e.ref}" if e.is_instance else e.ref
        for pname, (px, py) in e.pins:
            if (e.ref, pname) not in implicit_set:
                pin_coords[(owner_key, pname)] = (float(px), float(py))

    rail_nets = {r.net for r in lock.rails}
    wire_paths: list[str] = []
    net_segs: dict[str, list[Segment]] = defaultdict(list)
    pin_pts_by_net: dict[str, set[Point]] = defaultdict(set)
    for e in lock.elements:
        if e.kind.lower() in ("port", "power", "ground", "vdd", "vss", "gnd"):
            continue
        pmap = module.instances[e.ref].pin_bindings if (e.is_instance and e.ref in module.instances) else (module.devices[e.ref].pins if e.ref in module.devices else {})
        for pname, pt in e.pins:
            if (pnet := pmap.get(pname)):
                pin_pts_by_net[pnet].add(pt)
    w_stroke = stroke_attrs(st.stroke_wire, style=st)
    for net, segs in lock.wires:
        net_segs[net].extend(segs)
        if net in rail_nets:
            continue
        merged = _merge_colinear_segments(segs)
        if not merged:
            continue
        d_str = " ".join(f"M {x1} {y1} L {x2} {y2}" for x1, y1, x2, y2 in merged)
        wire_paths.append(f'<path class="wire" data-net="{escape(net)}" d="{d_str}" {w_stroke}/>')
    for net, (ax, ay), (tx, ty) in lock.stubs:
        net_segs[net].append((ax, ay, tx, ty))
    for m in lock.markers:
        if m.role != "no_connect":
            net_segs[m.net].append((m.anchor[0], m.anchor[1], m.tip[0], m.tip[1]))
    for r in lock.rails:
        net_segs[r.net].append((r.x_span[0], r.y, r.x_span[1], r.y))
        for tref, tpin in r.taps:
            if (el := elem_by_ref.get(tref)) is not None and (pt := dict(el.pins).get(tpin)) is not None and pt[1] != r.y:
                net_segs[r.net].append((pt[0], pt[1], pt[0], r.y))
    power_bars = [(min(r.x_span), max(r.x_span), r.y) for r in lock.rails if r.role == "power"]
    junction_pts: set[Point] = set()
    for net, segs in net_segs.items():
        for jx, jy in _compute_degree3_junctions(_merge_colinear_segments(tuple(segs)), pin_pts_by_net.get(net, frozenset())):
            if not any(by == jy and bx1 <= jx <= bx2 for bx1, bx2, by in power_bars):
                junction_pts.add((jx, jy))

    junc_svg = "".join(
        f'<circle cx="{jx}" cy="{jy}" r="{st.junction_radius:g}" fill="{st.fg}"/>' for jx, jy in sorted(junction_pts)
    )

    explicit_true_nets = {lock.stubs[i][0] for i, fl in enumerate(lock.stub_port_circles) if i < len(lock.stubs) and fl is True}
    emitted_port_circles = {e.ref for e in lock.elements if e.kind.lower() == "port"}
    stub_svg_parts: list[str] = []
    for idx, (net, (ax, ay), (tx, ty)) in enumerate(lock.stubs):
        lp = by_owner[f"stub:{idx}"]
        lbl_svg = _recolor(format_math_text_svg(lp.text, "net", x=lp.x, y=lp.y, anchor=lp.anchor, data_attr="data-net"), st)
        fl = lock.stub_port_circles[idx] if idx < len(lock.stub_port_circles) else None
        show_circle = net in port_nets and fl is not False and (fl is True or (net not in explicit_true_nets and net not in emitted_port_circles))
        if show_circle:
            emitted_port_circles.add(net)
        p_dot = f'<circle class="port-terminal" cx="{tx}" cy="{ty}" r="{st.port_radius:g}" {stroke_attrs(st.stroke_passive, fill=st.bg, style=st)}/>' if show_circle else ""
        stub_svg_parts.append(
            f'<g class="net-stub" data-net="{escape(net)}"><line x1="{ax}" y1="{ay}" x2="{tx}" y2="{ty}" {w_stroke}/>{p_dot}{lbl_svg}</g>'
        )

    rail_svg_parts: list[str] = []
    wire_map = dict(lock.wires)
    for idx, r in enumerate(lock.rails):
        cls = "power-rail" if r.role == "power" else "rail ground"
        bus_seg = (r.x_span[0], r.y, r.x_span[1], r.y)
        tap_segs: list[Segment] = [s for s in wire_map.get(r.net, ()) if s != bus_seg]
        for tref, tpin in r.taps:
            el = elem_by_ref.get(tref)
            if el is not None and (pt := dict(el.pins).get(tpin)) is not None and pt[1] != r.y:
                tap_segs.append((pt[0], pt[1], pt[0], r.y))
        merged_taps = _merge_colinear_segments(tuple(tap_segs))
        tap_d = " ".join(f"M {x1} {y1} L {x2} {y2}" for x1, y1, x2, y2 in merged_taps)
        bus_stroke = stroke_attrs(st.stroke_power_bar if r.role == "power" else st.stroke_wire, style=st)
        bus_el = f'<path d="M {bus_seg[0]} {bus_seg[1]} L {bus_seg[2]} {bus_seg[3]}" {bus_stroke}/>'
        tap_el = f'<path d="{tap_d}" {w_stroke}/>' if tap_d else ""
        gnd_glyph = (
            ""
            if r.role == "power"
            else f'<path d="M {r.marker_x} {r.y} L {r.marker_x} {r.y + 6}" {w_stroke}/>'
            f'<path d="M {r.marker_x - 8} {r.y + 6} L {r.marker_x + 8} {r.y + 6} '
            f'M {r.marker_x - 5} {r.y + 10.5} L {r.marker_x + 5} {r.y + 10.5} '
            f'M {r.marker_x - 2.2} {r.y + 15} L {r.marker_x + 2.2} {r.y + 15}" {stroke_attrs(st.stroke_ground, style=st)}/>'
        )
        lbl_svg = ""
        if (lp := by_owner.get(f"rail:{idx}")) is not None:
            lbl_svg = _recolor(format_math_text_svg(lp.text, "power", x=lp.x, y=lp.y, anchor=lp.anchor, data_attr="data-net"), st)
        rail_svg_parts.append(f'<g class="{cls}" data-net="{escape(r.net)}">{bus_el}{tap_el}{gnd_glyph}{lbl_svg}</g>')

    marker_svg_parts: list[str] = []
    for idx, m in enumerate(lock.markers):
        (ax, ay), (tx, ty) = m.anchor, m.tip
        if m.role == "no_connect":
            marker_svg_parts.append(
                f'<g class="no-connect" data-net="{escape(m.net)}">'
                f'<path d="M {ax - 4} {ay - 4} L {ax + 4} {ay + 4} M {ax - 4} {ay + 4} L {ax + 4} {ay - 4}" '
                f'{stroke_attrs(st.stroke_passive, style=st)}/></g>'
            )
            continue
        cls = "power-flag" if m.role == "power" else "ground-flag"
        lead = f'<path d="M {ax} {ay} L {tx} {ty}" {w_stroke}/>'
        glyph = (
            f'<path d="M {tx - 8} {ty} L {tx + 8} {ty}" {stroke_attrs(st.stroke_power_bar, style=st)}/>'
            if m.role == "power"
            else f'<path d="M {tx - 8} {ty} L {tx + 8} {ty} M {tx - 5} {ty + 4.5} L {tx + 5} {ty + 4.5} '
            f'M {tx - 2.2} {ty + 9} L {tx + 2.2} {ty + 9}" {stroke_attrs(st.stroke_ground, style=st)}/>'
        )
        lbl_svg = ""
        if (lp := by_owner.get(f"marker:{idx}")) is not None:
            lbl_svg = _recolor(format_math_text_svg(lp.text, "power", x=lp.x, y=lp.y, anchor=lp.anchor, data_attr="data-net"), st)
        marker_svg_parts.append(f'<g class="{cls}" data-net="{escape(m.net)}">{lead}{glyph}{lbl_svg}</g>')

    dev_svg_parts: list[str] = []
    port_svg_parts: list[str] = []
    for e in lock.elements:
        if e.kind.lower() == "port":
            lp = by_owner[f"port:{e.ref}"]
            lbl_svg = _recolor(format_math_text_svg(lp.text, "port", x=lp.x, y=lp.y, anchor=lp.anchor, data_attr="data-port"), st)
            port_svg_parts.append(
                f'<g class="port" data-net="{escape(e.ref)}"><circle cx="{e.x}" cy="{e.y}" r="{st.port_radius:g}" '
                f'{stroke_attrs(st.stroke_passive, fill=st.bg, style=st)}/>{lbl_svg}</g>'
            )
            continue
        inst = module.instances.get(e.ref) if e.is_instance else None
        dev = module.devices.get(e.ref) if inst is None else None
        tip_bits = [f"{e.ref} ({e.module_name})" if inst is not None else f"{e.ref} ({e.kind})"]
        if dev is not None and dev.params:
            tip_bits.append(" ".join(f"{k}={v}" for k, v in dev.params.items()))
        if dc_op and e.ref in dc_op:
            tip_bits.append(f"dc={dc_op[e.ref]:.4g}")
        dev_svg_parts.append(_recolor(render_symbol_svg(e, tooltip=" | ".join(tip_bits), pin_nets=inst.pin_bindings if inst is not None else None), st))
        if show_values and dev is not None and dev.params and e.ref not in passive_vals:
            val_s = " ".join(f"{k}={v}" for k, v in list(dev.params.items())[:2])
            dev_svg_parts.append(
                f'<text x="{e.x}" y="{e.keepout[3] + 12}" text-anchor="middle" '
                f'font-family="{st.font_family}" font-size="8" fill="{st.value_fg}">{escape(val_s)}</text>'
            )

    lbl_svg_parts: list[str] = []
    for lp in all_labels:
        if lp.role == "device":
            lbl_svg_parts.append(_recolor(format_math_text_svg(lp.text, "device", x=lp.x, y=lp.y, anchor=lp.anchor), st))
            if (pval := passive_vals.get(lp.owner)):
                lbl_svg_parts.append(format_plain_text_svg(pval, x=lp.x, y=lp.y + 13, anchor=lp.anchor, style=st))
        elif lp.owner.startswith("route:"):
            lbl_svg_parts.append(_recolor(format_math_text_svg(lp.text, "net", x=lp.x, y=lp.y, anchor=lp.anchor), st))

    badge_parts: list[str] = []
    seen_dc: set[str] = set()
    dc_map: dict[str, float] = {}
    if dc_op:
        pfx = f"{instance_prefix.rstrip('.').lower()}." if instance_prefix.strip(".") else ""
        for k, v in sorted(dc_op.items()):
            kl = k.lower()
            if pfx and kl.startswith(pfx):
                dc_map[k[len(pfx):].lower()] = float(v)
            elif not pfx or "." not in k:
                dc_map.setdefault(kl, float(v))

    def _add_badge(net_k: str, lx: float, ly: float, anc: str) -> None:
        kl = net_k.lower()
        if kl in seen_dc or kl not in dc_map:
            return
        seen_dc.add(kl)
        txt = _format_dc_voltage(dc_map[kl])
        bw = max(28, int(len(txt) * 5.8 + 8))
        bx, by = (lx if anc == "start" else (lx - bw if anc == "end" else lx - bw / 2)), ly + 4
        badge_parts.append(f'<g class="dc-op-badge" data-dc-net="{escape(net_k)}"><rect x="{bx:.1f}" y="{by:.1f}" width="{bw}" height="12" rx="3" fill="{st.badge_bg}" stroke="{st.badge_border}" stroke-width="0.8"/><text x="{bx + bw / 2:.1f}" y="{by + 9.2:.1f}" text-anchor="middle" font-family="{st.font_family}" font-size="8.5" font-weight="700" fill="{st.badge_fg}">{escape(txt)}</text></g>')

    for lp in (all_labels if dc_map else ()):
        if lp.role in ("net", "port"):
            _add_badge(lp.text, lp.x, lp.y, lp.anchor)
    for net, segs in (lock.wires if dc_map else ()):
        if net.lower() in dc_map and net.lower() not in seen_dc and segs:
            x1, y1, x2, y2 = max(segs, key=lambda s: abs(s[2] - s[0]) + abs(s[3] - s[1]))
            _add_badge(net, (x1 + x2) / 2, (y1 + y2) / 2, "middle")
    dc_grp = f'<g class="dc-op-badges">{"".join(badge_parts)}</g>' if badge_parts else ""
    theme_attr = "classic" if st.name == "textbook-v1" else st.name
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{vw}" height="{vh}" viewBox="{vx} {vy} {vw} {vh}" data-theme="{escape(theme_attr)}">'
        f'<rect x="{vx}" y="{vy}" width="{vw}" height="{vh}" fill="{st.bg}"/>'
        f'<g class="wires">{"".join(wire_paths)}{junc_svg}</g>'
        f'{"".join(stub_svg_parts)}{"".join(rail_svg_parts)}{"".join(marker_svg_parts)}'
        f'{"".join(dev_svg_parts)}{"".join(port_svg_parts)}'
        f'<g class="labels">{"".join(lbl_svg_parts)}</g>{dc_grp}</svg>'
    )
    metrics = compute_sketch_layout_metrics(module, lock, labels=all_labels, viewbox=(vx, vy, vw, vh))
    return CompiledSchematic(svg=svg.replace("Ω", "&#937;"), pin_coords=pin_coords, metrics=metrics, solver_used="sketch")
