"""Tests for scripts/build_pages_showcase.py and GitHub Pages Milestone Golden vs cktir-flow workflow."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path


def _load_showcase_module():
    script_path = Path(__file__).resolve().parents[1] / "scripts/build_pages_showcase.py"
    spec = importlib.util.spec_from_file_location("build_pages_showcase", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["build_pages_showcase"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_build_pages_showcase_generates_milestone_comparison_homepage(tmp_path: Path) -> None:
    """build_showcase renders the Milestone Golden vs Flow comparison directly at index.html with blind aggregate KPIs."""
    mod = _load_showcase_module()
    corpus_dir = tmp_path / "corpus"
    (corpus_dir / "circuits/cal_inv").mkdir(parents=True)
    (corpus_dir / "circuits/secret_heldout_xyz").mkdir(parents=True)

    spice_txt = (
        ".subckt DEMO_INV IN OUT VDD VSS\n"
        "MP1 OUT IN VDD VDD sky130_fd_pr__pfet_01v8 W=2u L=0.18u\n"
        "MN1 OUT IN VSS VSS sky130_fd_pr__nfet_01v8 W=1u L=0.18u\n"
        ".ends DEMO_INV\n"
    )
    svg_txt = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200" width="200" height="200">'
        '<rect x="40" y="40" width="40" height="40" fill="none" stroke="#000"/>'
        '<line x1="10" y1="60" x2="40" y2="60" stroke="#000"/>'
        "</svg>"
    )
    (corpus_dir / "circuits/cal_inv/cal_inv.spice").write_text(spice_txt, encoding="utf-8")
    (corpus_dir / "circuits/cal_inv/cal_inv.svg").write_text(svg_txt, encoding="utf-8")
    (corpus_dir / "circuits/secret_heldout_xyz/secret.spice").write_text(spice_txt, encoding="utf-8")
    (corpus_dir / "circuits/secret_heldout_xyz/secret.svg").write_text(svg_txt, encoding="utf-8")

    manifest_path = corpus_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "entries": [
                    {
                        "id": "efx8jakksk",
                        "name": "Demo Cal Inverter",
                        "license": "CC0-1.0",
                        "split": "calibration",
                        "svg_path": "circuits/cal_inv/cal_inv.svg",
                        "netlist_path": "circuits/cal_inv/cal_inv.spice",
                        "componentCount": 2,
                    },
                    {
                        "id": "secret_heldout_xyz",
                        "name": "Secret Blind Circuit",
                        "license": "CC0-1.0",
                        "split": "heldout",
                        "svg_path": "circuits/secret_heldout_xyz/secret.svg",
                        "netlist_path": "circuits/secret_heldout_xyz/secret.spice",
                        "componentCount": 2,
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    out_dir = tmp_path / "_site"
    out_html = mod.build_showcase(manifest_path, out_dir)

    assert out_html.exists()
    index_html = (out_dir / "index.html").read_text(encoding="utf-8")
    assert index_html == out_html.read_text(encoding="utf-8")
    assert "Milestone v" in index_html
    assert 'class="eco-bar"' in index_html
    assert "https://why250.github.io/cktir/" in index_html
    assert "https://why250.github.io/cktir-eda/" in index_html
    assert "5T OTA (Current-Mirror Bias)" in index_html
    assert "Blind Held-Out Aggregate: 1/1 SVS" in index_html
    # Strict blind-set isolation: never expose held-out circuit IDs or names in public HTML
    assert "secret_heldout_xyz" not in index_html
    assert "Secret Blind Circuit" not in index_html
    assert "Sync Pan/Zoom" in index_html
    assert "Split Slider" in index_html
    assert "CC0-1.0" in index_html
    assert "golden_vs_flow.html" in index_html
    for theme in ("classic", "paper", "dark", "xschem"):
        assert f'"{theme}"' in index_html


def test_pages_workflow_builds_from_golden_corpus_without_vendoring() -> None:
    """pages.yml shallow-clones why250/cktir-golden-schematics at CI time and builds into _site."""
    repo_root = Path(__file__).resolve().parents[1]
    wf = (repo_root / ".github/workflows/pages.yml").read_text(encoding="utf-8")
    assert "why250/cktir-golden-schematics" in wf
    assert "scripts/build_pages_showcase.py" in wf
    assert "path: _site" in wf


def test_curated_calibration_plans_cover_all_six_and_compile_strictly(tmp_path: Path) -> None:
    """Every CURATED_CALIBRATION circuit has a semantic-layout-plan-v2 plan and compiles with semantic_plan_v2."""
    mod = _load_showcase_module()
    cal_ids = {spec.circuit_id for spec in mod.CURATED_CALIBRATION}
    assert set(mod.CURATED_CALIBRATION_PLANS.keys()) == cal_ids
    for cid, plan in mod.CURATED_CALIBRATION_PLANS.items():
        assert plan["schema"] in ("semantic-layout-plan-v2", "semantic-layout-plan-v3"), f"{cid} must use semantic-layout-plan-v2 or v3"
        assert plan.get("placements"), f"{cid} must define placements"

    # Compile a full 6T efx8jakksk netlist end-to-end through build_showcase to verify strict semantic_plan_v2
    corpus_dir = tmp_path / "corpus_5t"
    (corpus_dir / "circuits/ota_5t").mkdir(parents=True)
    spice_5t = (
        ".subckt ota_5t VDD VSS vinp vinn vout ibias\n"
        "XM1 net0 vinp net1 VSS sky130_fd_pr__nfet_01v8 W=96 L=1\n"
        "XM2 vout vinn net1 VSS sky130_fd_pr__nfet_01v8 W=96 L=1\n"
        "XM3 net0 net0 VDD VDD sky130_fd_pr__pfet_01v8 W=64 L=1\n"
        "XM4 vout net0 VDD VDD sky130_fd_pr__pfet_01v8 W=64 L=1\n"
        "XM5 net1 ibias VSS VSS sky130_fd_pr__nfet_01v8 W=200 L=3\n"
        "XM6 ibias ibias VSS VSS sky130_fd_pr__nfet_01v8 W=60 L=3\n"
        ".ends ota_5t\n"
    )
    svg_txt = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200" width="200" height="200">'
        '<rect x="40" y="40" width="40" height="40" fill="none" stroke="#000"/>'
        "</svg>"
    )
    (corpus_dir / "circuits/ota_5t/ota_5t.spice").write_text(spice_5t, encoding="utf-8")
    (corpus_dir / "circuits/ota_5t/ota_5t.svg").write_text(svg_txt, encoding="utf-8")
    manifest_path = corpus_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "entries": [
                    {
                        "id": "efx8jakksk",
                        "name": "Five-transistor OTA with current-mirror bias",
                        "license": "CC0-1.0",
                        "split": "calibration",
                        "svg_path": "circuits/ota_5t/ota_5t.svg",
                        "netlist_path": "circuits/ota_5t/ota_5t.spice",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    out_dir = tmp_path / "_site_5t"
    mod.build_showcase(manifest_path, out_dir, include_heldout_aggregate=False)
    html_out = (out_dir / "index.html").read_text(encoding="utf-8")
    assert '"placementStrategy": "semantic_plan_v2"' in html_out
    assert '"semanticReadabilityPassed": true' in html_out
    assert "Semantic Plan v2" in html_out


def test_two_terminal_passives_auto_orient_to_neighbors() -> None:
    """Symmetric passives (res/cap/ind) swap P/N pins automatically to face rails and connected nodes."""
    from cktir.model import Device, Module, Port

    from cktir_flow import FlowConfig, FlowSchematicCompiler
    from cktir_flow.layer_a.primitives import draw_two_terminal

    # Direct primitive check: swap_pn flips symmetric passives, leaves diode polarity intact
    cap_std = draw_two_terminal(100, 100, kind="cap", ref="C1", title="C1", subtitle="1p", horizontal=True)
    cap_swp = draw_two_terminal(100, 100, kind="cap", ref="C1", title="C1", subtitle="1p", horizontal=True, swap_pn=True)
    assert cap_std.pins["P"][0] < cap_std.pins["N"][0]
    assert cap_swp.pins["P"][0] > cap_swp.pins["N"][0]

    dio_std = draw_two_terminal(100, 100, kind="diode", ref="D1", title="D1", subtitle="D", horizontal=True)
    dio_swp = draw_two_terminal(100, 100, kind="diode", ref="D1", title="D1", subtitle="D", horizontal=True, swap_pn=True)
    assert dio_std.pins == dio_swp.pins

    # End-to-end semantic plan check: Vin->C1(P=net0,N=Vin)->L1(P=net1,N=net0)->M1, C3(P=VSS,N=net1)
    mod = Module(name="lna_orient", ports={"VDD": Port(name="VDD", direction="power"), "VSS": Port(name="VSS", direction="ground"), "Vin": Port(name="Vin", direction="in"), "Vout": Port(name="Vout", direction="out")})
    mod.devices["C1"] = Device(ref="C1", kind="cap", variant="cap", pins={"P": "net0", "N": "Vin"}, value="1p")
    mod.devices["L1"] = Device(ref="L1", kind="ind", variant="ind", pins={"P": "Vout", "N": "net0"}, value="1n")
    mod.devices["C3"] = Device(ref="C3", kind="cap", variant="cap", pins={"P": "VSS", "N": "Vout"}, value="1p")
    plan = {
        "schema": "semantic-layout-plan-v2",
        "port_sides": {"left": ["Vin"], "right": ["Vout"]},
        "placements": [
            {"ref": "C1", "col": 0.0, "tier": 0.0, "horizontal": True},
            {"ref": "L1", "col": 1.0, "tier": 0.0, "horizontal": True},
            {"ref": "C3", "col": 2.0, "tier": 0.0},
        ],
    }
    snap, res = FlowSchematicCompiler(FlowConfig(theme="classic")).compile_with_snapshot(
        mod, solver="flow", semantic_plan=plan, strict_semantic_plan=True,
    )
    assert res.metrics.hard_gates_passed
    pdevs = dict(snap.placed_devs)
    # C1: N(Vin) must face left, P(net0) must face right
    assert pdevs["C1"].pins["N"][0] < pdevs["C1"].pins["P"][0]
    # L1: N(net0) must face left, P(Vout) must face right
    assert pdevs["L1"].pins["N"][0] < pdevs["L1"].pins["P"][0]
    # C3: N(Vout) must be on top, P(VSS) must be on bottom
    assert pdevs["C3"].pins["N"][1] < pdevs["C3"].pins["P"][1]


def test_pages_showcase_includes_mobile_responsive_layout() -> None:
    mod = _load_showcase_module()
    html_out = mod.render_golden_vs_flow_html([], version="0.31.0")
    assert "@media (max-width: 820px)" in html_out
    assert "overflow-y:auto" in html_out
    assert "grid-template-columns:1fr" in html_out
