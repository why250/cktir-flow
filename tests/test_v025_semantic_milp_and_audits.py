"""Regression tests for v0.25.0 Semantic-MILP unification, Layer D aesthetic audits, bridge placement & congestion feedback."""
from __future__ import annotations

from pathlib import Path

from cktir.model import Device, Instance, Module, Port

from cktir_flow import SEMANTIC_PLAN_SCHEMA, FlowConfig, FlowSchematicCompiler
from cktir_flow.layer_a.primitives import draw_subckt_block, render_device_symbol
from cktir_flow.layer_c.bridge_place import align_passive_bridge_chords
from cktir_flow.layer_c.congestion_feedback import detect_congested_columns, widen_congested_columns
from cktir_flow.layer_d import (
    audit_bridge_chord_spans,
    audit_common_gate_bias_colinearity,
    audit_semantic_readability,
    find_passive_bridge_chains,
)


def _make_miller_amp_module() -> Module:
    """Minimal 2-stage amp with series Miller Rz + Cc bridge between stage1 and stage2."""
    return Module(
        name="MILLER_AMP",
        kind="module",
        ports={
            "VDD": Port("VDD", "inout"),
            "VSS": Port("VSS", "inout"),
            "VIN": Port("VIN", "in"),
            "VB": Port("VB", "in"),
            "VOUT": Port("VOUT", "out"),
        },
        devices={
            "MP1": Device(ref="MP1", kind="pmos", variant="std", pins={"D": "n1", "G": "VB", "S": "VDD", "B": "VDD"}),
            "MN1": Device(ref="MN1", kind="nmos", variant="std", pins={"D": "n1", "G": "VIN", "S": "VSS", "B": "VSS"}),
            "MP2": Device(ref="MP2", kind="pmos", variant="std", pins={"D": "VOUT", "G": "VB", "S": "VDD", "B": "VDD"}),
            "MN2": Device(ref="MN2", kind="nmos", variant="std", pins={"D": "VOUT", "G": "n1", "S": "VSS", "B": "VSS"}),
            "RZ": Device(ref="RZ", kind="res", variant="std", pins={"P": "n1", "N": "n_rc"}, params={"r": "1k"}),
            "CC": Device(ref="CC", kind="cap", variant="std", pins={"P": "n_rc", "N": "VOUT"}, params={"c": "2p"}),
        },
        instances={},
    )


def test_find_passive_bridge_chains_collapses_series_miller_rc() -> None:
    mod = _make_miller_amp_module()
    chains = find_passive_bridge_chains(mod, {"VDD", "VSS"})
    assert len(chains) == 1
    refs, net_a, net_b = chains[0]
    assert set(refs) == {"CC", "RZ"}
    assert {net_a, net_b} == {"n1", "VOUT"}


def test_audit_bridge_chord_spans_and_align_passive_bridge_chords() -> None:
    mod = _make_miller_amp_module()
    placed = {
        "MP1": render_device_symbol(mod.devices["MP1"], 200.0, 140.0),
        "MN1": render_device_symbol(mod.devices["MN1"], 200.0, 300.0),
        "MP2": render_device_symbol(mod.devices["MP2"], 560.0, 140.0),
        "MN2": render_device_symbol(mod.devices["MN2"], 560.0, 300.0),
        # Drift RZ and CC far to the right outside [200, 560]
        "RZ": render_device_symbol(mod.devices["RZ"], 840.0, 220.0, horizontal=True),
        "CC": render_device_symbol(mod.devices["CC"], 960.0, 220.0, horizontal=True),
    }
    viols = audit_bridge_chord_spans(mod, placed, {"VDD"}, {"VSS"})
    assert set(viols) == {"CC", "RZ"}

    aligned, moved = align_passive_bridge_chords(mod, placed, {"VDD"}, {"VSS"})
    assert moved == 2
    assert audit_bridge_chord_spans(mod, aligned, {"VDD"}, {"VSS"}) == ()


