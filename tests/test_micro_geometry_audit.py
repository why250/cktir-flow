"""Unit tests for Layer D deterministic micro-geometry readability audits."""
from __future__ import annotations

from cktir.model import Device, Module, Port

from cktir_flow import FlowConfig, FlowSchematicCompiler
from cktir_flow.layer_a.primitives import render_device_symbol
from cktir_flow.layer_d import (
    MicroGeometryAuditReport,
    audit_micro_geometry,
    audit_semantic_readability,
    extract_svg_wire_segments,
)
from cktir_flow.layer_d.micro_geometry_audit import (
    audit_misaligned_vertical_stacks,
    audit_off_span_shunt_passives,
    audit_port_immediate_bends,
    audit_unbridged_mirror_gates,
)


def test_detects_all_four_micro_geometry_defects() -> None:
    """Each of the 4 micro-geometry detectors fires cleanly on its target defect geometry."""
    # 1. Immediate vertical bend right off an edge port badge
    segs_bad_port = [(82.0, 140.0, 96.0, 140.0), (96.0, 140.0, 96.0, 192.0), (96.0, 192.0, 260.0, 192.0)]
    assert audit_port_immediate_bends(segs_bad_port, {"VB1": (82.0, 140.0)}) == ("VB1",)
    segs_good_port = [(82.0, 192.0, 260.0, 192.0), (260.0, 192.0, 260.0, 140.0)]
    assert audit_port_immediate_bends(segs_good_port, {"VB1": (82.0, 192.0)}) == ()

    # 2. Facing collinear mirror gates lacking a direct 0-bend horizontal spine
    mod_m = Module(
        name="mirror_defect",
        ports={"VDD": Port(name="VDD", direction="power"), "VB1": Port(name="VB1", direction="in")},
    )
    mod_m.devices["XM1"] = Device(ref="XM1", kind="pmos", variant="pfet", pins={"D": "n1", "G": "VB1", "S": "VDD", "B": "VDD"})
    mod_m.devices["XM2"] = Device(ref="XM2", kind="pmos", variant="pfet", pins={"D": "n2", "G": "VB1", "S": "VDD", "B": "VDD"})
    devs_m = {
        "XM1": render_device_symbol(mod_m.devices["XM1"], 180.0, 140.0, flip_x=True),
        "XM2": render_device_symbol(mod_m.devices["XM2"], 460.0, 140.0, flip_x=False),
    }
    g1, g2 = devs_m["XM1"].pins["G"], devs_m["XM2"].pins["G"]
    u_detour = [(g1[0], g1[1], g1[0], 192.0), (g1[0], 192.0, g2[0], 192.0), (g2[0], 192.0, g2[0], g2[1])]
    assert audit_unbridged_mirror_gates(mod_m, devs_m, u_detour, {"VDD"}, {"VSS"}) == (("XM1", "XM2"),)
    direct = [(g1[0], g1[1], g2[0], g2[1])]
    assert audit_unbridged_mirror_gates(mod_m, devs_m, direct, {"VDD"}, {"VSS"}) == ()

    # 3. Misaligned vertical stack (16 px offset between vertical inductor and MOS drain)
    mod_s = Module(
        name="stack_defect",
        ports={"VDD": Port(name="VDD", direction="power"), "VSS": Port(name="VSS", direction="ground")},
    )
    mod_s.devices["L2"] = Device(ref="L2", kind="ind", variant="ideal", pins={"P": "VDD", "N": "net1"})
    mod_s.devices["XM2"] = Device(ref="XM2", kind="nmos", variant="nfet", pins={"D": "net1", "G": "vcas", "S": "VSS", "B": "VSS"})
    devs_s = {
        "L2": render_device_symbol(mod_s.devices["L2"], 460.0, 140.0, horizontal=False),
        "XM2": render_device_symbol(mod_s.devices["XM2"], 460.0, 280.0, flip_x=False),
    }
    assert audit_misaligned_vertical_stacks(mod_s, devs_s, {"VDD"}, {"VSS"}) == (("L2", "XM2"),)

    # 4. Off-span vertical shunt passive sitting under L1 instead of inside [L1.P, XM1.G]
    mod_p = Module(name="shunt_defect", ports={"VSS": Port(name="VSS", direction="ground")})
    mod_p.devices["L1"] = Device(ref="L1", kind="ind", variant="ideal", pins={"P": "net4", "N": "vin"})
    mod_p.devices["XM1"] = Device(ref="XM1", kind="nmos", variant="nfet", pins={"D": "out", "G": "net4", "S": "VSS", "B": "VSS"})
    mod_p.devices["R1"] = Device(ref="R1", kind="res", variant="ideal", pins={"P": "net4", "N": "vb"})
    devs_p = {
        "L1": render_device_symbol(mod_p.devices["L1"], 320.0, 420.0, horizontal=True, swap_pn=True),
        "XM1": render_device_symbol(mod_p.devices["XM1"], 460.0, 420.0, flip_x=False),
        "R1": render_device_symbol(mod_p.devices["R1"], 320.0, 560.0, horizontal=False),
    }
    assert audit_off_span_shunt_passives(mod_p, devs_p, {"VDD"}, {"VSS"}) == ("R1",)


