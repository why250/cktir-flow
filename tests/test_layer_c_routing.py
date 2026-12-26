"""Tests for PR-3 (v0.11.2): semantic data-net wire attributes and CrossingStyle.BRIDGE micro-hops."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from cktir.model import Module
from cktir.parser import load_design
from cktir.schematic import audit_svg_connectivity

from cktir_flow import CrossingStyle, FlowConfig, FlowSchematicCompiler
from cktir_flow.layer_b.p6_svg_emit import apply_bridge_hops_to_wires, classify_net_role

VALID_NET_CLASSES = {"power", "ground", "clock", "bus", "signal"}


def test_classify_net_role() -> None:
    pr, gr = {"VDD", "AVDD"}, {"VSS", "GND"}
    assert classify_net_role("VDD", power_rails=pr, ground_rails=gr) == "power"
    assert classify_net_role("VSS", power_rails=pr, ground_rails=gr) == "ground"
    assert classify_net_role("CLK", power_rails=pr, ground_rails=gr) == "clock"
    assert classify_net_role("PHI1", power_rails=pr, ground_rails=gr) == "clock"
    assert classify_net_role("B_P0", power_rails=pr, ground_rails=gr, bus_nets={"B_P0"}) == "bus"
    assert classify_net_role("D[3]", power_rails=pr, ground_rails=gr) == "bus"
    assert classify_net_role("VOUT", power_rails=pr, ground_rails=gr) == "signal"


def test_every_routed_wire_carries_data_net_and_class(five_t_ota_module: Module) -> None:
    compiled = FlowSchematicCompiler(FlowConfig(engine="p1p7")).compile(five_t_ota_module)
    root = ET.fromstring(compiled.svg)
    wire_paths = []
    for elem in root:
        if elem.tag.rsplit("}", 1)[-1] == "g" and elem.attrib.get("class") == "wires":
            for child in elem:
                if child.tag.rsplit("}", 1)[-1] == "path":
                    wire_paths.append(child)
    assert wire_paths, "Expected routed wire paths"
    for wp in wire_paths:
        assert wp.attrib.get("data-net"), f"Missing data-net on wire path: {ET.tostring(wp, encoding='unicode')}"
        assert wp.attrib.get("data-net-class") in VALID_NET_CLASSES


def test_apply_bridge_hops_unit_geometry() -> None:
    wires = [
        '  <g class="wires">',
        '    <path data-net="NET_A" data-net-class="signal" d="M 0.0 50.0 L 100.0 50.0" stroke="#0369a1"/>',
        '    <path data-net="NET_B" data-net-class="signal" d="M 50.0 0.0 L 50.0 100.0" stroke="#0369a1"/>',
        "  </g>",
    ]
    bridged = apply_bridge_hops_to_wires(wires, obstacles=[])
    # Horizontal wire NET_A should now hop over x=50.0 (y=46.0)
    assert "46.0" in bridged[1]
    assert bridged[2] == wires[2]

    # Obstacle right on the crossing suppresses the hop
    blocked = apply_bridge_hops_to_wires(wires, obstacles=[(40.0, 40.0, 60.0, 60.0)])
    assert blocked[1] == wires[1]


@pytest.mark.parametrize("style", [CrossingStyle.PLAIN, CrossingStyle.BRIDGE])
def test_crossing_style_plain_and_bridge_pass_connectivity_and_hard_gates(
    cktir_benchmarks_dir: Path | None,
    style: CrossingStyle,
) -> None:
    if cktir_benchmarks_dir is None:
        pytest.skip("cktir benchmarks directory not available")
    for rel in ("analog_ip/01_five_t_ota.ckt.json", "sar_adc/strongarm_comp.ckt.json", "sar_adc/sar_adc_top.ckt.json"):
        design = load_design(cktir_benchmarks_dir / rel)
        compiled = FlowSchematicCompiler(config=FlowConfig(crossing_style=style)).compile(design.root)
        audit = audit_svg_connectivity(compiled, design.root)
        assert audit.passed, f"{rel} ({style}) connectivity failed: {audit}"
        assert compiled.metrics.connectivity_opens == 0
        assert compiled.metrics.connectivity_shorts == 0
        assert compiled.metrics.wire_device_crossings == 0
        assert compiled.metrics.hard_gates_passed


def test_port_bundles_reexport_and_bus_corridor_headroom() -> None:
    from cktir_flow.layer_c import bus_corridor, port_bundles

    assert bus_corridor.route_port_bundles is port_bundles.route_port_bundles
    bc_lines = len(Path(bus_corridor.__file__).read_text(encoding="utf-8").splitlines())
    pb_lines = len(Path(port_bundles.__file__).read_text(encoding="utf-8").splitlines())
    assert bc_lines <= 450, f"bus_corridor.py expected <= 450 raw lines, got {bc_lines}"
    assert pb_lines <= 250, f"port_bundles.py expected <= 250 raw lines, got {pb_lines}"


def test_distant_stub_two_bend_escape_avoids_dense_pill_collision() -> None:
    """When adjacent horizontal wires and pills block direct stubs, 2-bend escape stays collision-free."""
    from cktir_flow.layer_a.primitives import bboxes_overlap
    from cktir_flow.layer_c.stubs import _render_distant_stubs

    used_labels = [
        (27.0, 789.0, 81.0, 807.0),
        (27.0, 817.0, 81.0, 835.0),
        (27.0, 845.0, 81.0, 863.0),
        (98.0, 738.0, 126.0, 754.0),
        (98.0, 758.0, 126.0, 774.0),
        (98.0, 790.0, 126.0, 806.0),
        (98.0, 816.0, 126.0, 832.0),
        (98.0, 846.0, 126.0, 862.0),
    ]
    prior_segs = [
        (82.0, 798.0, 96.0, 798.0),
        (82.0, 854.0, 96.0, 854.0),
        (192.0, 806.0, 128.0, 806.0),
        (128.0, 806.0, 128.0, 824.0),
    ]
    aux_obstacles = [
        (27.0, 789.0, 81.0, 807.0),
        (27.0, 817.0, 81.0, 835.0),
        (27.0, 845.0, 81.0, 863.0),
    ]
    obstacles = [(190.0, 178.0, 370.0, 1142.0)]
    svg_lines, _wlen, _bends, segs = _render_distant_stubs(
        "f5",
        [(82.0, 826.0)],
        stroke="#0369a1",
        obstacles=obstacles,
        used_labels=used_labels,
        prior_segs=prior_segs,
        aux_obstacles=aux_obstacles,
    )
    assert svg_lines and segs
    for i in range(len(used_labels)):
        for j in range(i + 1, len(used_labels)):
            assert not bboxes_overlap(used_labels[i], used_labels[j]), (used_labels[i], used_labels[j])
