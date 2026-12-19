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


def _build_cascode_lna() -> tuple[Module, dict[str, object]]:
    mod = Module(
        name="cascode_lna_align",
        ports={
            "VDD": Port(name="VDD", direction="power"),
            "VSS": Port(name="VSS", direction="ground"),
            "Vin": Port(name="Vin", direction="in"),
            "Vcas": Port(name="Vcas", direction="in"),
            "Vb": Port(name="Vb", direction="in"),
            "Vout": Port(name="Vout", direction="out"),
        },
    )
    mod.devices["C1"] = Device(ref="C1", kind="cap", variant="ideal", pins={"P": "net0", "N": "Vin"}, params={"C": "1p"})
    mod.devices["L1"] = Device(ref="L1", kind="ind", variant="ideal", pins={"P": "net4", "N": "net0"}, params={"L": "1n"})
    mod.devices["R1"] = Device(ref="R1", kind="res", variant="ideal", pins={"P": "net4", "N": "Vb"}, params={"R": "1k"})
    mod.devices["XM1"] = Device(ref="XM1", kind="nmos", variant="nfet", pins={"D": "net3", "G": "net4", "S": "net2", "B": "VSS"})
    mod.devices["XM2"] = Device(ref="XM2", kind="nmos", variant="nfet", pins={"D": "net1", "G": "Vcas", "S": "net3", "B": "VSS"})
    mod.devices["L2"] = Device(ref="L2", kind="ind", variant="ideal", pins={"P": "VDD", "N": "net1"}, params={"L": "1n"})
    mod.devices["L3"] = Device(ref="L3", kind="ind", variant="ideal", pins={"P": "net2", "N": "VSS"}, params={"L": "1n"})
    mod.devices["C2"] = Device(ref="C2", kind="cap", variant="ideal", pins={"P": "Vout", "N": "net1"}, params={"C": "1p"})
    mod.devices["C3"] = Device(ref="C3", kind="cap", variant="ideal", pins={"P": "VSS", "N": "Vout"}, params={"C": "1p"})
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
    return mod, plan


def test_passive_stack_alignment_shunt_t_junction_and_horiz_exit_port() -> None:
    """Stacked vertical passives align with MOS channels, shunt passives align under horizontal spans, and horiz-exit pins win edge ports."""
    mod, plan = _build_cascode_lna()
    snap, res = FlowSchematicCompiler(FlowConfig(theme="classic")).compile_with_snapshot(
        mod, solver="flow", semantic_plan=plan, strict_semantic_plan=True,
    )
    assert res.metrics.hard_gates_passed
    assert res.metrics.device_overlaps == 0
    assert res.metrics.wire_device_crossings == 0
    assert res.metrics.wire_bends <= 4

    pdevs = dict(snap.placed_devs)
    # 1. Vertical stack L2 -> XM2 -> XM1 -> L3 shares one exact channel x
    col_x = pdevs["XM1"].pins["D"][0]
    assert abs(pdevs["XM2"].pins["D"][0] - col_x) < 0.5
    assert abs(pdevs["L2"].pins["N"][0] - col_x) < 0.5
    assert abs(pdevs["L3"].pins["P"][0] - col_x) < 0.5

    # 2. Shunt vertical resistor R1 shifts into horizontal span [L1.P.x, XM1.G.x]
    l1_right_x = max(pdevs["L1"].pins["P"][0], pdevs["L1"].pins["N"][0])
    xm1_gate_x = pdevs["XM1"].pins["G"][0]
    r1_x = pdevs["R1"].pins["P"][0]
    assert l1_right_x + 8.0 <= r1_x <= xm1_gate_x - 8.0

    # 3. Output port Vout aligns with horizontal-exit C2.P.y rather than vertical-exit C3.N.y
    c2_y = pdevs["C2"].pins["P"][1]
    assert f"L {pdevs['C2'].pins['P'][0]:.1f} {c2_y:.1f}" in res.svg or f"M {pdevs['C2'].pins['P'][0]:.1f} {c2_y:.1f}" in res.svg


def test_best_edge_port_y_prefers_horiz_exit_when_unobstructed() -> None:
    """Horizontal-exit pins take priority over vertical-exit shunt pins when their ray to the edge is clear."""
    c2_pin = (634.0, 200.0)
    c3_pin = (720.0, 326.0)
    c3_box = (698.0, 324.0, 788.0, 396.0)
    picked_y = _best_edge_port_y(
        [c2_pin, c3_pin],
        side="right",
        edge_x=860.0,
        obstacles=[c3_box],
        horiz_exit_pts={(634, 200)},
    )
    assert abs(picked_y - 200.0) < 0.5


