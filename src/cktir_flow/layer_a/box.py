"""Layer A: Well-formed geometric Box IR with keepout frames, outward pin normals, and eccentric axis anchors."""
from __future__ import annotations

from dataclasses import dataclass

from cktir.model import Device, Instance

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
        )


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
) -> GeometricBox:
    """Construct a GeometricBox for a hierarchical submodule instance matching draw_subckt_block."""
    p_rails = power_rails or set()
    g_rails = ground_rails or set()
    all_ports = list(instance.pin_bindings.keys())
    top_ports: list[str] = []
    bottom_ports: list[str] = []
    signal_ports: list[str] = []
    for pname in all_ports:
        net = instance.pin_bindings[pname]
        if net in p_rails:
            top_ports.append(pname)
        elif net in g_rails:
            bottom_ports.append(pname)
        else:
            signal_ports.append(pname)

    mid = (len(signal_ports) + 1) // 2
    left_ports = signal_ports[:mid]
    right_ports = signal_ports[mid:]

    w = 148.0 if len(all_ports) >= 8 else 130.0
    rows = max(len(left_ports), len(right_ports), 1)
    h = max(86.0, 26.0 + rows * 22.0)
    x1, y1 = -w / 2.0, -h / 2.0
    x2, y2 = w / 2.0, h / 2.0

    pin_ports: list[PinPort] = []
    for idx, pname in enumerate(left_ports):
        py = y1 + 32.0 + idx * 20.0
        pin_ports.append(PinPort(pname, x1 - 14.0, py, Direction.LEFT))
    for idx, pname in enumerate(right_ports):
        py = y1 + 32.0 + idx * 20.0
        pin_ports.append(PinPort(pname, x2 + 14.0, py, Direction.RIGHT))
    for idx, pname in enumerate(top_ports):
        px = x2 - 22.0 - idx * 28.0
        pin_ports.append(PinPort(pname, px, y1 - 12.0, Direction.UP))
    for idx, pname in enumerate(bottom_ports):
        px = (idx - (len(bottom_ports) - 1) / 2.0) * 28.0
        pin_ports.append(PinPort(pname, px, y2 + 10.0, Direction.DOWN))

    top_pad = 22.0 if top_ports else 18.0
    bot_pad = 16.0 if bottom_ports else 6.0
    half_h = max(h / 2.0 + top_pad, h / 2.0 + bot_pad)
    return GeometricBox(
        box_id=f"inst:{instance.name}",
        kind="instance",
        half_w=w / 2.0 + 16.0,
        half_h=half_h,
        pins=tuple(pin_ports),
        axis_anchor=(0.0, 0.0),
        left_ports=tuple(left_ports),
        right_ports=tuple(right_ports),
        top_ports=tuple(top_ports),
        bottom_ports=tuple(bottom_ports),
    )
