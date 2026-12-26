"""Unit & integration tests for v0.15.0-v0.15.3 visual fidelity, dummy dock, crossing router, and compact labels."""
from __future__ import annotations

from pathlib import Path

from cktir.model import Device, Module, Port
from cktir.schematic import audit_svg_connectivity

from cktir_flow import FlowConfig, FlowSchematicCompiler
from cktir_flow.cli import main as cli_main
from cktir_flow.layer_b.p4_parallel_fold import apply_compact_labels
from cktir_flow.layer_b.p4_side_dock import detect_dummy_devices
from cktir_flow.layer_b.p6_svg_emit import render_vdd_safe_power_rails
from cktir_flow.layer_c.ortho_router import _pick_clear_trunk_y
from cktir_flow.layer_d import (
    audit_svg_text_clipping,
    audit_svg_text_overlaps,
    audit_svg_viewbox_clipping,
    audit_terminal_departures,
    audit_wire_wire_crossings,
)


def test_pr1_visual_audit_metrics() -> None:
    svg_cross = """<svg viewBox="0 0 200 200" xmlns="http://www.w3.org/2000/svg">
  <g class="wires">
    <path d="M 20 100 L 180 100" data-net="netA" fill="none" stroke="#0369a1"/>
    <path d="M 100 20 L 100 180" data-net="netB" fill="none" stroke="#0369a1"/>
    <path d="M 140 20 L 140 100" data-net="netA" fill="none" stroke="#0369a1"/>
  </g>
  <text x="195" y="50" font-size="10" text-anchor="start">CLIPPED_RIGHT</text>
  <text x="50" y="50" font-size="10" text-anchor="start">OVERLAP_A</text>
  <text x="52" y="51" font-size="10" text-anchor="start">OVERLAP_B</text>
</svg>"""
    # netA crosses netB once; same-net T-junction is not counted
    assert audit_wire_wire_crossings(svg_cross) == 1
    assert audit_svg_text_clipping(svg_cross) >= 1
    assert audit_svg_viewbox_clipping(svg_cross) >= 1
    assert audit_svg_text_overlaps(svg_cross) >= 1

    # Terminal departure defect check: wire going straight into device interior
    svg_dep = """<svg viewBox="0 0 200 200" xmlns="http://www.w3.org/2000/svg">
  <g class="wires">
    <path d="M 100 100 L 120 100" data-net="n1" fill="none" stroke="#0369a1"/>
  </g>
</svg>"""
    assert audit_terminal_departures(svg_dep, {("M1", "G"): (100.0, 100.0)}, [(98.0, 80.0, 150.0, 120.0)]) == 1


def _build_dummy_test_module() -> Module:
    """Module with active diff pair, diode-connected load, rail MOS cap, and true shorted D==S dummies."""
    return Module(
        name="dummy_dock_ut",
        kind="analog",
        ports={
            "INP": Port(name="INP", direction="in"),
            "INN": Port(name="INN", direction="in"),
            "OUT": Port(name="OUT", direction="out"),
            "VDD": Port(name="VDD", direction="inout"),
            "VSS": Port(name="VSS", direction="inout"),
        },
        devices={
            # Active diff pair
            "M1": Device(ref="M1", kind="nmos", variant="4t", pins={"D": "n1", "G": "INP", "S": "tail", "B": "VSS"}, params={"w": "2u", "l": "0.18u"}),
            "M2": Device(ref="M2", kind="nmos", variant="4t", pins={"D": "OUT", "G": "INN", "S": "tail", "B": "VSS"}, params={"w": "2u", "l": "0.18u"}),
            # Diode-connected active load (G == D, D != S -> MUST NOT be classified as dummy)
            "M3": Device(ref="M3", kind="pmos", variant="4t", pins={"D": "n1", "G": "n1", "S": "VDD", "B": "VDD"}, params={"w": "4u", "l": "0.18u"}),
            "M4": Device(ref="M4", kind="pmos", variant="4t", pins={"D": "OUT", "G": "n1", "S": "VDD", "B": "VDD"}, params={"w": "4u", "l": "0.18u"}),
            # Rail-tied MOS decoupling cap (D == S == VSS, G on active bias -> MUST NOT be classified as dummy)
            "MCAP": Device(ref="MCAP", kind="nmos", variant="4t", pins={"D": "VSS", "G": "tail", "S": "VSS", "B": "VSS"}, params={"w": "10u", "l": "1u"}),
            # True layout dummies (D == S == G on rail, and non-rail D == S dummy)
            "XM1_dummy_1": Device(ref="XM1_dummy_1", kind="nmos", variant="4t", pins={"D": "VSS", "G": "VSS", "S": "VSS", "B": "VSS"}, params={"w": "2u", "l": "0.18u"}),
            "XM2_dummy_2": Device(ref="XM2_dummy_2", kind="pmos", variant="4t", pins={"D": "VDD", "G": "VDD", "S": "VDD", "B": "VDD"}, params={"w": "4u", "l": "0.18u"}),
            "MTAIL": Device(ref="MTAIL", kind="nmos", variant="4t", pins={"D": "tail", "G": "n1", "S": "VSS", "B": "VSS"}, params={"w": "4u", "l": "0.5u"}),
        },
        instances={},
    )


