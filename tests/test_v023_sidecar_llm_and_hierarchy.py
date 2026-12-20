"""Tests for v0.23.0 E1 (sidecar auto-discovery & --plan-dir), E2 (LLM repair loop), E3 (hierarchy)."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest
from cktir.model import Device, Instance, Module, Port
from cktir.parser import load_design

from cktir_flow import FlowConfig, FlowSchematicCompiler
from cktir_flow.cli import main as cli_main
from cktir_flow.layer_b import SemanticPlanError, parse_semantic_plan, run_layer_b_pipeline

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_script_module(script_name: str):
    path = REPO_ROOT / "scripts" / script_name
    spec = importlib.util.spec_from_file_location(script_name.replace(".py", ""), path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _make_inverter_spice(path: Path) -> Path:
    path.write_text(
        ".subckt inv VIN VOUT VDD VSS\n"
        "MP1 VOUT VIN VDD VDD pfet\n"
        "MN1 VOUT VIN VSS VSS nfet\n"
        ".ends inv\n",
        encoding="utf-8",
    )
    return path


def _make_inv_plan(col_p: int = 0, col_n: int = 0) -> dict[str, object]:
    return {
        "schema": "semantic-layout-plan-v1",
        "placements": [
            {"ref": "MP1", "col": col_p, "tier": 0, "flip_x": False},
            {"ref": "MN1", "col": col_n, "tier": 1, "flip_x": False},
        ],
    }


def _make_mixed_module() -> Module:
    return Module(
        name="mixed_top",
        ports={"IN": Port(name="IN", direction="in"), "OUT": Port(name="OUT", direction="out"), "VDD": Port(name="VDD", direction="inout"), "VSS": Port(name="VSS", direction="inout")},
        devices={
            "R1": Device(ref="R1", kind="res", variant="ideal", pins={"P": "IN", "N": "MID"}, params={"r": "10k"}),
            "C1": Device(ref="C1", kind="cap", variant="ideal", pins={"P": "OUT", "N": "VSS"}, params={"c": "1p"}),
        },
        instances={
            "XBUF": Instance(
                name="XBUF",
                module_name="BUF_CELL",
                pin_bindings={"IN": "MID", "OUT": "OUT", "VDD": "VDD", "VSS": "VSS"},
            ),
        },
    )


def test_e1_sidecar_auto_discovery_and_opt_out(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    sp = _make_inverter_spice(tmp_path / "inv.sp")
    sidecar = tmp_path / "inv.plan.json"
    sidecar.write_text(json.dumps(_make_inv_plan()), encoding="utf-8")
    out_svg = tmp_path / "inv.svg"

    rc = cli_main(["render", str(sp), "-o", str(out_svg), "--strict-plan", "--strict", "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["plan"] == str(sidecar)
    assert payload["hard_gates_passed"] is True

    # Opt-out via --no-auto-plan
    out_svg2 = tmp_path / "inv_noplan.svg"
    rc2 = cli_main(["render", str(sp), "-o", str(out_svg2), "--no-auto-plan", "--json"])
    assert rc2 == 0
    payload2 = json.loads(capsys.readouterr().out)
    assert payload2["plan"] is None

    # Explicit --plan overrides sidecar
    explicit = tmp_path / "custom.plan.json"
    explicit.write_text(json.dumps(_make_inv_plan(col_p=1, col_n=1)), encoding="utf-8")
    out_svg3 = tmp_path / "inv_explicit.svg"
    rc3 = cli_main(["render", str(sp), "-o", str(out_svg3), "--plan", str(explicit), "--strict-plan", "--json"])
    assert rc3 == 0
    payload3 = json.loads(capsys.readouterr().out)
    assert payload3["plan"] == str(explicit)


def test_e1_recursive_plan_dir_sidecars(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    sp = tmp_path / "top.sp"
    sp.write_text(
        ".subckt inv_leaf A Y VDD VSS\n"
        "MP1 Y A VDD VDD pfet\n"
        "MN1 Y A VSS VSS nfet\n"
        ".ends inv_leaf\n"
        ".subckt top IN OUT VDD VSS\n"
        "X1 IN OUT VDD VSS inv_leaf\n"
        ".ends top\n",
        encoding="utf-8",
    )
    plan_dir = tmp_path / "plans"
    plan_dir.mkdir()
    (plan_dir / "inv_leaf.plan.json").write_text(json.dumps(_make_inv_plan()), encoding="utf-8")
    (plan_dir / "top.plan.json").write_text(
        json.dumps(
            {
                "schema": "semantic-layout-plan-v1",
                "placements": [{"ref": "inst:X1", "col": 0, "tier": 0}],
            }
        ),
        encoding="utf-8",
    )
    out_svg = tmp_path / "top.svg"
    out_html = tmp_path / "top.html"
    rc = cli_main(
        [
            "render",
            str(sp),
            "--subckt",
            "top",
            "--plan-dir",
            str(plan_dir),
            "--recursive",
            "--strict-plan",
            "-o",
            str(out_svg),
            "--html",
            str(out_html),
            "--json",
        ]
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["hard_gates_passed"] is True
    assert out_html.is_file()


def test_e2_llm_plan_verify_repair_loop_mocked(tmp_path: Path) -> None:
    gen = _load_script_module("generate_semantic_plan.py")
    sp = _make_inverter_spice(tmp_path / "inv.sp")
    out_plan = tmp_path / "inv.plan.json"
    out_svg = tmp_path / "inv.svg"

    calls: list[list[dict[str, str]]] = []

    def fake_transport(messages: list[dict[str, str]]) -> str:
        calls.append(messages)
        if len(calls) == 1:
            # First attempt misses MN1 -> triggers --strict-plan exit code 2
            return json.dumps({
                "schema": "semantic-layout-plan-v1",
                "placements": [{"ref": "MP1", "col": 0, "tier": 0, "flip_x": False}],
            })
        # Second attempt repairs missing ref
        return f"```json\n{json.dumps(_make_inv_plan())}\n```"

    result = gen.run_plan_verify_repair_loop(
        sp,
        out_plan,
        render_svg=out_svg,
        max_repairs=1,
        transport=fake_transport,
    )
    assert result["status"] == "passed"
    assert result["attempts"] == 2
    assert len(calls) == 2
    assert "missing_refs" in calls[1][-1]["content"] or "MN1" in calls[1][-1]["content"]
    assert out_plan.is_file()
    assert out_svg.is_file()


def test_e3_mixed_device_and_instance_semantic_plan() -> None:
    mod = _make_mixed_module()
    plan = {
        "schema": "semantic-layout-plan-v1",
        "placements": [
            {"ref": "R1", "col": 0, "tier": 0, "flip_x": False},
            {"ref": "inst:XBUF", "col": 1, "tier": 0},
            {"ref": "C1", "col": 2, "tier": 0, "flip_x": False},
        ],
    }
    parsed = parse_semantic_plan(plan, mod.devices.keys(), valid_instance_refs=mod.instances.keys())
    assert sum(1 for p in parsed.placements if p.is_instance) == 1
    assert sum(1 for p in parsed.placements if not p.is_instance) == 2

    snap, res = run_layer_b_pipeline(mod, semantic_plan=plan, strict_semantic_plan=True)
    assert snap.placement_strategy == "semantic_plan_v1"
    assert res.metrics.hard_gates_passed is True
    assert res.metrics.device_overlaps == 0
    assert "XBUF" in dict(snap.placed_insts)
    assert set(dict(snap.placed_devs).keys()) == {"R1", "C1"}


def test_e3_hierarchical_sar_adc_top_semantic_plan(cktir_benchmarks_dir: Path | None) -> None:
    if cktir_benchmarks_dir is None:
        pytest.skip("CKTIR_BENCHMARKS_DIR not set")
    sar_path = cktir_benchmarks_dir / "sar_adc" / "sar_adc_top.ckt.json"
    if not sar_path.is_file():
        pytest.skip(f"Missing {sar_path}")
    sar = load_design(sar_path).root
    sar_plan = {
        "schema": "semantic-layout-plan-v1",
        "placements": [
            {"ref": "XSWP", "col": 0, "tier": 0},
            {"ref": "XSWN", "col": 0, "tier": 1},
            {"ref": "XBIAS", "col": 0, "tier": 2},
            {"ref": "XCDAC", "col": 1, "tier": 0},
            {"ref": "XCLK", "col": 1, "tier": 1},
            {"ref": "XCOMP", "col": 2, "tier": 0},
            {"ref": "inst:XLOGIC", "col": 3, "tier": 0},
        ],
    }
    snap, res = run_layer_b_pipeline(sar, semantic_plan=sar_plan, strict_semantic_plan=True)
    assert snap.placement_strategy == "semantic_plan_v1"
    assert res.metrics.hard_gates_passed is True
    assert res.metrics.device_overlaps == 0
    assert len(snap.placed_insts) == 7

    # Missing instance must raise SemanticPlanError under strict mode
    bad_plan = {
        "schema": "semantic-layout-plan-v1",
        "placements": sar_plan["placements"][:-1],
    }
    with pytest.raises(SemanticPlanError):
        run_layer_b_pipeline(sar, semantic_plan=bad_plan, strict_semantic_plan=True)

    # Also verify FlowSchematicCompiler respects hints["semantic_plan"]
    sar.hints["semantic_plan"] = sar_plan
    compiled = FlowSchematicCompiler(FlowConfig()).compile(sar)
    assert compiled.metrics.hard_gates_passed is True
    assert compiled.metrics.device_overlaps == 0


def test_e4_two_way_semantic_showcase_html_omits_baseline_panel() -> None:
    showcase = _load_script_module("build_pages_showcase.py")
    assert not hasattr(showcase, "CURATED_HELDOUT")
    assert not hasattr(showcase, "CURATED_SEMANTIC_PLANS")
    cal_ids = {spec.circuit_id for spec in showcase.CURATED_CALIBRATION}
    assert cal_ids == set(showcase.CURATED_CALIBRATION_PLANS.keys())
    sample_records = [
        {
            "id": "synth_ota_15t",
            "title": "Synthetic 15T Op-Amp",
            "name": "synth_ota_15t",
            "category": "Analog OpAmp",
            "blurb": "15T synthetic op amp",
            "split": "calibration",
            "license": "CC0-1.0",
            "deviceCount": 15,
            "placementStrategy": "semantic_plan_v1",
            "goldenScore": 78.3,
            "flowScore": 76.5,
            "flowInternalScore": 91.3,
            "hardGatesPassed": True,
            "overlaps": 0,
            "wireLength": 5220,
            "wireBends": 24,
            "aspectRatio": 2.94,
            "goldenSvg": '<svg viewBox="0 0 100 100"></svg>',
            "flowSvgs": {"classic": '<svg viewBox="0 0 100 100"></svg>'},
            "sourceUrl": "https://github.com/why250/cktir-golden-schematics",
        }
    ]
    html_out = showcase.render_golden_vs_flow_html(sample_records, version="0.24.0")
    assert "Semantic Plan" in html_out
    assert '"semantic_plan_v1"' in html_out
    assert "Baseline Flow" not in html_out
    assert "3-Way (Semantic Plan)" not in html_out
