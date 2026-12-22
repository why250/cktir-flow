"""Schematic export backends (static HTML + deprecated lazy shims to cktir-eda)."""
from __future__ import annotations

import importlib
import warnings
from typing import Any

from .static_html import build_static_html

_DEPRECATED_EDA_EXPORTS: dict[str, tuple[str, str]] = {
    "DEFAULT_SYMBOL_MAP": ("cktir_eda.backend_canvas_json", "DEFAULT_SYMBOL_MAP"),
    "FlowCanvasJsonBackend": ("cktir_eda.backend_canvas_json", "FlowCanvasJsonBackend"),
    "FlowRnlBackend": ("cktir_eda.backend_rnl", "FlowRnlBackend"),
    "RnlDialect": ("cktir_eda.backend_rnl", "RnlDialect"),
    "export_design_canvas_json": ("cktir_eda.backend_canvas_json", "export_design_canvas_json"),
    "export_eda_source_v3": ("cktir_eda.backend_eda_source_v3", "export_eda_source_v3"),
    "export_geometry_canvas_json": ("cktir_eda.backend_canvas_json", "export_geometry_canvas_json"),
    "export_snapshot_canvas_json": ("cktir_eda.backend_canvas_json", "export_snapshot_canvas_json"),
    "export_snapshot_rnl": ("cktir_eda.backend_rnl", "export_snapshot_rnl"),
    "extract_geometry_plan": ("cktir_eda.backend_rnl", "extract_geometry_plan"),
    "extract_snapshot_geometry": ("cktir_eda.backend_rnl", "extract_snapshot_geometry"),
}

__all__ = [
    "build_static_html",
    *_DEPRECATED_EDA_EXPORTS.keys(),
]


def __getattr__(name: str) -> Any:
    target = _DEPRECATED_EDA_EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    mod_name, attr_name = target
    warnings.warn(
        f"cktir_flow.export.{name} is deprecated and has moved to {mod_name}.{attr_name} "
        f"(package 'cktir-eda'); import from 'cktir_eda' instead.",
        DeprecationWarning,
        stacklevel=2,
    )
    try:
        mod = importlib.import_module(mod_name)
    except ImportError as exc:
        raise ImportError(
            f"'{name}' moved to optional package 'cktir-eda'. "
            f"Install 'cktir-eda>=0.5.0' and import from '{mod_name}'."
        ) from exc
    return getattr(mod, attr_name)
