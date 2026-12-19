"""Unit tests for PR5 Steiner orthogonal T-drop tapping and nearest-edge port guard."""
from __future__ import annotations

from cktir.model import Device, Module, Port

from cktir_flow.layer_b.p6_ports import place_port_badges
from cktir_flow.layer_b.p6_svg_emit import is_output_port_name
from cktir_flow.layer_b.snapshot import PassSnapshot
from cktir_flow.layer_c.route_polish import try_best_steiner_direct_tap, try_clean_u_detour_tap


def test_steiner_direct_tap_prefers_zero_bend_interior_t_drop() -> None:
    connected = [(100.0, 200.0), (500.0, 200.0)]
    tree_segs = [(100.0, 200.0, 500.0, 200.0)]
    remaining = [(300.0, 260.0)]

    res = try_best_steiner_direct_tap(
        connected,
        tree_segs,
        remaining,
        obstacles=[],
        prior_hv=([], []),
        other_pins=[],
    )
    assert res is not None
    tap_pt, dst_pt, path, is_interior = res
    assert tap_pt == (300.0, 200.0)
    assert dst_pt == (300.0, 260.0)
    assert path == [(300.0, 200.0), (300.0, 260.0)]
    assert is_interior is True


def test_steiner_direct_tap_avoids_obstacle_on_t_drop() -> None:
    connected = [(100.0, 200.0), (500.0, 200.0)]
    tree_segs = [(100.0, 200.0, 500.0, 200.0)]
    remaining = [(300.0, 260.0)]
    # Obstacle blocks vertical T-drop at x=300 between y=200 and y=260
    obs = [(280.0, 215.0, 320.0, 245.0)]

    res = try_best_steiner_direct_tap(
        connected,
        tree_segs,
        remaining,
        obstacles=obs,
        prior_hv=([], []),
        other_pins=[],
    )
    assert res is not None
    tap_pt, dst_pt, path, is_interior = res
    assert dst_pt == (300.0, 260.0)
    assert is_interior is False
    assert tap_pt in ((100.0, 200.0), (500.0, 200.0))
    assert len(path) == 3  # 1-bend L-tap around obstacle


def test_extended_output_port_name_classification() -> None:
    for name in ("VOUT+", "VOUT-", "IOUTP", "IOUTN", "iout", "outb", "VoutB", "SUM", "CARRY", "CARRY_bar", "Cout", "clk_out"):
        assert is_output_port_name(name), f"Expected output port classification for {name!r}"
    for name in ("VIN+", "VIN-", "ibias", "vref", "vdd", "vss", "clk", "in1"):
        assert not is_output_port_name(name), f"Unexpected output port classification for {name!r}"


def test_nearest_edge_port_guard_flips_untyped_inout_on_wide_canvas() -> None:
    mod = Module(
        name="wide_test",
        ports={
            "vb": Port(name="vb", direction="inout"),
            "voutp": Port(name="voutp", direction="inout"),
            "explicit_in": Port(name="explicit_in", direction="in"),
        },
        devices={
            "R1": Device(ref="R1", kind="res", variant="ideal", pins={"P": "vb", "N": "voutp"}),
        },
    )
    snap = PassSnapshot(stage="P4", module_name="wide_test")
    # Wide canvas spanning x=160..960 (span=800 >= 360)
    all_bboxes = [(160.0, 120.0, 220.0, 180.0), (900.0, 120.0, 960.0, 180.0)]
    net_points = {
        "vb": [(930.0, 150.0)],  # untyped input-like name, but strictly on far right
        "voutp": [(190.0, 150.0)],  # untyped output-like name, but strictly on far left
        "explicit_in": [(930.0, 200.0)],  # explicit direction="in" must stay on left
    }
    res = place_port_badges(
        mod,
        snap,
        all_bboxes=all_bboxes,
        all_pin_pts=[(930.0, 150.0), (190.0, 150.0), (930.0, 200.0)],
        net_points=net_points,
        power_rails=set(),
        ground_rails=set(),
        folded_common_nets=set(),
        bus_nets=set(),
        bus_res=None,
    )
    # vb flipped to right edge, voutp flipped to left edge, explicit_in stayed on left edge
    assert res.port_anchors["vb"][0] > 900.0
    assert res.port_anchors["voutp"][0] < 120.0
    assert res.port_anchors["explicit_in"][0] < 120.0


def test_clean_u_detour_tap_prefers_2bend_exact_pin_path_with_aux_clearance() -> None:
    """Exact-pin 2-bend U-detour avoids off-grid A* stubs and clears local rail flags."""
    src = (1066.0, 400.0)
    dst = (1256.0, 394.0)
    obstacles = [(1064.0, 372.0, 1136.0, 430.0)]
    aux_obstacles = [
        (1113.0, 364.0, 1155.0, 398.0),
        (1087.5, 370.5, 1112.5, 388.5),
        (1089.3, 414.5, 1110.7, 430.0),
    ]
    path = try_clean_u_detour_tap(
        src,
        dst,
        obstacles,
        ([], []),
        [],
        aux_obstacles=aux_obstacles,
    )
    assert path is not None
    assert len(path) == 4
    assert path[0] == src and path[-1] == dst
    assert path[1][0] == src[0] and path[2][0] == dst[0]
    assert path[1][1] == path[2][1]
    # Must route cleanly below the capacitor (y > 430) rather than skimming the top rail flag.
    assert path[1][1] >= 440.0
