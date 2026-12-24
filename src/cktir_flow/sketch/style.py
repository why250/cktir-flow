"""Single source of visual truth for textbook-v1 schematic rendering (Apache-2.0 clean-room)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal
from xml.sax.saxutils import escape


@dataclass(frozen=True)
class StyleProfile:
    """Centralized monochrome textbook visual tokens (docs/specs/textbook-visual-contract.md)."""

    name: str = "textbook-v1"
    bg: str = "#ffffff"
    fg: str = "#000000"
    value_fg: str = "#000000"
    linecap: Literal["butt"] = "butt"
    linejoin: Literal["miter"] = "miter"
    miterlimit: int = 4
    stroke_wire: float = 1.6
    stroke_body: float = 2.4
    stroke_passive: float = 1.6
    stroke_power_bar: float = 3.2
    stroke_ground: float = 2.6
    stroke_bulk: float = 1.3
    junction_radius: float = 3.2
    port_radius: float = 3.0
    font_family: str = "DejaVu Sans, Helvetica Neue, Helvetica, Arial, sans-serif"
    font_size: float = 12.5
    font_weight: int = 700
    value_font_size: float = 11.0
    sub_scale: float = 0.74
    sub_dy: float = 3.0
    sub_gap_em: float = 0.05


TEXTBOOK_STYLE = StyleProfile()

_NARROW_CHARS = frozenset("ilI1jtfr.,:;|!()[]")
_WIDE_CHARS = frozenset("MWmw@#%&Ω")


def stroke_attrs(
    width: float,
    *,
    fill: str = "none",
    style: StyleProfile = TEXTBOOK_STYLE,
) -> str:
    """Return canonical SVG stroke attributes obeying butt cap + miter join."""
    return (
        f'fill="{fill}" stroke="{style.fg}" stroke-width="{width:g}" '
        f'stroke-linecap="{style.linecap}" stroke-linejoin="{style.linejoin}" '
        f'stroke-miterlimit="{style.miterlimit}"'
    )


def measure_text_width(text: str, font_size: float) -> float:
    """Estimate bold sans-serif advance width in SVG user units."""
    total = 0.0
    for ch in text:
        if ch in _NARROW_CHARS:
            total += 0.38
        elif ch in _WIDE_CHARS:
            total += 0.92
        elif ch.isupper():
            total += 0.74
        else:
            total += 0.62
    return total * font_size


def measure_math_label(
    stem: str,
    sub: str,
    *,
    style: StyleProfile = TEXTBOOK_STYLE,
) -> tuple[float, float, float]:
    """Return ``(stem_w, sub_w, total_w)`` for a bold italic stem + bold upright subscript label."""
    stem_w = measure_text_width(stem, style.font_size)
    sub_w = measure_text_width(sub, style.font_size * style.sub_scale) if sub else 0.0
    gap = style.font_size * style.sub_gap_em if sub else 0.0
    return (stem_w, sub_w, max(8.0, stem_w + gap + sub_w))


def format_math_text_svg(
    raw: str,
    stem: str,
    sub: str,
    *,
    x: int,
    y: int,
    anchor: Literal["start", "middle", "end"] = "start",
    data_attr: str = "",
    style: StyleProfile = TEXTBOOK_STYLE,
) -> str:
    """Render renderer-invariant start-anchored bold italic stem + bold upright subscript SVG ``<text>``."""
    stem_w, _, total_w = measure_math_label(stem, sub, style=style)
    x0 = float(x) if anchor == "start" else (x - total_w / 2.0 if anchor == "middle" else x - total_w)
    attr_s = f' {data_attr}="{escape(raw)}"' if data_attr else ""
    body = f'<tspan font-style="italic">{escape(stem)}</tspan>'
    if sub:
        sub_x = x0 + stem_w + style.font_size * style.sub_gap_em
        body += (
            f'<tspan x="{sub_x:.1f}" dy="{style.sub_dy:g}" '
            f'font-size="{style.sub_scale:g}em" font-style="normal">{escape(sub)}</tspan>'
        )
    return (
        f'<text x="{x0:.1f}" y="{y}" text-anchor="start" font-family="{style.font_family}" '
        f'font-size="{style.font_size:g}" font-weight="{style.font_weight}" fill="{style.fg}"{attr_s}>{body}</text>'
    )


def format_plain_text_svg(
    text: str,
    *,
    x: int,
    y: int,
    anchor: Literal["start", "middle", "end"] = "start",
    font_size: float | None = None,
    style: StyleProfile = TEXTBOOK_STYLE,
) -> str:
    """Render a crisp bold upright value/annotation SVG ``<text>``."""
    fs = style.value_font_size if font_size is None else font_size
    w = measure_text_width(text, fs)
    x0 = float(x) if anchor == "start" else (x - w / 2.0 if anchor == "middle" else x - w)
    return (
        f'<text x="{x0:.1f}" y="{y}" text-anchor="start" font-family="{style.font_family}" '
        f'font-size="{fs:g}" font-weight="{style.font_weight}" fill="{style.value_fg}">{escape(text)}</text>'
    )
