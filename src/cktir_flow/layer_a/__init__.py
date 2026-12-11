"""Layer A exports: discrete integer lattice, D4/pin-swap groups, GeometricBox IR, and symbol adapters."""
from __future__ import annotations

from .box import GeometricBox, PinPort, build_device_box, build_instance_box
from .grid import Direction, GridBBox, GridPoint, is_on_grid, snap_to_grid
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
)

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
    "build_device_box",
    "build_instance_box",
    "is_on_grid",
    "render_device_box",
    "render_instance_box",
    "snap_to_grid",
]
