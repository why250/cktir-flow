"""Thin compatibility re-export wrapper for packaged cktir_flow.sketch.auto_sketch."""
from __future__ import annotations

from cktir_flow.sketch.auto_sketch import (
    build_auto_sketch_spec as build_routed_analog_sketch_spec,
)
from cktir_flow.sketch.auto_sketch import (
    compile_auto_sketch,
)

__all__ = ["build_routed_analog_sketch_spec", "compile_auto_sketch"]
