"""Tests for Layer D: 8-dimensional zero-defect vector and 3-tier asymmetric hard gates."""
from __future__ import annotations

from pathlib import Path

import pytest

from cktir_flow.layer_d import (
    DefectVector,
    HardGateViolations,
    audit_devices_above_vdd,
    audit_svg_viewbox_clipping,
    audit_vdd_label_crossings,
    compute_tiered_score,
)


def test_zero_defect_vector_scores_100_and_rejects_negative() -> None:
    report = compute_tiered_score(HardGateViolations(), DefectVector(), aspect_ratio=2.0, area_utilization=0.4)
    assert report.tier == 2
    assert report.score == 100.0

    with pytest.raises(ValueError, match="must be >= 0.0"):
        DefectVector(wire=-0.1)


def test_hard_gate_violations_force_tier0_zero_score() -> None:
    for field_name in (
        "connectivity_opens",
        "connectivity_shorts",
        "floating_ports",
        "device_overlaps",
        "wire_device_crossings",
        "label_collisions",
        "vdd_label_crossings",
        "inverted_above_vdd",
        "viewbox_clipping",
    ):
        hg = HardGateViolations(**{field_name: 1})
        assert not hg.passed
        report = compute_tiered_score(hg, DefectVector(), aspect_ratio=1.5)
        assert report.tier == 0
        assert report.score == 0.0


def test_tier1_aspect_ratio_plateau_caps_flat_strip_layouts() -> None:
    report = compute_tiered_score(HardGateViolations(), DefectVector(), aspect_ratio=12.0)
    assert report.tier == 1
    assert report.score <= 60.0


def test_svg_viewbox_clipping_and_vdd_label_crossing_audits() -> None:
    clipped_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200">'
        '  <g class="wires"><path d="M 10 10 L 250 10"/></g>'
        "</svg>"
    )
    assert audit_svg_viewbox_clipping(clipped_svg) >= 1

    clean_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200">'
        '  <g class="wires"><path d="M 10 10 L 180 10"/></g>'
        "</svg>"
    )
    assert audit_svg_viewbox_clipping(clean_svg) == 0

    vdd_crossed_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 200">'
        '  <path d="M 40 80 L 260 80" stroke="#dc2626"/>'
        '  <text x="150" y="73" fill="#dc2626">VDD</text>'
        '  <g class="wires"><path d="M 100 70 L 200 70"/></g>'
        "</svg>"
    )
    assert audit_vdd_label_crossings(vdd_crossed_svg) == 1
    assert audit_devices_above_vdd(vdd_crossed_svg, [(100.0, 40.0, 160.0, 70.0)]) == 1
    assert audit_devices_above_vdd(vdd_crossed_svg, [(100.0, 100.0, 160.0, 160.0)]) == 0


