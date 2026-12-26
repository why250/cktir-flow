"""M15 Slice 4 tests: auto_net trunk-and-T-tap router, 12k corridor cap, and suggest_clear_via."""
from __future__ import annotations

from cktir import parse_design_dict

from cktir_flow.sketch import (
    BranchSpec,
    FrozenObstacles,
    GuardViolation,
    RailSpec,
    RouteSpec,
    SketchSpec,
    StubSpec,
    audit_sketch_lock,
    compile_sketch,
    route_auto_net,
    route_bounded_corridor,
    suggest_clear_via,
)


def test_auto_net_3pin_tail_node_compiles_clean_with_strict_continuity() -> None:
    mod = parse_design_dict({
        "$schema": "cktir/v0.2",
        "module": "DIFF_PAIR_AUTONET",
        "ports": {"vinp": "in signal", "vinm": "in signal", "vop": "out signal", "von": "out signal", "vb": "in signal", "VDD": "inout power", "VSS": "inout power"},
        "devices": {
            "R1": "res (VDD vop) r=10k",
            "R2": "res (VDD von) r=10k",
            "M1": "nmos (vop vinp tail B=VSS) w=2u l=180n",
            "M2": "nmos (von vinm tail B=VSS) w=2u l=180n",
            "M5": "nmos (tail vb VSS B=VSS) w=4u l=180n",
        },
    }).root
    spec = SketchSpec(
        module_name="DIFF_PAIR_AUTONET",
        branches=(
            BranchSpec("left", ("R1", "M1"), axis_x=100, top_y=60, gap=20),
            BranchSpec("right", ("R2", "M2"), axis_x=240, top_y=60, gap=20, orients=("R0", "MY")),
            BranchSpec("tail_br", ("M5",), axis_x=170, top_y=200),
        ),
        rails=(
            RailSpec("VDD", "power", 40, (80, 260), 170, taps=(("R1", "P"), ("R2", "P"))),
            RailSpec("VSS", "ground", 260, (80, 260), 170, taps=(("M5", "S"),)),
        ),
        routes=(
            RouteSpec("tail", "auto_net", taps=(("M1", "S"), ("M2", "S"), ("M5", "D"))),
        ),
        stubs=(
            StubSpec("M1", "G", "vinp", "left", 20),
            StubSpec("M2", "G", "vinm", "right", 20),
            StubSpec("M1", "D", "vop", "left", 20),
            StubSpec("M2", "D", "von", "right", 20),
            StubSpec("M5", "G", "vb", "left", 20),
        ),
    )
    lock, cv = compile_sketch(mod, spec)
    assert cv == ()
    assert audit_sketch_lock(mod, lock, check_port_terminals=True, check_signal_continuity=True) == ()
    assert "tail" in dict(lock.wires)


def test_auto_net_is_deterministic_independent_of_tap_order() -> None:
    obs = FrozenObstacles(keepouts=(("B1", (140, 80, 180, 120)),))
    taps_a = [((100, 100), (0, 1)), ((220, 100), (0, 1)), ((160, 160), (0, -1))]
    taps_b = list(reversed(taps_a))
    res_a = route_auto_net(taps_a, obstacles=obs, net="n_det")
    res_b = route_auto_net(taps_b, obstacles=obs, net="n_det")
    assert not isinstance(res_a, GuardViolation)
    assert res_a == res_b


def test_corridor_unroutable_suggests_clear_via_waypoint() -> None:
    obs = FrozenObstacles(keepouts=(("WALL", (80, 60, 140, 140)),))
    via = suggest_clear_via((60, 100), (160, 100), obs, "sig")
    assert via is not None
    assert via[0] % 10 == 0 and via[1] % 10 == 0
    # Force corridor failure with max_bends=0 across the wall -> actionable via hint
    res = route_bounded_corridor((60, 100), (160, 100), obstacles=obs, net="sig", pad_grids=2, max_bends=0)
    assert isinstance(res, GuardViolation)
    assert res.code == "CORRIDOR_UNROUTABLE"
    assert "via=[[" in res.hint
