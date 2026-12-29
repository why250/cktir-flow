"""Wave 1B tests: relational branch/mirror/place/rail/route compiler and bounded read-only corridor router."""
from __future__ import annotations

import time

from cktir import parse_design_dict

from cktir_flow.sketch.compiler import compile_sketch
from cktir_flow.sketch.corridor import FrozenObstacles, route_bounded_corridor
from cktir_flow.sketch.guard import audit_sketch_lock
from cktir_flow.sketch.types import (
    GRID_STEP,
    BranchSpec,
    GuardViolation,
    MarkerSpec,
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


def test_auto_net_avoids_power_marker_tbar_keepout() -> None:
    doc = {
        "$schema": "cktir/v0.2",
        "module": "MARKER_KEEPOUT_TEST",
        "ports": {"vin": "in", "vout": "out", "VDD": "inout", "VSS": "inout"},
        "devices": {
            "M1": "pmos (n1 vin VDD B=VDD) w=2u l=180n",
            "M2": "nmos (n1 vin VSS B=VSS) w=1u l=180n",
            "M3": "pmos (n2 vin VDD B=VDD) w=2u l=180n",
            "M4": "nmos (n2 vin VSS B=VSS) w=1u l=180n",
            "M5": "pmos (vout n1 VDD B=VDD) w=2u l=180n",
            "M6": "nmos (vout n1 VSS B=VSS) w=1u l=180n",
        },
    }
    mod = parse_design_dict(doc).root
    # inv2 (x=200) sits between inv1 (x=100) and inv3 (x=300); M3.S is at (200, 120)
    # with power marker tip at (200, 110) and T-bar [190..210, 110].
    # M1.D is at (100, 110) and M5.G is at (280, 110), so the straight y=110 track
    # would collide with M3's VDD marker T-bar unless _build_obs() registers marker_bars.
    spec = SketchSpec(
        module_name="MARKER_KEEPOUT_TEST",
        branches=(
            BranchSpec(id="inv1", items=("M1", "M2"), axis_x=100, top_y=70, gap=10),
            BranchSpec(id="inv2", items=("M3", "M4"), axis_x=200, top_y=120, gap=10),
            BranchSpec(id="inv3", items=("M5", "M6"), axis_x=300, top_y=90, gap=10),
        ),
        markers=(
            MarkerSpec(ref="M1", pin="S", net="VDD", role="power", direction="up", length=10),
            MarkerSpec(ref="M2", pin="S", net="VSS", role="ground", direction="down", length=10),
            MarkerSpec(ref="M3", pin="S", net="VDD", role="power", direction="up", length=10),
            MarkerSpec(ref="M4", pin="S", net="VSS", role="ground", direction="down", length=10),
            MarkerSpec(ref="M5", pin="S", net="VDD", role="power", direction="up", length=10),
            MarkerSpec(ref="M6", pin="S", net="VSS", role="ground", direction="down", length=10),
        ),
        routes=(
            RouteSpec(net="n1", kind="auto_net", taps=(("M1", "D"), ("M2", "D"), ("M5", "G"), ("M6", "G")), pad_grids=6, max_bends=6),
        ),
        stubs=(
            StubSpec(ref="M1", pin="G", net="vin", direction="left", length=20),
            StubSpec(ref="M2", pin="G", net="vin", direction="left", length=20),
            StubSpec(ref="M3", pin="G", net="vin", direction="left", length=20),
            StubSpec(ref="M4", pin="G", net="vin", direction="left", length=20),
            StubSpec(ref="M3", pin="D", net="n2", direction="right", length=20),
            StubSpec(ref="M4", pin="D", net="n2", direction="right", length=20),
            StubSpec(ref="M5", pin="D", net="vout", direction="right", length=20),
            StubSpec(ref="M6", pin="D", net="vout", direction="right", length=20),
        ),
    )
    lock, violations = compile_sketch(mod, spec)
    assert violations == (), violations
    audit_viols = audit_sketch_lock(mod, lock)
    assert audit_viols == (), audit_viols
    # Explicitly verify n1 never passes through M3's VDD marker T-bar [190..210, 110].
    n1_segs = dict(lock.wires).get("n1", ())
    assert n1_segs
    for x1, y1, x2, y2 in n1_segs:
        if y1 == y2 == 110:
            assert not (min(x1, x2) < 210 and max(x1, x2) > 190), f"n1 crossed marker T-bar: {(x1, y1, x2, y2)}"


def test_corridor_max_expansions_fast_fails_with_blocker_and_hint() -> None:
    # Walled-off 2-pin net inside a wide pad_grids envelope; max_expansions=500 must fast-fail < 50 ms.
    wall = FrozenObstacles(
        keepouts=(
            ("M_WALL_L", (130, -200, 170, 400)),
            ("M_FAR", (500, 500, 540, 540)),
        ),
    )
    t0 = time.perf_counter()
    res = route_bounded_corridor(
        (100, 100), (200, 100),
        obstacles=wall, net="v_blocked", pad_grids=12, max_bends=8, max_expansions=500,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert elapsed_ms < 50.0, f"Expected fast-fail < 50 ms, took {elapsed_ms:.2f} ms"
    assert isinstance(res, GuardViolation)
    assert res.code == "CORRIDOR_UNROUTABLE"
    assert "M_WALL_L" in res.refs
    assert "500" in res.message
    assert res.hint


def test_stdcell_two_stage_chain_flows_left_to_right_with_zero_violations() -> None:
    doc = {
        "$schema": "cktir/v0.2",
        "module": "STDCELL_CHAIN",
        "ports": {"a": "in", "b": "in", "y": "out", "VDD": "inout", "VSS": "inout"},
        "instances": {
            "X1": "sky130_fd_sc_hd__inv_2 (P1=a P2=VSS P3=VSS P4=VDD P5=VDD P6=n_mid)",
            "X2": "sky130_fd_sc_hd__nand2_1 (P1=n_mid P2=b P3=VSS P4=VSS P5=VDD P6=VDD P7=y)",
        },
    }
    mod = parse_design_dict(doc).root
    spec = SketchSpec(
        module_name="STDCELL_CHAIN",
        places=(
            PlaceSpec(ref="X1", orient="R0", at=(100, 120)),
            PlaceSpec(ref="X2", orient="R0", at=(280, 120)),
        ),
        rails=(
            RailSpec("VDD", "power", 40, (60, 340), 200),
            RailSpec("VSS", "ground", 200, (60, 340), 200),
        ),
        routes=(
            RouteSpec(net="n_mid", kind="auto_net", taps=(("X1", "P6"), ("X2", "P1")), pad_grids=4, max_bends=4),
        ),
        stubs=(
            StubSpec(ref="X1", pin="P1", net="a", direction="left", length=20),
            StubSpec(ref="X2", pin="P2", net="b", direction="left", length=20),
            StubSpec(ref="X2", pin="P7", net="y", direction="right", length=20),
        ),
    )
    lock, violations = compile_sketch(mod, spec)
    assert violations == (), violations
    by_ref = {e.ref: e for e in lock.elements}
    x1_sides = dict(by_ref["X1"].pin_sides)
    x2_sides = dict(by_ref["X2"].pin_sides)
    assert x1_sides["P6"] == "right" and x1_sides["P1"] == "left"
    assert x2_sides["P1"] == "left" and x2_sides["P2"] == "left" and x2_sides["P7"] == "right"
    assert dict(by_ref["X1"].pins)["P6"][0] > by_ref["X1"].x
    assert dict(by_ref["X2"].pins)["P1"][0] < by_ref["X2"].x
    assert audit_sketch_lock(mod, lock) == ()


def test_compile_sketch_solve_labels_option() -> None:
    mod = _make_ota_diff_module()
    spec = SketchSpec(
        module_name="DIFF_CORE",
        branches=(BranchSpec(id="left", items=("M3", "M1"), axis_x=100, top_y=60, gap=20),),
        mirrors=(MirrorSpec(id="right", source_id="left", symmetry_x=160, ref_map=(("M3", "M4"), ("M1", "M2"))),),
        places=(PlaceSpec(ref="R1", orient="R90", align_pin=("P", "M1", "D", 20, 0)),),
        rails=(RailSpec("VDD", "power", 40, (80, 240), 160),),
        markers=(
            MarkerSpec(ref="M1", pin="S", net="v_tail", role="no_connect"),
        ),
        routes=(
            RouteSpec(net="n_l", kind="diode", diode_ref="M3"),
            RouteSpec(net="n_l", kind="trunk", axis="h", coord=80, taps=(("M3", "G"), ("M4", "G"))),
            RouteSpec(net="v_tail", kind="trunk", axis="h", coord=180, taps=(("M1", "S"), ("M2", "S"))),
        ),
        stubs=(StubSpec(ref="M1", pin="G", net="vinp", direction="left", length=20),),
    )
    lock_default, v1 = compile_sketch(mod, spec)
    lock_labeled, v2 = compile_sketch(mod, spec, solve_labels=True)
    assert v1 == () and v2 == ()
    assert lock_default.labels == ()
    assert len(lock_labeled.labels) > 0
    assert lock_labeled.to_dict()["labels"]


def test_corridor_strict_normal_forces_outward_step() -> None:
    obs = FrozenObstacles(keepouts=(("X1", (40, 80, 100, 120)),))
    segs = route_bounded_corridor(
        (100, 100),
        (100, 140),
        obstacles=obs,
        net="n_out",
        src_normal=(1, 0),
        strict_src_normal=True,
    )
    assert not isinstance(segs, GuardViolation), segs
    first = next(s for s in segs if (s[0], s[1]) == (100, 100) or (s[2], s[3]) == (100, 100))
    other = (first[2], first[3]) if (first[0], first[1]) == (100, 100) else (first[0], first[1])
    assert other[1] == 100 and other[0] >= 110, f"Expected outward +x departure >=10, got {first}"


def test_subckt_pin_strict_outward_departure_auto_net() -> None:
    doc = {
        "$schema": "cktir/v0.2",
        "module": "CTLE_SHUNT_MINI",
        "ports": {"vdd": "inout", "outn": "out", "vss": "inout"},
        "devices": {
            "R1": "res (P=outn N=vss) r=50",
        },
        "instances": {
            "Xind": "ind_oct_cell (pa=vdd pb=outn ct=vdd)",
        },
    }
    mod = parse_design_dict(doc).root
    # Place R1.P directly below Xind's right-side pin pb so naive L-route would hug the box border downward
    probe_spec = SketchSpec(module_name="CTLE_SHUNT_MINI", places=(PlaceSpec(ref="Xind", orient="R0", at=(200, 100)),))
    probe_lock, _ = compile_sketch(mod, probe_spec)
    xind_el = next(e for e in probe_lock.elements if e.ref == "Xind")
    pb_pt = dict(xind_el.pins)["pb"]
    pb_side = dict(xind_el.pin_sides)["pb"]
    assert pb_side in ("left", "right")

    spec = SketchSpec(
        module_name="CTLE_SHUNT_MINI",
        places=(
            PlaceSpec(ref="Xind", orient="R0", at=(200, 100)),
            PlaceSpec(ref="R1", orient="R0", align_pin=("P", "Xind", "pb", 0, 70)),
        ),
        routes=(
            RouteSpec(net="outn", kind="auto_net", taps=(("Xind", "pb"), ("R1", "P")), pad_grids=4, max_bends=4),
        ),
        stubs=(
            StubSpec(ref="Xind", pin="pa", net="vdd", direction="up", length=20),
            StubSpec(ref="Xind", pin="ct", net="vdd", direction="up", length=20),
            StubSpec(ref="R1", pin="N", net="vss", direction="down", length=20),
        ),
    )
    lock, violations = compile_sketch(mod, spec)
    assert violations == (), violations
    assert audit_sketch_lock(mod, lock) == ()
    segs = dict(lock.wires)["outn"]
    touching = [s for s in segs if (s[0], s[1]) == pb_pt or (s[2], s[3]) == pb_pt]
    assert len(touching) == 1
    s = touching[0]
    other = (s[2], s[3]) if (s[0], s[1]) == pb_pt else (s[0], s[1])
    expected_dx = 10 if pb_side == "right" else -10
    assert other[1] == pb_pt[1] and (other[0] - pb_pt[0]) * expected_dx > 0 and abs(other[0] - pb_pt[0]) >= 10, (
        f"Expected horizontal outward departure from {pb_pt} ({pb_side}), got segment {s}"
    )


def test_ortho_route_folds_180_degree_backtrack_spur() -> None:
    doc = {
        "$schema": "cktir/v0.2",
        "module": "BACKTRACK_MINI",
        "ports": {"vdd": "inout", "vss": "inout"},
        "devices": {},
        "instances": {
            "Xm": "latch_cell (dp=qn vdd=vdd vss=vss)",
            "Xs": "latch_cell (qn=qn vdd=vdd vss=vss)",
        },
    }
    mod = parse_design_dict(doc).root
    probe, _ = compile_sketch(
        mod,
        SketchSpec(
            module_name="BACKTRACK_MINI",
            places=(
                PlaceSpec(ref="Xm", orient="R0", at=(200, 100)),
                PlaceSpec(ref="Xs", orient="R0", at=(400, 200)),
            ),
        ),
    )
    xs_qn = dict(next(e for e in probe.elements if e.ref == "Xs").pins)["qn"]
    xm_dp = dict(next(e for e in probe.elements if e.ref == "Xm").pins)["dp"]
    # Intentionally set first via 20u above Xs.qn (mimicking stale hardcoded via)
    xm_left = next(e for e in probe.elements if e.ref == "Xm").keepout[0]
    stale_via = ((xs_qn[0] + 60, xs_qn[1] - 20), (xs_qn[0] + 60, xs_qn[1] + 100), (xm_left - 40, xs_qn[1] + 100), (xm_left - 40, xm_dp[1]))
    spec = SketchSpec(
        module_name="BACKTRACK_MINI",
        places=(
            PlaceSpec(ref="Xm", orient="R0", at=(200, 100)),
            PlaceSpec(ref="Xs", orient="R0", at=(400, 200)),
        ),
        routes=(RouteSpec(net="qn", kind="ortho", a=("Xs", "qn"), b=("Xm", "dp"), via=stale_via),),
        stubs=(
            StubSpec(ref="Xm", pin="vdd", net="vdd", direction="up", length=20),
            StubSpec(ref="Xm", pin="vss", net="vss", direction="down", length=20),
            StubSpec(ref="Xs", pin="vdd", net="vdd", direction="up", length=20),
            StubSpec(ref="Xs", pin="vss", net="vss", direction="down", length=20),
        ),
    )
    lock, comp_v = compile_sketch(mod, spec)
    assert comp_v == ()
    assert audit_sketch_lock(mod, lock) == ()
    # No segment should visit the stale backtrack point (xs_qn[0] + 60, xs_qn[1] - 20)
    stale_pt = (xs_qn[0] + 60, xs_qn[1] - 20)
    qn_segs = dict(lock.wires)["qn"]
    assert all(stale_pt not in ((s[0], s[1]), (s[2], s[3])) for s in qn_segs)


def test_audit_flags_dangling_foldback_and_sideways_subckt_departure() -> None:
    from dataclasses import replace

    doc = {
        "$schema": "cktir/v0.2",
        "module": "AUDIT_INVARIANT_MINI",
        "ports": {"vdd": "inout", "vss": "inout", "sig": "out"},
        "devices": {},
        "instances": {
            "X1": "cell_a (a=sig vdd=vdd vss=vss)",
            "X2": "cell_a (a=sig vdd=vdd vss=vss)",
        },
    }
    mod = parse_design_dict(doc).root
    lock, _ = compile_sketch(
        mod,
        SketchSpec(
            module_name="AUDIT_INVARIANT_MINI",
            places=(
                PlaceSpec(ref="X1", orient="R0", at=(200, 200)),
                PlaceSpec(ref="X2", orient="R0", at=(200, 400)),
            ),
            stubs=(
                StubSpec(ref="X1", pin="vdd", net="vdd", direction="up", length=20),
                StubSpec(ref="X1", pin="vss", net="vss", direction="down", length=20),
                StubSpec(ref="X2", pin="vdd", net="vdd", direction="up", length=20),
                StubSpec(ref="X2", pin="vss", net="vss", direction="down", length=20),
            ),
        ),
    )
    p1 = dict(next(e for e in lock.elements if e.ref == "X1").pins)["a"]
    p2 = dict(next(e for e in lock.elements if e.ref == "X2").pins)["a"]
    # Inject a box-hugging vertical wire straight from p1 to p2 + a 180-deg foldback spur
    bad_lock = replace(
        lock,
        wires=(("sig", ((p1[0], p1[1], p2[0], p2[1]), (p1[0], p1[1], p1[0] - 20, p1[1]), (p1[0] - 20, p1[1], p1[0] - 20, p1[1] - 20), (p1[0] - 20, p1[1] - 20, p1[0] - 20, p1[1]))),),
    )
    codes = {v.code for v in audit_sketch_lock(mod, bad_lock)}
    assert "TERMINAL_DEPARTURE_VIOLATION" in codes
    assert "DANGLING_WIRE_ENDPOINT" in codes
