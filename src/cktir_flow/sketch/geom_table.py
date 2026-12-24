"""Pure-data exact-on-lattice (10*Z^2) symbol pin offsets and keepout table."""
from __future__ import annotations

from dataclasses import dataclass

from .types import BBox, Orient, Point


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
    "terminal": ((("P", (0, 0)),), (-6, -6, 6, 6)),
}
_KIND_ALIASES = {
    "nmos": "nmos", "nfet": "nmos", "nmos4": "nmos", "pmos": "pmos", "pfet": "pmos", "pmos4": "pmos",
    "npn": "npn", "pnp": "pnp", "res": "passive", "r": "passive", "cap": "passive", "c": "passive",
    "ind": "passive", "l": "passive", "diode": "passive", "d": "passive", "vsrc": "passive",
    "v": "passive", "isrc": "passive", "i": "passive", "port": "terminal", "power": "terminal",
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
