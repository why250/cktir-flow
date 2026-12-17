"""Layer A: Dedicated analog/RF vector symbols (IEEE BJT NPN/PNP and SerDes center-tap T-Coil)."""
from __future__ import annotations

from html import escape

from .primitives import SymbolRender


def _tx(cx: float, dx: float, flip_x: bool) -> float:
    return cx - dx if flip_x else cx + dx


def draw_bjt(
    cx: float,
    cy: float,
    *,
    kind: str,
    ref: str,
    title: str,
    subtitle: str,
    flip_x: bool = False,
) -> SymbolRender:
    """Draw a standard IEEE NPN or PNP bipolar transistor centered at (cx, cy).

    Pins sit on exact integer offsets from ``(cx, cy)``:
    - ``B`` at ``(cx - 34, cy)`` (or mirrored ``(cx + 34, cy)``)
    - For NPN: ``C`` at top ``(cx + 16, cy - 34)``, ``E`` at bottom ``(cx + 16, cy + 34)``
    - For PNP: ``E`` at top ``(cx + 16, cy - 34)``, ``C`` at bottom ``(cx + 16, cy + 34)``
    """
    is_pnp = kind.lower() == "pnp"
    stroke = "#0f172a"
    base_x = _tx(cx, -34.0, flip_x)
    bar_x = _tx(cx, -8.0, flip_x)
    lead_x = _tx(cx, 16.0, flip_x)
    top_y = cy - 34.0
    bot_y = cy + 34.0

    arrow_svg = (
        f'    <polygon class="arrow" points="{_tx(cx, -1.0, flip_x):.1f},{cy - 12.0:.1f} '
        f'{_tx(cx, 7.0, flip_x):.1f},{cy - 19.0:.1f} {_tx(cx, 9.0, flip_x):.1f},{cy - 12.0:.1f}" fill="{stroke}"/>'
        if is_pnp
        else f'    <polygon class="arrow" points="{_tx(cx, 12.0, flip_x):.1f},{cy + 18.0:.1f} '
        f'{_tx(cx, 3.0, flip_x):.1f},{cy + 17.0:.1f} {_tx(cx, 6.0, flip_x):.1f},{cy + 11.0:.1f}" fill="{stroke}"/>'
    )
    anchor = "end" if flip_x else "start"
    lines = [
        f'  <g class="device bjt {escape(kind.lower())}" data-ref="{escape(ref)}">',
        f"    <title>{escape(title)}</title>",
        f'    <line x1="{base_x:.1f}" y1="{cy:.1f}" x2="{bar_x:.1f}" y2="{cy:.1f}" stroke="{stroke}" stroke-width="2" stroke-linecap="round"/>',
        f'    <line x1="{bar_x:.1f}" y1="{cy - 16.0:.1f}" x2="{bar_x:.1f}" y2="{cy + 16.0:.1f}" stroke="{stroke}" stroke-width="2.6" stroke-linecap="round"/>',
        f'    <line x1="{bar_x:.1f}" y1="{cy - 8.0:.1f}" x2="{lead_x:.1f}" y2="{cy - 20.0:.1f}" stroke="{stroke}" stroke-width="2" stroke-linecap="round"/>',
        f'    <line x1="{lead_x:.1f}" y1="{cy - 20.0:.1f}" x2="{lead_x:.1f}" y2="{top_y:.1f}" stroke="{stroke}" stroke-width="2" stroke-linecap="round"/>',
        f'    <line x1="{bar_x:.1f}" y1="{cy + 8.0:.1f}" x2="{lead_x:.1f}" y2="{cy + 20.0:.1f}" stroke="{stroke}" stroke-width="2" stroke-linecap="round"/>',
        f'    <line x1="{lead_x:.1f}" y1="{cy + 20.0:.1f}" x2="{lead_x:.1f}" y2="{bot_y:.1f}" stroke="{stroke}" stroke-width="2" stroke-linecap="round"/>',
        arrow_svg,
        f'    <text class="device-ref" x="{_tx(cx, 23.0, flip_x):.1f}" y="{cy - 4.0:.1f}" text-anchor="{anchor}" font-size="11.5" font-weight="700" fill="#0f172a">{escape(ref)}</text>',
        f'    <text class="device-value" x="{_tx(cx, 24.0, flip_x):.1f}" y="{cy + 12.0:.1f}" text-anchor="{anchor}" font-size="10" fill="#2563eb">{escape(subtitle)}</text>',
        "  </g>",
    ]
    pins = {
        "B": (base_x, cy),
        "E": (lead_x, top_y) if is_pnp else (lead_x, bot_y),
        "C": (lead_x, bot_y) if is_pnp else (lead_x, top_y),
    }
    return SymbolRender(svg="\n".join(lines), pins=pins, bbox=(cx - 38.0, cy - 36.0, cx + 38.0, cy + 36.0))