def test_all_eight_defect_dimensions_respond_monotonically_to_planted_defects() -> None:
    from cktir.model import Device, Module, Port
    from cktir.schematic import CompiledSchematic, LayoutMetrics

    from cktir_flow.layer_a.primitives import SymbolRender
    from cktir_flow.layer_b.snapshot import PassSnapshot, SymmetryPair
    from cktir_flow.layer_d import evaluate_compiled_schematic

    mod = Module(
        name="EIGHT_D_TEST",
        kind="subckt",
        ports={
            "VIN": Port(name="VIN", direction="in"),
            "VOUT": Port(name="VOUT", direction="out"),
            "VDD": Port(name="VDD", direction="inout"),
            "VSS": Port(name="VSS", direction="inout"),
        },
        devices={
            "MP1": Device(ref="MP1", kind="pmos", variant="pmos", pins={"D": "VOUT", "G": "VIN", "S": "VDD", "B": "VDD"}),
            "MN1": Device(ref="MN1", kind="nmos", variant="nmos", pins={"D": "VOUT", "G": "VIN", "S": "VSS", "B": "VSS"}),
            "MN2": Device(ref="MN2", kind="nmos", variant="nmos", pins={"D": "MID", "G": "VOUT", "S": "VSS", "B": "VSS"}),
        },
    )

    clean_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300">'
        '  <g class="wires"><path d="M 100 100 L 200 100"/></g>'
        "</svg>"
    )
    base_metrics = LayoutMetrics(
        device_count=3,
        instance_count=0,
        motif_count=1,
        device_overlaps=0,
        total_wire_length=100.0,
        wire_bends=1,
        layout_score=100.0,
        area_utilization=0.35,
        aspect_ratio=1.5,
    )

    def _sym(cx: float, cy: float) -> SymbolRender:
        return SymbolRender(svg="", bbox=(cx - 20.0, cy - 20.0, cx + 20.0, cy + 20.0), pins={})

    clean_snap = PassSnapshot(
        stage="P6",
        module_name=mod.name,
        power_rails=frozenset({"VDD"}),
        ground_rails=frozenset({"VSS"}),
        symmetry_pairs=(SymmetryPair(left_ref="MN1", right_ref="MN2", kind="match"),),
        placed_devs=(
            ("MP1", _sym(100.0, 80.0)),
            ("MN1", _sym(100.0, 180.0)),
            ("MN2", _sym(220.0, 180.0)),
        ),
        used_labels=((10.0, 10.0, 50.0, 22.0), (100.0, 10.0, 140.0, 22.0)),
        wire_segments=((100.0, 100.0, 200.0, 100.0),),
    )
    clean_comp = CompiledSchematic(
        svg=clean_svg,
        motifs=[],
        metrics=base_metrics,
        boxes=[],
        pin_coords={"MP1.D": (100.0, 100.0), "MN1.D": (100.0, 160.0), "MN2.G": (200.0, 180.0)},
    )
    clean_rep = evaluate_compiled_schematic(clean_comp, mod, snapshot=clean_snap)
    assert clean_rep.defects.align == 0.0
    assert clean_rep.defects.flow == 0.0
    assert clean_rep.defects.power == 0.0
    assert clean_rep.defects.struct == 0.0
    assert clean_rep.defects.text == 0.0
    assert clean_rep.defects.conv == 0.0
    diag_map = dict(clean_rep.diagnostics)
    assert diag_map["routed_nets"] >= 1.0
    assert diag_map["wire_segments"] == 1.0

    # Plant defects in all 6 geometry dimensions simultaneously:
    # - align: MP1 nudged 16px off MN1 vertical stack
    # - power: MP1 placed below MN1 (y=240 > y=140)
    # - struct: MN2 shifted vertically by 30px relative to MN1
    # - flow: MN2.G placed left of MP1.D/MN1.D (non-feedback backward edge)
    # - text: two labels within 1px near-miss
    # - conv: diagonal off-grid wire segment
    bad_snap = PassSnapshot(
        stage="P6",
        module_name=mod.name,
        power_rails=frozenset({"VDD"}),
        ground_rails=frozenset({"VSS"}),
        symmetry_pairs=(SymmetryPair(left_ref="MN1", right_ref="MN2", kind="match"),),
        placed_devs=(
            ("MP1", _sym(116.0, 240.0)),
            ("MN1", _sym(100.0, 140.0)),
            ("MN2", _sym(40.0, 175.0)),
        ),
        used_labels=((10.0, 10.0, 50.0, 22.0), (51.0, 10.0, 90.0, 22.0)),
        wire_segments=((100.3, 100.0, 150.7, 130.0),),
    )
    bad_comp = CompiledSchematic(
        svg=clean_svg,
        motifs=[],
        metrics=base_metrics,
        boxes=[],
        pin_coords={"MP1.D": (116.0, 220.0), "MN1.D": (100.0, 160.0), "MN2.G": (40.0, 175.0)},
    )
    bad_rep = evaluate_compiled_schematic(bad_comp, mod, snapshot=bad_snap)
    assert bad_rep.defects.align > clean_rep.defects.align
    assert bad_rep.defects.flow > clean_rep.defects.flow
    assert bad_rep.defects.power > clean_rep.defects.power
    assert bad_rep.defects.struct > clean_rep.defects.struct
    assert bad_rep.defects.text > clean_rep.defects.text
    assert bad_rep.defects.conv > clean_rep.defects.conv

    # Verify feedback_cuts exempts backward flow penalty
    fb_snap = bad_snap.evolve("P6", feedback_cuts=frozenset({"VOUT"}))
    fb_rep = evaluate_compiled_schematic(bad_comp, mod, snapshot=fb_snap)
    assert fb_rep.defects.flow == 0.0


