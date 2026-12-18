"""Tests for general vertical channel-pin alignment, unobstructed-ray edge port alignment, and collinear gate-spine routing."""
from __future__ import annotations

from cktir.model import Device, Module, Port

from cktir_flow import FlowConfig, FlowSchematicCompiler
from cktir_flow.layer_b.p6_ports import _best_edge_port_y
from cktir_flow.layer_c.route_polish import try_collinear_spine_route


def _build_5t_ota() -> tuple[Module, dict[str, object]]:
    mod = Module(
        name="ota_5t_align",
        ports={
            "VDD": Port(name="VDD", direction="power"),
            "VSS": Port(name="VSS", direction="ground"),
            "vinp": Port(name="vinp", direction="in"),
            "vinn": Port(name="vinn", direction="in"),
            "vout": Port(name="vout", direction="out"),
            "ibias": Port(name="ibias", direction="in"),
        },
    )
    mod.devices["XM1"] = Device(ref="XM1", kind="nmos", variant="nfet", pins={"D": "net0", "G": "vinp", "S": "net1", "B": "VSS"})
    mod.devices["XM2"] = Device(ref="XM2", kind="nmos", variant="nfet", pins={"D": "vout", "G": "vinn", "S": "net1", "B": "VSS"})
    mod.devices["XM3"] = Device(ref="XM3", kind="pmos", variant="pfet", pins={"D": "net0", "G": "net0", "S": "VDD", "B": "VDD"})
    mod.devices["XM4"] = Device(ref="XM4", kind="pmos", variant="pfet", pins={"D": "vout", "G": "net0", "S": "VDD", "B": "VDD"})
    mod.devices["XM5"] = Device(ref="XM5", kind="nmos", variant="nfet", pins={"D": "net1", "G": "ibias", "S": "VSS", "B": "VSS"})
    mod.devices["XM6"] = Device(ref="XM6", kind="nmos", variant="nfet", pins={"D": "ibias", "G": "ibias", "S": "VSS", "B": "VSS"})
    plan: dict[str, object] = {
        "schema": "semantic-layout-plan-v2",
        "symmetry_pairs": [["XM1", "XM2"], ["XM3", "XM4"]],
        "port_sides": {"left": ["vinp", "ibias"], "right": ["vinn", "vout"]},
        "placements": [
            {"ref": "XM3", "col": 0.0, "tier": 0.0, "flip_x": True},
            {"ref": "XM4", "col": 2.0, "tier": 0.0, "flip_x": False},
            {"ref": "XM1", "col": 0.0, "tier": 1.0, "flip_x": False},
            {"ref": "XM2", "col": 2.0, "tier": 1.0, "flip_x": True},
            {"ref": "XM6", "col": 0.0, "tier": 2.0, "flip_x": True},
            {"ref": "XM5", "col": 1.0, "tier": 2.0, "flip_x": False},
        ],
    }
    return mod, plan


def test_vertical_channel_alignment_and_zero_bend_port_ray() -> None:
    """Stacked opposite-flip_x MOS pairs align D/S pins in x, and left/right edge ports snap to clear rays."""
    mod, plan = _build_5t_ota()
    snap, res = FlowSchematicCompiler(FlowConfig(theme="classic")).compile_with_snapshot(
        mod, solver="flow", semantic_plan=plan, strict_semantic_plan=True,
    )
    assert res.metrics.hard_gates_passed
    assert res.metrics.device_overlaps == 0
    assert res.metrics.wire_device_crossings == 0

    pdevs = dict(snap.placed_devs)
    # 1. Stacked opposite-flip_x drain pins must share exact x coordinates
    assert abs(pdevs["XM3"].pins["D"][0] - pdevs["XM1"].pins["D"][0]) < 0.5
    assert abs(pdevs["XM4"].pins["D"][0] - pdevs["XM2"].pins["D"][0]) < 0.5

    # 2. Unobstructed-ray edge port alignment picks XM6.D.y (not blocked avg_y behind XM6 body)
    xm6_box = pdevs["XM6"].bbox
    ibias_pts = [pdevs["XM6"].pins["D"], pdevs["XM6"].pins["G"], pdevs["XM5"].pins["G"]]
    picked_y = _best_edge_port_y(ibias_pts, side="left", edge_x=82.0, obstacles=[xm6_box])
    assert abs(picked_y - pdevs["XM6"].pins["D"][1]) < 0.5


def test_collinear_spine_routes_mirror_gates_horizontally() -> None:
    """Current-mirror nets route their collinear gate pins with a 0-bend horizontal spine."""
    # Mirror gates at y=140 (x=246 and x=486), aligned vertical drains at x=196 (y=174 and y=266)
    pins = [(246.0, 140.0), (486.0, 140.0), (196.0, 174.0), (196.0, 266.0)]
    obstacles = [
        (174.0, 104.0, 250.0, 176.0),  # XM3
        (482.0, 104.0, 558.0, 176.0),  # XM4
        (142.0, 264.0, 218.0, 336.0),  # XM1
    ]
    res = try_collinear_spine_route(pins, obstacles, ([], []), ())
    assert res is not None
    segs, juncs = res
    # Must include the direct 0-bend horizontal spine connecting the two facing gates
    assert any(
        abs(y1 - 140.0) < 0.5 and abs(y2 - 140.0) < 0.5 and abs(min(x1, x2) - 246.0) < 0.5 and abs(max(x1, x2) - 486.0) < 0.5
        for x1, y1, x2, y2 in segs
    )
    # Must include the 0-bend vertical drain-to-drain segment
    assert any(
        abs(x1 - 196.0) < 0.5 and abs(x2 - 196.0) < 0.5 and abs(min(y1, y2) - 174.0) < 0.5 and abs(max(y1, y2) - 266.0) < 0.5
        for x1, y1, x2, y2 in segs
    )
    assert len(juncs) >= 1