def draw_tcoil(
    cx: float,
    cy: float,
    *,
    ref: str,
    title: str,
    subtitle: str,
) -> SymbolRender:
    """Draw a SerDes center-tap coupled T-Coil RF inductor centered at (cx, cy).

    Pins sit on exact integer offsets from ``(cx, cy)``:
    - ``P1`` at ``(cx - 34, cy)``
    - ``P2`` at ``(cx + 34, cy)``
    - ``CT`` at ``(cx, cy + 34)``
    """
    stroke = "#0f172a"
    p1 = (cx - 34.0, cy)
    p2 = (cx + 34.0, cy)
    ct = (cx, cy + 34.0)

    lines = [
        f'  <g class="device tcoil" data-ref="{escape(ref)}">',
        f"    <title>{escape(title)}</title>",
        # Left & right horizontal leads
        f'    <line x1="{cx - 34.0:.1f}" y1="{cy:.1f}" x2="{cx - 24.0:.1f}" y2="{cy:.1f}" stroke="{stroke}" stroke-width="2" stroke-linecap="round"/>',
        f'    <line x1="{cx + 24.0:.1f}" y1="{cy:.1f}" x2="{cx + 34.0:.1f}" y2="{cy:.1f}" stroke="{stroke}" stroke-width="2" stroke-linecap="round"/>',
        # Left coupled winding (two arches)
        f'    <path d="M {cx - 24.0:.1f},{cy:.1f} A 6,6 0 0,1 {cx - 12.0:.1f},{cy:.1f} '
        f'A 6,6 0 0,1 {cx:.1f},{cy:.1f}" fill="none" stroke="{stroke}" stroke-width="2"/>',
        # Right coupled winding (two arches)
        f'    <path d="M {cx:.1f},{cy:.1f} A 6,6 0 0,1 {cx + 12.0:.1f},{cy:.1f} '
        f'A 6,6 0 0,1 {cx + 24.0:.1f},{cy:.1f}" fill="none" stroke="{stroke}" stroke-width="2"/>',
        # Center-tap drop + junction dot
        f'    <line x1="{cx:.1f}" y1="{cy:.1f}" x2="{cx:.1f}" y2="{cy + 34.0:.1f}" stroke="{stroke}" stroke-width="2" stroke-linecap="round"/>',
        f'    <circle class="junction" cx="{cx:.1f}" cy="{cy:.1f}" r="2.6" fill="{stroke}"/>',
        # Mutual-coupling polarity dots & magnetic coupling bar
        f'    <circle class="arrow" cx="{cx - 18.0:.1f}" cy="{cy - 10.0:.1f}" r="2.0" fill="{stroke}"/>',
        f'    <circle class="arrow" cx="{cx + 6.0:.1f}" cy="{cy - 10.0:.1f}" r="2.0" fill="{stroke}"/>',
        f'    <line x1="{cx - 20.0:.1f}" y1="{cy - 15.0:.1f}" x2="{cx + 20.0:.1f}" y2="{cy - 15.0:.1f}" stroke="{stroke}" stroke-width="1.4"/>',
        # Reference & value annotations
        f'    <text class="device-ref" x="{cx:.1f}" y="{cy - 20.0:.1f}" text-anchor="middle" font-size="11.5" font-weight="700" fill="#0f172a">{escape(ref)}</text>',
        f'    <text class="device-value" x="{cx + 8.0:.1f}" y="{cy + 22.0:.1f}" text-anchor="start" font-size="9.5" fill="#2563eb">{escape(subtitle)}</text>',
        "  </g>",
    ]
    return SymbolRender(
        svg="\n".join(lines),
        pins={"P1": p1, "P2": p2, "CT": ct},
        bbox=(cx - 36.0, cy - 30.0, cx + 36.0, cy + 36.0),
    )


