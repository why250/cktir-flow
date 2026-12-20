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
    return SymbolRender(svg="\n".join(lines), pins=pins, bbox=(cx - 38.0, cy - 36.0, cx + 38.0, cy + 36.0), cx=cx, cy=cy, flip_x=flip_x)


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
        cx=cx,
        cy=cy,
    )


def draw_varactor(
    cx: float,
    cy: float,
    *,
    ref: str,
    title: str,
    subtitle: str,
    horizontal: bool = False,
    swap_pn: bool = False,
    flip_x: bool = False,
    ctrl_top: bool | None = None,
) -> SymbolRender:
    """Draw a 3-terminal accumulation/tuning varactor centered at (cx, cy).

    Pins sit on exact integer offsets from ``(cx, cy)``:
    - Vertical (default): ``P`` at ``(cx, cy - 34)``, ``N`` at ``(cx, cy + 34)``,
      ``CTRL`` at ``(cx - 34, cy)`` (or ``(cx + 34, cy)`` when ``flip_x=True``).
    - Horizontal: ``P`` at ``(cx - 34, cy)``, ``N`` at ``(cx + 34, cy)``,
      ``CTRL`` at ``(cx, cy + 34)`` (or ``(cx, cy - 34)`` when ``ctrl_top=True``).
    """
    stroke = "#0f172a"
    lines = [
        f'  <g class="device cap varactor" data-ref="{escape(ref)}">',
        f"    <title>{escape(title)}</title>",
    ]
    if horizontal:
        p_pt = (cx - 34.0, cy)
        n_pt = (cx + 34.0, cy)
        use_top = bool(ctrl_top) if ctrl_top is not None else bool(flip_x)
        ctrl_y = cy - 34.0 if use_top else cy + 34.0
        bar_y = cy - 16.0 if use_top else cy + 16.0
        ctrl_pt = (cx, ctrl_y)
        lines.extend(
            [
                f'    <line x1="{cx - 34.0:.1f}" y1="{cy:.1f}" x2="{cx - 5.0:.1f}" y2="{cy:.1f}" stroke="{stroke}" stroke-width="2" stroke-linecap="round"/>',
                f'    <line x1="{cx - 5.0:.1f}" y1="{cy - 14.0:.1f}" x2="{cx - 5.0:.1f}" y2="{cy + 14.0:.1f}" stroke="{stroke}" stroke-width="2.4" stroke-linecap="round"/>',
                f'    <line x1="{cx + 5.0:.1f}" y1="{cy - 14.0:.1f}" x2="{cx + 5.0:.1f}" y2="{cy + 14.0:.1f}" stroke="{stroke}" stroke-width="2.4" stroke-linecap="round"/>',
                f'    <line x1="{cx + 5.0:.1f}" y1="{cy:.1f}" x2="{cx + 34.0:.1f}" y2="{cy:.1f}" stroke="{stroke}" stroke-width="2" stroke-linecap="round"/>',
                f'    <line x1="{cx:.1f}" y1="{ctrl_y:.1f}" x2="{cx:.1f}" y2="{bar_y:.1f}" stroke="{stroke}" stroke-width="2" stroke-linecap="round"/>',
                f'    <line x1="{cx - 8.0:.1f}" y1="{bar_y:.1f}" x2="{cx + 8.0:.1f}" y2="{bar_y:.1f}" stroke="{stroke}" stroke-width="2.0" stroke-linecap="round"/>',
                f'    <line x1="{cx - 12.0:.1f}" y1="{cy + 11.0:.1f}" x2="{cx + 12.0:.1f}" y2="{cy - 11.0:.1f}" stroke="{stroke}" stroke-width="1.5"/>',
                f'    <polygon class="arrow" points="{cx + 14.0:.1f},{cy - 13.0:.1f} {cx + 7.5:.1f},{cy - 11.5:.1f} {cx + 11.5:.1f},{cy - 7.5:.1f}" fill="{stroke}"/>',
            ]
        )
        ref_y = cy + 24.0 if use_top else cy - 28.0
        val_y = cy + 35.0 if use_top else cy - 17.0
        lines.extend(
            [
                f'    <text class="device-ref" x="{cx:.1f}" y="{ref_y:.1f}" text-anchor="middle" font-size="11.5" font-weight="700" fill="#0f172a">{escape(ref)}</text>',
                f'    <text class="device-value" x="{cx:.1f}" y="{val_y:.1f}" text-anchor="middle" font-size="9.5" fill="#2563eb">{escape(subtitle)}</text>',
                "  </g>",
            ]
        )
        bbox = (cx - 36.0, cy - 38.0, cx + 36.0, cy + 38.0)
    else:
        p_pt = (cx, cy - 34.0)
        n_pt = (cx, cy + 34.0)
        ctrl_x = _tx(cx, -34.0, flip_x)
        bar_x = _tx(cx, -16.0, flip_x)
        ctrl_pt = (ctrl_x, cy)
        anchor = "end" if flip_x else "start"
        lbl_x = _tx(cx, 18.0, flip_x)
        lines.extend(
            [
                f'    <line x1="{cx:.1f}" y1="{cy - 34.0:.1f}" x2="{cx:.1f}" y2="{cy - 5.0:.1f}" stroke="{stroke}" stroke-width="2" stroke-linecap="round"/>',
                f'    <line x1="{cx - 14.0:.1f}" y1="{cy - 5.0:.1f}" x2="{cx + 14.0:.1f}" y2="{cy - 5.0:.1f}" stroke="{stroke}" stroke-width="2.4" stroke-linecap="round"/>',
                f'    <line x1="{cx - 14.0:.1f}" y1="{cy + 5.0:.1f}" x2="{cx + 14.0:.1f}" y2="{cy + 5.0:.1f}" stroke="{stroke}" stroke-width="2.4" stroke-linecap="round"/>',
                f'    <line x1="{cx:.1f}" y1="{cy + 5.0:.1f}" x2="{cx:.1f}" y2="{cy + 34.0:.1f}" stroke="{stroke}" stroke-width="2" stroke-linecap="round"/>',
                f'    <line x1="{ctrl_x:.1f}" y1="{cy:.1f}" x2="{bar_x:.1f}" y2="{cy:.1f}" stroke="{stroke}" stroke-width="2" stroke-linecap="round"/>',
                f'    <line x1="{bar_x:.1f}" y1="{cy - 8.0:.1f}" x2="{bar_x:.1f}" y2="{cy + 8.0:.1f}" stroke="{stroke}" stroke-width="2.0" stroke-linecap="round"/>',
                f'    <line x1="{cx - 11.0:.1f}" y1="{cy + 12.0:.1f}" x2="{cx + 11.0:.1f}" y2="{cy - 12.0:.1f}" stroke="{stroke}" stroke-width="1.5"/>',
                f'    <polygon class="arrow" points="{cx + 13.0:.1f},{cy - 14.0:.1f} {cx + 7.5:.1f},{cy - 11.5:.1f} {cx + 11.5:.1f},{cy - 7.5:.1f}" fill="{stroke}"/>',
                f'    <text class="device-ref" x="{lbl_x:.1f}" y="{cy - 4.0:.1f}" text-anchor="{anchor}" font-size="11.5" font-weight="700" fill="#0f172a">{escape(ref)}</text>',
                f'    <text class="device-value" x="{lbl_x:.1f}" y="{cy + 11.0:.1f}" text-anchor="{anchor}" font-size="9.5" fill="#2563eb">{escape(subtitle)}</text>',
                "  </g>",
            ]
        )
        bbox = (cx - 38.0, cy - 36.0, cx + 38.0, cy + 36.0)

    if swap_pn:
        p_pt, n_pt = n_pt, p_pt
    eff_flip = (bool(ctrl_top) if ctrl_top is not None else bool(flip_x)) if horizontal else bool(flip_x)
    return SymbolRender(
        svg="\n".join(lines),
        pins={"P": p_pt, "N": n_pt, "CTRL": ctrl_pt},
        bbox=bbox,
        cx=cx,
        cy=cy,
        flip_x=eff_flip,
        horizontal=horizontal,
        swap_pn=swap_pn,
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
        cx=cx,
        cy=cy,
        swap_pn=swap_pn,
    )