def test_compiled_cascode_lna_and_mirror_have_zero_micro_geometry_defects() -> None:
    """Verified PR #81-#83 compiler outputs pass micro-geometry audit with 0 defects."""
    mod = Module(
        name="cascode_lna_clean",
        ports={
            "VDD": Port(name="VDD", direction="power"),
            "VSS": Port(name="VSS", direction="ground"),
            "Vin": Port(name="Vin", direction="in"),
            "Vcas": Port(name="Vcas", direction="in"),
            "Vb": Port(name="Vb", direction="in"),
            "Vout": Port(name="Vout", direction="out"),
        },
    )
    mod.devices["C1"] = Device(ref="C1", kind="cap", variant="ideal", pins={"P": "net0", "N": "Vin"})
    mod.devices["L1"] = Device(ref="L1", kind="ind", variant="ideal", pins={"P": "net4", "N": "net0"})
    mod.devices["R1"] = Device(ref="R1", kind="res", variant="ideal", pins={"P": "net4", "N": "Vb"})
    mod.devices["XM1"] = Device(ref="XM1", kind="nmos", variant="nfet", pins={"D": "net3", "G": "net4", "S": "net2", "B": "VSS"})
    mod.devices["XM2"] = Device(ref="XM2", kind="nmos", variant="nfet", pins={"D": "net1", "G": "Vcas", "S": "net3", "B": "VSS"})
    mod.devices["L2"] = Device(ref="L2", kind="ind", variant="ideal", pins={"P": "VDD", "N": "net1"})
    mod.devices["L3"] = Device(ref="L3", kind="ind", variant="ideal", pins={"P": "net2", "N": "VSS"})
    mod.devices["C2"] = Device(ref="C2", kind="cap", variant="ideal", pins={"P": "Vout", "N": "net1"})
    mod.devices["C3"] = Device(ref="C3", kind="cap", variant="ideal", pins={"P": "VSS", "N": "Vout"})
    plan: dict[str, object] = {
        "schema": "semantic-layout-plan-v2",
        "port_sides": {"left": ["Vcas", "Vin", "Vb"], "right": ["Vout"]},
        "placements": [
            {"ref": "C1", "col": 0.0, "tier": 2.0, "horizontal": True},
            {"ref": "L1", "col": 1.0, "tier": 2.0, "horizontal": True},
            {"ref": "R1", "col": 1.0, "tier": 3.0},
            {"ref": "L2", "col": 2.0, "tier": 0.0},
            {"ref": "XM2", "col": 2.0, "tier": 1.0},
            {"ref": "XM1", "col": 2.0, "tier": 2.0},
            {"ref": "L3", "col": 2.0, "tier": 3.0},
            {"ref": "C2", "col": 3.0, "tier": 0.4, "horizontal": True},
            {"ref": "C3", "col": 3.8, "tier": 1.6},
        ],
    }
    snap, res = FlowSchematicCompiler(FlowConfig(theme="classic")).compile_with_snapshot(
        mod, solver="flow", semantic_plan=plan, strict_semantic_plan=True,
    )
    segs = extract_svg_wire_segments(res.svg)
    pdevs = dict(snap.placed_devs)
    report = audit_micro_geometry(mod, pdevs, segs, {}, {"VDD"}, {"VSS"})
    assert isinstance(report, MicroGeometryAuditReport)
    assert report.total_defects == 0

    # Backward-compatible SemanticReadabilityReport wiring
    sem_plain = audit_semantic_readability(mod, pdevs, {"VDD"}, {"VSS"})
    assert sem_plain.micro_geometry is None
    assert "micro_geometry" not in sem_plain.to_dict()
    sem_with = audit_semantic_readability(mod, pdevs, {"VDD"}, {"VSS"}, wire_segments=segs, port_anchors={})
    assert sem_with.micro_geometry is not None
    assert sem_with.to_dict()["micro_geometry"]["total_defects"] == 0


