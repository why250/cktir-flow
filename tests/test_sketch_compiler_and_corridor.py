"""Wave 1B tests: relational branch/mirror/place/rail/route compiler and bounded read-only corridor router."""
from __future__ import annotations

from cktir import parse_design_dict

from cktir_flow.sketch.compiler import compile_sketch
from cktir_flow.sketch.corridor import FrozenObstacles, route_bounded_corridor
from cktir_flow.sketch.types import (
    GRID_STEP,
    BranchSpec,
    GuardViolation,
    MirrorSpec,
    PlaceSpec,
    RailSpec,
    RouteSpec,
    SketchSpec,
    StubSpec,
)


def _make_ota_diff_module():
    doc = {
        "$schema": "cktir/v0.2",
        "module": "DIFF_CORE",
        "ports": {"vinp": "in", "vinm": "in", "vout": "out", "vb": "in", "VDD": "inout", "VSS": "inout"},
        "devices": {
            "M1": "nmos (n_l vinp v_tail B=VSS) w=2u l=180n",
            "M2": "nmos (vout vinm v_tail B=VSS) w=2u l=180n",
            "M3": "pmos (n_l n_l VDD B=VDD) w=4u l=180n",
            "M4": "pmos (vout n_l VDD B=VDD) w=4u l=180n",
            "R1": "res (vout n_l) 10k",
        },
    }
    return parse_design_dict(doc).root


def test_branch_collinearity_mirror_symmetry_and_align_pin() -> None:
    mod = _make_ota_diff_module()
    spec = SketchSpec(
        module_name="DIFF_CORE",
        branches=(BranchSpec(id="left", items=("M3", "M1"), axis_x=100, top_y=60, gap=20),),
        mirrors=(MirrorSpec(id="right", source_id="left", symmetry_x=160, ref_map=(("M3", "M4"), ("M1", "M2"))),),
        places=(PlaceSpec(ref="R1", orient="R90", align_pin=("P", "M1", "D", 20, 0)),),
        rails=(RailSpec("VDD", "power", 40, (80, 240), 160),),
        routes=(
            RouteSpec(net="n_l", kind="diode", diode_ref="M3"),
            RouteSpec(net="n_l", kind="trunk", axis="h", coord=80, taps=(("M3", "G"), ("M4", "G"))),
            RouteSpec(net="v_tail", kind="trunk", axis="h", coord=180, taps=(("M1", "S"), ("M2", "S"))),
        ),
        stubs=(StubSpec(ref="M1", pin="G", net="vinp", direction="left", length=20),),
    )
    lock, violations = compile_sketch(mod, spec)
    assert violations == ()
    by_ref = {e.ref: e for e in lock.elements}

    # (a) Branch M3+M1 0-jog vertical collinearity on axis_x=100
    assert dict(by_ref["M3"].pins)["D"][0] == 100
    assert dict(by_ref["M1"].pins)["D"][0] == 100
    assert by_ref["M3"].x == 90 and by_ref["M1"].x == 90

    # (b) Mirror exact pixel-level symmetry across symmetry_x=160 (x_l + x_r == 320, R0 <-> MY)
    assert by_ref["M3"].x + by_ref["M4"].x == 320
    assert by_ref["M1"].x + by_ref["M2"].x == 320
    assert by_ref["M4"].orient == "MY" and by_ref["M2"].orient == "MY"

    # Relative align_pin placed R1.P exactly +20 right of M1.D
    assert dict(by_ref["R1"].pins)["P"] == (120, dict(by_ref["M1"].pins)["D"][1])
    assert all(px % GRID_STEP == 0 and py % GRID_STEP == 0 for e in lock.elements for _, (px, py) in e.pins)


def test_corridor_router_detours_readonly_and_reports_impossible_wall() -> None:
    obs = FrozenObstacles(
        keepouts=(("M_BLOCK", (130, 80, 170, 120)),),
        foreign_pins=(("other", (150, 100)),),
        existing_wires=(("other", (150, 70, 150, 130)),),
    )
    obs_snapshot = FrozenObstacles(obs.keepouts, obs.foreign_pins, obs.existing_wires)

    res = route_bounded_corridor((100, 100), (200, 100), obstacles=obs, net="v_fb", pad_grids=4, max_bends=4)
    assert not isinstance(res, GuardViolation), res
    assert len(res) >= 3  # Must detour around M_BLOCK
    # Strict locality: input obstacles are bit-identical
    assert obs == obs_snapshot
    # Every vertex on 10*Z^2 and never entering M_BLOCK keepout interior
    for x1, y1, x2, y2 in res:
        assert all(v % GRID_STEP == 0 for v in (x1, y1, x2, y2))
        if y1 == y2 and 80 < y1 < 120:
            assert not (min(x1, x2) < 170 and max(x1, x2) > 130)

    # Impossible sealed wall inside pad_grids=1 -> returns constructive GuardViolation cleanly
    wall = FrozenObstacles(keepouts=(("WALL", (130, 0, 170, 300)),))
    fail = route_bounded_corridor((100, 100), (200, 100), obstacles=wall, net="v_fb", pad_grids=1, max_bends=4)
    assert isinstance(fail, GuardViolation)
    assert fail.code == "CORRIDOR_UNROUTABLE"


def test_corridor_prefers_detour_over_foreign_crossing_and_avoids_10px_hugging() -> None:
    # A short foreign vertical segment at x=150, y in [80, 120] can be detoured in 3 grids (y=70 or y=130)
    obs = FrozenObstacles(existing_wires=(("other", (150, 80, 150, 120)),))
    res = route_bounded_corridor((120, 100), (180, 100), obstacles=obs, net="sig", pad_grids=4, max_bends=4)
    assert not isinstance(res, GuardViolation), res
    # Must detour around (150, 80..120) with 0 orthogonal crossings
    for x1, y1, x2, y2 in res:
        if y1 == y2 and 80 < y1 < 120:
            assert not (min(x1, x2) < 150 < max(x1, x2)), f"Avoidable crossing in {res}"

    # Parallel foreign wire at y=110: equal-length L-routes through y=100 (10px away) vs y=130 (20px away)
    obs_par = FrozenObstacles(existing_wires=(("other", (110, 110, 170, 110)),))
    res_par = route_bounded_corridor((100, 100), (180, 130), obstacles=obs_par, net="sig", pad_grids=4, max_bends=4)
    assert not isinstance(res_par, GuardViolation), res_par
    # Horizontal run should prefer y=130 (20px from y=110) over y=100 (10px hugging)
    h_ys = [y1 for x1, y1, x2, y2 in res_par if y1 == y2 and abs(x2 - x1) >= 40]
    assert 130 in h_ys and 100 not in h_ys, res_par
