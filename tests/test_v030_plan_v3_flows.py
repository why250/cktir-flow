"""Tests for v3 power/signal flow semantics (`rails`, `signal_paths`, `feedback_nets`)."""
from __future__ import annotations

import pytest
from cktir.model import Device, Module, Port

from cktir_flow import (
    SEMANTIC_PLAN_V2_SCHEMA,
    SEMANTIC_PLAN_V3_SCHEMA,
    FlowSchematicCompiler,
    SemanticPlanError,
    SemanticRails,
    parse_semantic_plan,
)
from cktir_flow.layer_b import run_layer_b_pipeline
from cktir_flow.layer_d.semantic_audit import audit_signal_path_monotonicity


def _make_custom_rail_ota() -> Module:
    return Module(
        name="CUSTOM_RAIL_OTA",
        ports={
            "VP": Port("VP", "inout", "signal"),
            "VN": Port("VN", "inout", "signal"),
            "VCM": Port("VCM", "in", "signal"),
            "INP": Port("INP", "in", "signal"),
            "INM": Port("INM", "in", "signal"),
            "VBIAS": Port("VBIAS", "in", "bias"),
            "OUT": Port("OUT", "out", "signal"),
        },
        devices={
            "M3": Device("M3", "pmos", "svt", {"D": "N_MIR", "G": "N_MIR", "S": "VP", "B": "VP"}),
            "M4": Device("M4", "pmos", "svt", {"D": "OUT", "G": "N_MIR", "S": "VP", "B": "VP"}),
            "M1": Device("M1", "nmos", "svt", {"D": "N_MIR", "G": "INM", "S": "TAIL", "B": "VN"}),
            "M2": Device("M2", "nmos", "svt", {"D": "OUT", "G": "INP", "S": "TAIL", "B": "VN"}),
            "M5": Device("M5", "nmos", "svt", {"D": "TAIL", "G": "VBIAS", "S": "VN", "B": "VN"}),
            "RCM": Device("RCM", "res", "poly", {"P": "OUT", "N": "VCM"}),
        },
    )


def _base_ota_placements() -> list[dict]:
    return [
        {"ref": "M3", "col": 0.0, "tier": 0.0, "flip_x": True},
        {"ref": "M4", "col": 1.0, "tier": 0.0, "flip_x": False},
        {"ref": "M1", "col": 0.0, "tier": 1.0, "flip_x": False},
        {"ref": "M2", "col": 1.0, "tier": 1.0, "flip_x": True},
        {"ref": "M5", "col": 0.5, "tier": 2.0, "flip_x": False},
        {"ref": "RCM", "col": 2.0, "tier": 1.0, "horizontal": True},
    ]


def test_v3_rails_override_and_v2_rejection() -> None:
    mod = _make_custom_rail_ota()
    v2_bad = {
        "schema": SEMANTIC_PLAN_V2_SCHEMA,
        "rails": {"power": ["VP"], "ground": ["VN"]},
        "placements": _base_ota_placements(),
    }
    with pytest.raises(SemanticPlanError) as exc_v2:
        parse_semantic_plan(v2_bad, mod.devices.keys(), module=mod)
    assert exc_v2.value.reason == "unknown_field"

    v3_conflict = {
        "schema": SEMANTIC_PLAN_V3_SCHEMA,
        "rails": {"power": ["VP"], "ground": ["VP"]},
        "placements": _base_ota_placements(),
    }
    with pytest.raises(SemanticPlanError) as exc_c:
        parse_semantic_plan(v3_conflict, mod.devices.keys(), module=mod)
    assert exc_c.value.reason == "conflicting_rails"

    v3_plan = {
        "schema": SEMANTIC_PLAN_V3_SCHEMA,
        "rails": {"power": ["VP"], "ground": ["VN"], "mid": ["VCM"]},
        "placements": _base_ota_placements(),
    }
    parsed = parse_semantic_plan(v3_plan, mod.devices.keys(), module=mod)
    assert parsed.rails == SemanticRails(power=("VP",), ground=("VN",), mid=("VCM",))

    snap, page = run_layer_b_pipeline(mod, semantic_plan=v3_plan, strict_semantic_plan=True)
    assert "VP" in snap.power_rails
    assert "VN" in snap.ground_rails
    assert "VCM" not in snap.power_rails and "VCM" not in snap.ground_rails
    assert page.metrics.hard_gates_passed


def test_v3_signal_paths_monotonicity_audit_and_feedback_nets() -> None:
    mod = _make_custom_rail_ota()
    v3_good = {
        "schema": SEMANTIC_PLAN_V3_SCHEMA,
        "rails": {"power": ["VP"], "ground": ["VN"], "mid": ["VCM"]},
        "signal_paths": [["M1", "M2", "RCM"]],
        "net_hints": {"feedback_nets": ["N_MIR"]},
        "placements": _base_ota_placements(),
    }
    snap, page = FlowSchematicCompiler().compile_with_snapshot(
        mod, semantic_plan=v3_good, strict_semantic_plan=True
    )
    assert page.metrics.hard_gates_passed
    assert audit_signal_path_monotonicity(dict(snap.placed_devs), {}, [("M1", "M2", "RCM")]) == ()
    assert audit_signal_path_monotonicity(dict(snap.placed_devs), {}, [("RCM", "M1")]) == (("RCM", "M1"),)

    v3_reversed = {**v3_good, "signal_paths": [["RCM", "M1"]]}
    with pytest.raises(SemanticPlanError) as exc_rev:
        run_layer_b_pipeline(mod, semantic_plan=v3_reversed, strict_semantic_plan=True)
    assert exc_rev.value.reason == "semantic_readability_failed"