def test_post_milp_vertical_stack_alignment_preserves_orientation_and_locks() -> None:
    """_align_vertical_channel_pins preserves inferred flip_x/swap_pn and respects locked_refs."""
    from cktir_flow.layer_b.p4_orient import _align_vertical_channel_pins

    mod = Module(
        name="stack_align_test",
        ports={
            "VDD": Port(name="VDD", direction="power"),
            "VSS": Port(name="VSS", direction="ground"),
            "vb": Port(name="vb", direction="in"),
        },
    )
    mod.devices["M1"] = Device(ref="M1", kind="pmos", variant="pfet", pins={"D": "n1", "G": "vb", "S": "VDD", "B": "VDD"})
    mod.devices["R1"] = Device(ref="R1", kind="res", variant="res", pins={"P": "n1", "N": "n2"})
    mod.devices["M2"] = Device(ref="M2", kind="nmos", variant="nfet", pins={"D": "n2", "G": "vb", "S": "VSS", "B": "VSS"})
    placed = {
        "M1": render_device_symbol(mod.devices["M1"], 200.0, 120.0, flip_x=True),
        "R1": render_device_symbol(mod.devices["R1"], 224.0, 260.0, horizontal=False, swap_pn=True),
        "M2": render_device_symbol(mod.devices["M2"], 200.0, 400.0, flip_x=True),
    }
    _align_vertical_channel_pins(
        mod,
        placed,
        {},
        {},
        {"VDD"},
        {"VSS"},
        locked_refs=frozenset({"M1"}),
    )
    assert abs(placed["M1"].pins["D"][0] - placed["R1"].pins["P"][0]) < 1.0
    assert abs(placed["M1"].pins["D"][0] - placed["M2"].pins["D"][0]) < 1.0
    assert placed["M2"].pins["G"][0] > placed["M2"].pins["D"][0]
    assert placed["R1"].pins["P"][1] > placed["R1"].pins["N"][1]


def test_trunk_bus_and_stubs_bridge_collinear_mirror_gates() -> None:
    """High-fanout trunk_bus and distant stubs both bridge facing collinear gates directly."""
    from cktir_flow.layer_c.stubs import _render_distant_stubs
    from cktir_flow.layer_c.trunk_bus import _build_h_trunk_with_bridges

    # 1) High-fanout horizontal trunk bridges facing pair (300, 140) <-> (420, 140)
    pins = [(100.0, 140.0), (100.0, 260.0), (300.0, 140.0), (420.0, 140.0)]
    segs, _juncs, _tlen, _bends, bridged = _build_h_trunk_with_bridges(
        pins, 180.0, obstacles=[], aux_obstacles=[], other_pins=[], prior_segs=[]
    )
    assert bridged >= 1
    assert any(
        abs(y1 - 140.0) < 0.5 and abs(y2 - 140.0) < 0.5 and min(x1, x2) <= 300.5 and max(x1, x2) >= 419.5
        for x1, y1, x2, y2 in segs
    )

    # 2) Distant stubs bridge facing pair (320, 200) <-> (380, 200) with one shared pill
    svg, _wlen, _sbends, stub_segs = _render_distant_stubs(
        "Vbp",
        [(320.0, 200.0), (380.0, 200.0), (900.0, 200.0)],
        stroke="#0284c7",
    )
    assert any(
        abs(y1 - 200.0) < 0.5 and abs(y2 - 200.0) < 0.5 and min(x1, x2) <= 320.5 and max(x1, x2) >= 379.5
        for x1, y1, x2, y2 in stub_segs
    )
    # 2 pills total (one shared pill for the bridged pair + one for the distant pin at x=900)
    assert sum(1 for line in svg if "<rect " in line) == 2
