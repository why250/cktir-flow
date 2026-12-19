"""Layer A: Symbol rendering adapter bridging GeometricBox to layer_a.primitives.SymbolRender."""
from __future__ import annotations

from cktir.model import Device, Instance

from .box import GeometricBox
from .primitives import SymbolRender, draw_mosfet, draw_subckt_block, draw_two_terminal
from .symbols_rf import draw_bjt, draw_tcoil, draw_varactor


def _device_subtitle(device: Device) -> str:
    if device.value:
        return device.value
    parts: list[str] = []
    for key in ("w", "l", "m", "nf", "W", "L", "M"):
        if key in device.params:
            parts.append(f"{key}={device.params[key]}")
    if parts:
        return " ".join(parts[:2])
    return device.variant or device.kind


def render_device_box(box: GeometricBox, device: Device, cx: float, cy: float) -> SymbolRender:
    """Render a placed atomic device GeometricBox into a cktir-compatible SymbolRender."""
    kind = device.kind.lower()
    title = f"{device.ref} ({device.variant or device.kind})"
    subtitle = _device_subtitle(device)
    flip_x = box.transform.mirror_x

    if kind in ("nmos", "pmos"):
        return draw_mosfet(cx, cy, kind=kind, ref=device.ref, title=title, subtitle=subtitle, flip_x=flip_x)
    if kind in ("npn", "pnp"):
        return draw_bjt(cx, cy, kind=kind, ref=device.ref, title=title, subtitle=subtitle, flip_x=flip_x)
    if kind == "tcoil":
        return draw_tcoil(cx, cy, ref=device.ref, title=title, subtitle=subtitle)
    if (kind == "cap" and "CTRL" in device.pins) or kind == "varicap":
        w_pins = box.world_pin_coords(cx, cy)
        p_pt = w_pins["P"]
        n_pt = w_pins["N"]
        c_pt = w_pins["CTRL"]
        horizontal = abs(p_pt[1] - n_pt[1]) < 1.0
        swap_pn = (p_pt[0] > n_pt[0]) if horizontal else (p_pt[1] > n_pt[1])
        ctrl_flag = (c_pt[1] < cy) if horizontal else (c_pt[0] > cx)
        return draw_varactor(
            cx,
            cy,
            ref=device.ref,
            title=title,
            subtitle=subtitle,
            horizontal=horizontal,
            swap_pn=swap_pn,
            flip_x=ctrl_flag,
            ctrl_top=ctrl_flag,
        )

    horizontal = box.transform.rot90 % 2 == 1
    sym = draw_two_terminal(
        cx,
        cy,
        kind=kind,
        ref=device.ref,
        title=title,
        subtitle=subtitle,
        horizontal=horizontal,
    )
    if box.pin_swapped and "P" in sym.pins and "N" in sym.pins:
        swapped_pins = dict(sym.pins)
        swapped_pins["P"], swapped_pins["N"] = swapped_pins["N"], swapped_pins["P"]
        return SymbolRender(svg=sym.svg, pins=swapped_pins, bbox=sym.bbox)
    return sym


def render_instance_box(box: GeometricBox, instance: Instance, cx: float, cy: float) -> SymbolRender:
    """Render a placed submodule instance GeometricBox into a cktir-compatible SymbolRender."""
    return draw_subckt_block(
        cx,
        cy,
        name=instance.name,
        module_name=instance.module_name,
        ports=list(instance.pin_bindings.keys()),
        left_ports=list(box.left_ports),
        right_ports=list(box.right_ports),
        top_ports=list(box.top_ports),
        bottom_ports=list(box.bottom_ports),
        left_controls=list(box.left_controls),
        shape=box.shape,
    )