def test_q1_audit_page_detects_three_mutations_and_projects_host_hard_gates(five_t_ota_module) -> None:
    """Q1: stripped pin, clipped wire, and device above VDD are independently detected and fail host gates."""
    from dataclasses import replace

    from cktir_flow import FlowSchematicCompiler
    from cktir_flow.layer_d import (
        AUDITED_METRICS,
        HardGateViolations,
        TieredScoreReport,
        apply_score_to_metrics,
        audit_page,
        compute_tiered_score,
    )

    compiler = FlowSchematicCompiler()
    snap, compiled = compiler.compile_with_snapshot(five_t_ota_module, solver="flow")
    assert isinstance(snap.score_report, TieredScoreReport)
    assert snap.score_report.score == compiled.metrics.layout_score
    assert compiled.metrics.audited_metrics == AUDITED_METRICS
    assert compiled.metrics.viewbox_clipping == 0
    assert compiled.metrics.inverted_above_vdd == 0

    clean = audit_page(compiled, five_t_ota_module)
    assert set(clean) == {
        "opens",
        "shorts",
        "floating_ports",
        "outside_points",
        "vdd_label_crossings",
        "inverted_above_vdd",
        "missing_visible_pins",
    }
    assert all(v == 0 for v in clean.values()), f"Expected clean Flow page, got {clean}"

    # Mutation 1: stripped visible pin
    stripped_coords = dict(compiled.pin_coords)
    stripped_coords.pop(("M1", "G"))
    stripped_comp = replace(compiled, pin_coords=stripped_coords)
    m_pin = audit_page(stripped_comp, five_t_ota_module)
    assert m_pin["missing_visible_pins"] == 1

    # Mutation 2: clipped wire outside viewBox
    clipped_svg = compiled.svg.replace(
        "</svg>",
        '  <g class="wires"><path d="M -5000 -5000 L -4900 -5000"/></g>\n</svg>',
    )
    clipped_comp = replace(compiled, svg=clipped_svg)
    m_clip = audit_page(clipped_comp, five_t_ota_module)
    assert m_clip["outside_points"] >= 1
    clip_rep = compute_tiered_score(HardGateViolations(viewbox_clipping=m_clip["outside_points"]), DefectVector())
    proj_clip = apply_score_to_metrics(compiled.metrics, clip_rep)
    assert proj_clip.viewbox_clipping >= 1
    assert proj_clip.hard_gates_passed is False

    # Mutation 3: device placed above unified red VDD rail
    above_svg = compiled.svg.replace(
        "</svg>",
        '  <path d="M 40 80 L 300 80" stroke="#dc2626"/>\n'
        '  <g class="device mosfet" data-ref="M_BAD"><rect x="100" y="10" width="20" height="20"/></g>\n</svg>',
    )
    above_comp = replace(compiled, svg=above_svg)
    m_above = audit_page(above_comp, five_t_ota_module)
    assert m_above["inverted_above_vdd"] >= 1
    above_rep = compute_tiered_score(HardGateViolations(inverted_above_vdd=m_above["inverted_above_vdd"]), DefectVector())
    proj_above = apply_score_to_metrics(compiled.metrics, above_rep)
    assert proj_above.inverted_above_vdd >= 1
    assert proj_above.hard_gates_passed is False


def test_q3_audit_text_crossings_detects_all_four_classes() -> None:
    """Q3: synthetic wires through header, instance_name, device_value, and dc_op text are each detected."""
    from cktir_flow.layer_d import audit_text_crossings

    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 400">\n'
        '  <text class="schematic-header-title" x="24" y="34" font-size="17">TOP</text>\n'
        '  <g class="instance subckt" data-ref="XCDAC">\n'
        '    <text x="200" y="120" font-size="11.5" text-anchor="middle" fill="#0f172a">XCDAC</text>\n'
        '  </g>\n'
        '  <g class="device mosfet" data-ref="M1">\n'
        '    <text x="100" y="200" font-size="11.5" fill="#0f172a">M1</text>\n'
        '    <text x="100" y="215" font-size="9.5" fill="#2563eb">20u/500n</text>\n'
        '  </g>\n'
        '  <g class="dc-op-annotations">\n'
        '    <text x="350" y="280" font-size="9.5" fill="#854d0e">v(out): 0.9V</text>\n'
        '  </g>\n'
        '  <g class="wires">\n'
        '    <path d="M 10 26 L 120 26"/>\n'
        '    <path d="M 170 115 L 230 115"/>\n'
        '    <path d="M 95 210 L 160 210"/>\n'
        '    <path d="M 340 275 L 420 275"/>\n'
        '  </g>\n'
        '</svg>'
    )
    res = audit_text_crossings(svg)
    assert res["header"] >= 1
    assert res["instance_name"] >= 1
    assert res["device_value"] >= 1
    assert res["dc_op"] >= 1


