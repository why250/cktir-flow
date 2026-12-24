"""Clean-room monochrome SVG symbol primitives aligned to 10*Z^2 terminals."""
from __future__ import annotations

from xml.sax.saxutils import escape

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
    if kind in ("res", "r"):
        return f'<path d="M 0 -20 L 0 -12 L -5 -10 L 5 -6 L -5 -2 L 5 2 L -5 6 L 5 10 L 0 12 L 0 20" {_PASSIVE_STROKE}/>'
    if kind in ("cap", "c"):
        return (
            f'<path d="M 0 -20 L 0 -3 M 0 3 L 0 20" {_WIRE_STROKE}/>'
            f'<path d="M -10 -3 L 10 -3 M -10 3 L 10 3" {_BODY_STROKE}/>'
        )
    if kind in ("ind", "l"):
        return (
            f'<path d="M 0 -20 L 0 -14 '
            f'C 7.5 -14 7.5 -6.5 0 -6.5 C -3 -6.5 -3 -8.5 0 -8.5 '
            f'C 7.5 -8.5 7.5 -0.5 0 -0.5 C -3 -0.5 -3 -2.5 0 -2.5 '
            f'C 7.5 -2.5 7.5 5.5 0 5.5 C -3 5.5 -3 3.5 0 3.5 '
            f'C 7.5 3.5 7.5 14 0 14 L 0 20" {_PASSIVE_STROKE}/>'
        )
    if kind in ("diode", "d"):
        return (
            f'<path d="M 0 -20 L 0 -6 M -6 -6 L 6 -6 L 0 6 Z M -6 6 L 6 6 M 0 6 L 0 20" '
            f'{_PASSIVE_STROKE}/>'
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


def render_symbol_svg(el: PlacedSketchElement, *, tooltip: str = "") -> str:
    """Emit a monochrome SVG group for ``el`` aligned to ``resolve_symbol_geometry``."""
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
