"""Layer B: 7-stage immutable flow construction pipeline (P1 -> P7)."""
from __future__ import annotations

from collections.abc import Mapping

from cktir.model import Module
from cktir.schematic import CompiledSchematic

from ..config import FlowConfig
from .p1_topology import run_p1_topology
from .p2_symmetry import run_p2_symmetry
from .p3_boxing import run_p3_boxing
from .p4_placement import build_cross_coupled_x_svg, run_p4_placement
from .p5_shunts import run_p5_shunts
from .p6_closure import run_p6_closure
from .p7_annotate import run_p7_annotate
from .snapshot import FoldedArrayBank, FoldedArrayGroup, PassSnapshot, QuotientBox, SymmetryPair


def canonicalize_module(module: Module) -> Module:
    """Return a shallow canonicalized Module with sorted ports/devices/instances to eliminate JSON key drift."""
    return Module(
        name=module.name,
        kind=module.kind,
        desc=module.desc,
        params=dict(sorted(module.params.items())),
        imports=dict(sorted(module.imports.items())),
        ports=dict(sorted(module.ports.items())),
        devices=dict(sorted(module.devices.items())),
        instances=dict(sorted(module.instances.items())),
        constraints=module.constraints,
        hints=module.hints,
        sim=module.sim,
        source_path=module.source_path,
    )


def run_layer_b_pipeline(
    module: Module,
    *,
    dc_op: Mapping[str, float] | None = None,
    solver: str = "default",
    instance_prefix: str = "",
    max_stub_span_x: float | None = None,
    config: FlowConfig | None = None,
) -> tuple[PassSnapshot, CompiledSchematic]:
    """Execute the full immutable P1 -> P7 Layer B compilation pipeline."""
    cfg = config or FlowConfig()
    canon = canonicalize_module(module)
    s1 = run_p1_topology(canon)
    s2 = run_p2_symmetry(canon, s1)
    s3 = run_p3_boxing(canon, s2)
    s4 = run_p4_placement(canon, s3, solver=solver, config=cfg)
    s5 = run_p5_shunts(canon, s4)
    s6 = run_p6_closure(
        canon,
        s5,
        dc_op=dc_op,
        instance_prefix=instance_prefix,
        max_stub_span_x=max_stub_span_x,
        config=cfg,
    )
    return run_p7_annotate(canon, s6, dc_op=dc_op, config=cfg)


__all__ = [
    "FoldedArrayBank",
    "FoldedArrayGroup",
    "PassSnapshot",
    "QuotientBox",
    "SymmetryPair",
    "build_cross_coupled_x_svg",
    "canonicalize_module",
    "run_layer_b_pipeline",
    "run_p1_topology",
    "run_p2_symmetry",
    "run_p3_boxing",
    "run_p4_placement",
    "run_p5_shunts",
    "run_p6_closure",
    "run_p7_annotate",
]
