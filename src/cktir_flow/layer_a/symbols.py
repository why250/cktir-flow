"""Layer A: Symbol rendering adapter bridging GeometricBox to layer_a.primitives.SymbolRender."""
from __future__ import annotations

from cktir.model import Device, Instance

from .box import GeometricBox
from .device_catalog import is_varactor_device
from .primitives import SymbolRender, draw_subckt_block, render_device_symbol


def render_device_box(box: GeometricBox, device: Device, cx: float, cy: float) -> SymbolRender:
    """Render a placed atomic device GeometricBox via canonical ``render_device_symbol``."""
    flip_x = box.transform.mirror_x
    horizontal = box.transform.rot90 % 2 == 1
    swap_pn: bool | None = box.pin_swapped if box.pin_swapped else None

    if is_varactor_device(device):
        w_pins = box.world_pin_coords(cx, cy)
        p_pt = w_pins["P"]
        n_pt = w_pins["N"]
        c_pt = w_pins["CTRL"]
        horizontal = abs(p_pt[1] - n_pt[1]) < 1.0
        swap_pn = (p_pt[0] > n_pt[0]) if horizontal else (p_pt[1] > n_pt[1])
        flip_x = (c_pt[1] < cy) if horizontal else (c_pt[0] > cx)

    return render_device_symbol(
        device,
        cx,
        cy,
        flip_x=flip_x,
        horizontal=horizontal,
        swap_pn=swap_pn,
    )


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
