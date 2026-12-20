"""Layer A: Well-formed geometric Box IR with keepout frames, outward pin normals, and eccentric axis anchors."""
from __future__ import annotations

from dataclasses import dataclass

from cktir.model import Device, Instance

from .device_catalog import axis_anchor_for_kind, is_four_terminal_device, is_varactor_device
from .grid import Direction
from .symmetry import D4_IDENTITY, D4Transform, PinSwapGroup


@dataclass(frozen=True)
class PinPort:
    """Pin geometry descriptor relative to a box's local center (0, 0)."""

    name: str
    local_dx: float
    local_dy: float
    normal: Direction


@dataclass(frozen=True)
class GeometricBox:
    """Well-formed geometric container for an atomic device or submodule instance.

    Attributes:
        box_id: Canonical identifier (device ``ref`` or ``"inst:<name>"``).
        kind: Device kind (``"nmos"``, ``"pmos"``, ``"res"``, etc.) or ``"instance"``.
        half_w: Local half-width of the keepout frame (before D4 transform).
        half_h: Local half-height of the keepout frame (before D4 transform).
        pins: Tuple of local PinPort descriptors in canonical (untransformed) coordinates.
        axis_anchor: Eccentric conducting-channel anchor ``(dx, dy)`` in local coordinates.
            For MOSFET/BJT symbols, the conducting channel (D-S / C-E axis) sits at
            ``dx = +16.0`` relative to the visual center; vertical stacking aligns this
            anchor rather than the bounding-box center to eliminate channel jogs.
        transform: Pure geometric D4 orientation (never alters pin-to-net bindings).
        pin_swapped: Electrical P<->N pin swap flag (strictly limited to ideal symmetric passives).
        left_ports / right_ports / top_ports / bottom_ports: Ordered port lists for submodule blocks.
    """

    box_id: str
    kind: str
    half_w: float
    half_h: float
    pins: tuple[PinPort, ...]
    axis_anchor: tuple[float, float] = (0.0, 0.0)
    transform: D4Transform = D4_IDENTITY
    pin_swapped: bool = False
    left_ports: tuple[str, ...] = ()
    right_ports: tuple[str, ...] = ()
    top_ports: tuple[str, ...] = ()
    bottom_ports: tuple[str, ...] = ()
    left_controls: tuple[str, ...] = ()
    shape: str = "rect"

    def __post_init__(self) -> None:
        PinSwapGroup.validate_swap(self.kind, self.pin_swapped)

    def transformed_axis_anchor(self) -> tuple[float, float]:
        """Return the eccentric conducting-channel anchor after applying D4 orientation."""
        return self.transform.apply_vec(self.axis_anchor[0], self.axis_anchor[1])

    def center_for_channel_column(self, col_x: float, row_y: float) -> tuple[float, float]:
        """Compute box center (cx, cy) so that ``axis_anchor`` lands exactly on (col_x, row_y)."""
        ax, ay = self.transformed_axis_anchor()
        return (col_x - ax, row_y - ay)

    def transformed_pins(self) -> dict[str, tuple[float, float, Direction]]:
        """Return ``{pin_name: (dx, dy, outward_normal)}`` after D4 and legal electrical swap."""
        raw: dict[str, tuple[float, float, Direction]] = {}
        for p in self.pins:
            dx, dy = self.transform.apply_vec(p.local_dx, p.local_dy)
            normal = self.transform.apply_normal(p.normal)
            raw[p.name] = (dx, dy, normal)
        if self.pin_swapped and "P" in raw and "N" in raw:
            raw["P"], raw["N"] = raw["N"], raw["P"]
        return raw

    def world_pin_normals(self, cx: float, cy: float) -> dict[str, tuple[float, float, Direction]]:
        """Return absolute ``(x, y, outward_normal)`` for every pin under the active D4 transform."""
        return {name: (cx + dx, cy + dy, d) for name, (dx, dy, d) in self.transformed_pins().items()}

    def world_pin_coords(self, cx: float, cy: float) -> dict[str, tuple[float, float]]:
        """Return absolute world coordinates for every pin when placed at center (cx, cy)."""
        return {name: (cx + dx, cy + dy) for name, (dx, dy, _) in self.transformed_pins().items()}

    def world_keepout_bbox(self, cx: float, cy: float) -> tuple[float, float, float, float]:
        """Return axis-aligned world keepout bounding box (x1, y1, x2, y2)."""
        if self.transform.rot90 % 2 == 1:
            hw, hh = self.half_h, self.half_w
        else:
            hw, hh = self.half_w, self.half_h
        return (cx - hw, cy - hh, cx + hw, cy + hh)

    def world_label_keepout(
        self,
        cx: float,
        cy: float,
        *,
        label_text: str | None = None,
        side: Direction = Direction.RIGHT,
        font_size: float = 9.0,
        margin: float = 4.0,
    ) -> tuple[float, float, float, float]:
        """Return canonical world-space label keepout box placed outside the device body."""
        x1, y1, x2, y2 = self.world_keepout_bbox(cx, cy)
        text = self.box_id if label_text is None else label_text
        if side == Direction.RIGHT:
            return compute_label_keepout(text, x2 + margin + 3.0, cy, font_size=font_size, text_anchor="start")
        if side == Direction.LEFT:
            return compute_label_keepout(text, x1 - margin - 3.0, cy, font_size=font_size, text_anchor="end")
        if side == Direction.UP:
            return compute_label_keepout(text, cx, y1 - margin - 4.0, font_size=font_size, text_anchor="middle")
        return compute_label_keepout(text, cx, y2 + margin + font_size, font_size=font_size, text_anchor="middle")

    def with_transform(self, transform: D4Transform) -> GeometricBox:
        return GeometricBox(
            box_id=self.box_id,
            kind=self.kind,
            half_w=self.half_w,
            half_h=self.half_h,
            pins=self.pins,
            axis_anchor=self.axis_anchor,
            transform=transform,
            pin_swapped=self.pin_swapped,
            left_ports=self.left_ports,
            right_ports=self.right_ports,
            top_ports=self.top_ports,
            bottom_ports=self.bottom_ports,
            left_controls=self.left_controls,
            shape=self.shape,
        )

    def with_pin_swap(self, swapped: bool) -> GeometricBox:
        PinSwapGroup.validate_swap(self.kind, swapped)
        return GeometricBox(
            box_id=self.box_id,
            kind=self.kind,
            half_w=self.half_w,
            half_h=self.half_h,
            pins=self.pins,
            axis_anchor=self.axis_anchor,
            transform=self.transform,
            pin_swapped=swapped,
            left_ports=self.left_ports,
            right_ports=self.right_ports,
            top_ports=self.top_ports,
            bottom_ports=self.bottom_ports,
            left_controls=self.left_controls,
            shape=self.shape,
        )



