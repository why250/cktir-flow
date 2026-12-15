"""Layer A: Golden symbol palette renderer for visual inspection and regression testing."""
from __future__ import annotations

from html import escape

from .primitives import (
    SymbolRender,
    draw_ground_flag,
    draw_mosfet,
    draw_port_badge,
    draw_power_flag,
    draw_subckt_block,
    draw_two_terminal,
)
from .symbols_rf import draw_bjt, draw_tcoil
from .theme import get_theme


def build_palette_entries() -> list[tuple[str, SymbolRender]]:
    """Construct all canonical Layer A vector symbols placed on a clean integer lattice."""
    entries: list[tuple[str, SymbolRender]] = []
    specs = [
        ("NMOS", draw_mosfet(100.0, 110.0, kind="nmos", ref="M1", title="NMOS", subtitle="2u/180n")),
        ("PMOS", draw_mosfet(260.0, 110.0, kind="pmos", ref="M2", title="PMOS", subtitle="4u/180n", flip_x=True)),
        ("NPN", draw_bjt(420.0, 110.0, kind="npn", ref="Q1", title="NPN", subtitle="1x")),
        ("PNP", draw_bjt(580.0, 110.0, kind="pnp", ref="Q2", title="PNP", subtitle="1x", flip_x=True)),
        ("T-Coil", draw_tcoil(740.0, 110.0, ref="L1", title="T-Coil", subtitle="1.2n k=0.45")),
        ("Res (V)", draw_two_terminal(100.0, 240.0, kind="res", ref="R1", title="Resistor V", subtitle="10k")),
        ("Cap (V)", draw_two_terminal(260.0, 240.0, kind="cap", ref="C1", title="Capacitor V", subtitle="1p")),
        ("Ind (V)", draw_two_terminal(420.0, 240.0, kind="ind", ref="L2", title="Inductor V", subtitle="2n")),
        ("Diode (V)", draw_two_terminal(580.0, 240.0, kind="diode", ref="D1", title="Diode V", subtitle="D_ESD")),
        ("Vsrc (V)", draw_two_terminal(740.0, 240.0, kind="vsrc", ref="V1", title="Vsrc V", subtitle="1.8V")),
        ("Res (H)", draw_two_terminal(100.0, 360.0, kind="res", ref="R2", title="Resistor H", subtitle="50", horizontal=True)),
        ("Cap (H)", draw_two_terminal(260.0, 360.0, kind="cap", ref="C2", title="Capacitor H", subtitle="500f", horizontal=True)),
        ("Ind (H)", draw_two_terminal(420.0, 360.0, kind="ind", ref="L3", title="Inductor H", subtitle="800p", horizontal=True)),
        ("Diode (H)", draw_two_terminal(580.0, 360.0, kind="diode", ref="D2", title="Diode H", subtitle="D_H", horizontal=True)),
        ("Vsrc (H)", draw_two_terminal(740.0, 360.0, kind="vsrc", ref="V2", title="Vsrc H", subtitle="0.9V", horizontal=True)),
        ("Isrc (H)", draw_two_terminal(100.0, 480.0, kind="isrc", ref="I1", title="Isrc H", subtitle="100u", horizontal=True)),
        ("Isrc (V)", draw_two_terminal(260.0, 480.0, kind="isrc", ref="I2", title="Isrc V", subtitle="50u", horizontal=False)),
        (
            "Subckt",
            draw_subckt_block(
                500.0,
                480.0,
                name="X_CTLE",
                module_name="CTLE_STAGE",
                ports=["VINP", "VINN", "VOUTP", "VOUTN", "VDD", "VSS"],
                left_ports=["VINP", "VINN"],
                right_ports=["VOUTP", "VOUTN"],
                top_ports=["VDD"],
                bottom_ports=["VSS"],
            ),
        ),
    ]
    entries.extend(specs)
    return entries


def render_symbol_palette(theme: str = "classic") -> str:
    """Render a complete standalone SVG sheet containing every Layer A schematic symbol."""
    skin = get_theme(theme)
    vw, vh = 860, 580
    entries = build_palette_entries()
    lines: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" data-theme="{escape(skin.name)}" '
        f'width="{vw}" height="{vh}" viewBox="0 0 {vw} {vh}" '
        f'font-family="{escape(skin.font_family)}">',
    ]
    if skin.name != "classic":
        lines.append(skin.to_svg_style_block())
    lines.extend(
        [
            f'  <rect class="schematic-bg" x="0.5" y="0.5" width="{vw - 1:.1f}" height="{vh - 1:.1f}" '
            f'fill="{skin.canvas_bg}" stroke="{skin.canvas_border}" stroke-width="1" rx="10"/>',
            f'  <text class="schematic-header-title" x="24" y="34" font-size="16" font-weight="700" fill="{skin.header_title}">'
            f'cktir-flow Layer A Symbol Palette <tspan font-size="12" font-weight="500" fill="{skin.header_kind}">({escape(skin.name)})</tspan></text>',
            f'  <line class="schematic-header-divider" x1="20" y1="50" x2="{vw - 20}" y2="50" stroke="{skin.header_divider}" stroke-width="1.2"/>',
        ]
    )
    for _label, sym in entries:
        lines.append(sym.svg)
    lines.append(draw_power_flag(700.0, 460.0, "VDD"))
    lines.append(draw_ground_flag(700.0, 490.0, "VSS"))
    lines.append(draw_port_badge(760.0, 460.0, "VIN", side="left"))
    lines.append(draw_port_badge(760.0, 500.0, "VOUT", side="right"))
    lines.append("</svg>")
    return "\n".join(lines) + "\n"
