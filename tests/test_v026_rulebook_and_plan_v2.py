"""Tests for v0.26.0: F1 mirror-gate audit, F2 JSON rulebook, F3 plan-v2 & scorer exemption, F4 eval harness."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from cktir.model import Device, Module, Port
from cktir.parser import load_design

from cktir_flow.layer_b import run_layer_b_pipeline
from cktir_flow.layer_b.p6_closure import _count_perp_crossings, _index_prior_hv
from cktir_flow.layer_b.rulebook import (
    compile_system_prompt,
    load_semantic_rulebook,
    load_semantic_rules,
    render_prompt_markdown,
)
from cktir_flow.layer_b.semantic_plan import (
    SEMANTIC_PLAN_V2_SCHEMA,
    SemanticPlanError,
    parse_semantic_plan,
)
from cktir_flow.layer_d.orientation_audit import audit_mirror_gate_orientation
from cktir_flow.layer_d.semantic_audit import audit_semantic_readability

_REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_folded_cascode_module() -> Module:
    bench_dir = os.environ.get("CKTIR_BENCHMARKS_DIR")
    if bench_dir:
        cand = Path(bench_dir) / "analog_ip/04_folded_cascode_ota.ckt.json"
        if cand.is_file():
            return load_design(cand).root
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


def _fc_placements(inward_mirrors: bool) -> list[dict]:
    left_m = inward_mirrors
    right_m = not inward_mirrors
    return [
        {"ref": "M1", "col": 0.0, "tier": 2.0, "flip_x": False},
        {"ref": "M2", "col": 1.0, "tier": 2.0, "flip_x": True},
        {"ref": "M3", "col": 0.5, "tier": 3.0, "flip_x": False},
        {"ref": "M4", "col": 2.0, "tier": 0.0, "flip_x": left_m},
        {"ref": "M5", "col": 3.0, "tier": 0.0, "flip_x": right_m},
        {"ref": "M6", "col": 2.0, "tier": 1.0, "flip_x": left_m},
        {"ref": "M7", "col": 3.0, "tier": 1.0, "flip_x": right_m},
        {"ref": "M8", "col": 2.0, "tier": 2.0, "flip_x": left_m},
        {"ref": "M9", "col": 3.0, "tier": 2.0, "flip_x": right_m},
        {"ref": "M10", "col": 2.0, "tier": 3.0, "flip_x": left_m},
        {"ref": "M11", "col": 3.0, "tier": 3.0, "flip_x": right_m},
    ]


# --- F1: Mirror-gate orientation audit ---

def test_f1_mirror_gate_orientation_audit_flags_outward_and_passes_inward() -> None:
    mod = _make_folded_cascode_module()
    sym = [["M1", "M2"], ["M4", "M5"], ["M6", "M7"], ["M8", "M9"], ["M10", "M11"]]

    plan_outward = {
        "schema": "semantic-layout-plan-v1",
        "circuit_role": "folded_cascode_ota",
        "symmetry_pairs": sym,
        "placements": _fc_placements(inward_mirrors=False),
    }
    snap_out, _ = run_layer_b_pipeline(mod, semantic_plan=plan_outward, strict_semantic_plan=True)
    rep_out = audit_semantic_readability(
        mod, dict(snap_out.placed_devs), snap_out.power_rails, snap_out.ground_rails,
        sym_pairs=[tuple(p) for p in sym],
    )
    assert len(rep_out.outward_mirror_gates) == 4
    assert "M4/M5(VBP1)" in rep_out.outward_mirror_gates
    assert "M10/M11(CL)" in rep_out.outward_mirror_gates

    plan_inward = {
        "schema": "semantic-layout-plan-v1",
        "circuit_role": "folded_cascode_ota",
        "symmetry_pairs": sym,
        "placements": _fc_placements(inward_mirrors=True),
    }
    snap_in, _ = run_layer_b_pipeline(mod, semantic_plan=plan_inward, strict_semantic_plan=True)
    outward_in = audit_mirror_gate_orientation(
        mod, dict(snap_in.placed_devs), snap_in.power_rails, snap_in.ground_rails,
        sym_pairs=[tuple(p) for p in sym],
    )
    assert outward_in == ()


# --- F2: Stdlib JSON rulebook, ablation & doc sync ---

def test_f2_rulebook_examples_valid_and_doc_in_sync() -> None:
    rb = load_semantic_rulebook()
    rules = load_semantic_rules()
    assert len(rules) >= 6

    for rule in rules:
        assert rule.unit_example is not None, f"Rule {rule.id} missing unit_example"
        parsed = parse_semantic_plan(rule.unit_example["plan"], rule.unit_example["valid_refs"])
        assert len(parsed.placements) == len(rule.unit_example["valid_refs"])

    p_v1 = compile_system_prompt(rb, include_v2=False)
    p_v2 = compile_system_prompt(rb, include_v2=True)
    assert "R07" not in p_v1 and "semantic-layout-plan-v1" in p_v1
    assert "semantic-layout-plan-v2" in p_v2
    assert len(p_v1) // 4 < 1200

    p_ablated = compile_system_prompt(rb, disabled_ids=["R04_MIRROR_GATES_INWARD"])
    assert "Shared-Gate Mirror Orientation" not in p_ablated

    doc_text = (_REPO_ROOT / "docs/semantic-layout-plan-prompt.md").read_text(encoding="utf-8")
    assert doc_text == render_prompt_markdown(rb)


# --- F3: Backward-compatible plan-v2 & declared bias-stub scorer exemption ---

def test_f3_plan_v2_validation_and_folded_cascode_improvement() -> None:
    mod = _make_folded_cascode_module()
    sym = [["M1", "M2"], ["M4", "M5"], ["M6", "M7"], ["M8", "M9"], ["M10", "M11"]]

    # v1 must still reject v2-only fields strictly
    bad_v1 = {
        "schema": "semantic-layout-plan-v1",
        "circuit_role": "folded_cascode_ota",
        "groups": [{"id": "g0", "refs": ["M1", "M2", "M3"], "order": 0}],
        "placements": _fc_placements(inward_mirrors=True),
    }
    with pytest.raises(SemanticPlanError) as exc_v1:
        parse_semantic_plan(bad_v1, mod.devices.keys(), module=mod)
    assert exc_v1.value.reason == "unknown_field"

    # v2 must reject ineligible 2-pin primary signal net in stub_nets
    bad_stub = {
        "schema": SEMANTIC_PLAN_V2_SCHEMA,
        "circuit_role": "folded_cascode_ota",
        "placements": _fc_placements(inward_mirrors=True),
        "net_hints": {"stub_nets": ["NL"]},
    }
    with pytest.raises(SemanticPlanError) as exc_stub:
        parse_semantic_plan(bad_stub, mod.devices.keys(), module=mod)
    assert exc_stub.value.reason == "ineligible_stub_net"

    # Valid v2 plan with groups + align_x + bias stub_nets + port_sides
    plan_v2 = {
        "schema": SEMANTIC_PLAN_V2_SCHEMA,
        "circuit_role": "folded_cascode_ota",
        "groups": [
            {"id": "input_stage", "refs": ["M1", "M2", "M3"], "order": 0},
            {"id": "cascode_stage", "refs": ["M4", "M5", "M6", "M7", "M8", "M9", "M10", "M11"], "order": 1},
        ],
        "symmetry_pairs": sym,
        "align_x": [["M4", "M6", "M8", "M10"], ["M5", "M7", "M9", "M11"]],
        "placements": _fc_placements(inward_mirrors=True),
        "net_hints": {"stub_nets": ["VBP1", "VBP2", "VBN1", "VBN2"]},
        "port_sides": {"left": ["INM", "INP"], "right": ["OUT"]},
    }
    snap_v2, page_v2 = run_layer_b_pipeline(mod, semantic_plan=plan_v2, strict_semantic_plan=True)
    assert page_v2.metrics.hard_gates_passed
    ph, pv = _index_prior_hv(snap_v2.wire_segments)
    ww_cross = _count_perp_crossings(snap_v2.wire_segments, ph, pv)
    assert page_v2.metrics.total_wire_length <= 2700.0
    assert page_v2.metrics.wire_bends <= 12
    assert ww_cross <= 10
    assert page_v2.metrics.layout_score >= 95.0
    assert set(snap_v2.declared_stub_nets) == {"VBP1", "VBP2", "VBN1", "VBN2"}


# --- F4: Eval harness metrics & strict cal-only few-shot isolation ---

def _load_script_module(script_name: str):
    import importlib.util
    import sys

    path = Path(__file__).resolve().parent.parent / "scripts" / script_name
    spec = importlib.util.spec_from_file_location(script_name.replace(".py", ""), path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_f4_eval_metrics_and_few_shot_cal_isolation(tmp_path: Path) -> None:
    eval_mod = _load_script_module("eval_semantic_prompt.py")
    gen_mod = _load_script_module("generate_semantic_plan.py")
    kendall_tau_col_order = eval_mod.kendall_tau_col_order
    symmetry_pair_f1 = eval_mod.symmetry_pair_f1
    retrieve_few_shot_examples = gen_mod.retrieve_few_shot_examples

    assert kendall_tau_col_order({"M1": 0.0, "M2": 1.0, "M3": 2.0}, {"M1": 0.0, "M2": 1.0, "M3": 2.0}) == 1.0
    assert kendall_tau_col_order({"M1": 2.0, "M2": 1.0, "M3": 0.0}, {"M1": 0.0, "M2": 1.0, "M3": 2.0}) == -1.0
    assert symmetry_pair_f1([("M1", "M2"), ("M3", "M4")], [("M2", "M1"), ("M3", "M4")]) == 1.0

    # Create synthetic cal + heldout corpus to verify strict split isolation & leave-one-out
    cal = tmp_path / "cal"
    held = tmp_path / "heldout"
    cal.mkdir()
    held.mkdir()
    sample_ckt = {
        "$schema": "cktir/v0.1",
        "module": "INV",
        "kind": "module",
        "ports": {"VDD": "inout power v=1.8", "VSS": "inout power v=0", "IN": "in signal", "OUT": "out signal"},
        "devices": {
            "M1": "pmos.svt (OUT IN VDD B=VDD)",
            "M2": "nmos.svt (OUT IN VSS B=VSS)",
        },
    }
    sample_plan = {
        "schema": "semantic-layout-plan-v1",
        "circuit_role": "inv",
        "symmetry_pairs": [],
        "placements": [
            {"ref": "M1", "col": 0.0, "tier": 0.0, "flip_x": False},
            {"ref": "M2", "col": 0.0, "tier": 1.0, "flip_x": False},
        ],
    }
    for folder, name in ((cal, "cal_inv"), (held, "held_inv")):
        (folder / f"{name}.ckt.json").write_text(json.dumps(sample_ckt), encoding="utf-8")
        (folder / f"{name}.plan.json").write_text(json.dumps(sample_plan), encoding="utf-8")

    # Must retrieve only from cal, never heldout, and exclude self
    shots = retrieve_few_shot_examples(set(), tmp_path, k=5, exclude_stem="other")
    assert len(shots) == 1
    shots_self = retrieve_few_shot_examples(set(), tmp_path, k=5, exclude_stem="cal_inv")
    assert len(shots_self) == 0