def test_multi_tier_cascode_full_stack_align_and_obstructed_mirror_port_corridor() -> None:
    """4-tier cascode stacks stay in one aligned column and blocked bias ports snap to clear corridors."""
    mod = Module(
        name="cascode_4tier_align",
        ports={
            "VDD": Port(name="VDD", direction="power"),
            "VSS": Port(name="VSS", direction="ground"),
            "VB1": Port(name="VB1", direction="in"),
            "VB2": Port(name="VB2", direction="in"),
            "Vinp": Port(name="Vinp", direction="in"),
            "Vinn": Port(name="Vinn", direction="in"),
        },
    )
    mod.devices["XM1"] = Device(ref="XM1", kind="pmos", variant="pfet", pins={"D": "n6", "G": "VB1", "S": "VDD", "B": "VDD"})
    mod.devices["XM2"] = Device(ref="XM2", kind="pmos", variant="pfet", pins={"D": "n7", "G": "VB1", "S": "VDD", "B": "VDD"})
    mod.devices["XM3"] = Device(ref="XM3", kind="pmos", variant="pfet", pins={"D": "n0", "G": "VB2", "S": "n6", "B": "VDD"})
    mod.devices["XM4"] = Device(ref="XM4", kind="pmos", variant="pfet", pins={"D": "n1", "G": "VB2", "S": "n7", "B": "VDD"})
    mod.devices["XM5"] = Device(ref="XM5", kind="nmos", variant="nfet", pins={"D": "n0", "G": "Vinp", "S": "n2", "B": "VSS"})
    mod.devices["XM6"] = Device(ref="XM6", kind="nmos", variant="nfet", pins={"D": "n1", "G": "Vinn", "S": "n2", "B": "VSS"})
    plan: dict[str, object] = {
        "schema": "semantic-layout-plan-v2",
        "port_sides": {"left": ["VB1", "VB2", "Vinp"], "right": ["Vinn"]},
        "placements": [
            {"ref": "XM1", "col": 0.0, "tier": 0.0, "flip_x": True},
            {"ref": "XM2", "col": 2.0, "tier": 0.0, "flip_x": False},
            {"ref": "XM3", "col": 0.0, "tier": 1.0, "flip_x": True},
            {"ref": "XM4", "col": 2.0, "tier": 1.0, "flip_x": False},
            {"ref": "XM5", "col": 0.0, "tier": 2.0, "flip_x": False},
            {"ref": "XM6", "col": 2.0, "tier": 2.0, "flip_x": True},
        ],
    }
    snap, res = FlowSchematicCompiler(FlowConfig(theme="classic")).compile_with_snapshot(
        mod, solver="flow", semantic_plan=plan, strict_semantic_plan=True,
    )
    assert res.metrics.hard_gates_passed
    assert res.metrics.device_overlaps == 0
    assert res.metrics.wire_device_crossings == 0

    pdevs = dict(snap.placed_devs)
    # All 3 vertically stacked devices in each column must share exact channel x
    left_x = pdevs["XM5"].pins["D"][0]
    assert abs(pdevs["XM3"].pins["D"][0] - left_x) < 0.5
    assert abs(pdevs["XM1"].pins["D"][0] - left_x) < 0.5
    right_x = pdevs["XM6"].pins["D"][0]
    assert abs(pdevs["XM4"].pins["D"][0] - right_x) < 0.5
    assert abs(pdevs["XM2"].pins["D"][0] - right_x) < 0.5

    # Mirror gates XM1.G and XM2.G must connect via a direct horizontal spine
    g1x, g1y = pdevs["XM1"].pins["G"]
    g2x, g2y = pdevs["XM2"].pins["G"]
    assert abs(g1y - g2y) < 0.5
    assert f"M {g1x:.1f} {g1y:.1f} L {g2x:.1f} {g2y:.1f}" in res.svg

    # _best_edge_port_y for obstructed inward-facing mirror gates must pick a clear corridor outside XM1's y-band
    vb1_y = _best_edge_port_y(
        [pdevs["XM1"].pins["G"], pdevs["XM2"].pins["G"]],
        side="left",
        edge_x=82.0,
        obstacles=[sr.bbox for sr in pdevs.values()],
    )
    xm1_box = pdevs["XM1"].bbox
    assert vb1_y > xm1_box[3] + 4.0 or vb1_y < xm1_box[1] - 4.0


def test_vertical_channel_align_fallback_anchor_avoids_blocker() -> None:
    """When aligning onto the primary anchor causes an overlap, fallback to an alternate stack member."""
    from cktir_flow.layer_a.primitives import count_overlaps, render_device_symbol
    from cktir_flow.layer_b.p4_orient import _align_vertical_channel_pins

    mod = Module(
        name="fallback_anchor_stack",
        ports={
            "VDD": Port(name="VDD", direction="power"),
            "VSS": Port(name="VSS", direction="ground"),
            "IN": Port(name="IN", direction="in"),
            "OUT": Port(name="OUT", direction="out"),
        },
    )
    mod.devices["M_TOP"] = Device(ref="M_TOP", kind="pmos", variant="pfet", pins={"D": "OUT", "G": "IN", "S": "VDD", "B": "VDD"})
    mod.devices["M_BOT"] = Device(ref="M_BOT", kind="nmos", variant="nfet", pins={"D": "OUT", "G": "IN", "S": "VSS", "B": "VSS"})
    mod.devices["M_BLOCK"] = Device(ref="M_BLOCK", kind="pmos", variant="pfet", pins={"D": "n_other", "G": "IN", "S": "VDD", "B": "VDD"})

    # M_BOT has higher anchor priority (larger cy), but M_BLOCK sits directly left of M_TOP so M_TOP cannot shift left.
    # Fallback anchor M_TOP lets M_BOT shift right cleanly with zero overlaps.
    placed = {
        "M_TOP": render_device_symbol(mod.devices["M_TOP"], 340.0, 200.0, flip_x=False),
        "M_BOT": render_device_symbol(mod.devices["M_BOT"], 300.0, 360.0, flip_x=False),
        "M_BLOCK": render_device_symbol(mod.devices["M_BLOCK"], 250.0, 200.0, flip_x=False),
    }
    assert abs(placed["M_TOP"].pins["D"][0] - placed["M_BOT"].pins["D"][0]) > 30.0
    _align_vertical_channel_pins(mod, placed, {}, {}, {"VDD"}, {"VSS"})
    assert count_overlaps([sr.bbox for sr in placed.values()]) == 0
    assert abs(placed["M_TOP"].pins["D"][0] - placed["M_BOT"].pins["D"][0]) < 0.5
