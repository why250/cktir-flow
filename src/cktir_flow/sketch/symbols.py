"""Clean-room monochrome SVG symbol primitives aligned to 10*Z^2 terminals."""
from __future__ import annotations

from collections.abc import Mapping
from xml.sax.saxutils import escape

from ..layer_a.bus import is_vector_bus_name
from .geom_table import resolve_symbol_geometry
from .style import TEXTBOOK_STYLE, stroke_attrs
from .types import Orient, PlacedSketchElement

_ORIENT_TRANSFORM: dict[Orient, str] = {
    "R0": "",
    "MY": " scale(-1,1)",
    "MX": " scale(1,-1)",
    "R90": " rotate(-90)",
    "R180": " rotate(180)",
    "R270": " rotate(90)",
}

_S = TEXTBOOK_STYLE
_WIRE_STROKE = stroke_attrs(_S.stroke_wire)
_BODY_STROKE = stroke_attrs(_S.stroke_body)
_PASSIVE_STROKE = stroke_attrs(_S.stroke_passive)
_BULK_STROKE = stroke_attrs(_S.stroke_bulk)


def _mos_glyph(is_pmos: bool, explicit_bulk: bool) -> str:
    """Emit analog textbook MOSFET glyph (source arrow only, no digital PMOS gate bubble)."""
    parts = [
        f'<path d="M -20 0 L -8 0" {_WIRE_STROKE}/>',
        f'<path d="M -8 -10 L -8 10 M -4 -12 L -4 12" {_BODY_STROKE}/>',
        f'<path d="M -4 -10 L 10 -10 L 10 -20 M -4 10 L 10 10 L 10 20" {_WIRE_STROKE}/>',
    ]
    if is_pmos:
        parts.append(f'<polygon points="-1,-10 5,-13.5 5,-6.5" fill="{_S.fg}"/>')
    else:
        parts.append(f'<polygon points="8,10 2,6.5 2,13.5" fill="{_S.fg}"/>')
    if explicit_bulk:
        parts.append(f'<path d="M -4 0 L 20 0" {_BULK_STROKE}/>')
    return "".join(parts)


def _bjt_glyph(is_pnp: bool) -> str:
    arrow = f'<polygon points="0,-8 6,-11.5 4,-5" fill="{_S.fg}"/>' if is_pnp else f'<polygon points="7,11.5 1,8 4,4.5" fill="{_S.fg}"/>'
    return (
        f'<path d="M -20 0 L -6 0" {_WIRE_STROKE}/>'
        f'<path d="M -6 -11 L -6 11" {_BODY_STROKE}/>'
        f'<path d="M -6 -5 L 10 -13 L 10 -20 M -6 5 L 10 13 L 10 20" {_WIRE_STROKE}/>'
        + arrow
    )