def draw_mutual_badge(
    cx: float,
    cy: float,
    *,
    ref: str,
    title: str,
    subtitle: str,
) -> SymbolRender:
    """Draw a pinless dashed magnetic-coupling badge fallback for ``kind == 'mutual'`` devices."""
    label = f"{ref}: k={subtitle}" if subtitle and not subtitle.lower().startswith("k") else f"{ref} {subtitle}".strip()
    bw = max(68.0, len(label) * 6.0 + 18.0)
    bh = 24.0
    x0, y0 = cx - bw * 0.5, cy - bh * 0.5
    lines = [
        f'  <g class="device mutual mutual-badge" data-ref="{escape(ref)}">',
        f"    <title>{escape(title)}</title>",
        f'    <rect x="{x0:.1f}" y="{y0:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="5" '
        f'fill="#f8fafc" stroke="#475569" stroke-width="1.3" stroke-dasharray="4,2.5"/>',
        f'    <text class="device-ref" x="{cx:.1f}" y="{cy + 3.5:.1f}" text-anchor="middle" '
        f'font-size="10.5" font-weight="600" fill="#0f172a">{escape(label)}</text>',
        "  </g>",
    ]
    return SymbolRender(
        svg="\n".join(lines),
        pins={},
        bbox=(x0 - 2.0, y0 - 2.0, x0 + bw + 2.0, y0 + bh + 2.0),
        cx=cx,
        cy=cy,
    )


