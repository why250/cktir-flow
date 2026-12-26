"""PR-4 regression tests: single-parse ParsedSchematicScene, single-pass P7, and orthogonal scoring."""
from __future__ import annotations

import inspect
import xml.etree.ElementTree as ET

import pytest
from cktir.model import Device, Module, Port
from cktir.schematic import CompiledSchematic, LayoutMetrics

from cktir_flow import FlowConfig, FlowSchematicCompiler
from cktir_flow.layer_a.primitives import render_device_symbol
from cktir_flow.layer_b import p7_annotate
from cktir_flow.layer_b.snapshot import PassSnapshot
from cktir_flow.layer_d import (
    audit_page,
    evaluate_compiled_schematic,
    extract_layout_features,
    parse_schematic_svg_once,
)


def _make_inverter_module() -> Module:
    return Module(
        name="PR4_INV",
        kind="subckt",
        ports={
            "VDD": Port("VDD", "power"),
            "VSS": Port("VSS", "ground"),
            "IN": Port("IN", "in"),
            "OUT": Port("OUT", "out"),
        },
        devices={
            "MP1": Device(ref="MP1", kind="pmos", variant="pfet", pins={"D": "OUT", "G": "IN", "S": "VDD", "B": "VDD"}),
            "MN1": Device(ref="MN1", kind="nmos", variant="nfet", pins={"D": "OUT", "G": "IN", "S": "VSS", "B": "VSS"}),
        },
    )


def test_parse_schematic_svg_once_handles_tspan_and_affine_group_transforms() -> None:
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300">'
        '  <g transform="translate(100, 50)">'
        '    <text x="10" y="20" font-size="12">M1 <tspan font-size="10">(pfet)</tspan></text>'
        '    <g class="wires"><path d="M 0 0 L 80 0" data-net="N1" stroke="#0369a1"/></g>'
        "  </g>"
        "</svg>"
    )
    sc = parse_schematic_svg_once(svg)
    assert sc.viewbox == (0.0, 0.0, 400.0, 300.0)
    assert len(sc.text_boxes) == 1
    txt, bbox = sc.text_boxes[0]
    assert txt == "M1 (pfet)"
    assert bbox[0] == pytest.approx(110.0)
    assert sc.signal_wire_segments == ((100.0, 50.0, 180.0, 50.0),)
    assert sc.data_net_wire_segments == ((100.0, 50.0, 180.0, 50.0),)


def test_layer_d_evaluators_parse_svg_exactly_once(monkeypatch: pytest.MonkeyPatch) -> None:
    mod = _make_inverter_module()
    snap, compiled = FlowSchematicCompiler(FlowConfig(theme="classic")).compile_with_snapshot(mod, solver="flow")

    flow_calls = 0
    real_fromstring = ET.fromstring

    def _counting_fromstring(text: str, *args, **kwargs):
        nonlocal flow_calls
        caller = inspect.currentframe()
        caller_file = caller.f_back.f_code.co_filename if (caller and caller.f_back) else ""
        if "cktir_flow" in caller_file:
            flow_calls += 1
        return real_fromstring(text, *args, **kwargs)

    monkeypatch.setattr(ET, "fromstring", _counting_fromstring)

    flow_calls = 0
    evaluate_compiled_schematic(compiled, mod, snapshot=snap)
    assert flow_calls == 1, f"evaluate_compiled_schematic parsed SVG {flow_calls} times in cktir_flow (expected 1)"

    flow_calls = 0
    audit_page(compiled, mod)
    assert flow_calls == 1, f"audit_page parsed SVG {flow_calls} times in cktir_flow (expected 1)"

    flow_calls = 0
    extract_layout_features(compiled.svg)
    assert flow_calls == 1, f"extract_layout_features parsed SVG {flow_calls} times in cktir_flow (expected 1)"