def _passive_glyph(kind: str) -> str:
    if kind in ("res", "resistor", "r"):
        return f'<path d="M 0 -20 L 0 -12 L -5 -10 L 5 -6 L -5 -2 L 5 2 L -5 6 L 5 10 L 0 12 L 0 20" {_PASSIVE_STROKE}/>'
    if kind in ("cap", "capacitor", "varactor", "varicap", "c"):
        return (
            f'<path d="M 0 -20 L 0 -3 M 0 3 L 0 20" {_WIRE_STROKE}/>'
            f'<path d="M -10 -3 L 10 -3 M -10 3 L 10 3" {_BODY_STROKE}/>'
        )
    if kind in ("ind", "inductor", "l"):
        return (
            f'<path d="M 0 -20 L 0 -14 '
            f'C 7.5 -14 7.5 -6.5 0 -6.5 C -3 -6.5 -3 -8.5 0 -8.5 '
            f'C 7.5 -8.5 7.5 -0.5 0 -0.5 C -3 -0.5 -3 -2.5 0 -2.5 '
            f'C 7.5 -2.5 7.5 5.5 0 5.5 C -3 5.5 -3 3.5 0 3.5 '
            f'C 7.5 3.5 7.5 14 0 14 L 0 20" {_PASSIVE_STROKE}/>'
        )
    if kind in ("diode", "d"):
        return f'<path d="M 0 -20 L 0 -6 M -6 -6 L 6 -6 L 0 6 Z M -6 6 L 6 6 M 0 6 L 0 20" {_PASSIVE_STROKE}/>'
    if kind in ("mutual", "k"):
        return (
            f'<path d="M -8 -4 Q 0 -12 8 -4" {_PASSIVE_STROKE}/>'
            f'<polygon points="-9,-3 -5,-6 -6,-2" fill="{_S.fg}"/><polygon points="9,-3 5,-6 6,-2" fill="{_S.fg}"/>'
            f'<circle cx="-6" cy="4" r="1.8" fill="{_S.fg}"/><circle cx="6" cy="4" r="1.8" fill="{_S.fg}"/>'
        )
    if kind in ("vswitch", "sw", "vccs", "vcvs", "cccs", "ccvs"):
        return (
            f'<path d="M 0 -20 L 0 -8 M 0 8 L -6 -6 M 0 8 L 0 20 M -20 -10 L -10 -10 M -20 10 L -10 10" {_WIRE_STROKE}/>'
            f'<path d="M -10 -10 L -10 10 M -10 0 L -4 0" stroke="{_S.fg}" stroke-width="1" stroke-dasharray="2,2" fill="none"/>'
        )
    if kind in ("vsrc", "v"):
        return (
            f'<path d="M 0 -20 L 0 -11 M 0 11 L 0 20 M -3 -5 L 3 -5 M 0 -8 L 0 -2 M -3 5 L 3 5" {_WIRE_STROKE}/>'
            f'<circle cx="0" cy="0" r="11" {stroke_attrs(_S.stroke_passive, fill=_S.bg)}/>'
        )
    return (
        f'<path d="M 0 -20 L 0 -11 M 0 11 L 0 20 M 0 6 L 0 -5" {_WIRE_STROKE}/>'
        f'<circle cx="0" cy="0" r="11" {stroke_attrs(_S.stroke_passive, fill=_S.bg)}/>'
        f'<polygon points="0,-7 -3,-2 3,-2" fill="{_S.fg}"/>'
    )




def _gate_glyph(el: PlacedSketchElement) -> str:
    is_inv = el.symbol_hint == "inv"
    tip = 10 if is_inv else 14
    parts = [
        f'<path d="M -20 0 L -14 0 M {16 if is_inv else 14} 0 L 20 0" {_WIRE_STROKE}/>',
        f'<polygon points="-14,-14 {tip},0 -14,14" {stroke_attrs(_S.stroke_body, fill=_S.bg)}/>',
    ]
    if is_inv:
        parts.append(f'<circle cx="13" cy="0" r="3" {stroke_attrs(_S.stroke_body, fill=_S.bg)}/>')
    sides = dict(el.pin_sides)
    for pname, _ in el.pins:
        if sides.get(pname) == "top":
            parts.append(f'<path d="M 0 -20 L 0 -7" {_WIRE_STROKE}/>')
        elif sides.get(pname) == "bottom":
            parts.append(f'<path d="M 0 7 L 0 20" {_WIRE_STROKE}/>')
    return "".join(parts)


