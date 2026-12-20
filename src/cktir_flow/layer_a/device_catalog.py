"""Layer A: Canonical single source of truth for device classification, pin tables, and export maps."""
from __future__ import annotations

from cktir.model import Device

MOS_KINDS: frozenset[str] = frozenset({"nmos", "pmos"})
BJT_KINDS: frozenset[str] = frozenset({"npn", "pnp"})
ACTIVE_KINDS: frozenset[str] = MOS_KINDS | BJT_KINDS
SYMMETRIC_PASSIVE_KINDS: frozenset[str] = frozenset({"res", "cap", "ind"})
PASSIVE_KINDS: frozenset[str] = frozenset({"res", "cap", "ind", "diode", "tcoil", "varicap"})
FOUR_TERMINAL_KINDS: frozenset[str] = frozenset({"vcvs", "vccs", "ccvs", "cccs", "vswitch", "switch"})
SOURCE_KINDS: frozenset[str] = frozenset({"vsrc", "isrc", "vcvs", "vccs", "ccvs", "cccs"})

# Canonical conducting terminal pairs (top/positive -> bottom/negative in default vertical pose)
CONDUCTING_PINS: dict[str, tuple[str, str]] = {
    "nmos": ("D", "S"),
    "pmos": ("S", "D"),
    "npn": ("C", "E"),
    "pnp": ("E", "C"),
    "diode": ("A", "K"),
    "tcoil": ("P1", "P2"),
}

# Eccentric conducting-channel anchor (dx, dy) in canonical untransformed local coordinates
AXIS_ANCHORS: dict[str, tuple[float, float]] = {
    "nmos": (16.0, 0.0),
    "pmos": (16.0, 0.0),
    "npn": (16.0, 0.0),
    "pnp": (16.0, 0.0),
}

# Standard schematic symbols omit implicit bulk/substrate terminals
IMPLICIT_BULK_PINS: dict[str, frozenset[str]] = {
    "nmos": frozenset({"B", "SUB"}),
    "pmos": frozenset({"B", "SUB"}),
    "npn": frozenset({"SUB", "S"}),
    "pnp": frozenset({"SUB", "S"}),
    "res": frozenset({"SUB", "B"}),
    "cap": frozenset({"SUB", "B"}),
    "ind": frozenset({"SUB", "B"}),
}

# Portable flow-canvas symbol library mapping
CANVAS_SYMBOL_MAP: dict[str, str] = {
    "nmos": "analog.nmos4",
    "pmos": "analog.pmos4",
    "res": "passive.resistor",
    "cap": "passive.capacitor",
    "ind": "passive.inductor",
    "diode": "analog.diode",
    "npn": "analog.npn",
    "pnp": "analog.pnp",
    "vsrc": "source.vdc",
    "isrc": "source.idc",
    "vcvs": "source.vcvs",
    "vccs": "source.vccs",
    "ccvs": "source.ccvs",
    "cccs": "source.cccs",
    "switch": "analog.switch",
    "vswitch": "analog.switch",
    "tcoil": "passive.inductor",
    "tline": "passive.tline",
    "subckt": "hierarchy.block",
}

# Analog Canvas EDA Source v3 device class mapping
EDA_DEVICE_CLASS_MAP: dict[str, str] = {
    "nmos": "mos",
    "pmos": "mos",
    "res": "resistor",
    "cap": "capacitor",
    "ind": "inductor",
    "tcoil": "inductor",
    "vsrc": "voltage-source",
    "isrc": "current-source",
    "subckt": "subcircuit",
}

_TWO_PIN_ORDER: dict[str, int] = {
    "P": 1,
    "A": 1,
    "+": 1,
    "POS": 1,
    "1": 1,
    "N": 2,
    "K": 2,
    "-": 2,
    "NEG": 2,
    "2": 2,
}
_FOUR_PIN_CTL_ORDER: dict[str, int] = {"P": 1, "N": 2, "CP": 3, "CN": 4}

# SPICE positional pin index mapping for RNL 0.4 export
SPICE_PIN_ORDER: dict[str, dict[str, int]] = {
    "nmos": {"D": 1, "G": 2, "S": 3, "B": 4},
    "pmos": {"D": 1, "G": 2, "S": 3, "B": 4},
    "res": _TWO_PIN_ORDER,
    "cap": _TWO_PIN_ORDER,
    "ind": _TWO_PIN_ORDER,
    "diode": _TWO_PIN_ORDER,
    "vsrc": _TWO_PIN_ORDER,
    "isrc": _TWO_PIN_ORDER,
    "npn": {"C": 1, "B": 2, "E": 3, "S": 4},
    "pnp": {"C": 1, "B": 2, "E": 3, "S": 4},
    "vcvs": _FOUR_PIN_CTL_ORDER,
    "vccs": _FOUR_PIN_CTL_ORDER,
    "ccvs": {"P": 1, "N": 2},
    "cccs": {"P": 1, "N": 2},
    "switch": _FOUR_PIN_CTL_ORDER,
    "vswitch": _FOUR_PIN_CTL_ORDER,
    "tcoil": {"P1": 1, "P2": 2, "CT": 3, "TAP": 3, "C": 3},
}


def is_varactor_device(dev: Device) -> bool:
    """Return True when ``dev`` is a 3-terminal tuning varactor."""
    kind = dev.kind.lower()
    return (kind == "cap" and "CTRL" in dev.pins) or kind == "varicap"


def is_four_terminal_device(dev: Device) -> bool:
    """Return True when ``dev`` renders as a 4-terminal controlled source or switch."""
    return dev.kind.lower() in FOUR_TERMINAL_KINDS and len(dev.pins) >= 4


def axis_anchor_for_kind(kind: str) -> tuple[float, float]:
    """Return canonical eccentric conducting-channel anchor ``(dx, dy)`` for ``kind``."""
    return AXIS_ANCHORS.get(kind.lower(), (0.0, 0.0))


def conducting_pin_pair(kind: str) -> tuple[str, str]:
    """Return the primary conducting pin pair for ``kind``."""
    return CONDUCTING_PINS.get(kind.lower(), ("P", "N"))