def test_p7_annotate_builds_and_reflows_svg_once(monkeypatch: pytest.MonkeyPatch) -> None:
    mod = _make_inverter_module()
    build_calls = 0
    reflow_calls = 0
    patch_calls = 0
    real_build = p7_annotate._build_svg
    real_reflow = p7_annotate.reflow_collided_device_labels
    real_patch = p7_annotate._patch_header_score

    def _spy_build(*args, **kwargs):
        nonlocal build_calls
        build_calls += 1
        return real_build(*args, **kwargs)

    def _spy_reflow(*args, **kwargs):
        nonlocal reflow_calls
        reflow_calls += 1
        return real_reflow(*args, **kwargs)

    def _spy_patch(*args, **kwargs):
        nonlocal patch_calls
        patch_calls += 1
        return real_patch(*args, **kwargs)

    monkeypatch.setattr(p7_annotate, "_build_svg", _spy_build)
    monkeypatch.setattr(p7_annotate, "reflow_collided_device_labels", _spy_reflow)
    monkeypatch.setattr(p7_annotate, "_patch_header_score", _spy_patch)

    # 1. Standard frame: single _build_svg + single reflow + in-place header score patch
    res = FlowSchematicCompiler(FlowConfig(theme="classic", minimal_frame=False, engine="p1p7")).compile(mod, solver="flow")
    assert build_calls == 1
    assert reflow_calls == 1
    assert patch_calls == 1
    assert f"score: {res.metrics.layout_score:.1f}</text>" in res.svg

    # 2. Minimal frame: single _build_svg + single reflow + skip header score patch
    build_calls = reflow_calls = patch_calls = 0
    res_min = FlowSchematicCompiler(FlowConfig(theme="classic", minimal_frame=True, engine="p1p7")).compile(mod, solver="flow")
    assert build_calls == 1
    assert reflow_calls == 1
    assert patch_calls == 0
    assert "schematic-header-meta" not in res_min.svg


def test_orthogonal_scoring_deduplicates_align_and_power_penalties() -> None:
    mod = Module(
        name="ORTHO_TEST",
        kind="subckt",
        ports={
            "VDD": Port("VDD", "power"),
            "VSS": Port("VSS", "ground"),
            "IN": Port("IN", "in"),
            "OUT": Port("OUT", "out"),
        },
        devices={
            "MP1": Device(ref="MP1", kind="pmos", variant="pfet", pins={"D": "OUT", "G": "IN", "S": "VDD", "B": "VDD"}),
            "MN1": Device(ref="MN1", kind="nmos", variant="nfet", pins={"D": "OUT", "G": "IN", "S": "VSS", "B": "VSS"}),
        },
    )
    # Plant BOTH a vertical-stack misalignment (16px X offset) AND a PMOS-below-NMOS inversion
    mp1_sym = render_device_symbol(mod.devices["MP1"], 216.0, 280.0)
    mn1_sym = render_device_symbol(mod.devices["MN1"], 200.0, 140.0)
    snap = PassSnapshot(
        stage="P6",
        module_name=mod.name,
        power_rails=frozenset({"VDD"}),
        ground_rails=frozenset({"VSS"}),
        placed_devs=(("MP1", mp1_sym), ("MN1", mn1_sym)),
        wire_segments=((200.0, 140.0, 216.0, 280.0),),
    )
    compiled = CompiledSchematic(
        svg='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 400"><g class="wires"><path d="M 200 140 L 216 140" data-net="OUT"/></g></svg>',
        motifs=[],
        metrics=LayoutMetrics(
            device_count=2,
            instance_count=0,
            motif_count=0,
            device_overlaps=0,
            total_wire_length=16.0,
            wire_bends=0,
            layout_score=100.0,
            area_utilization=0.35,
            aspect_ratio=1.2,
        ),
        boxes=[],
        pin_coords={
            ("MP1", "D"): mp1_sym.pins["D"],
            ("MN1", "D"): mn1_sym.pins["D"],
        },
    )
    report = evaluate_compiled_schematic(compiled, mod, snapshot=snap)
    diag = dict(report.diagnostics)
    # Both pairs were counted by micro_geometry / semantic_audit -> zero double-counting in geometry defects
    assert diag["stacked_misaligned"] == 0.0
    assert diag["power_inversions"] == 0.0
    assert diag["semantic_dc_inversions"] == 1.0
    assert report.defects.align == pytest.approx(1.2)
    assert report.defects.power == pytest.approx(3.0)