def draw_four_terminal(
    cx: float,
    cy: float,
    *,
    kind: str,
    ref: str,
    title: str,
    subtitle: str,
    swap_pn: bool = False,
) -> SymbolRender:
    """Draw a 4-terminal controlled source (VCVS/VCCS/CCVS/CCCS) or voltage switch (VSWITCH).

    Pins sit on exact integer offsets from ``(cx, cy)``:
    - Control terminals on left: ``CP`` at ``(cx - 34, cy - 14)``, ``CN`` at ``(cx - 34, cy + 14)``
    - Output/channel terminals on right: ``P`` at ``(cx + 34, cy - 14)``, ``N`` at ``(cx + 34, cy + 14)``
    """
    stroke = "#0f172a"
    klow = kind.lower()
    cp = (cx - 34.0, cy - 14.0)
    cn = (cx - 34.0, cy + 14.0)
    p_out = (cx + 34.0, cy + 14.0) if swap_pn else (cx + 34.0, cy - 14.0)
    n_out = (cx + 34.0, cy - 14.0) if swap_pn else (cx + 34.0, cy + 14.0)

    if klow in ("vswitch", "switch"):
        glyph = [
            f'    <rect x="{cx - 18.0:.1f}" y="{cy - 20.0:.1f}" width="36.0" height="40.0" rx="4" fill="#ffffff" stroke="{stroke}" stroke-width="1.8"/>',
            f'    <line x1="{cx + 6.0:.1f}" y1="{cy - 14.0:.1f}" x2="{cx - 4.0:.1f}" y2="{cy + 8.0:.1f}" stroke="{stroke}" stroke-width="2" stroke-linecap="round"/>',
            f'    <circle cx="{cx + 6.0:.1f}" cy="{cy - 14.0:.1f}" r="2.2" fill="{stroke}"/>',
            f'    <circle cx="{cx + 6.0:.1f}" cy="{cy + 14.0:.1f}" r="2.2" fill="{stroke}"/>',
            f'    <text x="{cx - 10.0:.1f}" y="{cy + 3.0:.1f}" text-anchor="middle" font-size="8.5" font-weight="700" fill="{stroke}">SW</text>',
        ]
    else:
        glyph = [
            f'    <polygon points="{cx:.1f},{cy - 20.0:.1f} {cx + 20.0:.1f},{cy:.1f} {cx:.1f},{cy + 20.0:.1f} {cx - 20.0:.1f},{cy:.1f}" fill="#ffffff" stroke="{stroke}" stroke-width="1.8"/>',
            f'    <text x="{cx:.1f}" y="{cy + 3.5:.1f}" text-anchor="middle" font-size="8.5" font-weight="700" fill="{stroke}">{escape(klow.upper())}</text>',
        ]

    lines = [
        f'  <g class="device four-terminal {escape(klow)}" data-ref="{escape(ref)}">',
        f"    <title>{escape(title)}</title>",
        f'    <line x1="{cp[0]:.1f}" y1="{cp[1]:.1f}" x2="{cx - 18.0:.1f}" y2="{cp[1]:.1f}" stroke="{stroke}" stroke-width="2" stroke-linecap="round"/>',
        f'    <line x1="{cn[0]:.1f}" y1="{cn[1]:.1f}" x2="{cx - 18.0:.1f}" y2="{cn[1]:.1f}" stroke="{stroke}" stroke-width="2" stroke-linecap="round"/>',
        f'    <line x1="{cx + 18.0:.1f}" y1="{p_out[1]:.1f}" x2="{p_out[0]:.1f}" y2="{p_out[1]:.1f}" stroke="{stroke}" stroke-width="2" stroke-linecap="round"/>',
        f'    <line x1="{cx + 18.0:.1f}" y1="{n_out[1]:.1f}" x2="{n_out[0]:.1f}" y2="{n_out[1]:.1f}" stroke="{stroke}" stroke-width="2" stroke-linecap="round"/>',
        *glyph,
        f'    <text class="device-ref" x="{cx:.1f}" y="{cy - 24.0:.1f}" text-anchor="middle" font-size="11.5" font-weight="700" fill="#0f172a">{escape(ref)}</text>',
        f'    <text class="device-value" x="{cx:.1f}" y="{cy + 32.0:.1f}" text-anchor="middle" font-size="9.5" fill="#2563eb">{escape(subtitle)}</text>',
        "  </g>",
    ]
    return SymbolRender(
        svg="\n".join(lines),
        pins={"CP": cp, "CN": cn, "P": p_out, "N": n_out},
        bbox=(cx - 26.0, cy - 26.0, cx + 26.0, cy + 28.0),
    )
