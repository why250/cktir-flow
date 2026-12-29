"""Top-level SchematicCompilerPlugin implementation for cktir-flow (10*Z^2 single kernel)."""
from __future__ import annotations

import importlib.util
import json
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any

from cktir.model import Module
from cktir.schematic import CompiledSchematic

from .config import GRID_UNIT, FlowConfig

# Accept host CLI default ("grid") as well as flow/sketch aliases for the 10*Z^2 kernel.
SUPPORTED_SOLVERS: frozenset[str] = frozenset({"default", "flow", "grid", "sketch", "fast", "milp"})


@dataclass(frozen=True)
class PlacedSymbolPlan:
    """Single placed device or hierarchical instance anchor in Flow coordinate space.

    Coordinates ``(x, y)`` represent the center of the symbol bounding box.
    """

    ref: str
    x: float
    y: float
    orient: str = "R0"
    role: str = "general"
    bbox: tuple[float, float, float, float] | None = None
    pins: tuple[tuple[str, tuple[float, float]], ...] = ()


@dataclass(frozen=True)
class GeometryStub:
    """Port or net stub segment anchored at a pin or wire with an outer label tip."""

    net: str
    anchor: tuple[float, float]
    tip: tuple[float, float]


@dataclass(frozen=True)
class GeometryRail:
    """Continuous horizontal power/ground rail with marker x-position and device taps."""

    net: str
    role: str
    y: float
    x_span: tuple[float, float]
    marker_x: float
    taps: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class GeometryMarker:
    """Compact local power/ground/no-connect marker anchored at a pin."""

    net: str
    role: str
    anchor: tuple[float, float]
    tip: tuple[float, float]


@dataclass(frozen=True)
class GeometryImplicitTie:
    """Implicit substrate/bulk tie (e.g. MOS B pin tied locally to vdd/vss)."""

    ref: str
    pin: str
    net: str


@dataclass(frozen=True)
class ModuleGeometryPlan:
    """Versioned module placement and routed wire-segment handoff for downstream EDA backends."""

    module_name: str
    grid_step: float
    placements: dict[str, PlacedSymbolPlan]
    wires: dict[str, tuple[tuple[float, float, float, float], ...]]
    geometry_plan_version: int = 2
    viewbox: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    power_rails: frozenset[str] = frozenset()
    ground_rails: frozenset[str] = frozenset()
    local_left_ports: tuple[tuple[str, tuple[float, float]], ...] = ()
    local_right_ports: tuple[tuple[str, tuple[float, float]], ...] = ()
    parallel_fold_groups: tuple[tuple[str, str, tuple[str, ...]], ...] = ()
    stubs: tuple[GeometryStub, ...] = ()
    rails: tuple[GeometryRail, ...] = ()
    markers: tuple[GeometryMarker, ...] = ()
    implicit_ties: tuple[GeometryImplicitTie, ...] = ()


def has_highspy() -> bool:
    """Return True if the optional third-party highspy package is installed."""
    return importlib.util.find_spec("highspy") is not None


def geometry_plan_from_snapshot(
    module: Module | None,
    snap: Any,
    *,
    grid_step: float = float(GRID_UNIT),
) -> ModuleGeometryPlan:
    """Compatibility passthrough for downstream cktir-eda callers expecting geometry_plan_from_snapshot."""
    if isinstance(snap, ModuleGeometryPlan):
        return snap
    raise ValueError(
        f"Legacy PassSnapshot was retired in Milestone M14 (got {type(snap).__name__}); "
        "use FlowSchematicCompiler.compile_geometry() to obtain a ModuleGeometryPlan v2."
    )