def test_q3_three_key_fixtures_have_zero_header_and_instance_name_crossings(
    cktir_benchmarks_dir,
) -> None:
    """Q3: sar_adc_top, 04_folded_cascode_ota, and 05_rrio_opamp have 0 header & instance_name crossings with/without dc_op."""
    if cktir_benchmarks_dir is None:
        pytest.skip("cktir benchmarks directory not available in environment")

    from cktir import load_design
    from cktir.schematic import compile_schematic

    from cktir_flow.layer_d import audit_text_crossings

    sample_dc = {"v(vout)": 0.9, "v(vinp)": 0.9, "v(vinn)": 0.9, "v(vdd)": 1.8, "v(vcm)": 0.9, "i(vdd)": 2.4e-4}
    for rel in (
        "sar_adc/sar_adc_top.ckt.json",
        "analog_ip/04_folded_cascode_ota.ckt.json",
        "analog_ip/05_rrio_opamp.ckt.json",
    ):
        mod = load_design(cktir_benchmarks_dir / rel).root
        for dc in (None, sample_dc):
            comp = compile_schematic(mod, compiler="flow", solver="flow", dc_op=dc)
            assert 'class="schematic-header-title"' in comp.svg
            assert 'class="schematic-header-subtitle"' in comp.svg
            assert 'class="schematic-header-meta"' in comp.svg
            assert comp.metrics.hard_gates_passed, f"{rel} (dc={bool(dc)}): hard gates failed"
            tc = audit_text_crossings(comp.svg)
            assert tc["header"] == 0, f"{rel} (dc={bool(dc)}): header crossings={tc}"
            assert tc["instance_name"] == 0, f"{rel} (dc={bool(dc)}): instance_name crossings={tc}"
            assert tc["dc_op"] == 0, f"{rel} (dc={bool(dc)}): dc_op crossings={tc}"


def test_f3_text_crossing_details_consistency_and_23_page_budget(
    cktir_benchmarks_dir: Path | None,
) -> None:
    from cktir.parser import load_design
    from cktir.schematic import compile_schematic

    from cktir_flow.layer_d import audit_text_crossings, text_crossing_details

    # Synthetic negative & positive control for all required detail keys
    svg_hit = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200">'
        '<g class="wires"><path d="M 10.0 50.0 L 180.0 50.0" stroke="#0369a1"/></g>'
        '<g class="device"><text x="60.0" y="54.0" font-size="10" fill="#2563eb">w=4u l=180n</text></g>'
        '</svg>'
    )
    details = text_crossing_details(svg_hit)
    assert len(details) == 1
    hit = details[0]
    for key in ("category", "text", "bbox", "wire_segment", "element_index"):
        assert key in hit
    assert hit["category"] == "device_value"
    assert hit["text"] == "w=4u l=180n"
    assert audit_text_crossings(svg_hit) == {"header": 0, "instance_name": 0, "device_value": 1, "dc_op": 0}

    if cktir_benchmarks_dir is None:
        pytest.skip("cktir benchmarks directory not available in environment")

    paths = sorted((cktir_benchmarks_dir / "analog_ip").glob("*.ckt.json")) + sorted(
        (cktir_benchmarks_dir / "sar_adc").glob("*.ckt.json")
    )
    assert len(paths) == 23
    total_dev_val = 0
    for p in paths:
        mod = load_design(p).root
        comp = compile_schematic(mod, compiler="flow", solver="flow")
        counts = audit_text_crossings(comp.svg)
        det = text_crossing_details(comp.svg)
        assert sum(counts.values()) == len(det)
        assert counts["header"] == 0, f"{p.name}: header crossings={counts}"
        assert counts["instance_name"] == 0, f"{p.name}: instance_name crossings={counts}"
        total_dev_val += counts["device_value"]
    assert total_dev_val <= 13, f"Expected <=13 device_value candidates across 23 pages, got {total_dev_val}"


