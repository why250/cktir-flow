"""Clean-room monochrome SVG symbol primitives aligned to 10*Z^2 terminals."""
from __future__ import annotations

from xml.sax.saxutils import escape

from .geom_table import resolve_symbol_geometry
from .types import Orient, PlacedSketchElement

_ORIENT_TRANSFORM: dict[Orient, str] = {
    "R0": "",
    "MY": " scale(-1,1)",
    "MX": " scale(1,-1)",
    "R90": " rotate(-90)",
    "R180": " rotate(180)",
    "R270": " rotate(90)",
}

_STROKE = 'fill="none" stroke="#000000" stroke-linecap="round" stroke-linejoin="miter"'


def _mos_glyph(is_pmos: bool, explicit_bulk: bool) -> str:
    gate_x = -14 if is_pmos else -8
    parts = [
        f'<path d="M -20 0 L {gate_x} 0" {_STROKE} stroke-width="1.2"/>',
        f'<path d="M -8 -10 L -8 10 M -4 -12 L -4 12" {_STROKE} stroke-width="1.45"/>',
        f'<path d="M -4 -10 L 10 -10 L 10 -20 M -4 10 L 10 10 L 10 20" {_STROKE} stroke-width="1.2"/>',
    ]
    if is_pmos:
        parts.append('<circle cx="-11" cy="0" r="3" fill="#ffffff" stroke="#000000" stroke-width="1.2"/>')
        parts.append('<polygon points="2,-10 7,-13 7,-7" fill="#000000"/>')
    else:
        parts.append('<polygon points="7,10 2,7 2,13" fill="#000000"/>')
    if explicit_bulk:
        parts.append(f'<path d="M -4 0 L 20 0" {_STROKE} stroke-width="1.1"/>')
    return "".join(parts)


def _bjt_glyph(is_pnp: bool) -> str:
    arrow = '<polygon points="1,-8 6,-11 4,-5" fill="#000000"/>' if is_pnp else '<polygon points="6,11 1,8 4,5" fill="#000000"/>'
    return (
        f'<path d="M -20 0 L -6 0 M -6 -11 L -6 11" {_STROKE} stroke-width="1.45"/>'
        f'<path d="M -6 -5 L 10 -13 L 10 -20 M -6 5 L 10 13 L 10 20" {_STROKE} stroke-width="1.2"/>'
        + arrow
    )


def _passive_glyph(kind: str) -> str:
    if kind in ("res", "r"):
        return f'<path d="M 0 -20 L 0 -12 L -5 -10 L 5 -6 L -5 -2 L 5 2 L -5 6 L 5 10 L 0 12 L 0 20" {_STROKE} stroke-width="1.35"/>'
    if kind in ("cap", "c"):
        return f'<path d="M 0 -20 L 0 -3 M -9 -3 L 9 -3 M -9 3 L 9 3 M 0 3 L 0 20" {_STROKE} stroke-width="1.35"/>'
    if kind in ("ind", "l"):
        return (
            f'<path d="M 0 -20 L 0 -12 A 4 4 0 0 1 0 -4 A 4 4 0 0 1 0 4 A 4 4 0 0 1 0 12 L 0 20" '
            f'{_STROKE} stroke-width="1.35"/>'
        )
    if kind in ("diode", "d"):
        return (
            f'<path d="M 0 -20 L 0 -6 M -6 -6 L 6 -6 L 0 6 Z M -6 6 L 6 6 M 0 6 L 0 20" '
            f'{_STROKE} stroke-width="1.35"/>'
        )
    if kind in ("vsrc", "v"):
        return (
            f'<path d="M 0 -20 L 0 -11 M 0 11 L 0 20 M -3 -5 L 3 -5 M 0 -8 L 0 -2 M -3 5 L 3 5" {_STROKE} stroke-width="1.25"/>'
            '<circle cx="0" cy="0" r="11" fill="#ffffff" stroke="#000000" stroke-width="1.35"/>'
        )
    return (
        f'<path d="M 0 -20 L 0 -11 M 0 11 L 0 20 M 0 6 L 0 -5" {_STROKE} stroke-width="1.25"/>'
        '<circle cx="0" cy="0" r="11" fill="#ffffff" stroke="#000000" stroke-width="1.35"/>'
        '<polygon points="0,-7 -3,-2 3,-2" fill="#000000"/>'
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
        body = '<circle cx="0" cy="0" r="3" fill="#ffffff" stroke="#000000" stroke-width="1.35"/>'
    elif k in ("power", "vdd"):
        body = f'<path d="M -8 0 L 8 0" {_STROKE} stroke-width="2.2"/>'
    elif k in ("ground", "vss", "gnd"):
        body = f'<path d="M 0 0 L 0 5 M -8 5 L 8 5 M -5 9 L 5 9 M -2 13 L 2 13" {_STROKE} stroke-width="1.5"/>'
    else:
        body = _passive_glyph(k)

    tf = f"translate({el.x},{el.y}){_ORIENT_TRANSFORM[el.orient]}"
    title_el = f"<title>{escape(tooltip)}</title>" if tooltip else ""
    return f'<g class="device" data-ref="{escape(el.ref)}" transform="{tf}">{title_el}{body}</g>'
