"""Shared Layer A primitives retained for 10*Z^2 Sketch: array folding, subckt classification, and themes."""
from __future__ import annotations

from .bus import fold_module_arrays, split_bus_signal
from .subckt_symbol import SubcktPinClass, classify_subckt_pins
from .theme import DEFAULT_THEME, VALID_THEMES, SchematicTheme, get_theme

__all__ = [
    "DEFAULT_THEME",
    "SchematicTheme",
    "SubcktPinClass",
    "VALID_THEMES",
    "classify_subckt_pins",
    "fold_module_arrays",
    "get_theme",
    "split_bus_signal",
]