def compute_label_keepout(
    text: str,
    anchor_x: float,
    anchor_y: float,
    *,
    font_size: float = 9.0,
    text_anchor: str = "middle",
    pad_x: float = 3.0,
    pad_y: float = 2.0,
) -> tuple[float, float, float, float]:
    """Return canonical axis-aligned keepout box ``(x1, y1, x2, y2)`` for an SVG text label."""
    width = max(12.0, len(text) * font_size * 0.62)
    height = max(10.0, font_size * 1.25)
    if text_anchor == "start":
        x1, x2 = anchor_x, anchor_x + width
    elif text_anchor == "end":
        x1, x2 = anchor_x - width, anchor_x
    else:
        x1, x2 = anchor_x - 0.5 * width, anchor_x + 0.5 * width
    y1 = anchor_y - 0.8 * height
    y2 = anchor_y + 0.2 * height
    return (x1 - pad_x, y1 - pad_y, x2 + pad_x, y2 + pad_y)


def build_device_box(
    device: Device,
    *,
    transform: D4Transform = D4_IDENTITY,
    pin_swapped: bool = False,
) -> GeometricBox:
    """Construct a canonical GeometricBox matching Layer A symbol pin offsets and eccentric channel anchor."""
    kind = device.kind.lower()
    if kind == "nmos":
        pins = (
            PinPort("G", -34.0, 0.0, Direction.LEFT),
            PinPort("D", 16.0, -34.0, Direction.UP),
            PinPort("S", 16.0, 34.0, Direction.DOWN),
        )
        return GeometricBox(
            box_id=device.ref,
            kind=kind,
            half_w=38.0,
            half_h=36.0,
            pins=pins,
            axis_anchor=(16.0, 0.0),
            transform=transform,
        )
    if kind == "pmos":
        pins = (
            PinPort("G", -34.0, 0.0, Direction.LEFT),
            PinPort("S", 16.0, -34.0, Direction.UP),
            PinPort("D", 16.0, 34.0, Direction.DOWN),
        )
        return GeometricBox(
            box_id=device.ref,
            kind=kind,
            half_w=38.0,
            half_h=36.0,
            pins=pins,
            axis_anchor=(16.0, 0.0),
            transform=transform,
        )
    if kind == "npn":
        pins = (
            PinPort("B", -34.0, 0.0, Direction.LEFT),
            PinPort("C", 16.0, -34.0, Direction.UP),
            PinPort("E", 16.0, 34.0, Direction.DOWN),
        )
        return GeometricBox(
            box_id=device.ref,
            kind=kind,
            half_w=38.0,
            half_h=36.0,
            pins=pins,
            axis_anchor=(16.0, 0.0),
            transform=transform,
        )
    if kind == "pnp":
        pins = (
            PinPort("B", -34.0, 0.0, Direction.LEFT),
            PinPort("E", 16.0, -34.0, Direction.UP),
            PinPort("C", 16.0, 34.0, Direction.DOWN),
        )
        return GeometricBox(
            box_id=device.ref,
            kind=kind,
            half_w=38.0,
            half_h=36.0,
            pins=pins,
            axis_anchor=(16.0, 0.0),
            transform=transform,
        )
    if kind == "tcoil":
        pins = (
            PinPort("P1", -34.0, 0.0, Direction.LEFT),
            PinPort("P2", 34.0, 0.0, Direction.RIGHT),
            PinPort("CT", 0.0, 34.0, Direction.DOWN),
        )
        return GeometricBox(
            box_id=device.ref,
            kind=kind,
            half_w=36.0,
            half_h=36.0,
            pins=pins,
            axis_anchor=(0.0, 0.0),
            transform=transform,
        )
    if kind == "diode":
        pins = (
            PinPort("A", 0.0, -34.0, Direction.UP),
            PinPort("K", 0.0, 34.0, Direction.DOWN),
        )
        return GeometricBox(
            box_id=device.ref,
            kind=kind,
            half_w=36.0,
            half_h=36.0,
            pins=pins,
            axis_anchor=(0.0, 0.0),
            transform=transform,
        )
    if kind == "mutual":
        return GeometricBox(
            box_id=device.ref,
            kind=kind,
            half_w=36.0,
            half_h=14.0,
            pins=(),
            axis_anchor=axis_anchor_for_kind(kind),
            transform=transform,
        )
    if is_four_terminal_device(device):
        pins = (
            PinPort("CP", -34.0, -14.0, Direction.LEFT),
            PinPort("CN", -34.0, 14.0, Direction.LEFT),
            PinPort("P", 34.0, -14.0, Direction.RIGHT),
            PinPort("N", 34.0, 14.0, Direction.RIGHT),
        )
        return GeometricBox(
            box_id=device.ref,
            kind=kind,
            half_w=26.0,
            half_h=28.0,
            pins=pins,
            axis_anchor=axis_anchor_for_kind(kind),
            transform=transform,
            pin_swapped=pin_swapped,
        )
    if is_varactor_device(device):
        pins = (
            PinPort("P", 0.0, -34.0, Direction.UP),
            PinPort("N", 0.0, 34.0, Direction.DOWN),
            PinPort("CTRL", -34.0, 0.0, Direction.LEFT),
        )
        return GeometricBox(
            box_id=device.ref,
            kind=kind,
            half_w=38.0,
            half_h=36.0,
            pins=pins,
            axis_anchor=(0.0, 0.0),
            transform=transform,
            pin_swapped=pin_swapped,
        )
    # Two-terminal passives (res, cap, ind) and sources (vsrc, isrc, etc.)
    pins = (
        PinPort("P", 0.0, -34.0, Direction.UP),
        PinPort("N", 0.0, 34.0, Direction.DOWN),
    )
    return GeometricBox(
        box_id=device.ref,
        kind=kind,
        half_w=36.0,
        half_h=36.0,
        pins=pins,
        axis_anchor=(0.0, 0.0),
        transform=transform,
        pin_swapped=pin_swapped,
    )


