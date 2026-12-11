"""Tests for placement solvers migrated from CktIR core to cktir-flow."""
from __future__ import annotations

from cktir.model import Device, Module, Port
from cktir.motifs import build_box_ir, detect_motifs

from cktir_flow import HighsMilpPlacementSolver, SimulatedAnnealingPlacementSolver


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
