"""Tests for Layer A: discrete integer lattice, D4/pin-swap group separation, and eccentric axis_anchor."""
from __future__ import annotations

import pytest
from cktir.model import Device, Instance

from cktir_flow.config import GRID_UNIT
from cktir_flow.layer_a import (
    ALL_D4,
    D4_FLIP_X,
    D4_IDENTITY,
    D4_ROT90,
    Direction,
    GridBBox,
    GridPoint,
    PinSwapGroup,
    build_device_box,
    build_instance_box,
    is_on_grid,
    render_device_box,
    render_instance_box,
    snap_to_grid,
)


def test_integer_grid_lattice_invariants() -> None:
    assert GRID_UNIT == 20
    pt = GridPoint.from_world(59.4, -41.2)
    assert pt == GridPoint(3, -2)
    assert pt.to_world() == (60.0, -40.0)
    assert is_on_grid(60.0)
    assert not is_on_grid(50.0)
    assert snap_to_grid(51.0) == 60.0

    b1 = GridBBox(0, 0, 4, 4)
    b2 = GridBBox(4, 0, 8, 4)  # touching edge only, non-overlapping
    b3 = GridBBox(3, 3, 6, 6)
    assert not b1.overlaps(b2)
    assert b1.overlaps(b3)


def test_d4_group_axioms_closure_and_inverses() -> None:
    assert len(set(ALL_D4)) == 8
    for g in ALL_D4:
        inv = g.inverse()
        assert g.compose(inv) == D4_IDENTITY
        assert inv.compose(g) == D4_IDENTITY
        for h in ALL_D4:
            assert g.compose(h) in ALL_D4


def test_d4_preserves_pin_bindings_and_separates_electrical_swap() -> None:
    nmos = Device("M1", "nmos", "nmos_1v8", {"D": "OUT", "G": "IN", "S": "VSS"})
    box = build_device_box(nmos)
    mirrored = box.with_transform(D4_FLIP_X)

    # Geometry flips X, but pin names D/G/S remain intact
    pins_orig = box.transformed_pins()
    pins_flip = mirrored.transformed_pins()
    assert set(pins_orig) == {"D", "G", "S"}
    assert set(pins_flip) == {"D", "G", "S"}
    assert pins_orig["G"][2] is Direction.LEFT
    assert pins_flip["G"][2] is Direction.RIGHT
    assert pins_orig["D"][0] == 16.0
    assert pins_flip["D"][0] == -16.0

    # Electrical pin swap is strictly forbidden on active/polarized devices
    for kind in ("nmos", "pmos", "npn", "pnp", "diode", "vsrc", "isrc"):
        assert not PinSwapGroup.allows_swap(kind)
        with pytest.raises(ValueError, match="forbidden"):
            PinSwapGroup.validate_swap(kind, True)

    # Ideal symmetric passives allow electrical pin swap
    res = Device("R1", "res", "res", {"P": "A", "N": "B"}, value="1k")
    rbox = build_device_box(res)
    rbox_swapped = rbox.with_pin_swap(True)
    assert rbox.world_pin_coords(100.0, 100.0)["P"] == rbox_swapped.world_pin_coords(100.0, 100.0)["N"]
    assert rbox.world_pin_coords(100.0, 100.0)["N"] == rbox_swapped.world_pin_coords(100.0, 100.0)["P"]


def test_eccentric_axis_anchor_aligns_stacked_mosfet_channels() -> None:
    pmos = Device("M_P", "pmos", "pmos_1v8", {"D": "OUT", "G": "IN", "S": "VDD"})
    nmos = Device("M_N", "nmos", "nmos_1v8", {"D": "OUT", "G": "IN", "S": "VSS"})
    p_box = build_device_box(pmos, transform=D4_IDENTITY)
    n_box = build_device_box(nmos, transform=D4_FLIP_X)

    col_x = 200.0
    p_cx, p_cy = p_box.center_for_channel_column(col_x, 120.0)
    n_cx, n_cy = n_box.center_for_channel_column(col_x, 220.0)

    # Even with opposite mirror_x orientations, their conducting channel D/S axes align at exact col_x
    p_sym = render_device_box(p_box, pmos, p_cx, p_cy)
    n_sym = render_device_box(n_box, nmos, n_cx, n_cy)
    assert p_sym.pins["D"][0] == col_x
    assert p_sym.pins["S"][0] == col_x
    assert n_sym.pins["D"][0] == col_x
    assert n_sym.pins["S"][0] == col_x


def test_horizontal_passive_and_instance_box_rendering() -> None:
    cap = Device("C1", "cap", "cap", {"P": "N1", "N": "N2"}, value="2p")
    cbox = build_device_box(cap, transform=D4_ROT90)
    csym = render_device_box(cbox, cap, 200.0, 160.0)
    assert csym.pins["P"][1] == csym.pins["N"][1] == 160.0

    inst = Instance("U1", "comp", {"INP": "VIP", "INN": "VIN", "OUT": "VO", "VDD": "VDD", "VSS": "VSS"})
    ibox = build_instance_box(inst, power_rails={"VDD"}, ground_rails={"VSS"})
    assert ibox.top_ports == ("VDD",)
    assert ibox.bottom_ports == ("VSS",)
    isym = render_instance_box(ibox, inst, 300.0, 200.0)
    assert set(isym.pins) == {"INP", "INN", "OUT", "VDD", "VSS"}


def test_layer_a_primitives_and_boxes_are_self_contained() -> None:
    """Layer A owns symbol drawing, flag/badge bboxes, and SchematicBox/build_box_ir."""
    from cktir.model import Device, Module, Port

    from cktir_flow.layer_a.boxes import SchematicBox, build_box_ir
    from cktir_flow.layer_a.primitives import (
        SymbolRender,
        draw_ground_flag,
        draw_mosfet,
        draw_port_badge,
        draw_power_flag,
        ground_flag_bbox,
        port_badge_bbox,
        power_flag_bbox,
        render_device_symbol,
    )

    m = Module(name="DIFF_TEST")
    m.ports["VDD"] = Port(name="VDD", direction="inout", category="power")
    m.ports["VSS"] = Port(name="VSS", direction="inout", category="power", attrs={"v": "0"})
    m.devices["M1"] = Device(
        ref="M1",
        kind="nmos",
        variant="lv",
        pins={"D": "outn", "G": "inp", "S": "tail", "B": "VSS"},
        params={"w": "2u", "l": "180n"},
    )
    m.devices["M2"] = Device(
        ref="M2",
        kind="nmos",
        variant="lv",
        pins={"D": "outp", "G": "inn", "S": "tail", "B": "VSS"},
        params={"w": "2u", "l": "180n"},
    )

    boxes = build_box_ir(m)
    assert any(isinstance(b, SchematicBox) and b.kind == "diff_pair" for b in boxes)

    sym = render_device_symbol(m.devices["M1"], 100.0, 200.0)
    assert isinstance(sym, SymbolRender)
    assert set(sym.pins) == {"G", "D", "S"}
    assert "M1" in draw_mosfet(100.0, 200.0, kind="nmos", ref="M1", title="M1", subtitle="2u/180n").svg
    assert "VDD" in draw_power_flag(100.0, 100.0, "VDD")
    assert "VSS" in draw_ground_flag(100.0, 100.0, "VSS")
    assert "INP" in draw_port_badge(100.0, 100.0, "INP", side="left")
    assert power_flag_bbox(100.0, 100.0)[1] < 100.0
    assert ground_flag_bbox(100.0, 100.0)[3] > 100.0
    assert port_badge_bbox(100.0, 100.0, "INP", side="left")[2] < 100.0