def resolve_coupled_mutual_refs(
    module: object,
    placed_devs: dict[str, SymbolRender],
) -> dict[str, tuple[str, str]]:
    """Map placed ``mutual`` (K) devices to their coupled inductor ref pairs ``(l1_ref, l2_ref)``."""
    devices = getattr(module, "devices", None) or {}
    lower_to_ref = {r.lower(): r for r in placed_devs}
    resolved: dict[str, tuple[str, str]] = {}
    for ref in sorted(placed_devs):
        dev = devices.get(ref)
        if dev is None or getattr(dev, "kind", "") != "mutual":
            continue
        params = getattr(dev, "params", None) or {}
        raw_l1 = str(params.get("l1") or params.get("L1") or params.get("ind1") or "").strip()
        raw_l2 = str(params.get("l2") or params.get("L2") or params.get("ind2") or "").strip()
        r1 = raw_l1 if raw_l1 in placed_devs else lower_to_ref.get(raw_l1.lower())
        r2 = raw_l2 if raw_l2 in placed_devs else lower_to_ref.get(raw_l2.lower())
        if r1 and r2 and r1 != r2:
            resolved[ref] = (r1, r2)
    return resolved


def draw_mutual_coupling_arc(
    l1_sym: SymbolRender,
    l2_sym: SymbolRender,
    *,
    ref: str,
    title: str,
    subtitle: str,
) -> tuple[str, tuple[float, float, float, float]]:
    """Render a magnetic-coupling dashed arc, polarity dots, and ``K`` label between two inductors."""
    stroke = "#0f172a"
    c1x, c1y = 0.5 * (l1_sym.bbox[0] + l1_sym.bbox[2]), 0.5 * (l1_sym.bbox[1] + l1_sym.bbox[3])
    c2x, c2y = 0.5 * (l2_sym.bbox[0] + l2_sym.bbox[2]), 0.5 * (l2_sym.bbox[1] + l2_sym.bbox[3])
    k_val = subtitle if (not subtitle or subtitle.lower().startswith("k")) else f"k={subtitle}"
    label = f"{ref} ({k_val})" if k_val else ref

    if abs(c1x - c2x) >= abs(c1y - c2y):
        left_sym, right_sym = (l1_sym, l2_sym) if c1x <= c2x else (l2_sym, l1_sym)
        lx = 0.5 * (left_sym.bbox[0] + left_sym.bbox[2])
        rx = 0.5 * (right_sym.bbox[0] + right_sym.bbox[2])
        # Polarity dots near each inductor's P pin (or left coil end)
        l_dot = left_sym.pins.get("P") or (left_sym.bbox[0] + 12.0, 0.5 * (left_sym.bbox[1] + left_sym.bbox[3]))
        r_dot = right_sym.pins.get("P") or (right_sym.bbox[0] + 12.0, 0.5 * (right_sym.bbox[1] + right_sym.bbox[3]))
        l_dx = lx - 14.0 if l_dot[0] <= lx else lx + 14.0
        r_dx = rx - 14.0 if r_dot[0] <= rx else rx + 14.0
        l_pin_y = left_sym.pins["P"][1] if "P" in left_sym.pins else 0.5 * (left_sym.bbox[1] + left_sym.bbox[3])
        r_pin_y = right_sym.pins["P"][1] if "P" in right_sym.pins else 0.5 * (right_sym.bbox[1] + right_sym.bbox[3])
        y1 = min(left_sym.bbox[1], l_pin_y - 16.0) - 4.0
        y2 = min(right_sym.bbox[1], r_pin_y - 16.0) - 4.0
        arch = min(64.0, max(26.0, abs(rx - lx) * 0.12))
        ctrl_y = min(y1, y2) - arch
        mx = 0.5 * (lx + rx)
        apex_y = 0.25 * y1 + 0.5 * ctrl_y + 0.25 * y2
        lines = [
            f'  <g class="device mutual mutual-coupling" data-ref="{escape(ref)}">',
            f"    <title>{escape(title)}</title>",
            f'    <circle class="arrow" cx="{l_dx:.1f}" cy="{l_pin_y - 11.0:.1f}" r="2.3" fill="{stroke}"/>',
            f'    <circle class="arrow" cx="{r_dx:.1f}" cy="{r_pin_y - 11.0:.1f}" r="2.3" fill="{stroke}"/>',
            f'    <path class="mutual-coupling-arc" d="M {lx:.1f},{y1:.1f} Q {mx:.1f},{ctrl_y:.1f} {rx:.1f},{y2:.1f}" '
            f'fill="none" stroke="{stroke}" stroke-width="1.4" stroke-dasharray="5,3"/>',
            f'    <polygon class="arrow" points="{lx:.1f},{y1:.1f} {lx + 3.0:.1f},{y1 - 7.5:.1f} {lx + 8.0:.1f},{y1 - 3.0:.1f}" fill="{stroke}"/>',
            f'    <polygon class="arrow" points="{rx:.1f},{y2:.1f} {rx - 3.0:.1f},{y2 - 7.5:.1f} {rx - 8.0:.1f},{y2 - 3.0:.1f}" fill="{stroke}"/>',
            f'    <text class="device-ref" x="{mx:.1f}" y="{apex_y - 6.0:.1f}" text-anchor="middle" '
            f'font-size="10.5" font-weight="600" fill="{stroke}">{escape(label)}</text>',
            "  </g>",
        ]
        tw = max(48.0, len(label) * 6.0)
        bbox = (min(lx, mx - tw * 0.5), apex_y - 18.0, max(rx, mx + tw * 0.5), max(y1, y2))
    else:
        top_sym, bot_sym = (l1_sym, l2_sym) if c1y <= c2y else (l2_sym, l1_sym)
        ty = 0.5 * (top_sym.bbox[1] + top_sym.bbox[3])
        by = 0.5 * (bot_sym.bbox[1] + bot_sym.bbox[3])
        t_pin_x = top_sym.pins["P"][0] if "P" in top_sym.pins else 0.5 * (top_sym.bbox[0] + top_sym.bbox[2])
        b_pin_x = bot_sym.pins["P"][0] if "P" in bot_sym.pins else 0.5 * (bot_sym.bbox[0] + bot_sym.bbox[2])
        x1 = min(top_sym.bbox[0], t_pin_x - 16.0) - 4.0
        x2 = min(bot_sym.bbox[0], b_pin_x - 16.0) - 4.0
        arch = min(56.0, max(24.0, abs(by - ty) * 0.14))
        ctrl_x = min(x1, x2) - arch
        my = 0.5 * (ty + by)
        apex_x = 0.25 * x1 + 0.5 * ctrl_x + 0.25 * x2
        lines = [
            f'  <g class="device mutual mutual-coupling" data-ref="{escape(ref)}">',
            f"    <title>{escape(title)}</title>",
            f'    <circle class="arrow" cx="{t_pin_x - 11.0:.1f}" cy="{ty - 14.0:.1f}" r="2.3" fill="{stroke}"/>',
            f'    <circle class="arrow" cx="{b_pin_x - 11.0:.1f}" cy="{by - 14.0:.1f}" r="2.3" fill="{stroke}"/>',
            f'    <path class="mutual-coupling-arc" d="M {x1:.1f},{ty:.1f} Q {ctrl_x:.1f},{my:.1f} {x2:.1f},{by:.1f}" '
            f'fill="none" stroke="{stroke}" stroke-width="1.4" stroke-dasharray="5,3"/>',
            f'    <text class="device-ref" x="{apex_x - 6.0:.1f}" y="{my + 3.5:.1f}" text-anchor="end" '
            f'font-size="10.5" font-weight="600" fill="{stroke}">{escape(label)}</text>',
            "  </g>",
        ]
        tw = max(48.0, len(label) * 6.0)
        bbox = (apex_x - tw - 8.0, min(ty, by), max(x1, x2), max(ty, by))
    return "\n".join(lines), bbox
