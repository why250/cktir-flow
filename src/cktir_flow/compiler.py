"""Top-level SchematicCompilerPlugin implementation for cktir-flow."""
from __future__ import annotations

import importlib.util
from collections.abc import Mapping

from cktir.model import Module
from cktir.motifs import classify_rails
from cktir.schematic import CompiledSchematic, compile_schematic

from .config import FlowConfig
from .layer_a import GeometricBox, build_device_box, build_instance_box
from .layer_d import apply_score_to_metrics, evaluate_compiled_schematic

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

    def compile(
        self,
        module: Module,
        *,
        dc_op: Mapping[str, float] | None = None,
        solver: str = "default",
        instance_prefix: str = "",
        max_stub_span_x: float | None = None,
    ) -> CompiledSchematic:
        """Compile a coordinate-free CktIR Module into a zero-trust audited schematic.

        Args:
            module: Target CktIR Module.
            dc_op: Optional DC operating point voltages for non-intrusive annotation.
            solver: Solver mode: ``"default"`` / ``"flow"`` / ``"grid"`` (full),
                ``"milp"`` (require highspy), or ``"fast"`` (skip MILP).
            instance_prefix: Optional hierarchical prefix for DC operating point lookup.
            max_stub_span_x: Optional override for distant net stub span threshold.
        """
        s_key = (solver or "default").strip().lower()
        if s_key not in SUPPORTED_SOLVERS:
            raise ValueError(
                f"Unknown flow solver '{solver}'. Expected one of: {sorted(SUPPORTED_SOLVERS)}."
            )
        if s_key == "milp" and not has_highspy():
            raise RuntimeError("solver='milp' requested, but 'highspy' is not installed.")

        # Layer A: validate and build canonical geometric box IR
        self.build_layer_a_boxes(module)

        # M1 scaffold bridge: delegate initial layout/SVG generation to host builtin engine
        # until M2 (Layer B P1–P7) and M3 (Layer C L-BFGS-B + MILP + A*) replace this step.
        host_solver = "milp" if s_key == "milp" else "default"
        compiled = compile_schematic(
            module,
            dc_op=dc_op,
            instance_prefix=instance_prefix,
            solver=host_solver,
            max_stub_span_x=max_stub_span_x,
            compiler="builtin",
        )

        # Layer D: evaluate 8-dimensional zero-defect score & 3-tier asymmetric hard gates
        report = evaluate_compiled_schematic(compiled, module, config=self.config)
        compiled.metrics = apply_score_to_metrics(compiled.metrics, report)
        return compiled