class FlowSchematicCompiler:
    """Deterministic 10*Z^2 schematic compiler implementing cktir's SchematicCompilerPlugin protocol."""

    name: str = "flow"

    def __init__(self, config: FlowConfig | None = None) -> None:
        self.config = config or FlowConfig()

    def _compile_sketch_lock(
        self,
        module: Module,
        *,
        dc_op: Mapping[str, float] | None = None,
        solver: str = "default",
        instance_prefix: str = "",
        use_cktir_semantics: bool = False,
    ) -> tuple[Any, CompiledSchematic]:
        s_key = (solver or "default").strip().lower()
        if s_key not in SUPPORTED_SOLVERS:
            raise ValueError(f"Unknown flow solver '{solver}'. Expected one of: {sorted(SUPPORTED_SOLVERS)}.")

        from . import sketch as sk
        from .sketch.render_svg import _passive_value_text

        show_vals = self.config.label_style == "verbose"
        sidecar = sk.discover_sketch_sidecar(
            getattr(module, "source_path", None),
            module_name=module.name,
            sketch_dir=self.config.sketch_dir,
        )
        if sidecar is None:
            return sk.compile_auto_sketch(
                module,
                dc_op=dc_op,
                show_values=show_vals,
                theme=self.config.theme,
                instance_prefix=instance_prefix,
                use_cktir_semantics=use_cktir_semantics,
            )

        kind, path = sidecar
        raw = json.loads(path.read_text(encoding="utf-8"))
        if kind == "geom":
            lock = sk.SketchGeometryLock.from_dict(raw)
            viols = sk.audit_sketch_lock(module, lock)
        else:
            lock, cv = sk.compile_sketch(module, sk.sketch_spec_from_dict(raw))
            viols = cv + sk.audit_sketch_lock(module, lock)
            pvals = {
                e.ref: v
                for e in lock.elements
                if (d := module.devices.get(e.ref)) and (v := _passive_value_text(d))
            }
            lock = replace(
                lock,
                labels=sk.solve_cohort_labels(lock, device_values=pvals, port_nets=frozenset(module.ports)),
            )
        if viols:
            raise ValueError(f"Sketch sidecar {path} failed audit: {viols[0].code}: {viols[0].message}")
        return lock, sk.render_sketch_svg(
            module,
            lock,
            dc_op=dc_op,
            show_values=show_vals,
            theme=self.config.theme,
            instance_prefix=instance_prefix,
        )

    def compile_with_geometry(
        self,
        module: Module,
        *,
        dc_op: Mapping[str, float] | None = None,
        solver: str = "default",
        instance_prefix: str = "",
        max_stub_span_x: float | None = None,
        use_cktir_semantics: bool = False,
    ) -> tuple[ModuleGeometryPlan, CompiledSchematic]:
        """Compile once on the 10*Z^2 kernel and return (ModuleGeometryPlan v2, CompiledSchematic)."""
        del max_stub_span_x
        from .sketch import lock_to_geometry_plan

        lock, compiled = self._compile_sketch_lock(
            module,
            dc_op=dc_op,
            solver=solver,
            instance_prefix=instance_prefix,
            use_cktir_semantics=use_cktir_semantics,
        )
        return lock_to_geometry_plan(module, lock), compiled

    def compile(
        self,
        module: Module,
        *,
        dc_op: Mapping[str, float] | None = None,
        solver: str = "default",
        instance_prefix: str = "",
        max_stub_span_x: float | None = None,
        use_cktir_semantics: bool = False,
    ) -> CompiledSchematic:
        """Compile ``module`` into a deterministic 10*Z^2 SVG schematic with honest LayoutMetrics."""
        _, compiled = self.compile_with_geometry(
            module,
            dc_op=dc_op,
            solver=solver,
            instance_prefix=instance_prefix,
            max_stub_span_x=max_stub_span_x,
            use_cktir_semantics=use_cktir_semantics,
        )
        return compiled

    def compile_geometry(
        self,
        module: Module,
        *,
        solver: str = "default",
        use_cktir_semantics: bool = False,
    ) -> ModuleGeometryPlan:
        """Compile ``module`` and return a version-2 10*Z^2 ModuleGeometryPlan."""
        plan, _ = self.compile_with_geometry(
            module,
            solver=solver,
            use_cktir_semantics=use_cktir_semantics,
        )
        return plan
