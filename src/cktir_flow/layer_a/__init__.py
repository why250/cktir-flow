"""Layer A exports: discrete integer lattice, D4/pin-swap groups, GeometricBox IR, themes, and symbol adapters."""
from __future__ import annotations

from .box import GeometricBox, PinPort, build_device_box, build_instance_box, compute_label_keepout
from .grid import Direction, GridBBox, GridPoint, is_on_grid, snap_to_grid
from .subckt_symbol import (
    SubcktGeometry,
    SubcktPinLayout,
    classify_subckt_pins,
    compute_subckt_geometry,
    detect_subckt_shape,
)
from .symbols import render_device_box, render_instance_box
from .symmetry import (
    ALL_D4,
    D4_FLIP_X,
    D4_FLIP_X_ROT90,
    D4_FLIP_X_ROT270,
    D4_FLIP_Y,
    D4_IDENTITY,
    D4_ROT90,
    D4_ROT180,
    D4_ROT270,
    SYMMETRIC_TWO_TERMINAL_KINDS,
    D4Transform,
    PinSwapGroup,
    transform_pin_normals_d4,
)
from .theme import THEMES, VALID_THEMES, SchematicTheme, get_theme

__all__ = [
    "ALL_D4",
    "D4Transform",
    "D4_FLIP_X",
    "D4_FLIP_X_ROT90",
    "D4_FLIP_X_ROT270",
    "D4_FLIP_Y",
    "D4_IDENTITY",
    "D4_ROT90",
    "D4_ROT180",
    "D4_ROT270",
    "Direction",
    "GeometricBox",
    "GridBBox",
    "GridPoint",
    "PinPort",
    "PinSwapGroup",
    "SYMMETRIC_TWO_TERMINAL_KINDS",
    "SchematicTheme",
    "SubcktGeometry",
    "SubcktPinLayout",
    "THEMES",
    "VALID_THEMES",
    "build_device_box",
    "build_instance_box",
    "classify_subckt_pins",
    "compute_label_keepout",
    "compute_subckt_geometry",
    "detect_subckt_shape",
    "get_theme",
    "is_on_grid",
    "render_device_box",
    "render_instance_box",
    "snap_to_grid",
    "transform_pin_normals_d4",
]