def build_instance_box(
    instance: Instance,
    *,
    power_rails: set[str] | None = None,
    ground_rails: set[str] | None = None,
    module_ports: dict[str, object] | None = None,
) -> GeometricBox:
    """Construct a GeometricBox for a hierarchical submodule instance matching subckt_symbol."""
    from .subckt_symbol import classify_subckt_pins, compute_subckt_geometry

    layout = classify_subckt_pins(
        instance.pin_bindings,
        module_name=instance.module_name,
        power_rails=power_rails or set(),
        ground_rails=ground_rails or set(),
        module_ports=module_ports,
    )
    geom = compute_subckt_geometry(instance.name, instance.module_name, layout)
    pin_ports = tuple(
        PinPort(pname, dx, dy, normal)
        for pname, (dx, dy, normal) in geom.pins.items()
    )
    return GeometricBox(
        box_id=f"inst:{instance.name}",
        kind="instance",
        half_w=geom.keepout_half_w,
        half_h=geom.keepout_half_h,
        pins=pin_ports,
        axis_anchor=(0.0, 0.0),
        left_ports=layout.left_inputs,
        right_ports=layout.right_outputs,
        top_ports=layout.top_power,
        bottom_ports=layout.bottom_ground_neg,
        left_controls=layout.left_controls,
        shape=layout.shape,
    )
