"""Pure-data exact-on-lattice (10*Z^2) symbol pin offsets and keepout table."""
from __future__ import annotations

from dataclasses import dataclass

from .types import BBox, Orient, Point, SymbolHint


@dataclass(frozen=True)
class SymbolGeometry:
    kind: str
    orient: Orient
    pins: tuple[tuple[str, Point], ...]
    keepout: BBox


_CANONICAL_R0: dict[str, tuple[tuple[tuple[str, Point], ...], BBox]] = {
    "nmos": ((("D", (10, -20)), ("G", (-20, 0)), ("S", (10, 20))), (-20, -20, 16, 20)),
    "pmos": ((("S", (10, -20)), ("G", (-20, 0)), ("D", (10, 20))), (-20, -20, 16, 20)),
    "npn": ((("C", (10, -20)), ("B", (-20, 0)), ("E", (10, 20))), (-20, -20, 16, 20)),
    "pnp": ((("E", (10, -20)), ("B", (-20, 0)), ("C", (10, 20))), (-20, -20, 16, 20)),
    "passive": ((("P", (0, -20)), ("N", (0, 20))), (-8, -20, 8, 20)),
    "diode": ((("A", (0, -20)), ("K", (0, 20))), (-8, -20, 8, 20)),
    "mutual": ((), (-10, -10, 10, 10)),
    "vswitch": ((("P", (0, -20)), ("N", (0, 20)), ("CP", (-20, -10)), ("CN", (-20, 10))), (-20, -20, 10, 20)),
    "terminal": ((("P", (0, 0)),), (-6, -6, 6, 6)),
}
_KIND_ALIASES = {
    "nmos": "nmos", "nfet": "nmos", "nmos4": "nmos", "pmos": "pmos", "pfet": "pmos", "pmos4": "pmos",
    "npn": "npn", "pnp": "pnp", "res": "passive", "resistor": "passive", "r": "passive", "cap": "passive",
    "capacitor": "passive", "varactor": "passive", "varicap": "passive", "c": "passive", "ind": "passive",
    "inductor": "passive", "l": "passive", "diode": "diode", "d": "diode", "mutual": "mutual", "k": "mutual",
    "vswitch": "vswitch", "sw": "vswitch", "vccs": "vswitch", "vcvs": "vswitch", "cccs": "vswitch", "ccvs": "vswitch", "vsrc": "passive", "vsource": "passive", "v": "passive",
    "isrc": "passive", "isource": "passive", "i": "passive", "port": "terminal", "power": "terminal",
    "ground": "terminal", "vdd": "terminal", "vss": "terminal", "gnd": "terminal",
}
_ORIENT_OPS = {
    "R0": lambda x, y: (x, y), "MY": lambda x, y: (-x, y), "MX": lambda x, y: (x, -y),
    "R90": lambda x, y: (y, -x), "R180": lambda x, y: (-x, -y), "R270": lambda x, y: (-y, x),
}


def resolve_symbol_geometry(kind: str, orient: Orient = "R0", *, explicit_bulk: bool = False) -> SymbolGeometry:
    """Return exact 10*Z^2 pin offsets and body keepout for ``kind`` under ``orient``."""
    canon = _KIND_ALIASES.get(kind.lower())
    op = _ORIENT_OPS.get(orient)
    if canon is None or op is None:
        raise ValueError(f"Unsupported symbol kind/orientation: {kind!r}/{orient!r}")
    base_pins, (bx1, by1, bx2, by2) = _CANONICAL_R0[canon]
    pins_r0 = (*base_pins, ("B", (20, 0))) if (explicit_bulk and canon in ("nmos", "pmos")) else base_pins
    pins = tuple((name, op(px, py)) for name, (px, py) in pins_r0)
    x1, y1, x2, y2 = (*op(bx1, by1), *op(bx2, by2))
    return SymbolGeometry(kind.lower(), orient, pins, (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)))


def _snap_up_10(v: int) -> int:
    return ((v + 9) // 10) * 10


def _spread_axis(n: int, step: int = 20) -> list[int]:
    if n <= 0:
        return []
    start = -((n - 1) * step) // 2
    return [_snap_up_10(start + i * step) for i in range(n)]


def resolve_subckt_geometry(pin_layout: object, orient: Orient = "R0", *, symbol_hint: SymbolHint = "box") -> SymbolGeometry:
    """Return exact 10*Z^2 pin offsets and body keepout for a hierarchical subcircuit."""
    op = _ORIENT_OPS.get(orient)
    if op is None:
        raise ValueError(f"Unsupported orientation: {orient!r}")
    left = (*getattr(pin_layout, "left_inputs", ()), *getattr(pin_layout, "left_controls", ()))
    right = tuple(getattr(pin_layout, "right_outputs", ()))
    top = tuple(getattr(pin_layout, "top_power", ()))
    bot = tuple(getattr(pin_layout, "bottom_ground_neg", ()))
    if symbol_hint in ("inv", "buf") and len(left) == 1 and len(right) == 1:
        pins_r0 = [(left[0], (-20, 0)), (right[0], (20, 0))]
        pins_r0.extend((pname, (px, -20)) for pname, px in zip(top, _spread_axis(len(top)), strict=False))
        pins_r0.extend((pname, (px, 20)) for pname, px in zip(bot, _spread_axis(len(bot)), strict=False))
        pins = tuple((name, op(px, py)) for name, (px, py) in pins_r0)
        x1, y1, x2, y2 = (*op(-20, -15), *op(20, 15))
        return SymbolGeometry("subckt", orient, pins, (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)))
    max_v = max(len(left), len(right), 1)
    max_h = max(len(top), len(bot), 1)
    half_h = max(30, _snap_up_10(((max_v + 1) * 20) // 2))
    half_w = max(40, _snap_up_10(((max_h + 1) * 20) // 2))
    pins_r0: list[tuple[str, Point]] = []
    for pname, py in zip(left, _spread_axis(len(left)), strict=False):
        pins_r0.append((pname, (-half_w, py)))
    for pname, py in zip(right, _spread_axis(len(right)), strict=False):
        pins_r0.append((pname, (half_w, py)))
    for pname, px in zip(top, _spread_axis(len(top)), strict=False):
        pins_r0.append((pname, (px, -half_h)))
    for pname, px in zip(bot, _spread_axis(len(bot)), strict=False):
        pins_r0.append((pname, (px, half_h)))
    pins = tuple((name, op(px, py)) for name, (px, py) in pins_r0)
    x1, y1, x2, y2 = (*op(-half_w, -half_h), *op(half_w, half_h))
    return SymbolGeometry("subckt", orient, pins, (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)))
