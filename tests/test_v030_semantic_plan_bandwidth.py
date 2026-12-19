"""Tests for v0.30.0: semantic plan contract integrity, override fidelity, partial anchors & baseline export."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from cktir.model import Device, Module, Port

from cktir_flow.cli import main as cli_main
from cktir_flow.layer_b import run_layer_b_pipeline
from cktir_flow.layer_b.plan_export import export_semantic_plan
from cktir_flow.layer_b.rulebook import compile_system_prompt
from cktir_flow.layer_b.semantic_plan import (
    SEMANTIC_PLAN_V3_SCHEMA,
    SemanticPlanError,
    parse_semantic_plan,
)
from cktir_flow.layer_c.corridor_guide import build_corridor_side_bonus


def _make_five_t_ota() -> Module:
    return Module(
        name="FIVE_T_OTA",
        ports={
            "VDD": Port("VDD", "inout", "power", {"v": "1.8"}),
            "VSS": Port("VSS", "inout", "power", {"v": "0"}),
            "INP": Port("INP", "in", "signal"),
            "INM": Port("INM", "in", "signal"),
            "VBN": Port("VBN", "in", "bias"),
            "OUT": Port("OUT", "out", "signal"),
        },
        devices={
            "M1": Device("M1", "nmos", "svt", {"D": "N1", "G": "INM", "S": "TAIL", "B": "VSS"}),
            "M2": Device("M2", "nmos", "svt", {"D": "OUT", "G": "INP", "S": "TAIL", "B": "VSS"}),
            "M3": Device("M3", "pmos", "svt", {"D": "N1", "G": "N1", "S": "VDD", "B": "VDD"}),
            "M4": Device("M4", "pmos", "svt", {"D": "OUT", "G": "N1", "S": "VDD", "B": "VDD"}),
            "M5": Device("M5", "nmos", "svt", {"D": "TAIL", "G": "VBN", "S": "VSS", "B": "VSS"}),
        },
        constraints={"match": [["M1", "M2"], ["M3", "M4"]]},
    )


def _make_folded_cascode() -> Module:
    return Module(
        name="FOLDED_CASCODE_OTA",
        ports={
            "VDD": Port("VDD", "inout", "power", {"v": "1.8"}),
            "VSS": Port("VSS", "inout", "power", {"v": "0"}),
            "INP": Port("INP", "in", "signal"),
            "INM": Port("INM", "in", "signal"),
            "VBN1": Port("VBN1", "in", "bias"),
            "VBN2": Port("VBN2", "in", "bias"),
            "VBP1": Port("VBP1", "in", "bias"),
            "VBP2": Port("VBP2", "in", "bias"),
            "OUT": Port("OUT", "out", "signal"),
        },
        devices={
            "M1": Device("M1", "nmos", "svt", {"D": "FL", "G": "INM", "S": "TAIL", "B": "VSS"}),
            "M2": Device("M2", "nmos", "svt", {"D": "FR", "G": "INP", "S": "TAIL", "B": "VSS"}),
            "M3": Device("M3", "nmos", "svt", {"D": "TAIL", "G": "VBN1", "S": "VSS", "B": "VSS"}),
            "M4": Device("M4", "pmos", "svt", {"D": "FL", "G": "VBP1", "S": "VDD", "B": "VDD"}),
            "M5": Device("M5", "pmos", "svt", {"D": "FR", "G": "VBP1", "S": "VDD", "B": "VDD"}),
            "M6": Device("M6", "pmos", "svt", {"D": "CL", "G": "VBP2", "S": "FL", "B": "VDD"}),
            "M7": Device("M7", "pmos", "svt", {"D": "OUT", "G": "VBP2", "S": "FR", "B": "VDD"}),
            "M8": Device("M8", "nmos", "svt", {"D": "CL", "G": "VBN2", "S": "NL", "B": "VSS"}),
            "M9": Device("M9", "nmos", "svt", {"D": "OUT", "G": "VBN2", "S": "NR", "B": "VSS"}),
            "M10": Device("M10", "nmos", "svt", {"D": "NL", "G": "CL", "S": "VSS", "B": "VSS"}),
            "M11": Device("M11", "nmos", "svt", {"D": "NR", "G": "CL", "S": "VSS", "B": "VSS"}),
        },
        constraints={"match": [["M1", "M2"], ["M4", "M5"], ["M6", "M7"], ["M8", "M9"], ["M10", "M11"]]},
    )


def test_align_x_enforces_coaxial_channel_x_with_zero_overlaps() -> None:
    mod = _make_folded_cascode()
    plan = {
        "schema": SEMANTIC_PLAN_V3_SCHEMA,
        "circuit_role": "folded_cascode_ota",
        "symmetry_pairs": [["M1", "M2"], ["M4", "M5"], ["M6", "M7"], ["M8", "M9"], ["M10", "M11"]],
        "align_x": [["M4", "M6", "M8", "M10"], ["M5", "M7", "M9", "M11"]],
        "placements": [
            {"ref": "M1", "col": 0.0, "tier": 2.0, "flip_x": False},
            {"ref": "M2", "col": 1.0, "tier": 2.0, "flip_x": True},
            {"ref": "M3", "col": 0.5, "tier": 3.0, "flip_x": False},
            {"ref": "M4", "col": 2.0, "tier": 0.0, "flip_x": True},
            {"ref": "M5", "col": 3.0, "tier": 0.0, "flip_x": False},
            {"ref": "M6", "col": 2.0, "tier": 1.0, "flip_x": True},
            {"ref": "M7", "col": 3.0, "tier": 1.0, "flip_x": False},
            {"ref": "M8", "col": 2.0, "tier": 2.0, "flip_x": True},
            {"ref": "M9", "col": 3.0, "tier": 2.0, "flip_x": False},
            {"ref": "M10", "col": 2.0, "tier": 3.0, "flip_x": True},
            {"ref": "M11", "col": 3.0, "tier": 3.0, "flip_x": False},
        ],
    }
    snap, page = run_layer_b_pipeline(mod, semantic_plan=plan, strict_semantic_plan=True)
    assert page.metrics.hard_gates_passed
    assert page.metrics.device_overlaps == 0
    devs = dict(snap.placed_devs)
    left_xs = {round(devs[r].pins["D"][0], 1) for r in ("M4", "M6", "M8", "M10")}
    right_xs = {round(devs[r].pins["D"][0], 1) for r in ("M5", "M7", "M9", "M11")}
    assert len(left_xs) == 1
    assert len(right_xs) == 1


def test_corridors_validation_bonus_and_svs_routing() -> None:
    mod = _make_five_t_ota()
    with pytest.raises(SemanticPlanError) as exc_info:
        parse_semantic_plan(
            {
                "schema": SEMANTIC_PLAN_V3_SCHEMA,
                "placements": [{"ref": "M1", "col": 0.0, "tier": 1.0}],
                "partial": True,
                "net_hints": {"corridors": [{"net": "N1", "side": "diagonal"}]},
            },
            mod.devices.keys(),
            module=mod,
        )
    assert exc_info.value.reason == "invalid_net_hints"

    bonus = build_corridor_side_bonus(
        "top",
        [(100.0, 100.0, 400.0, 300.0)],
        [(140.0, 140.0), (340.0, 140.0)],
        grid_unit=20,
    )
    assert bonus
    assert max(bonus.values()) <= 0.45

    plan = {
        "schema": SEMANTIC_PLAN_V3_SCHEMA,
        "circuit_role": "five_t_ota",
        "symmetry_pairs": [["M1", "M2"], ["M3", "M4"]],
        "placements": [
            {"ref": "M3", "col": 0.0, "tier": 0.0, "flip_x": True},
            {"ref": "M4", "col": 1.0, "tier": 0.0, "flip_x": False},
            {"ref": "M1", "col": 0.0, "tier": 1.0, "flip_x": False},
            {"ref": "M2", "col": 1.0, "tier": 1.0, "flip_x": True},
            {"ref": "M5", "col": 0.5, "tier": 2.0, "flip_x": False},
        ],
        "net_hints": {
            "corridors": [{"net": "N1", "side": "top"}],
            "must_route_nets": ["N1", "OUT"],
        },
    }
    snap, page = run_layer_b_pipeline(mod, semantic_plan=plan, strict_semantic_plan=True)
    assert page.metrics.hard_gates_passed
    assert "N1" not in snap.stubbed_nets
    assert "OUT" not in snap.stubbed_nets


def test_must_route_nets_conflicts_with_stub_nets() -> None:
    mod = _make_five_t_ota()
    with pytest.raises(SemanticPlanError) as exc_info:
        parse_semantic_plan(
            {
                "schema": SEMANTIC_PLAN_V3_SCHEMA,
                "partial": True,
                "placements": [{"ref": "M1", "col": 0.0, "tier": 1.0}],
                "net_hints": {
                    "stub_nets": ["VBN"],
                    "must_route_nets": ["VBN"],
                },
            },
            mod.devices.keys(),
            module=mod,
        )
    assert exc_info.value.reason == "conflicting_net_hint"


def test_lock_and_grid_override_preserved_across_post_p4() -> None:
    mod = _make_five_t_ota()
    plan = {
        "schema": SEMANTIC_PLAN_V3_SCHEMA,
        "circuit_role": "five_t_ota",
        "symmetry_pairs": [["M1", "M2"], ["M3", "M4"]],
        "placements": [
            {"ref": "M3", "col": 0.0, "tier": 0.0, "flip_x": True},
            {"ref": "M4", "col": 1.0, "tier": 0.0, "flip_x": False},
            {"ref": "M1", "col": 0.0, "tier": 1.0, "flip_x": False},
            {"ref": "M2", "col": 1.0, "tier": 1.0, "flip_x": True},
            {"ref": "M5", "col": 0.5, "tier": 2.0, "flip_x": False, "grid_dx": 2, "lock": True},
        ],
    }
    parsed = parse_semantic_plan(plan, mod.devices.keys(), module=mod)
    m5_slot = next(s for s in parsed.placements if s.ref == "M5")
    assert m5_slot.is_override_locked()

    snap_base, _ = run_layer_b_pipeline(
        mod,
        semantic_plan={
            **plan,
            "placements": [
                {k: v for k, v in p.items() if k not in ("grid_dx", "lock")}
                for p in plan["placements"]
            ],
        },
        strict_semantic_plan=True,
    )
    snap_locked, page_locked = run_layer_b_pipeline(mod, semantic_plan=plan, strict_semantic_plan=True)
    assert page_locked.metrics.hard_gates_passed
    x_base = 0.5 * (dict(snap_base.placed_devs)["M5"].bbox[0] + dict(snap_base.placed_devs)["M5"].bbox[2])
    x_locked = 0.5 * (dict(snap_locked.placed_devs)["M5"].bbox[0] + dict(snap_locked.placed_devs)["M5"].bbox[2])
    assert abs((x_locked - x_base) - 40.0) < 1.0


def test_partial_plan_completion_and_strict_full_plan_default() -> None:
    mod = _make_folded_cascode()
    # Default partial=False must still reject missing refs
    with pytest.raises(SemanticPlanError) as exc_info:
        parse_semantic_plan(
            {
                "schema": SEMANTIC_PLAN_V3_SCHEMA,
                "placements": [
                    {"ref": "M1", "col": 0.0, "tier": 2.0, "flip_x": False},
                    {"ref": "M2", "col": 1.0, "tier": 2.0, "flip_x": True},
                ],
            },
            mod.devices.keys(),
            module=mod,
        )
    assert exc_info.value.reason == "missing_refs"

    # Opt-in partial=True anchors key diff pair + tail and lets compiler complete the rest
    partial_plan = {
        "schema": SEMANTIC_PLAN_V3_SCHEMA,
        "partial": True,
        "circuit_role": "folded_cascode_partial",
        "symmetry_pairs": [["M1", "M2"]],
        "placements": [
            {"ref": "M1", "col": 0.0, "tier": 2.0, "flip_x": False, "lock": True},
            {"ref": "M2", "col": 1.0, "tier": 2.0, "flip_x": True, "lock": True},
            {"ref": "M3", "col": 0.5, "tier": 3.0, "flip_x": False},
        ],
    }
    snap, page = run_layer_b_pipeline(mod, semantic_plan=partial_plan, strict_semantic_plan=True)
    assert page.metrics.hard_gates_passed
    assert page.metrics.device_overlaps == 0
    assert set(dict(snap.placed_devs).keys()) == set(mod.devices.keys())


def test_export_semantic_plan_roundtrip_and_cli_flag(tmp_path: Path) -> None:
    mod = _make_five_t_ota()
    snap, page = run_layer_b_pipeline(mod)
    assert page.metrics.hard_gates_passed

    exported = export_semantic_plan(mod, snap)
    assert exported["schema"] == SEMANTIC_PLAN_V3_SCHEMA
    assert len(exported["placements"]) == len(mod.devices)
    assert all("grid_xy" in p for p in exported["placements"])

    parsed = parse_semantic_plan(exported, mod.devices.keys(), module=mod)
    assert len(parsed.placements) == len(mod.devices)

    _, page_rt = run_layer_b_pipeline(mod, semantic_plan=exported, strict_semantic_plan=True)
    assert page_rt.metrics.hard_gates_passed
    assert page_rt.metrics.device_overlaps == 0

    # Verify CLI --export-plan end-to-end on a SPICE netlist
    sp_path = tmp_path / "ota.sp"
    sp_path.write_text(
        ".subckt FIVE_T_OTA VDD VSS INP INM VBN OUT\n"
        "M1 N1 INM TAIL VSS nmos W=1u L=180n\n"
        "M2 OUT INP TAIL VSS nmos W=1u L=180n\n"
        "M3 N1 N1 VDD VDD pmos W=2u L=180n\n"
        "M4 OUT N1 VDD VDD pmos W=2u L=180n\n"
        "M5 TAIL VBN VSS VSS nmos W=2u L=180n\n"
        ".ends FIVE_T_OTA\n",
        encoding="utf-8",
    )
    svg_out = tmp_path / "ota.svg"
    plan_out = tmp_path / "ota.base.plan.json"
    rc = cli_main(["render", str(sp_path), "-o", str(svg_out), "--export-plan", str(plan_out), "--strict"])
    assert rc == 0
    assert svg_out.is_file()
    assert plan_out.is_file()
    loaded = json.loads(plan_out.read_text(encoding="utf-8"))
    assert loaded["schema"] == SEMANTIC_PLAN_V3_SCHEMA
    assert len(loaded["placements"]) == 5

    # Re-render using the exported plan in strict mode
    svg_rt = tmp_path / "ota_rt.svg"
    rc_rt = cli_main(["render", str(sp_path), "--plan", str(plan_out), "--strict-plan", "--strict", "-o", str(svg_rt)])
    assert rc_rt == 0
    assert svg_rt.is_file()


def test_v3_rulebook_prompt_includes_progressive_override_guidance() -> None:
    prompt_v3 = compile_system_prompt(include_v3=True)
    assert "semantic-layout-plan-v3" in prompt_v3
    assert "partial" in prompt_v3
    assert "must_route_nets" in prompt_v3
    assert "--export-plan" in prompt_v3
