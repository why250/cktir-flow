"""Tests for Layer B: immutable P1->P7 pipeline, symmetry-safe SCC, CDAC folding, and zero viewBox clipping."""
from __future__ import annotations

from pathlib import Path

from cktir import load_design
from cktir.model import Device, Module, Port
from cktir.schematic import audit_svg_connectivity, compile_schematic

from cktir_flow import FlowSchematicCompiler
from cktir_flow.config import FlowConfig
from cktir_flow.layer_d import audit_svg_viewbox_clipping, audit_vdd_label_crossings


def _make_cdac_8b_module() -> Module:
    """Self-contained 8-bit differential CDAC array (18 capacitors) matching CDAC_ARRAY_8B."""
    ports: dict[str, Port] = {
        "TOP_P": Port("TOP_P", "inout"),
        "TOP_N": Port("TOP_N", "inout"),
        "VCM": Port("VCM", "inout"),
    }
    devices: dict[str, Device] = {}
    for i in range(8):
        ports[f"B_P{i}"] = Port(f"B_P{i}", "in")
        ports[f"B_N{i}"] = Port(f"B_N{i}", "in")
        val = f"{16 * (2**i)}f"
        devices[f"C_P{i}"] = Device(f"C_P{i}", "cap", "cap", {"P": "TOP_P", "N": f"B_P{i}"}, value=val)
        devices[f"C_N{i}"] = Device(f"C_N{i}", "cap", "cap", {"P": "TOP_N", "N": f"B_N{i}"}, value=val)
    devices["C_DUMMY_P"] = Device("C_DUMMY_P", "cap", "cap", {"P": "TOP_P", "N": "VCM"}, value="16f")
    devices["C_DUMMY_N"] = Device("C_DUMMY_N", "cap", "cap", {"P": "TOP_N", "N": "VCM"}, value="16f")
    return Module(
        name="CDAC_ARRAY_8B",
        kind="module",
        desc="8-bit differential binary-weighted CDAC array",
        ports=ports,
        devices=devices,
        constraints={"match": [[f"C_P{i}", f"C_N{i}"] for i in range(4, 8)]},
    )


def test_p1_to_p7_snapshot_monotonic_history(five_t_ota_module: Module) -> None:
    compiler = FlowSchematicCompiler()
    snap, compiled = compiler.compile_with_snapshot(five_t_ota_module)
    assert snap.stage == "P7"
    assert snap.history == ("P1", "P2", "P3", "P4", "P6", "P7")
    assert snap.power_rails == frozenset({"VDD"})
    assert snap.ground_rails == frozenset({"VSS"})
    assert compiled.metrics.hard_gates_passed
    assert audit_svg_viewbox_clipping(compiled.svg) == 0
    assert audit_vdd_label_crossings(compiled.svg) == 0


def test_p1_canonical_ordering_is_json_key_order_invariant(five_t_ota_module: Module) -> None:
    # Reverse device dictionary insertion order and verify byte-identical SVG output
    reversed_mod = Module(
        name=five_t_ota_module.name,
        kind=five_t_ota_module.kind,
        desc=five_t_ota_module.desc,
        ports=dict(reversed(list(five_t_ota_module.ports.items()))),
        devices=dict(reversed(list(five_t_ota_module.devices.items()))),
    )
    c1 = compile_schematic(five_t_ota_module, compiler="flow")
    c2 = compile_schematic(reversed_mod, compiler="flow")
    assert c1.svg == c2.svg


def test_p3_p4_differential_cdac_array_folding_achieves_target_score() -> None:
    cdac = _make_cdac_8b_module()
    compiler = FlowSchematicCompiler()
    snap, compiled = compiler.compile_with_snapshot(cdac)

    assert len(snap.folded_arrays) == 1
    assert len(snap.folded_arrays[0].banks) == 2
    assert compiled.metrics.device_count == 18
    assert compiled.metrics.device_overlaps == 0
    assert compiled.metrics.wire_device_crossings == 0
    assert compiled.metrics.distant_net_stubs == 0
    assert compiled.metrics.aspect_ratio <= 2.5
    assert compiled.metrics.layout_score >= 85.0
    assert audit_svg_viewbox_clipping(compiled.svg) == 0
    audit = audit_svg_connectivity(compiled, cdac)
    assert audit.passed, f"Audit failed: opens={audit.opens}, shorts={audit.shorts}, floating={audit.floating_ports}"


def test_zero_viewbox_clipping_across_available_benchmarks(cktir_benchmarks_dir: Path | None) -> None:
    if cktir_benchmarks_dir is None:
        return
    for path in sorted(cktir_benchmarks_dir.rglob("*.ckt.json")):
        design = load_design(path)
        compiled = compile_schematic(design.root, compiler="flow")
        assert audit_svg_viewbox_clipping(compiled.svg) == 0, f"viewBox clipping in {path.name}"
        assert compiled.metrics.connectivity_opens == 0, f"opens in {path.name}"
        assert compiled.metrics.connectivity_shorts == 0, f"shorts in {path.name}"
        assert compiled.metrics.floating_ports == 0, f"floating ports in {path.name}"


def test_p7_three_tier_dc_op_overlay_and_callout_box() -> None:
    from cktir.model import Device, Module, Port
    from cktir.schematic import audit_svg_connectivity

    from cktir_flow.layer_d import audit_svg_viewbox_clipping

    mod = Module(
        name="DC_OP_TEST",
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
        },
    )
    # Dense dc_op triggers both inline Tier 1/2 badges and Tier 3 callout table
    dc_op = {
        "V(VIN)": 0.9,
        "V(VOUT)": 0.85,
        "I(MP1)": 120e-6,
        "I(MN1)": 120e-6,
        "V(VDD)": 1.8,
        "V(N1)": 0.61,
        "V(N2)": 0.42,
        "V(N3)": 1.15,
        "I(MREF)": 25e-6,
    }
    p1p7 = FlowSchematicCompiler(FlowConfig(engine="p1p7"))
    res1 = p1p7.compile(mod, dc_op=dc_op)
    res2 = p1p7.compile(mod, dc_op=dc_op)
    assert res1.svg == res2.svg
    assert 'class="dc-op-annotations"' in res1.svg
    assert "DC Operating Point" in res1.svg
    assert "120uA" in res1.svg
    assert res1.metrics.hard_gates_passed
    assert res1.metrics.label_collisions == 0
    assert audit_svg_viewbox_clipping(res1.svg) == 0
    assert audit_svg_connectivity(res1, mod).passed