def test_pr2_dummy_detection_and_opt_out() -> None:
    mod = _build_dummy_test_module()
    dummies = detect_dummy_devices(mod)
    assert dummies == frozenset({"XM1_dummy_1", "XM2_dummy_2"})
    assert "M3" not in dummies  # diode-connected load preserved in active core
    assert "MCAP" not in dummies  # rail-tied MOS cap preserved in active core

    # Default: isolated in labeled bottom dock with 0 opens / 0 shorts
    res_dock = FlowSchematicCompiler(config=FlowConfig(isolate_dummy_devices=True, engine="p1p7")).compile(mod, solver="flow")
    conn_dock = audit_svg_connectivity(res_dock, mod)
    assert conn_dock.passed, f"dock connectivity failed: {conn_dock}"
    assert res_dock.metrics.hard_gates_passed
    assert 'class="dummy-dock"' in res_dock.svg
    assert "Dummy Devices" in res_dock.svg

    # Opt-out: flat placement without dummy dock
    res_flat = FlowSchematicCompiler(config=FlowConfig(isolate_dummy_devices=False, engine="p1p7")).compile(mod, solver="flow")
    conn_flat = audit_svg_connectivity(res_flat, mod)
    assert conn_flat.passed, f"flat connectivity failed: {conn_flat}"
    assert 'class="dummy-dock"' not in res_flat.svg


def test_pr3_crossing_aware_trunk_and_local_rail_flags() -> None:
    # Vertical foreign wire spans y=[140, 220] at x=200; centroid y=180 crosses it, while y=120 clears it
    prior = [(200.0, 140.0, 200.0, 220.0), (240.0, 140.0, 240.0, 220.0)]
    y_clear = _pick_clear_trunk_y(
        180.0, 100.0, 300.0, obstacles=[], points=[(100.0, 180.0), (300.0, 180.0)],
        prior_segs=prior, crossing_penalty_weight=12.0,
    )
    assert y_clear < 140.0 or y_clear > 220.0

    # Isolated far power tap (> local_rail_span_threshold) promoted to local power flag instead of long bus bar
    svg_lines = render_vdd_safe_power_rails(
        {"VDD": [(100.0, 140.0), (160.0, 140.0), (900.0, 140.0)]},
        obstacles=[],
        other_pins=[],
        flag_bboxes=[],
        vdd_label_boxes=[],
        min_active_y=120.0,
        local_rail_span_threshold=420.0,
    )
    joined = "\n".join(svg_lines)
    # Local power flag at x=900 should not draw a 800px horizontal rail from 100 to 900
    assert "M 100.0 " in joined
    assert "L 900.0 " not in joined


def test_pr4_compact_labels_and_cli_flag(tmp_path: Path) -> None:
    sample_svg = """<svg viewBox="0 0 300 200" xmlns="http://www.w3.org/2000/svg">
  <g class="symbol" data-ref="XM12" data-folded-refs="XM12,XM13">
    <text class="device-ref" x="80" y="60" font-size="10">XM12 (×2)</text>
    <text class="device-value" x="80" y="72" font-size="8.5">W=2u L=0.18u</text>
  </g>
  <g class="dummy-dock">
    <g class="symbol" data-ref="XM100_dummy_1">
      <text class="device-ref" x="80" y="140" font-size="10">XM100_dummy_1</text>
      <text class="device-value" x="80" y="152" font-size="8.5">W=1u L=0.18u</text>
    </g>
  </g>
</svg>"""
    compact = apply_compact_labels(sample_svg, label_style="compact")
    assert 'data-ref="XM12"' in compact
    assert 'data-folded-refs="XM12,XM13"' in compact
    assert ">M12 (×2)</text>" in compact
    assert ">M100d1</text>" in compact
    assert 'class="device-value"' not in compact

    verbose = apply_compact_labels(sample_svg, label_style="verbose")
    assert verbose == sample_svg

    # CLI --label-style smoke test & determinism
    fixture = Path(__file__).parent / "fixtures" / "benchmarks_tier2" / "bjt_npn_diff_pair.ckt.json"
    out_c = tmp_path / "compact.svg"
    out_v = tmp_path / "verbose.svg"
    assert cli_main(["render", str(fixture), "-o", str(out_c), "--label-style", "compact"]) == 0
    assert cli_main(["render", str(fixture), "-o", str(out_v), "--label-style", "verbose"]) == 0
    assert out_c.exists() and out_v.exists()
    out_c2 = tmp_path / "compact2.svg"
    assert cli_main(["render", str(fixture), "-o", str(out_c2), "--label-style", "compact"]) == 0
    assert out_c.read_text(encoding="utf-8") == out_c2.read_text(encoding="utf-8")