def test_scorer_v2_wires_uncapped_crossings_tail_bends_aesthetics_and_text_crossings() -> None:
    """Scorer v2 penalizes spaghetti tail bends, short jog stubs, parallel double lines, and text crossings."""
    from cktir.model import Device, Module, Port
    from cktir.schematic import CompiledSchematic, LayoutMetrics

    from cktir_flow.layer_d import count_net_tail_bends, evaluate_compiled_schematic

    mod = Module(
        name="SCORER_V2_WIRE_TEST",
        kind="subckt",
        ports={"IN": Port(name="IN", direction="in"), "OUT": Port(name="OUT", direction="out")},
        devices={
            "R1": Device(ref="R1", kind="res", variant="res", pins={"P": "IN", "N": "MID"}),
            "R2": Device(ref="R2", kind="res", variant="res", pins={"P": "MID", "N": "OUT"}),
        },
    )
    base_metrics = LayoutMetrics(
        device_count=2,
        instance_count=0,
        motif_count=0,
        device_overlaps=0,
        total_wire_length=200.0,
        wire_bends=2,
        layout_score=100.0,
        area_utilization=0.35,
        aspect_ratio=1.5,
    )

    clean_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 400">'
        '  <g class="wires">'
        '    <path data-net="MID" d="M 100 100 L 200 100" stroke="#0369a1"/>'
        "  </g>"
        '  <g class="device"><text x="300" y="300" font-size="10" fill="#2563eb">10k</text></g>'
        "</svg>"
    )
    # Ugly SVG: 1 spaghetti net with 7 bends (3 excess tail bends), short jogs, parallel double line, and wire-through-text
    ugly_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 400">'
        '  <g class="wires">'
        '    <path data-net="MID" d="M 60 100 L 66 100 L 66 60 L 260 60 L 260 94 L 270 94 L 270 150 L 360 150 L 360 220" stroke="#0369a1"/>'
        '    <path data-net="OUT" d="M 60 66 L 260 66 M 200 30 L 200 260" stroke="#0369a1"/>'
        '    <path data-net="IN" d="M 100 120 L 400 120 M 100 140 L 400 140 M 100 160 L 400 160 M 100 180 L 400 180 M 280 296 L 360 296" stroke="#0369a1"/>'
        "  </g>"
        '  <g class="device"><text x="300" y="300" font-size="10" fill="#2563eb">10k</text></g>'
        "</svg>"
    )

    excess_clean, max_clean = count_net_tail_bends(clean_svg, bend_threshold=4)
    excess_ugly, max_ugly = count_net_tail_bends(ugly_svg, bend_threshold=4)
    assert excess_clean == 0 and max_clean == 0
    assert excess_ugly >= 3 and max_ugly >= 7

    clean_rep = evaluate_compiled_schematic(
        CompiledSchematic(svg=clean_svg, motifs=[], metrics=base_metrics, boxes=[], pin_coords={}),
        mod,
    )
    ugly_rep = evaluate_compiled_schematic(
        CompiledSchematic(svg=ugly_svg, motifs=[], metrics=base_metrics, boxes=[], pin_coords={}),
        mod,
    )
    ugly_diag = dict(ugly_rep.diagnostics)
    assert ugly_diag["tail_bend_excess"] >= 3.0
    assert ugly_diag["short_jog_stubs"] >= 1.0
    assert ugly_diag["parallel_double_lines"] >= 1.0
    assert ugly_diag["text_crossings"] >= 1.0
    assert ugly_rep.defects.wire > clean_rep.defects.wire + 5.0
    assert ugly_rep.defects.text > clean_rep.defects.text + 2.0
    assert ugly_rep.score < clean_rep.score - 10.0


