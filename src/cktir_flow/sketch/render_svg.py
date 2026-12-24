"""Monochrome textbook SVG renderer consuming SketchGeometryLock (Lambda = 10*Z^2)."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from xml.sax.saxutils import escape

from cktir.model import Module
from cktir.schematic import CompiledSchematic

from .labels import format_math_text_svg, solve_cohort_labels
from .symbols import render_symbol_svg
from .types import Point, Segment, SketchGeometryLock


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


def _compute_degree3_junctions(segs: list[Segment]) -> set[Point]:
    """Return lattice points with confirmed conductor branch degree >= 3."""
    deg: dict[Point, int] = defaultdict(int)
    pts: set[Point] = set()
    for x1, y1, x2, y2 in segs:
        deg[(x1, y1)] += 1
        deg[(x2, y2)] += 1
        pts.add((x1, y1))
        pts.add((x2, y2))
    for px, py in pts:
        for x1, y1, x2, y2 in segs:
            if y1 == y2 == py and min(x1, x2) < px < max(x1, x2) or x1 == x2 == px and min(y1, y2) < py < max(y1, y2):
                deg[(px, py)] += 2
    return {pt for pt, d in deg.items() if d >= 3}


def _compute_viewbox(lock: SketchGeometryLock) -> tuple[int, int, int, int]:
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
        ys.append(r.y)
    for _, a, b in lock.stubs:
        xs.extend((a[0], b[0]))
        ys.extend((a[1], b[1]))
    if not xs:
        return (0, 0, 200, 200)
    pad = 40
    return (min(xs) - pad, min(ys) - pad, max(xs) - min(xs) + 2 * pad, max(ys) - min(ys) + 2 * pad)


def render_sketch_svg(
    module: Module,
    lock: SketchGeometryLock,
    *,
    dc_op: Mapping[str, float] | None = None,
    show_values: bool = False,
) -> CompiledSchematic:
    """Render ``lock`` to high-contrast monochrome textbook SVG passing zero-trust audit."""
    labels = lock.labels if lock.labels else solve_cohort_labels(lock)
    vx, vy, vw, vh = _compute_viewbox(lock)
    implicit_set = {(ref, pin) for ref, pin, _ in lock.implicit_ties}

    pin_coords: dict[tuple[str, str], tuple[float, float]] = {}
    elem_by_ref = {e.ref: e for e in lock.elements}
    for e in lock.elements:
        if e.kind.lower() in ("port", "power", "ground", "vdd", "vss", "gnd"):
            continue
        for pname, (px, py) in e.pins:
            if (e.ref, pname) not in implicit_set:
                pin_coords[(e.ref, pname)] = (float(px), float(py))

    rail_nets = {r.net for r in lock.rails}
    wire_paths: list[str] = []
    junction_pts: set[Point] = set()
    for net, segs in lock.wires:
        if net in rail_nets:
            continue
        merged = _merge_colinear_segments(segs)
        if not merged:
            continue
        d_str = " ".join(f"M {x1} {y1} L {x2} {y2}" for x1, y1, x2, y2 in merged)
        wire_paths.append(
            f'<path class="wire" data-net="{escape(net)}" d="{d_str}" '
            'fill="none" stroke="#000000" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="miter"/>'
        )
        junction_pts.update(_compute_degree3_junctions(merged))

    junc_svg = "".join(
        f'<circle cx="{jx}" cy="{jy}" r="2.4" fill="#000000"/>' for jx, jy in sorted(junction_pts)
    )

    stub_svg_parts: list[str] = []
    for net, (ax, ay), (tx, ty) in lock.stubs:
        anc = "end" if tx < ax else ("start" if tx > ax else "middle")
        lx = tx - 4 if tx < ax else (tx + 4 if tx > ax else tx)
        ly = ty + 4 if ty == ay else (ty - 4 if ty < ay else ty + 12)
        lbl_svg = format_math_text_svg(net, "net", x=lx, y=ly, anchor=anc, data_attr="data-net")
        stub_svg_parts.append(
            f'<g class="net-stub">'
            f'<line x1="{ax}" y1="{ay}" x2="{tx}" y2="{ty}" stroke="#000000" stroke-width="1.2"/>'
            f"{lbl_svg}</g>"
        )

    rail_svg_parts: list[str] = []
    wire_map = dict(lock.wires)
    for r in lock.rails:
        cls = "power-rail" if r.role == "power" else "rail ground"
        r_segs = list(_merge_colinear_segments(wire_map.get(r.net, ())))
        bus_seg = (r.x_span[0], r.y, r.x_span[1], r.y)
        if bus_seg not in r_segs:
            r_segs.insert(0, bus_seg)
        for tref, tpin in r.taps:
            el = elem_by_ref.get(tref)
            if el is not None:
                pmap = dict(el.pins)
                if tpin in pmap:
                    px, py = pmap[tpin]
                    r_segs.append((px, py, px, r.y))
        d_str = " ".join(f"M {x1} {y1} L {x2} {y2}" for x1, y1, x2, y2 in _merge_colinear_segments(tuple(r_segs)))
        ly = r.y - 8 if r.role == "power" else r.y + 18
        glyph = (
            f'<path d="M {r.marker_x - 8} {r.y} L {r.marker_x + 8} {r.y}" stroke="#000000" stroke-width="2.2"/>'
            if r.role == "power"
            else f'<path d="M {r.marker_x - 8} {r.y + 4} L {r.marker_x + 8} {r.y + 4} '
            f'M {r.marker_x - 5} {r.y + 8} L {r.marker_x + 5} {r.y + 8} '
            f'M {r.marker_x - 2} {r.y + 12} L {r.marker_x + 2} {r.y + 12}" stroke="#000000" stroke-width="1.4"/>'
        )
        lbl_svg = format_math_text_svg(r.net, "power", x=r.marker_x, y=ly, anchor="middle", data_attr="data-net")
        rail_svg_parts.append(
            f'<g class="{cls}">'
            f'<path d="{d_str}" fill="none" stroke="#000000" stroke-width="1.35"/>'
            f"{glyph}{lbl_svg}</g>"
        )

    dev_svg_parts: list[str] = []
    port_svg_parts: list[str] = []
    for e in lock.elements:
        if e.kind.lower() == "port":
            anc = "end" if e.orient == "R0" else "start"
            lx = e.x - 6 if anc == "end" else e.x + 6
            lbl_svg = format_math_text_svg(e.ref, "port", x=lx, y=e.y + 4, anchor=anc, data_attr="data-port")
            port_svg_parts.append(
                f'<g class="port">'
                f'<circle cx="{e.x}" cy="{e.y}" r="3" fill="#ffffff" stroke="#000000" stroke-width="1.35"/>'
                f"{lbl_svg}</g>"
            )
            continue
        dev = module.devices.get(e.ref)
        tip_bits = [f"{e.ref} ({e.kind})"]
        if dev is not None and dev.params:
            tip_bits.append(" ".join(f"{k}={v}" for k, v in dev.params.items()))
        if dc_op and e.ref in dc_op:
            tip_bits.append(f"dc={dc_op[e.ref]:.4g}")
        dev_svg_parts.append(render_symbol_svg(e, tooltip=" | ".join(tip_bits)))
        if show_values and dev is not None and dev.params:
            val_s = " ".join(f"{k}={v}" for k, v in list(dev.params.items())[:2])
            dev_svg_parts.append(
                f'<text x="{e.x}" y="{e.keepout[3] + 12}" text-anchor="middle" '
                f'font-family="sans-serif" font-size="8" fill="#444444">{escape(val_s)}</text>'
            )

    lbl_svg_parts = [
        format_math_text_svg(lp.text, lp.role, x=lp.x, y=lp.y, anchor=lp.anchor) for lp in labels
    ]

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vx} {vy} {vw} {vh}">'
        f'<rect x="{vx}" y="{vy}" width="{vw}" height="{vh}" fill="#ffffff"/>'
        f'<g class="wires">{"".join(wire_paths)}{junc_svg}</g>'
        f'{"".join(stub_svg_parts)}{"".join(rail_svg_parts)}{"".join(dev_svg_parts)}'
        f'{"".join(port_svg_parts)}<g class="labels">{"".join(lbl_svg_parts)}</g></svg>'
    )
    return CompiledSchematic(svg=svg, pin_coords=pin_coords)
