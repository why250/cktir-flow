"""Tests for placement solvers migrated from CktIR core to cktir-flow."""
from __future__ import annotations

from importlib.metadata import entry_points

from cktir.model import Device, Module, Port
from cktir.motifs import detect_motifs

from cktir_flow import HighsMilpPlacementSolver, SimulatedAnnealingPlacementSolver
from cktir_flow.layer_a.boxes import build_box_ir


def _sample_module() -> Module:
    return Module(
        name="RC_LADDER",
        ports={
            "in": Port(name="in", direction="in"),
            "out": Port(name="out", direction="out"),
            "gnd": Port(name="gnd", direction="inout"),
        },
        devices={
            "R1": Device(ref="R1", kind="resistor", variant="", pins={"p": "in", "n": "n1"}, params={"r": "1k"}),
            "R2": Device(ref="R2", kind="resistor", variant="", pins={"p": "n1", "n": "out"}, params={"r": "2k"}),
            "C1": Device(ref="C1", kind="capacitor", variant="", pins={"p": "n1", "n": "gnd"}, params={"c": "1p"}),
            "C2": Device(ref="C2", kind="capacitor", variant="", pins={"p": "out", "n": "gnd"}, params={"c": "2p"}),
        },
    )


def test_sa_and_milp_solvers_place_all_devices() -> None:
    mod = _sample_module()
    motifs = detect_motifs(mod)
    boxes = build_box_ir(mod, motifs)
    sa_res = SimulatedAnnealingPlacementSolver(seed=7, iterations=40).solve(mod, motifs, boxes, set(), {"gnd"})
    milp_res = HighsMilpPlacementSolver(time_limit_s=1.0).solve(mod, motifs, boxes, set(), {"gnd"})
    assert set(sa_res.placed_devs.keys()) == {"R1", "R2", "C1", "C2"}
    assert set(milp_res.placed_devs.keys()) == {"R1", "R2", "C1", "C2"}


def test_q4_zero_private_host_imports_and_placement_solver_entry_points() -> None:
    """Q4: zero cktir.schematic._* imports in src/cktir_flow and sa/milp registered via entry points."""
    from pathlib import Path

    from cktir.schematic import compile_schematic
    from cktir.schematic.api import API_VERSION

    assert API_VERSION == 2
    src_root = Path(__file__).resolve().parents[1] / "src" / "cktir_flow"
    offenders = [
        str(p.relative_to(src_root))
        for p in sorted(src_root.rglob("*.py"))
        if "cktir.schematic._" in p.read_text(encoding="utf-8")
    ]
    assert offenders == [], f"Private host imports remain in: {offenders}"

    flow_eps = [
        ep
        for ep in entry_points(group="cktir.placement_solvers")
        if ep.dist is not None and ep.dist.name.lower().replace("_", "-") == "cktir-flow"
    ]
    sa_eps = [ep for ep in flow_eps if ep.name == "sa"]
    milp_eps = [ep for ep in flow_eps if ep.name == "milp"]
    assert len(sa_eps) == 1, f"Expected exactly one cktir-flow 'sa' entry point, got {sa_eps}"
    assert len(milp_eps) == 1, f"Expected exactly one cktir-flow 'milp' entry point, got {milp_eps}"
    assert sa_eps[0].load() is SimulatedAnnealingPlacementSolver
    assert milp_eps[0].load() is HighsMilpPlacementSolver

    comp = compile_schematic(_sample_module(), compiler="flow", solver="flow")
    assert comp.solver_used in {"milp", "grid", "flow", "sketch"}
    assert comp.fallback_reason == ""
