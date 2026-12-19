"""Unit and integration tests for v0.31 declarative density, topology-aware gate-bus stubbing, and Hanan-Steiner routing."""
from __future__ import annotations

import pytest
from cktir.model import Device, Module, Port

from cktir_flow import FlowConfig, FlowSchematicCompiler
from cktir_flow.layer_b.plan_complete import complete_partial_semantic_plan
from cktir_flow.layer_b.plan_overrides import DENSITY_PITCH_PRESETS, parse_density, resolve_density_pitches
from cktir_flow.layer_b.semantic_plan import SEMANTIC_PLAN_V3_SCHEMA, SemanticPlanError, parse_semantic_plan
from cktir_flow.layer_c.stubs import is_high_fanout_gate_bus


def _make_five_t_ota() -> Module:
    mod = Module(
        name="five_t_ota_v031",
        ports={
            "VDD": Port(name="VDD", direction="power"),
            "VSS": Port(name="VSS", direction="ground"),
            "vinp": Port(name="vinp", direction="in"),
            "vinn": Port(name="vinn", direction="in"),
            "vout": Port(name="vout", direction="out"),
            "vb": Port(name="vb", direction="in"),
        },
    )
    mod.devices["M3"] = Device(ref="M3", kind="pmos", variant="pfet", pins={"D": "n1", "G": "n1", "S": "VDD", "B": "VDD"})
    mod.devices["M4"] = Device(ref="M4", kind="pmos", variant="pfet", pins={"D": "vout", "G": "n1", "S": "VDD", "B": "VDD"})
    mod.devices["M1"] = Device(ref="M1", kind="nmos", variant="nfet", pins={"D": "n1", "G": "vinp", "S": "tail", "B": "VSS"})
    mod.devices["M2"] = Device(ref="M2", kind="nmos", variant="nfet", pins={"D": "vout", "G": "vinn", "S": "tail", "B": "VSS"})
    mod.devices["M5"] = Device(ref="M5", kind="nmos", variant="nfet", pins={"D": "tail", "G": "vb", "S": "VSS", "B": "VSS"})
    return mod


def test_parse_and_resolve_density_presets() -> None:
    assert parse_density(None, SemanticPlanError) == "normal"
    assert parse_density("compact", SemanticPlanError) == "compact"
    assert parse_density("SPACIOUS", SemanticPlanError) == "spacious"
    assert resolve_density_pitches("normal", 140, 140) == (140, 140)
    assert resolve_density_pitches("compact", 140, 140) == DENSITY_PITCH_PRESETS["compact"]
    assert resolve_density_pitches("spacious", 140, 140) == DENSITY_PITCH_PRESETS["spacious"]
    with pytest.raises(SemanticPlanError) as exc_info:
        parse_density("ultra_dense", SemanticPlanError)
    assert exc_info.value.reason == "invalid_density"


def test_compact_density_reduces_wire_length_and_preserves_zero_overlaps() -> None:
    mod = _make_five_t_ota()
    base_plan = {
        "schema": SEMANTIC_PLAN_V3_SCHEMA,
        "circuit_role": "five_t_ota",
        "symmetry_pairs": [["M3", "M4"], ["M1", "M2"]],
        "placements": [
            {"ref": "M3", "col": 0.0, "tier": 0.0, "flip_x": True},
            {"ref": "M4", "col": 2.0, "tier": 0.0, "flip_x": False},
            {"ref": "M1", "col": 0.0, "tier": 1.0, "flip_x": False},
            {"ref": "M2", "col": 2.0, "tier": 1.0, "flip_x": True},
            {"ref": "M5", "col": 1.0, "tier": 2.0, "flip_x": False},
        ],
    }
    compact_plan = {**base_plan, "density": "compact"}
    parsed = parse_semantic_plan(compact_plan, mod.devices.keys(), module=mod)
    assert parsed.density == "compact"

    compiler = FlowSchematicCompiler(FlowConfig(theme="classic"))
    _, res_norm = compiler.compile_with_snapshot(mod, semantic_plan=base_plan)
    _, res_comp = compiler.compile_with_snapshot(mod, semantic_plan=compact_plan)
    assert res_norm.metrics.hard_gates_passed
    assert res_comp.metrics.hard_gates_passed
    assert res_comp.metrics.device_overlaps == 0
    assert res_comp.metrics.total_wire_length < res_norm.metrics.total_wire_length


def test_partial_plan_completion_preserves_density() -> None:
    mod = _make_five_t_ota()
    raw = {
        "schema": SEMANTIC_PLAN_V3_SCHEMA,
        "partial": True,
        "density": "compact",
        "placements": [
            {"ref": "M1", "col": 0.0, "tier": 1.0, "flip_x": False},
            {"ref": "M2", "col": 2.0, "tier": 1.0, "flip_x": True},
        ],
    }
    plan = parse_semantic_plan(raw, mod.devices.keys(), module=mod)
    snap, _ = FlowSchematicCompiler(FlowConfig(theme="classic")).compile_with_snapshot(mod, solver="flow")
    completed = complete_partial_semantic_plan(
        mod, plan, dict(snap.placed_devs), dict(snap.placed_insts), col_pitch=100, row_pitch=100
    )
    assert completed.density == "compact"
    assert completed.partial is False
    assert len(completed.placements) == len(mod.devices)


def test_is_high_fanout_gate_bus_topology_detection() -> None:
    mod = Module(
        name="bias_bank",
        ports={
            "VDD": Port(name="VDD", direction="power"),
            "VSS": Port(name="VSS", direction="ground"),
            "vinp": Port(name="vinp", direction="in"),
        },
    )
    for idx in range(1, 5):
        mod.devices[f"M{idx}"] = Device(
            ref=f"M{idx}",
            kind="nmos",
            variant="nfet",
            pins={"D": f"d{idx}", "G": "g1", "S": "VSS", "B": "VSS"},
        )
    for idx in range(5, 8):
        mod.devices[f"M{idx}"] = Device(
            ref=f"M{idx}",
            kind="nmos",
            variant="nfet",
            pins={"D": f"d{idx}", "G": "vinp", "S": "VSS", "B": "VSS"},
        )
    assert is_high_fanout_gate_bus("g1", mod, min_gates=3) is True
    assert is_high_fanout_gate_bus("vinp", mod, min_gates=3) is False
    assert is_high_fanout_gate_bus("d1", mod, min_gates=3) is False