def test_scorer_v2_wires_semantic_and_micro_geometry_penalties() -> None:
    """Scorer v2 penalizes DC inversions, input intrusions, and outward mirror gates."""
    from cktir.model import Device, Module, Port
    from cktir.schematic import CompiledSchematic, LayoutMetrics

    from cktir_flow.layer_a.primitives import SymbolRender
    from cktir_flow.layer_b.snapshot import PassSnapshot, SymmetryPair
    from cktir_flow.layer_d import evaluate_compiled_schematic

    mod = Module(
        name="SCORER_V2_SEM_TEST",
        kind="subckt",
        ports={
            "VIN": Port(name="VIN", direction="in"),
            "VOUT": Port(name="VOUT", direction="out"),
            "VDD": Port(name="VDD", direction="power"),
            "VSS": Port(name="VSS", direction="ground"),
        },
        devices={
            "MP1": Device(ref="MP1", kind="pmos", variant="pmos", pins={"D": "VOUT", "G": "VB", "S": "VDD"}),
            "MP2": Device(ref="MP2", kind="pmos", variant="pmos", pins={"D": "N2", "G": "VB", "S": "VDD"}),
            "MN1": Device(ref="MN1", kind="nmos", variant="nmos", pins={"D": "VOUT", "G": "VIN", "S": "VSS"}),
            "MN_INTRUDER": Device(ref="MN_INTRUDER", kind="nmos", variant="nmos", pins={"D": "N2", "G": "N3", "S": "VSS"}),
        },
    )
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 400">\n'
        '  <g class="wires">\n'
        '    <path data-net="VOUT" d="M 100 100 L 200 100"/>\n'
        '    <path data-net="VB" d="M 180 80 L 240 80"/>\n'
        '  </g>\n</svg>'
    )
    metrics = LayoutMetrics(
        device_count=4, instance_count=0, motif_count=1, device_overlaps=0,
        total_wire_length=100.0, wire_bends=0, layout_score=100.0, area_utilization=0.35, aspect_ratio=1.5,
    )

    def _mos(cx: float, cy: float, *, gate_right: bool) -> SymbolRender:
        gx = cx + 20.0 if gate_right else cx - 20.0
        return SymbolRender(
            svg="",
            bbox=(cx - 20.0, cy - 20.0, cx + 20.0, cy + 20.0),
            pins={"G": (gx, cy), "D": (cx, cy + 20.0), "S": (cx, cy - 20.0)},
        )

    # Clean: MP1/MP2 above MN1, gates facing inward, MN_INTRUDER to the right of MN1
    clean_snap = PassSnapshot(
        stage="P6",
        module_name=mod.name,
        power_rails=frozenset({"VDD"}),
        ground_rails=frozenset({"VSS"}),
        symmetry_pairs=(SymmetryPair(left_ref="MP1", right_ref="MP2", kind="match"),),
        placed_devs=(
            ("MP1", _mos(160.0, 80.0, gate_right=True)),
            ("MP2", _mos(260.0, 80.0, gate_right=False)),
            ("MN1", _mos(160.0, 200.0, gate_right=False)),
            ("MN_INTRUDER", _mos(260.0, 200.0, gate_right=False)),
        ),
    )
    # Flawed: MP1 placed below MN1 (DC inversion), MP1/MP2 gates face outward, MN_INTRUDER placed far left of input MN1
    bad_snap = PassSnapshot(
        stage="P6",
        module_name=mod.name,
        power_rails=frozenset({"VDD"}),
        ground_rails=frozenset({"VSS"}),
        symmetry_pairs=(SymmetryPair(left_ref="MP1", right_ref="MP2", kind="match"),),
        placed_devs=(
            ("MP1", _mos(160.0, 280.0, gate_right=False)),
            ("MP2", _mos(260.0, 280.0, gate_right=True)),
            ("MN1", _mos(160.0, 140.0, gate_right=False)),
            ("MN_INTRUDER", _mos(40.0, 140.0, gate_right=False)),
        ),
    )
    comp = CompiledSchematic(svg=svg, motifs=[], metrics=metrics, boxes=[], pin_coords={})
    clean_rep = evaluate_compiled_schematic(comp, mod, snapshot=clean_snap)
    bad_rep = evaluate_compiled_schematic(comp, mod, snapshot=bad_snap)
    bad_diag = dict(bad_rep.diagnostics)

    assert bad_diag["semantic_dc_inversions"] >= 1.0
    assert bad_diag["semantic_input_intrusions"] >= 1.0
    assert bad_diag["semantic_aesthetic_warnings"] >= 1.0
    assert bad_rep.defects.power > clean_rep.defects.power + 2.5
    assert bad_rep.defects.flow > clean_rep.defects.flow + 1.5
    assert bad_rep.defects.struct > clean_rep.defects.struct + 2.0
    assert bad_rep.score < clean_rep.score - 10.0


def test_scorer_v2_separates_clean_textbook_from_severely_flawed_benchmarks(
    cktir_benchmarks_dir: Path | None,
) -> None:
    """Clean textbook analog IP must stay >= 93 while high-crossing/flawed SAR stages drop <= 65."""
    if cktir_benchmarks_dir is None:
        pytest.skip("cktir benchmarks directory not available in environment")
    from cktir import load_design
    from cktir.schematic import compile_schematic

    clean_res = compile_schematic(
        load_design(cktir_benchmarks_dir / "analog_ip/01_five_t_ota.ckt.json").root,
        compiler="flow",
        solver="flow",
    )
    ugly_res = compile_schematic(
        load_design(cktir_benchmarks_dir / "sar_adc/sar_seq_stage.ckt.json").root,
        compiler="flow",
        solver="flow",
    )
    assert clean_res.metrics.hard_gates_passed
    assert ugly_res.metrics.hard_gates_passed
    assert clean_res.metrics.layout_score >= 93.0
    assert ugly_res.metrics.layout_score <= 65.0
    assert clean_res.metrics.layout_score - ugly_res.metrics.layout_score >= 30.0
