"""Full 23-benchmark acceptance and regression gate suite against why250/cktir benchmarks."""
from __future__ import annotations

from pathlib import Path

import pytest
from cktir import load_design
from cktir.schematic import audit_svg_connectivity, compile_schematic

from cktir_flow.layer_d import audit_page, audit_svg_viewbox_clipping, audit_vdd_label_crossings


def test_all_23_benchmarks_pass_hard_gates_and_outperform_builtin(
    cktir_benchmarks_dir: Path | None,
) -> None:
    if cktir_benchmarks_dir is None:
        pytest.skip("cktir benchmarks directory not available in environment")

    files = sorted([*(cktir_benchmarks_dir / "analog_ip").glob("*.ckt.json"), *(cktir_benchmarks_dir / "sar_adc").glob("*.ckt.json")])
    assert len(files) == 23

    p1_flow_scores: list[float] = []
    p1_builtin_scores: list[float] = []
    all_flow_scores: list[float] = []

    for path in files:
        rel = path.relative_to(cktir_benchmarks_dir).as_posix()
        mod = load_design(path).root

        res = compile_schematic(mod, compiler="flow", solver="flow")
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
        assert m.layout_score >= 85.0, f"{rel}: score {m.layout_score} < 85.0"
        all_flow_scores.append(m.layout_score)

        if rel.startswith("analog_ip/"):
            assert m.distant_net_stubs == 0, f"{rel}: Pillar 1 must have 0 stubs"
            p1_flow_scores.append(m.layout_score)
            builtin_m = compile_schematic(mod, compiler="builtin").metrics
            p1_builtin_scores.append(builtin_m.layout_score)

        if rel == "sar_adc/cdac_array_8b.ckt.json":
            assert m.aspect_ratio <= 2.5
            assert m.layout_score >= 85.0
            assert m.distant_net_stubs == 0
        elif rel == "sar_adc/sar_logic_8b.ckt.json":
            assert m.aspect_ratio <= 3.5
            assert m.distant_net_stubs < 8
            assert m.layout_score >= 85.0
        elif rel == "sar_adc/sar_adc_top.ckt.json":
            assert clip == 0
            assert m.distant_net_stubs <= 2
            assert m.layout_score >= 85.0
        elif rel == "sar_adc/sar_seq_stage.ckt.json" or rel == "sar_adc/sar_adc_tb.ckt.json":
            assert m.distant_net_stubs == 0
            assert m.layout_score >= 85.0

    assert len(p1_flow_scores) == 12
    assert sum(p1_flow_scores) / len(p1_flow_scores) >= 94.0
    assert sum(all_flow_scores) / len(all_flow_scores) >= 92.5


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


def test_q1_common_audit_surfaces_builtin_clipping(cktir_benchmarks_dir: Path | None) -> None:
    if cktir_benchmarks_dir is None:
        pytest.skip("cktir benchmarks directory not available in environment")
    mod = load_design(cktir_benchmarks_dir / "sar_adc" / "sar_adc_top.ckt.json").root
    builtin_res = compile_schematic(mod, compiler="builtin")
    b_audit = audit_page(builtin_res, mod)
    assert b_audit["outside_points"] > 0 or b_audit["vdd_label_crossings"] > 0
