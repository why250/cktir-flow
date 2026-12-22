"""Targeted regression tests for PR-0: compliance, non-visual bug fixes, and single-compile CLI export."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from cktir.model import Device, Instance, Module, Port

from cktir_flow import (
    MILP_NODE_LIMIT,
    SEMANTIC_PLAN_V3_SCHEMA,
    FlowSchematicCompiler,
    HighsMilpPlacementSolver,
    SemanticLayoutPlan,
    parse_semantic_plan,
)
from cktir_flow.cli import main as cli_main
from cktir_flow.layer_a.primitives import SymbolRender, render_device_symbol
from cktir_flow.layer_c.pin_orientation import optimize_device_orientations
from cktir_flow.viewer import build_viewer_html


def test_semantic_plan_v3_roundtrip_preserves_density_rails_signal_paths_and_feedback_nets() -> None:
    raw = {
        "schema": SEMANTIC_PLAN_V3_SCHEMA,
        "circuit_role": "Two-stage Miller-compensated op-amp",
        "density": "compact",
        "partial": True,
        "symmetry_pairs": [["M1", "M2"]],
        "groups": [{"id": "stage1", "refs": ["M1", "M2"], "order": 0}],
        "align_x": [["M1", "M3"]],
        "rails": {
            "power": ["VDD"],
            "ground": ["VSS"],
            "mid": ["VCM"],
        },
        "signal_paths": [["M1", "M3", "inst:XBUF"]],
        "net_hints": {
            "stub_nets": ["VBIAS"],
            "must_route_nets": ["OUT"],
            "diff_pairs": [["VINP", "VINN"]],
            "corridors": [{"net": "VFB", "side": "bottom"}],
            "feedback_nets": ["VFB"],
        },
        "port_sides": {"left": ["VINP", "VINN"], "right": ["OUT"]},
        "placements": [
            {"ref": "M1", "col": 0.0, "tier": 1.0, "flip_x": False},
            {"ref": "M2", "col": 1.0, "tier": 1.0, "flip_x": True},
            {"ref": "M3", "col": 0.0, "tier": 2.0, "flip_x": False},
            {"ref": "inst:XBUF", "col": 3.0, "tier": 1.0},
        ],
    }
    dev_refs = ["M1", "M2", "M3"]
    inst_refs = ["XBUF"]
    parsed_1 = parse_semantic_plan(raw, dev_refs, valid_instance_refs=inst_refs)
    assert isinstance(parsed_1, SemanticLayoutPlan)

    # Re-parse the SemanticLayoutPlan object directly via _plan_to_raw_dict
    parsed_2 = parse_semantic_plan(parsed_1, dev_refs, valid_instance_refs=inst_refs)
    assert parsed_2 == parsed_1
    assert parsed_2.density == "compact"
    assert parsed_2.rails.power == ("VDD",)
    assert parsed_2.rails.ground == ("VSS",)
    assert parsed_2.rails.mid == ("VCM",)
    assert parsed_2.signal_paths == (("M1", "M3", "XBUF"),)
    assert parsed_2.net_hints.feedback_nets == ("VFB",)


def test_pin_orientation_reads_instance_pin_bindings_in_mixed_module() -> None:
    m1 = Device(ref="M1", kind="nmos", variant="lv", pins={"D": "n_top", "G": "sig", "S": "gnd", "B": "gnd"})
    m2 = Device(ref="M2", kind="nmos", variant="lv", pins={"D": "n_top", "G": "bias", "S": "gnd", "B": "gnd"})
    xbuf = Instance(
        name="XBUF",
        module_name="BUF",
        pin_bindings={"OUT": "sig", "IN": "in_ext", "VSS": "gnd"},
    )
    mod = Module(
        name="mixed_orient",
        ports={p: Port(name=p, direction="inout") for p in ("in_ext", "n_top", "bias", "gnd")},
        devices={"M1": m1, "M2": m2},
        instances={"XBUF": xbuf},
    )
    # Place M1 on the left with Gate facing left (flip_x=False), while XBUF sits to M1's right driving 'sig'.
    placed_devs = {
        "M1": render_device_symbol(m1, 100.0, 200.0, flip_x=False),
        "M2": render_device_symbol(m2, 100.0, 360.0, flip_x=False),
    }
    placed_insts = {
        "XBUF": SymbolRender(svg="", bbox=(320.0, 160.0, 420.0, 240.0), pins={"OUT": (320.0, 200.0), "IN": (420.0, 200.0), "VSS": (370.0, 240.0)}),
    }

    updated = optimize_device_orientations(
        mod,
        placed_devs,
        placed_insts,
        rails={"gnd"},
        min_hpwl_gain=10.0,
    )
    assert updated["M1"].pins["G"][0] > placed_devs["M1"].pins["G"][0]


def test_visual_diff_check_uses_valid_render_visual_diff_png_kwargs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import importlib.util

    sp = tmp_path / "inv.sp"
    sp.write_text(
        ".subckt inv VIN VOUT VDD VSS\n"
        "MP1 VOUT VIN VDD VDD pfet\n"
        "MN1 VOUT VIN VSS VSS nfet\n"
        ".ends inv\n",
        encoding="utf-8",
    )
    before_svg = tmp_path / "before.svg"
    before_svg.write_text('<svg viewBox="0 0 100 100"></svg>', encoding="utf-8")
    out_png = tmp_path / "diff.png"

    script_path = Path(__file__).resolve().parent.parent / "scripts" / "visual_diff_check.py"
    spec = importlib.util.spec_from_file_location("visual_diff_check_pr0", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)

    captured: dict[str, object] = {}

    def fake_render(golden_svg: str, flow_svg: str, out_path: Path, *, title: str = "", golden_score: float = 0.0, flow_score: float = 0.0) -> bool:
        captured["title"] = title
        captured["flow_score"] = flow_score
        captured["out_path"] = out_path
        return True

    monkeypatch.setattr(mod, "render_visual_diff_png", fake_render)
    monkeypatch.setattr(
        sys,
        "argv",
        ["visual_diff_check.py", str(sp), "--before-svg", str(before_svg), "--out-diff-png", str(out_png)],
    )
    assert mod.main() == 0
    assert captured["out_path"] == out_png
    assert "inv" in str(captured["title"])
    assert isinstance(captured["flow_score"], float)


def test_viewer_html_defines_net_hl_net_dim_and_dragging_css(tmp_path: Path) -> None:
    ckt_json = tmp_path / "simple.ckt.json"
    ckt_json.write_text(
        json.dumps(
            {
                "cktir_version": "0.1",
                "root": "inv",
                "modules": [
                    {
                        "name": "inv",
                        "ports": [
                            {"name": "VIN", "direction": "in"},
                            {"name": "VOUT", "direction": "out"},
                            {"name": "VDD", "direction": "inout"},
                            {"name": "VSS", "direction": "inout"},
                        ],
                        "devices": [
                            {"ref": "MP1", "kind": "pmos", "pins": {"D": "VOUT", "G": "VIN", "S": "VDD", "B": "VDD"}},
                            {"ref": "MN1", "kind": "nmos", "pins": {"D": "VOUT", "G": "VIN", "S": "VSS", "B": "VSS"}},
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    html_out = build_viewer_html(ckt_json)
    assert ".net-hl" in html_out
    assert ".net-dim" in html_out
    assert ".dragging" in html_out


def test_highs_milp_placement_solver_uses_deterministic_mip_max_nodes(monkeypatch: pytest.MonkeyPatch) -> None:
    import highspy  # type: ignore[import-not-found]

    recorded_options: list[tuple[str, object]] = []
    orig_set_option = highspy.Highs.setOptionValue

    def spy_set_option(self, name: str, value: object):  # type: ignore[no-untyped-def]
        recorded_options.append((name, value))
        return orig_set_option(self, name, value)

    monkeypatch.setattr(highspy.Highs, "setOptionValue", spy_set_option)

    mod = Module(
        name="two_res",
        ports={"IN": Port(name="IN", direction="in"), "OUT": Port(name="OUT", direction="out"), "GND": Port(name="GND", direction="inout")},
        devices={
            "R1": Device(ref="R1", kind="res", variant="ideal", pins={"P": "IN", "N": "MID"}, params={"r": "1k"}),
            "R2": Device(ref="R2", kind="res", variant="ideal", pins={"P": "MID", "N": "OUT"}, params={"r": "2k"}),
        },
        instances={},
    )
    solver = HighsMilpPlacementSolver()
    assert solver.node_limit == MILP_NODE_LIMIT
    solver.solve(mod, [], [], set(), {"GND"})

    opt_dict = dict(recorded_options)
    assert opt_dict.get("mip_max_nodes") == MILP_NODE_LIMIT
    assert "time_limit" not in opt_dict


def test_cli_render_compiles_once_and_preserves_semantic_plan_across_rnl_and_eda(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sp = tmp_path / "pair.sp"
    sp.write_text(
        ".subckt pair IN OUT VDD VSS\n"
        "R1 IN MID 1k\n"
        "R2 MID OUT 2k\n"
        ".ends pair\n",
        encoding="utf-8",
    )
    plan_a = tmp_path / "plan_a.json"
    plan_a.write_text(
        json.dumps(
            {
                "schema": "semantic-layout-plan-v1",
                "placements": [
                    {"ref": "R1", "col": 0, "tier": 0},
                    {"ref": "R2", "col": 1, "tier": 0},
                ],
            }
        ),
        encoding="utf-8",
    )
    plan_b = tmp_path / "plan_b.json"
    plan_b.write_text(
        json.dumps(
            {
                "schema": "semantic-layout-plan-v1",
                "placements": [
                    {"ref": "R1", "col": 0, "tier": 0},
                    {"ref": "R2", "col": 4, "tier": 0},
                ],
            }
        ),
        encoding="utf-8",
    )

    compiled_calls: list[str] = []
    orig_compile = FlowSchematicCompiler.compile_with_snapshot

    def spy_compile(self, module, *args, **kwargs):  # type: ignore[no-untyped-def]
        compiled_calls.append(module.name)
        return orig_compile(self, module, *args, **kwargs)

    pytest.importorskip("cktir_eda")
    monkeypatch.setattr(FlowSchematicCompiler, "compile_with_snapshot", spy_compile)

    out_svg = tmp_path / "out_a.svg"
    out_rnl_a = tmp_path / "out_a.rnl.sp"
    out_eda_a = tmp_path / "out_a.eda.json"
    rc_a = cli_main(
        [
            "render",
            str(sp),
            "--plan",
            str(plan_a),
            "--strict-plan",
            "-o",
            str(out_svg),
            "--rnl",
            str(out_rnl_a),
            "--eda-source",
            str(out_eda_a),
            "--json",
        ]
    )
    assert rc_a == 0
    # Root module must be compiled exactly once across SVG + RNL + EDA export
    assert compiled_calls == ["pair"]

    out_rnl_b = tmp_path / "out_b.rnl.sp"
    out_eda_b = tmp_path / "out_b.eda.json"
    rc_b = cli_main(
        [
            "render",
            str(sp),
            "--plan",
            str(plan_b),
            "--strict-plan",
            "--rnl",
            str(out_rnl_b),
            "--eda-source",
            str(out_eda_b),
            "--json",
        ]
    )
    assert rc_b == 0
    assert compiled_calls == ["pair", "pair"]

    # Swapping R1/R2 columns in --plan must change exported EDA and RNL positions
    eda_a = json.loads(out_eda_a.read_text(encoding="utf-8"))
    eda_b = json.loads(out_eda_b.read_text(encoding="utf-8"))
    pos_a = {inst["reference"]: inst["sourcePosition"]["x"] for inst in eda_a["circuits"][0]["instances"]}
    pos_b = {inst["reference"]: inst["sourcePosition"]["x"] for inst in eda_b["circuits"][0]["instances"]}
    assert pos_a["R1"] < pos_a["R2"]
    assert (pos_b["R2"] - pos_b["R1"]) > (pos_a["R2"] - pos_a["R1"])
    assert out_rnl_a.read_text(encoding="utf-8") != out_rnl_b.read_text(encoding="utf-8")
