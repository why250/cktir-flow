"""Shared Layer A primitives retained for 10*Z^2 Sketch: array folding, subckt classification, and themes."""
from __future__ import annotations

from .bus import fold_module_arrays, is_vector_bus_name, split_bus_bit
from .subckt_symbol import Direction, SubcktGeometry, SubcktPinLayout, classify_subckt_pins
from .theme import THEMES, VALID_THEMES, SchematicTheme, get_theme

__all__ = [
    "Direction",
    "SchematicTheme",
    "SubcktGeometry",
    "SubcktPinLayout",
    "THEMES",
    "VALID_THEMES",
    "classify_subckt_pins",
    "fold_module_arrays",
    "get_theme",
    "is_vector_bus_name",
    "split_bus_bit",
]
