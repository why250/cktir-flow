"""Top-level SchematicCompilerPlugin implementation for cktir-flow."""
from __future__ import annotations

import importlib.util
from collections.abc import Mapping
from types import SimpleNamespace

from cktir.model import Module
from cktir.motifs import classify_rails
from cktir.schematic import CompiledSchematic

from .config import FlowConfig
from .layer_a import GeometricBox, build_device_box, build_instance_box
from .layer_b import PassSnapshot, run_layer_b_pipeline

# Accept host CLI default ("grid") as well as flow-native solver names.
SUPPORTED_SOLVERS: frozenset[str] = frozenset({"default", "flow", "grid", "milp", "fast"})


def has_highspy() -> bool:
    """Return True if the highspy MILP solver backend is installed."""
    return importlib.util.find_spec("highspy") is not None


class FlowSchematicCompiler:
    """Official heavy deterministic schematic compiler plugin for CktIR.

    Discovered automatically via the ``cktir.schematic_compilers`` entry-point group
    under the name ``"flow"``.
    """

    name: str = "flow"

    def __init__(self, config: FlowConfig | None = None) -> None:
        self.config = config or FlowConfig()

    def build_layer_a_boxes(self, module: Module) -> dict[str, GeometricBox]:
        """Construct Layer A well-formed GeometricBox descriptors for all devices and instances."""
        power_rails, ground_rails = classify_rails(module)
        boxes: dict[str, GeometricBox] = {}
        for ref in sorted(module.devices):
            boxes[ref] = build_device_box(module.devices[ref])
        for iname in sorted(module.instances):
            boxes[f"inst:{iname}"] = build_instance_box(
                module.instances[iname],
                power_rails=power_rails,
                ground_rails=ground_rails,
            )
        return boxes

    def compile_with_snapshot(
        self,
        module: Module,
        *,
        dc_op: Mapping[str, float] | None = None,
        solver: str = "default",
        instance_prefix: str = "",
        max_stub_span_x: float | None = None,
    ) -> tuple[PassSnapshot, CompiledSchematic]:
        """Execute Layer A -> Layer B (P1..P7) -> Layer D and return both PassSnapshot and CompiledSchematic."""
        s_key = (solver or "default").strip().lower()
        if s_key not in SUPPORTED_SOLVERS:
            raise ValueError(
                f"Unknown flow solver '{solver}'. Expected one of: {sorted(SUPPORTED_SOLVERS)}."
            )
        if s_key == "milp" and not has_highspy():
            raise RuntimeError("solver='milp' requested, but 'highspy' is not installed.")

        # Layer A: validate and build canonical geometric box IR
        self.build_layer_a_boxes(module)

        # Layer B (P1 -> P7) + Layer D full audit
        return run_layer_b_pipeline(
            module,
            dc_op=dc_op,
            solver=s_key,
            instance_prefix=instance_prefix,
            max_stub_span_x=max_stub_span_x,
            config=self.config,
        )

    def compile(
        self,
        module: Module,
        *,
        dc_op: Mapping[str, float] | None = None,
        solver: str = "default",
        instance_prefix: str = "",
        max_stub_span_x: float | None = None,
    ) -> CompiledSchematic:
        """Compile a coordinate-free CktIR Module into a zero-trust audited schematic."""
        _, compiled = self.compile_with_snapshot(
            module,
            dc_op=dc_op,
            solver=solver,
            instance_prefix=instance_prefix,
            max_stub_span_x=max_stub_span_x,
        )
        return compiled

    def compile_geometry(self, module: Module, *, solver: str = "default") -> SimpleNamespace:
        """Return lightweight module placement geometry for downstream EDA backends."""
        snap, _ = self.compile_with_snapshot(module, solver=solver)
        placements: dict[str, SimpleNamespace] = {}
        for ref, sym_r in snap.placed_devs:
            x1, y1, x2, y2 = sym_r.bbox
            cx, cy = round((x1 + x2) * 0.5, 4), round((y1 + y2) * 0.5, 4)
            orient = "R0"
            if "G" in sym_r.pins and "D" in sym_r.pins and sym_r.pins["G"][0] > sym_r.pins["D"][0]:
                orient = "MY"
            placements[ref] = SimpleNamespace(ref=ref, x=cx, y=cy, orient=orient)
        return SimpleNamespace(module_name=module.name, grid_step=20.0, placements=placements, wires={})