def _subckt_glyph(el: PlacedSketchElement, pin_nets: Mapping[str, str] | None = None) -> str:
    """Emit monochrome hierarchical subcircuit box with inner pin labels and thick bus leads."""
    bx1, by1, bx2, by2 = el.keepout[0] - el.x, el.keepout[1] - el.y, el.keepout[2] - el.x, el.keepout[3] - el.y
    w, h = bx2 - bx1, by2 - by1
    parts = [f'<rect x="{bx1}" y="{by1}" width="{w}" height="{h}" {stroke_attrs(_S.stroke_body, fill=_S.bg)}/>']
    hdr = el.module_name or el.ref
    parts.append(f'<text x="0" y="{by1 + 11}" text-anchor="middle" font-family="{_S.font_family}" font-size="8" font-weight="600" fill="{_S.fg}">{escape(hdr)}</text>')
    sides = dict(el.pin_sides)
    nets = pin_nets or {}
    for pname, (ax, ay) in el.pins:
        lx, ly = ax - el.x, ay - el.y
        side = sides.get(pname, "left")
        sw = f'stroke="{_S.fg}" stroke-width="2.2" fill="none"' if is_vector_bus_name(nets.get(pname, "")) else _WIRE_STROKE
        if side == "left":
            parts.append(f'<path d="M {lx} {ly} L {lx + 6} {ly}" {sw}/>')
            parts.append(f'<text x="{lx + 8}" y="{ly + 2.5}" text-anchor="start" font-family="{_S.font_family}" font-size="7" fill="{_S.fg}">{escape(pname)}</text>')
        elif side == "right":
            parts.append(f'<path d="M {lx} {ly} L {lx - 6} {ly}" {sw}/>')
            parts.append(f'<text x="{lx - 8}" y="{ly + 2.5}" text-anchor="end" font-family="{_S.font_family}" font-size="7" fill="{_S.fg}">{escape(pname)}</text>')
        elif side == "top":
            parts.append(f'<path d="M {lx} {ly} L {lx} {ly + 6}" {sw}/>')
            parts.append(f'<text x="{lx}" y="{ly + 14}" text-anchor="middle" font-family="{_S.font_family}" font-size="6.5" fill="{_S.fg}">{escape(pname)}</text>')
        else:
            parts.append(f'<path d="M {lx} {ly} L {lx} {ly - 6}" {sw}/>')
            parts.append(f'<text x="{lx}" y="{ly - 9}" text-anchor="middle" font-family="{_S.font_family}" font-size="6.5" fill="{_S.fg}">{escape(pname)}</text>')
    return "".join(parts)


def render_symbol_svg(
    el: PlacedSketchElement, *, tooltip: str = "", pin_nets: Mapping[str, str] | None = None,
) -> str:
    """Emit a monochrome SVG group for ``el`` aligned to ``resolve_symbol_geometry``."""
    if el.is_instance:
        title_el = f"<title>{escape(tooltip)}</title>" if tooltip else ""
        if el.symbol_hint in ("inv", "buf"):
            tf = f"translate({el.x},{el.y}){_ORIENT_TRANSFORM[el.orient]}"
            return f'<g class="subckt" data-ref="{escape(el.ref)}" transform="{tf}">{title_el}{_gate_glyph(el)}</g>'
        return f'<g class="subckt" data-ref="{escape(el.ref)}" transform="translate({el.x},{el.y})">{title_el}{_subckt_glyph(el, pin_nets)}</g>'
    resolve_symbol_geometry(el.kind, el.orient, explicit_bulk=el.explicit_bulk)
    k = el.kind.lower()
    if k in ("nmos", "nfet", "nmos4"):
        body = _mos_glyph(is_pmos=False, explicit_bulk=el.explicit_bulk)
    elif k in ("pmos", "pfet", "pmos4"):
        body = _mos_glyph(is_pmos=True, explicit_bulk=el.explicit_bulk)
    elif k in ("npn", "pnp"):
        body = _bjt_glyph(is_pnp=(k == "pnp"))
    elif k == "port":
        body = f'<circle cx="0" cy="0" r="{_S.port_radius:g}" {stroke_attrs(_S.stroke_passive, fill=_S.bg)}/>'
    elif k in ("power", "vdd"):
        body = f'<path d="M -8 0 L 8 0" {stroke_attrs(_S.stroke_power_bar)}/>'
    elif k in ("ground", "vss", "gnd"):
        body = f'<path d="M 0 0 L 0 5 M -8 5 L 8 5 M -5 9 L 5 9 M -2 13 L 2 13" {stroke_attrs(_S.stroke_ground)}/>'
    else:
        body = _passive_glyph(k)

    tf = f"translate({el.x},{el.y}){_ORIENT_TRANSFORM[el.orient]}"
    title_el = f"<title>{escape(tooltip)}</title>" if tooltip else ""
    return f'<g class="device" data-ref="{escape(el.ref)}" transform="{tf}">{title_el}{body}</g>'
