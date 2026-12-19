"""Regression and contract tests for v0.22 semantic-layout-plan-v1 (D1-D4)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from cktir.model import Device, Module, Port

from cktir_flow import (
    SEMANTIC_PLAN_SCHEMA,
    FlowConfig,
    FlowSchematicCompiler,
    SemanticPlanError,
    parse_semantic_plan,
)
from cktir_flow.cli import main as cli_main
from cktir_flow.layer_d import audit_page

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

_OTA_15T_PLAN = {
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


def _make_five_t_ota(hints: dict | None = None) -> Module:
    return Module(
        name="FIVE_T_OTA",
        kind="circuit",
        ports={
            "VDD": Port(name="VDD", direction="inout"),
            "VSS": Port(name="VSS", direction="inout"),
            "VINP": Port(name="VINP", direction="in"),
            "VINN": Port(name="VINN", direction="in"),
            "VB": Port(name="VB", direction="in"),
            "VOUT": Port(name="VOUT", direction="out"),
        },
        devices={
            "M1": Device(ref="M1", kind="nmos", variant="std", params={}, pins={"D": "n1", "G": "VINP", "S": "tail", "B": "VSS"}),
            "M2": Device(ref="M2", kind="nmos", variant="std", params={}, pins={"D": "VOUT", "G": "VINN", "S": "tail", "B": "VSS"}),
            "M3": Device(ref="M3", kind="pmos", variant="std", params={}, pins={"D": "n1", "G": "n1", "S": "VDD", "B": "VDD"}),
            "M4": Device(ref="M4", kind="pmos", variant="std", params={}, pins={"D": "VOUT", "G": "n1", "S": "VDD", "B": "VDD"}),
            "M5": Device(ref="M5", kind="nmos", variant="std", params={}, pins={"D": "tail", "G": "VB", "S": "VSS", "B": "VSS"}),
        },
        hints=dict(hints or {}),
    )


def _five_t_ota_plan() -> dict:
    return {
        "schema": SEMANTIC_PLAN_SCHEMA,
        "circuit_role": "5-transistor NMOS-input OTA",
        "symmetry_pairs": [["M1", "M2"], ["M3", "M4"]],
        "placements": [
            {"ref": "M3", "col": 0.0, "tier": 0.0, "flip_x": False},
            {"ref": "M4", "col": 1.0, "tier": 0.0, "flip_x": True},
            {"ref": "M1", "col": 0.0, "tier": 1.0, "flip_x": False},
            {"ref": "M2", "col": 1.0, "tier": 1.0, "flip_x": True},
            {"ref": "M5", "col": 0.5, "tier": 2.0, "flip_x": False},
        ],
    }


def test_parse_semantic_plan_validation_rules() -> None:
    valid_refs = ["M1", "M2", "M3", "M4", "M5"]
    plan = parse_semantic_plan(_five_t_ota_plan(), valid_refs)
    assert len(plan.placements) == 5
    assert plan.symmetry_pairs == (("M1", "M2"), ("M3", "M4"))

    # Case-insensitive unique ref resolution
    ci_plan = _five_t_ota_plan()
    ci_plan["placements"] = [{**p, "ref": p["ref"].lower()} for p in ci_plan["placements"]]
    parsed_ci = parse_semantic_plan(ci_plan, valid_refs)
    assert parsed_ci.ref_set() == frozenset(valid_refs)

    # Wrong schema
    with pytest.raises(SemanticPlanError) as exc_info:
        parse_semantic_plan({**_five_t_ota_plan(), "schema": "wrong-v0"}, valid_refs)
    assert exc_info.value.reason == "invalid_schema"

    # Missing device ref
    partial = _five_t_ota_plan()
    partial["placements"] = partial["placements"][:-1]
    with pytest.raises(SemanticPlanError) as exc_info:
        parse_semantic_plan(partial, valid_refs)
    assert exc_info.value.reason == "missing_refs"
    assert exc_info.value.details["missing_refs"] == ["M5"]

    # Slot collision
    colliding = _five_t_ota_plan()
    colliding["placements"][1] = {"ref": "M4", "col": 0.05, "tier": 0.05, "flip_x": True}
    with pytest.raises(SemanticPlanError) as exc_info:
        parse_semantic_plan(colliding, valid_refs)
    assert exc_info.value.reason == "slot_collision"


def test_semantic_plan_hints_and_determinism() -> None:
    mod_with_hints = _make_five_t_ota(hints={"semantic_plan": _five_t_ota_plan()})
    compiler = FlowSchematicCompiler(config=FlowConfig(theme="paper"))
    snap1, page1 = compiler.compile_with_snapshot(mod_with_hints)
    snap2, page2 = compiler.compile_with_snapshot(mod_with_hints)

    assert snap1.placement_strategy == "semantic_plan_v1"
    assert page1.svg == page2.svg
    assert page1.metrics.hard_gates_passed
    assert all(v == 0 for v in audit_page(page1, mod_with_hints).values())

    # Without plan, default strategy is unchanged and deterministic
    mod_plain = _make_five_t_ota()
    snap_plain, page_plain = compiler.compile_with_snapshot(mod_plain)
    assert snap_plain.placement_strategy != "semantic_plan_v1"
    assert page_plain.metrics.hard_gates_passed


def test_semantic_plan_graceful_fallback_and_strict_mode() -> None:
    mod = _make_five_t_ota()
    bad_plan = {"schema": SEMANTIC_PLAN_SCHEMA, "placements": [{"ref": "M1", "col": 0, "tier": 0}]}
    compiler = FlowSchematicCompiler()

    # Non-strict mode silently falls back to standard P4
    snap, page = compiler.compile_with_snapshot(mod, semantic_plan=bad_plan, strict_semantic_plan=False)
    assert snap.placement_strategy != "semantic_plan_v1"
    assert page.metrics.hard_gates_passed

    # Strict mode raises structured SemanticPlanError
    with pytest.raises(SemanticPlanError) as exc_info:
        compiler.compile_with_snapshot(mod, semantic_plan=bad_plan, strict_semantic_plan=True)
    assert exc_info.value.reason == "missing_refs"
    assert exc_info.value.to_dict()["error"] == "semantic_plan_error"


def test_semantic_plan_auto_pitch_stepping_recovers_from_tight_pitch() -> None:
    mod = _make_five_t_ota()
    # Tight 80px initial pitch forces overlap at step=0; auto pitch-stepping must resolve it cleanly
    cfg = FlowConfig(semantic_plan_col_pitch=80, semantic_plan_row_pitch=80, semantic_plan_max_pitch_steps=4)
    compiler = FlowSchematicCompiler(config=cfg)
    snap, page = compiler.compile_with_snapshot(
        mod, semantic_plan=_five_t_ota_plan(), strict_semantic_plan=True
    )
    assert snap.placement_strategy == "semantic_plan_v1"
    assert page.metrics.hard_gates_passed
    assert page.metrics.device_overlaps == 0


def test_ota_15t_cli_plan_beats_baseline_wire_length(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    sp_file = tmp_path / "dut.sp"
    sp_file.write_text(_OTA_15T_SPICE, encoding="utf-8")
    plan_file = tmp_path / "plan.json"
    plan_file.write_text(json.dumps(_OTA_15T_PLAN), encoding="utf-8")

    out_base = tmp_path / "base.svg"
    out_hyb = tmp_path / "hyb.svg"

    rc_base = cli_main(["render", str(sp_file), "-o", str(out_base), "--theme", "paper", "--json"])
    assert rc_base == 0
    base_summary = json.loads(capsys.readouterr().out)

    rc_hyb = cli_main(
        [
            "render",
            str(sp_file),
            "--plan",
            str(plan_file),
            "--strict-plan",
            "--strict",
            "-o",
            str(out_hyb),
            "--theme",
            "paper",
            "--json",
        ]
    )
    assert rc_hyb == 0
    hyb_summary = json.loads(capsys.readouterr().out)
    assert hyb_summary["hard_gates_passed"] is True
    assert hyb_summary["score"] >= 82.0
    assert hyb_summary["score"] >= base_summary["score"]
    assert out_hyb.is_file()

    # Invalid plan with --strict-plan exits with code 2 and JSON error
    bad_plan_file = tmp_path / "bad_plan.json"
    bad_plan_file.write_text(json.dumps({"schema": "bad"}), encoding="utf-8")
    rc_bad = cli_main(
        ["render", str(sp_file), "--plan", str(bad_plan_file), "--strict-plan", "--json", "-o", str(tmp_path / "x.svg")]
    )
    assert rc_bad == 2
    err_payload = json.loads(capsys.readouterr().out)
    assert err_payload["error"] == "semantic_plan_error"
    assert err_payload["reason"] == "invalid_schema"
