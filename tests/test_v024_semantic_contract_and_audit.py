"""Regression tests for v0.24.0 strict semantic-plan schema and Layer D semantic readability audits."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from cktir_flow import (
    SEMANTIC_PLAN_SCHEMA,
    FlowConfig,
    FlowSchematicCompiler,
    SemanticPlanError,
    parse_semantic_plan,
)
from cktir_flow.cli import _import_spice_modules
from cktir_flow.layer_d import audit_semantic_readability

REPO_ROOT = Path(__file__).resolve().parent.parent

_OTA_15T_SPICE = """\
.subckt dut VDD VSS Vb Vin1 Vin2
C2 net6 VSS 2.5n
CL net5 VSS 2.5n
ISS VDD net2 DC 40u
XM1 net5 net3 VSS VSS sky130_fd_pr__nfet_01v8 l=0.8 w=16 nf=4 m=1
XM10 net4 Vin2 net2 VDD sky130_fd_pr__pfet_01v8 l=0.5 w=16 nf=4 m=1
XM11 net3 Vb VSS VSS sky130_fd_pr__nfet_01v8 l=0.8 w=16 nf=4 m=1
XM12 net4 Vb VSS VSS sky130_fd_pr__nfet_01v8 l=0.8 w=16 nf=4 m=1
XM2 net5 net1 VDD VDD sky130_fd_pr__pfet_01v8 l=0.8 w=32 nf=8 m=1
XM3 net6 net4 VSS VSS sky130_fd_pr__nfet_01v8 l=0.8 w=16 nf=4 m=1
XM4 net6 net0 VDD VDD sky130_fd_pr__pfet_01v8 l=0.8 w=32 nf=8 m=1
XM5 net0 net3 VSS VSS sky130_fd_pr__nfet_01v8 l=0.8 w=16 nf=4 m=1
XM6 net1 net4 VSS VSS sky130_fd_pr__nfet_01v8 l=0.8 w=16 nf=4 m=1
XM7 net1 net1 VDD VDD sky130_fd_pr__pfet_01v8 l=0.8 w=32 nf=8 m=1
XM8 net0 net0 VDD VDD sky130_fd_pr__pfet_01v8 l=0.8 w=32 nf=8 m=1
XM9 net3 Vin1 net2 VDD sky130_fd_pr__pfet_01v8 l=0.5 w=16 nf=4 m=1
.ends dut
"""


def _load_ota_15t(tmp_path: Path):
    sp_path = tmp_path / "dut.sp"
    sp_path.write_text(_OTA_15T_SPICE, encoding="utf-8")
    _, mod, _ = _import_spice_modules(sp_path, None)
    return mod


_OTA_15T_VALID_PLAN: dict[str, object] = {
    "schema": SEMANTIC_PLAN_SCHEMA,
    "circuit_role": "PMOS-input differential OTA with symmetric push-pull current-mirror output stages",
    "symmetry_pairs": [
        ["XM9", "XM10"],
        ["XM11", "XM12"],
        ["XM7", "XM8"],
        ["XM2", "XM4"],
        ["XM5", "XM6"],
        ["XM1", "XM3"],
        ["CL", "C2"],
    ],
    "placements": [
        {"ref": "ISS", "col": 0.5, "tier": 0.0, "flip_x": False},
        {"ref": "XM9", "col": 0.0, "tier": 1.0, "flip_x": False},
        {"ref": "XM10", "col": 1.0, "tier": 1.0, "flip_x": True},
        {"ref": "XM11", "col": 0.0, "tier": 2.0, "flip_x": False},
        {"ref": "XM12", "col": 1.0, "tier": 2.0, "flip_x": False},
        {"ref": "XM7", "col": 2.2, "tier": 0.0, "flip_x": True},
        {"ref": "XM5", "col": 2.2, "tier": 2.0, "flip_x": False},
        {"ref": "XM2", "col": 3.2, "tier": 0.0, "flip_x": False},
        {"ref": "XM1", "col": 3.2, "tier": 2.0, "flip_x": False},
        {"ref": "CL", "col": 4.1, "tier": 2.0, "flip_x": False},
        {"ref": "C2", "col": 5.0, "tier": 2.0, "flip_x": False},
        {"ref": "XM4", "col": 5.9, "tier": 0.0, "flip_x": True},
        {"ref": "XM3", "col": 5.9, "tier": 2.0, "flip_x": True},
        {"ref": "XM8", "col": 6.9, "tier": 0.0, "flip_x": False},
        {"ref": "XM6", "col": 6.9, "tier": 2.0, "flip_x": True},
    ],
}


def _load_curated_calibration_plans() -> dict:
    script_path = REPO_ROOT / "scripts" / "build_pages_showcase.py"
    spec = importlib.util.spec_from_file_location("build_pages_showcase", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return dict(mod.CURATED_CALIBRATION_PLANS)


def test_parse_semantic_plan_rejects_unknown_fields_and_non_bool_flags() -> None:
    valid_refs = ["M1", "M2"]

    # Rejects "orient": "MY" (prevents silent mirror drop)
    with pytest.raises(SemanticPlanError) as exc_info:
        parse_semantic_plan(
            {
                "schema": SEMANTIC_PLAN_SCHEMA,
                "placements": [
                    {"ref": "M1", "col": 0.0, "tier": 0.0, "orient": "MY"},
                    {"ref": "M2", "col": 1.0, "tier": 0.0, "flip_x": False},
                ],
            },
            valid_refs,
        )
    assert exc_info.value.reason == "unknown_field"
    assert "orient" in exc_info.value.details["unknown_fields"]
    assert "flip_x" in exc_info.value.details["hint"]

    # Rejects unknown top-level key
    with pytest.raises(SemanticPlanError) as exc_info:
        parse_semantic_plan(
            {
                "schema": SEMANTIC_PLAN_SCHEMA,
                "extra_key": True,
                "placements": [
                    {"ref": "M1", "col": 0.0, "tier": 0.0},
                    {"ref": "M2", "col": 1.0, "tier": 0.0},
                ],
            },
            valid_refs,
        )
    assert exc_info.value.reason == "unknown_field"

    # Rejects string "false" for flip_x
    with pytest.raises(SemanticPlanError) as exc_info:
        parse_semantic_plan(
            {
                "schema": SEMANTIC_PLAN_SCHEMA,
                "placements": [
                    {"ref": "M1", "col": 0.0, "tier": 0.0, "flip_x": "false"},
                    {"ref": "M2", "col": 1.0, "tier": 0.0, "flip_x": False},
                ],
            },
            valid_refs,
        )
    assert exc_info.value.reason == "invalid_flag"


def test_semantic_readability_catches_center_outward_intrusion_and_dc_inversion(tmp_path: Path) -> None:
    mod = _load_ota_15t(tmp_path)
    compiler = FlowSchematicCompiler(FlowConfig(theme="paper"))

    # 1. Center-outward radial plan places output stage (XM4/XM3/C2) left of input pair (XM9/XM10)
    radial_plan = {
        "schema": SEMANTIC_PLAN_SCHEMA,
        "placements": [
            {"ref": "XM4", "col": 0.0, "tier": 0.0, "flip_x": False},
            {"ref": "XM3", "col": 0.0, "tier": 1.0, "flip_x": False},
            {"ref": "C2", "col": 0.0, "tier": 2.0, "flip_x": False},
            {"ref": "XM8", "col": 1.0, "tier": 0.0, "flip_x": True},
            {"ref": "XM9", "col": 1.0, "tier": 1.0, "flip_x": False},
            {"ref": "XM5", "col": 1.0, "tier": 2.0, "flip_x": True},
            {"ref": "XM11", "col": 1.0, "tier": 3.0, "flip_x": False},
            {"ref": "ISS", "col": 2.0, "tier": 0.0, "flip_x": False},
            {"ref": "XM7", "col": 3.0, "tier": 0.0, "flip_x": False},
            {"ref": "XM10", "col": 3.0, "tier": 1.0, "flip_x": True},
            {"ref": "XM6", "col": 3.0, "tier": 2.0, "flip_x": False},
            {"ref": "XM12", "col": 3.0, "tier": 3.0, "flip_x": True},
            {"ref": "XM2", "col": 4.0, "tier": 0.0, "flip_x": True},
            {"ref": "XM1", "col": 4.0, "tier": 1.0, "flip_x": True},
            {"ref": "CL", "col": 4.0, "tier": 2.0, "flip_x": False},
        ],
    }
    with pytest.raises(SemanticPlanError) as exc_info:
        compiler.compile(mod, semantic_plan=radial_plan, strict_semantic_plan=True)
    assert exc_info.value.reason == "semantic_readability_failed"
    assert {"C2", "XM3", "XM4"} <= set(exc_info.value.details["input_intrusions"])

    # 2. Inverted DC flow: ISS placed below XM9/XM10 (tier 2.0 vs tier 1.0)
    curated = _OTA_15T_VALID_PLAN
    inverted_dc = {
        **curated,
        "placements": [
            {**p, "tier": 2.0} if p["ref"] == "ISS" else p
            for p in curated["placements"]
        ],
    }
    with pytest.raises(SemanticPlanError) as exc_info:
        compiler.compile(mod, semantic_plan=inverted_dc, strict_semantic_plan=True)
    assert exc_info.value.reason == "semantic_readability_failed"
    assert any(pair[0] == "ISS" for pair in exc_info.value.details["dc_inversions"])


def test_curated_showcase_plan_passes_strict_schema_and_readability(tmp_path: Path) -> None:
    mod = _load_ota_15t(tmp_path)
    curated_plan = _OTA_15T_VALID_PLAN

    compiler = FlowSchematicCompiler(FlowConfig(theme="paper"))
    snap, page = compiler.compile_with_snapshot(
        mod,
        semantic_plan=curated_plan,
        strict_semantic_plan=True,
    )
    assert snap.placement_strategy == "semantic_plan_v1"
    assert page.metrics.hard_gates_passed is True
    assert page.metrics.layout_score >= 82.0
    rep = audit_semantic_readability(
        mod,
        dict(snap.placed_devs),
        set(snap.power_rails),
        set(snap.ground_rails),
    )
    assert rep.passed is True
    assert rep.dc_inversions == ()
    assert rep.input_intrusions == ()


def test_all_curated_calibration_plans_validate_strictly() -> None:
    plans = _load_curated_calibration_plans()
    assert len(plans) == 6
    for cid, plan in plans.items():
        placements = plan["placements"]
        dev_refs = [p["ref"] for p in placements if not str(p["ref"]).startswith("inst:")]
        inst_refs = [str(p["ref"])[5:] for p in placements if str(p["ref"]).startswith("inst:")]
        parsed = parse_semantic_plan(plan, dev_refs, valid_instance_refs=inst_refs)
        assert len(parsed.placements) == len(placements), cid


def test_vswitch_auto_orients_supply_top_and_ground_bottom(tmp_path: Path) -> None:
    spice = """\
.subckt sw_test VDD VSS EN EN_bar OUT
.model ideal_switch SW(RON=1 ROFF=1e12 VT=0.5 VH=0)
S3 OUT VDD EN_bar VSS ideal_switch
S2 VSS OUT EN VSS ideal_switch
.ends sw_test
"""
    sp_path = tmp_path / "sw_test.sp"
    sp_path.write_text(spice, encoding="utf-8")
    _, mod, _ = _import_spice_modules(sp_path, None)
    plan = {
        "schema": SEMANTIC_PLAN_SCHEMA,
        "placements": [
            {"ref": "S3", "col": 0.0, "tier": 0.0},
            {"ref": "S2", "col": 0.0, "tier": 1.0},
        ],
    }
    compiler = FlowSchematicCompiler(FlowConfig(theme="classic"))
    snap, page = compiler.compile_with_snapshot(mod, semantic_plan=plan, strict_semantic_plan=True)
    assert snap.placement_strategy == "semantic_plan_v1"
    assert page.metrics.hard_gates_passed is True
    assert page.metrics.wire_device_crossings == 0
    assert page.metrics.label_collisions == 0