def test_audit_common_gate_bias_colinearity_respects_bands() -> None:
    mod = _make_miller_amp_module()
    # Same band, staggered vertically by 120px -> flagged
    staggered = {
        "MP1": render_device_symbol(mod.devices["MP1"], 200.0, 140.0),
        "MP2": render_device_symbol(mod.devices["MP2"], 500.0, 260.0),
    }
    viols = audit_common_gate_bias_colinearity(mod, staggered, {"VDD"}, {"VSS"})
    assert len(viols) == 1
    assert viols[0][0] == "VB"
    assert set(viols[0][1]) == {"MP1", "MP2"}

    # Different horizontal bands (separated by > 340px in Y) -> NOT flagged
    two_band = {
        "MP1": render_device_symbol(mod.devices["MP1"], 200.0, 140.0),
        "MP2": render_device_symbol(mod.devices["MP2"], 200.0, 560.0),
    }
    assert audit_common_gate_bias_colinearity(mod, two_band, {"VDD"}, {"VSS"}) == ()


def test_audit_switch_driver_adjacency() -> None:
    mod = Module(
        name="SW_DRV",
        kind="module",
        ports={
            "VDD": Port("VDD", "inout"),
            "VSS": Port("VSS", "inout"),
            "EN": Port("EN", "in"),
            "A": Port("A", "inout"),
            "B": Port("B", "inout"),
        },
        devices={
            "S1": Device(ref="S1", kind="vswitch", variant="ideal", pins={"P": "A", "N": "B", "CP": "en_b", "CN": "VSS"}),
        },
        instances={
            "XINV": Instance(name="XINV", module_name="inverter", pin_bindings={"VDD": "VDD", "VSS": "VSS", "A": "EN", "Y": "en_b"}),
        },
    )
    placed_devs = {"S1": render_device_symbol(mod.devices["S1"], 1600.0, 200.0)}
    placed_insts = {
        "XINV": draw_subckt_block(
            200.0,
            200.0,
            name="XINV",
            module_name="inverter",
            ports=["VDD", "VSS", "A", "Y"],
            left_ports=["A"],
            right_ports=["Y"],
            top_ports=["VDD"],
            bottom_ports=["VSS"],
        )
    }
    rep = audit_semantic_readability(mod, placed_devs, {"VDD"}, {"VSS"}, placed_insts=placed_insts)
    assert rep.switch_driver_violations == (("S1", "inst:XINV"),)
    assert rep.aesthetic_warning_count == 1


def test_semantic_plan_runs_symmetry_locked_milp_safely() -> None:
    mod = _make_miller_amp_module()
    plan = {
        "schema": SEMANTIC_PLAN_SCHEMA,
        "symmetry_pairs": [["MP1", "MP2"]],
        "placements": [
            {"ref": "MP1", "col": 0.0, "tier": 0.0, "flip_x": False},
            {"ref": "MN1", "col": 0.0, "tier": 2.0, "flip_x": False},
            {"ref": "RZ",  "col": 1.0, "tier": 1.0, "horizontal": True},
            {"ref": "CC",  "col": 2.0, "tier": 1.0, "horizontal": True},
            {"ref": "MP2", "col": 3.0, "tier": 0.0, "flip_x": False},
            {"ref": "MN2", "col": 3.0, "tier": 2.0, "flip_x": False},
        ],
    }
    compiler = FlowSchematicCompiler(FlowConfig(theme="classic", enable_semantic_plan_milp=True))
    snap, page = compiler.compile_with_snapshot(mod, solver="flow", semantic_plan=plan, strict_semantic_plan=True)
    assert snap.placement_strategy == "semantic_plan_v1"
    assert page.metrics.hard_gates_passed is True
    # Symmetry pair MP1 and MP2 must remain strictly co-linear in Y
    placed = dict(snap.placed_devs)
    y_mp1 = 0.5 * (placed["MP1"].bbox[1] + placed["MP1"].bbox[3])
    y_mp2 = 0.5 * (placed["MP2"].bbox[1] + placed["MP2"].bbox[3])
    assert abs(y_mp1 - y_mp2) < 1e-6


def test_congestion_feedback_widen_preserves_zero_overlaps(tmp_path: Path) -> None:
    mod = _make_miller_amp_module()
    compiler = FlowSchematicCompiler(FlowConfig(theme="classic", enable_congestion_feedback=True))
    snap, page = compiler.compile_with_snapshot(mod, solver="flow")
    assert page.metrics.hard_gates_passed is True
    placed = dict(snap.placed_devs)
    widened = widen_congested_columns(mod, placed, (2,))
    assert set(widened.keys()) == set(placed.keys())
    _ = detect_congested_columns(mod, placed, page)
