"""Full 23-benchmark acceptance and regression gate suite against why250/cktir benchmarks."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from cktir import load_design
from cktir.schematic import audit_svg_connectivity, compile_schematic

from cktir_flow.compiler import FlowSchematicCompiler
from cktir_flow.config import FlowConfig
from cktir_flow.layer_d import audit_page, audit_svg_viewbox_clipping, audit_vdd_label_crossings


def test_all_23_benchmarks_pass_hard_gates_and_quality_floors(
    cktir_benchmarks_dir: Path | None,
) -> None:
    if cktir_benchmarks_dir is None:
        pytest.skip("cktir benchmarks directory not available in environment")

    files = sorted([*(cktir_benchmarks_dir / "analog_ip").glob("*.ckt.json"), *(cktir_benchmarks_dir / "sar_adc").glob("*.ckt.json")])
    assert len(files) == 23

    p1_flow_scores: list[float] = []
    all_flow_scores: list[float] = []

    for path in files:
        rel = path.relative_to(cktir_benchmarks_dir).as_posix()
        mod = load_design(path).root

        res = FlowSchematicCompiler(FlowConfig(engine="p1p7")).compile(mod, solver="flow")
        m = res.metrics
        audit = audit_svg_connectivity(res, mod)
        clip = audit_svg_viewbox_clipping(res.svg)
        vdd_x = audit_vdd_label_crossings(res.svg)

        assert audit.passed, f"{rel}: connectivity audit failed {audit}"
        assert m.hard_gates_passed, f"{rel}: hard gates failed {m}"
        page_audit = audit_page(res, mod)
        assert all(v == 0 for v in page_audit.values()), f"{rel}: audit_page failed {page_audit}"
        assert clip == 0, f"{rel}: viewBox clipping={clip}"
        assert vdd_x == 0, f"{rel}: VDD label crossings={vdd_x}"
        min_floor = 75.0 if rel.startswith("analog_ip/") else 30.0
        assert m.layout_score >= min_floor, f"{rel}: score {m.layout_score} < {min_floor}"
        all_flow_scores.append(m.layout_score)

        if rel.startswith("analog_ip/"):
            assert m.distant_net_stubs == 0, f"{rel}: Pillar 1 must have 0 stubs"
            p1_flow_scores.append(m.layout_score)

        if rel == "sar_adc/cdac_array_8b.ckt.json":
            assert m.aspect_ratio <= 2.5
            assert m.layout_score >= 95.0
            assert m.distant_net_stubs == 0
        elif rel == "sar_adc/sar_logic_8b.ckt.json":
            assert m.aspect_ratio <= 3.5
            assert m.distant_net_stubs < 8
            assert m.layout_score >= 80.0
        elif rel == "sar_adc/sar_adc_top.ckt.json":
            assert clip == 0
            assert m.distant_net_stubs <= 2
            assert m.layout_score >= 60.0
        elif rel == "sar_adc/sar_seq_stage.ckt.json":
            assert m.distant_net_stubs == 0
            assert m.layout_score >= 30.0
        elif rel == "sar_adc/sar_adc_tb.ckt.json":
            assert m.distant_net_stubs == 0
            assert m.layout_score >= 82.0

    assert len(p1_flow_scores) == 12
    assert sum(p1_flow_scores) / len(p1_flow_scores) >= 88.0
    assert sum(all_flow_scores) / len(all_flow_scores) >= 80.0


def test_benchmarks_determinism_on_key_pain_points(cktir_benchmarks_dir: Path | None) -> None:
    if cktir_benchmarks_dir is None:
        pytest.skip("cktir benchmarks directory not available in environment")

    for rel in (
        "analog_ip/04_folded_cascode_ota.ckt.json",
        "analog_ip/05_rrio_opamp.ckt.json",
        "sar_adc/cdac_array_8b.ckt.json",
        "sar_adc/sar_logic_8b.ckt.json",
        "sar_adc/sar_adc_top.ckt.json",
        "sar_adc/sar_seq_stage.ckt.json",
        "sar_adc/sar_adc_tb.ckt.json",
    ):
        mod = load_design(cktir_benchmarks_dir / rel).root
        s1 = compile_schematic(mod, compiler="flow", solver="flow").svg
        s2 = compile_schematic(mod, compiler="flow", solver="flow").svg
        assert s1 == s2, f"Non-deterministic SVG output for {rel}"


def test_q1_common_audit_surfaces_planted_clipping_and_vdd_crossing(cktir_benchmarks_dir: Path | None) -> None:
    if cktir_benchmarks_dir is None:
        pytest.skip("cktir benchmarks directory not available in environment")
    mod = load_design(cktir_benchmarks_dir / "sar_adc" / "sar_adc_top.ckt.json").root
    clean_res = compile_schematic(mod, compiler="flow", solver="flow")
    clean_audit = audit_page(clean_res, mod)
    assert clean_audit["outside_points"] == 0
    assert clean_audit["vdd_label_crossings"] == 0

    clipped_svg = clean_res.svg.replace(
        "</svg>",
        '  <g class="wires"><path d="M -5000 -5000 L -4900 -5000"/></g>\n</svg>',
        1,
    )
    clipped_res = replace(clean_res, svg=clipped_svg)
    assert audit_page(clipped_res, mod)["outside_points"] > 0
    assert audit_page(clean_res, mod)["outside_points"] == 0

    vdd_cross_svg = clean_res.svg.replace(
        "</svg>",
        '  <path d="M 40 80 L 260 80" stroke="#dc2626"/>\n'
        '  <text x="150" y="73" fill="#dc2626">VDD</text>\n'
        '  <g class="wires"><path d="M 100 70 L 200 70"/></g>\n</svg>',
        1,
    )
    vdd_cross_res = replace(clean_res, svg=vdd_cross_svg)
    assert audit_page(vdd_cross_res, mod)["vdd_label_crossings"] > 0
    assert audit_page(clean_res, mod)["vdd_label_crossings"] == 0
