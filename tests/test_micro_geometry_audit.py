"""Unit tests for Layer D deterministic micro-geometry readability audits."""
from __future__ import annotations

from dataclasses import dataclass

from cktir.model import Device, Module, Port

from cktir_flow.layer_d import (
    MicroGeometryAuditReport,
    audit_micro_geometry,
    audit_semantic_readability,
)
from cktir_flow.layer_d.micro_geometry_audit import (
    audit_misaligned_vertical_stacks,
    audit_off_span_shunt_passives,
    audit_port_immediate_bends,
    audit_unbridged_mirror_gates,
)


@dataclass(frozen=True)
class _MockSymbol:
    pins: dict[str, tuple[float, float]]
    bbox: tuple[float, float, float, float]
    cx: float
    cy: float


def _mos(cx: float, cy: float, *, flip_x: bool = False) -> _MockSymbol:
    gx = cx + 30.0 if flip_x else cx - 30.0
    dx = cx - 10.0 if flip_x else cx + 10.0
    return _MockSymbol(
        pins={"D": (dx, cy - 30.0), "G": (gx, cy), "S": (dx, cy + 30.0)},
        bbox=(cx - 30.0, cy - 30.0, cx + 30.0, cy + 30.0),
        cx=cx,
        cy=cy,
    )


def _two_term(cx: float, cy: float, *, horizontal: bool = False, swap_pn: bool = False) -> _MockSymbol:
    if horizontal:
        p, n = ((cx + 30.0, cy), (cx - 30.0, cy)) if swap_pn else ((cx - 30.0, cy), (cx + 30.0, cy))
    else:
        p, n = ((cx, cy + 30.0), (cx, cy - 30.0)) if swap_pn else ((cx, cy - 30.0), (cx, cy + 30.0))
    return _MockSymbol(
        pins={"P": p, "N": n},
        bbox=(cx - 30.0, cy - 30.0, cx + 30.0, cy + 30.0),
        cx=cx,
        cy=cy,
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
        "XM1": _mos(180.0, 140.0, flip_x=True),
        "XM2": _mos(460.0, 140.0, flip_x=False),
    }
    g1, g2 = devs_m["XM1"].pins["G"], devs_m["XM2"].pins["G"]
    u_detour = [(g1[0], g1[1], g1[0], 192.0), (g1[0], 192.0, g2[0], 192.0), (g2[0], 192.0, g2[0], g2[1])]
    assert audit_unbridged_mirror_gates(mod_m, devs_m, u_detour, {"VDD"}, {"VSS"}) == (("XM1", "XM2"),)
    direct = [(g1[0], g1[1], g2[0], g2[1])]
    assert audit_unbridged_mirror_gates(mod_m, devs_m, direct, {"VDD"}, {"VSS"}) == ()

    # 3. Misaligned vertical stack (10 px offset between vertical inductor and MOS drain)
    mod_s = Module(
        name="stack_defect",
        ports={"VDD": Port(name="VDD", direction="power"), "VSS": Port(name="VSS", direction="ground")},
    )
    mod_s.devices["L2"] = Device(ref="L2", kind="ind", variant="ideal", pins={"P": "VDD", "N": "net1"})
    mod_s.devices["XM2"] = Device(ref="XM2", kind="nmos", variant="nfet", pins={"D": "net1", "G": "vcas", "S": "VSS", "B": "VSS"})
    devs_s = {
        "L2": _two_term(460.0, 140.0, horizontal=False),
        "XM2": _mos(460.0, 280.0, flip_x=False),
    }
    assert audit_misaligned_vertical_stacks(mod_s, devs_s, {"VDD"}, {"VSS"}) == (("L2", "XM2"),)

    # 4. Off-span vertical shunt passive sitting under L1 instead of inside [L1.P, XM1.G]
    mod_p = Module(name="shunt_defect", ports={"VSS": Port(name="VSS", direction="ground")})
    mod_p.devices["L1"] = Device(ref="L1", kind="ind", variant="ideal", pins={"P": "net4", "N": "vin"})
    mod_p.devices["XM1"] = Device(ref="XM1", kind="nmos", variant="nfet", pins={"D": "out", "G": "net4", "S": "VSS", "B": "VSS"})
    mod_p.devices["R1"] = Device(ref="R1", kind="res", variant="ideal", pins={"P": "net4", "N": "vb"})
    devs_p = {
        "L1": _two_term(320.0, 420.0, horizontal=True, swap_pn=True),
        "XM1": _mos(460.0, 420.0, flip_x=False),
        "R1": _two_term(320.0, 560.0, horizontal=False),
    }
    assert audit_off_span_shunt_passives(mod_p, devs_p, {"VDD"}, {"VSS"}) == ("R1",)

    # Verify SemanticReadabilityReport wiring with micro_geometry
    report = audit_micro_geometry(mod_m, devs_m, direct, {}, {"VDD"}, {"VSS"})
    assert isinstance(report, MicroGeometryAuditReport)
    assert report.total_defects == 0
    sem_plain = audit_semantic_readability(mod_m, devs_m, {"VDD"}, {"VSS"})
    assert sem_plain.micro_geometry is None
    assert "micro_geometry" not in sem_plain.to_dict()
    sem_with = audit_semantic_readability(mod_m, devs_m, {"VDD"}, {"VSS"}, wire_segments=direct, port_anchors={})
    assert sem_with.micro_geometry is not None
    assert sem_with.to_dict()["micro_geometry"]["total_defects"] == 0
