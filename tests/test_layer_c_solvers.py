"""Tests for Layer C: L-BFGS-B slot refinement, deterministic highspy MILP, state-aware A*, and fallback paths."""
from __future__ import annotations

import pytest
from cktir.model import Device, Module, Port
from cktir.schematic import compile_schematic

from cktir_flow import CrossingStyle, FlowConfig, FlowSchematicCompiler
from cktir_flow.layer_a import GridPoint, build_device_box, render_device_box
from cktir_flow.layer_c import (
    milp_align,
    negotiate_ripup_reroute,
    refine_slots_zero_regression,
    route_point_to_point_state_astar,
    solve_vertical_jog_milp,
)


def test_deterministic_identical_svg_across_solver_modes(five_t_ota_module: Module) -> None:
    for solver in ("flow", "milp", "fast"):
        r1 = compile_schematic(five_t_ota_module, compiler="flow", solver=solver)
        r2 = compile_schematic(five_t_ota_module, compiler="flow", solver=solver)
        assert r1.svg == r2.svg
        assert r1.metrics == r2.metrics
        assert r1.metrics.hard_gates_passed


def test_milp_degradation_paths_when_highspy_unavailable(
    five_t_ota_module: Module,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(milp_align, "is_highspy_available", lambda: False)
    # Fast mode skips MILP cleanly
    fast_res = solve_vertical_jog_milp(five_t_ota_module, {}, {"VDD", "VSS"}, solver_mode="fast")
    assert fast_res.solver_used == "fast_skip"

    # Flow mode degrades gracefully when highspy is unavailable
    mod_with_res = Module(
        name="res_div",
        ports={"IN": Port("IN", "in"), "OUT": Port("OUT", "out"), "VSS": Port("VSS", "inout", category="ground")},
        devices={"R1": Device("R1", "res", "res", {"P": "IN", "N": "OUT"}, value="1k")},
    )
    rbox = build_device_box(mod_with_res.devices["R1"])
    placed = {"R1": render_device_box(rbox, mod_with_res.devices["R1"], 200.0, 200.0)}
    flow_res = solve_vertical_jog_milp(mod_with_res, placed, {"VSS"}, solver_mode="flow")
    assert flow_res.solver_used == "unavailable_fallback"

    # Explicit solver="milp" fails fast when highspy is absent
    with pytest.raises(RuntimeError, match="highspy"):
        solve_vertical_jog_milp(mod_with_res, placed, {"VSS"}, solver_mode="milp")


def test_milp_strictly_locks_mosfet_y_coordinates() -> None:
    mod = Module(
        name="mos_res",
        ports={"IN": Port("IN", "in"), "VDD": Port("VDD", "inout", category="power"), "VSS": Port("VSS", "inout", category="ground")},
        devices={
            "M1": Device("M1", "nmos", "nmos", {"D": "N1", "G": "IN", "S": "VSS"}),
            "R1": Device("R1", "res", "res", {"P": "VDD", "N": "N1"}, value="10k"),
        },
    )
    m_sym = render_device_box(build_device_box(mod.devices["M1"]), mod.devices["M1"], 200.0, 220.0)
    # Place R1 with a 20px vertical jog relative to M1.D
    r_sym = render_device_box(build_device_box(mod.devices["R1"]), mod.devices["R1"], 320.0, 140.0)
    res = solve_vertical_jog_milp(mod, {"M1": m_sym, "R1": r_sym}, {"VDD", "VSS"}, solver_mode="milp")
    assert res.solver_used == "highspy"
    assert res.locked_mosfets == 1
    assert res.placed_devs["M1"].pins["D"] == m_sym.pins["D"]
    assert res.placed_devs["M1"].pins["G"] == m_sym.pins["G"]


def test_lbfgs_and_v3_passive_flip_zero_regression() -> None:
    mod = Module(
        name="flip_test",
        ports={"A": Port("A", "in"), "B": Port("B", "out")},
        devices={
            "R1": Device("R1", "res", "res", {"P": "A", "N": "N1"}, value="1k"),
            "R2": Device("R2", "res", "res", {"P": "B", "N": "N1"}, value="1k"),
        },
    )
    # R1 top=P(A), bottom=N(N1); R2 placed below R1 with top=P(B), bottom=N(N1) -> flipping R2 reduces N1 HPWL
    s1 = render_device_box(build_device_box(mod.devices["R1"]), mod.devices["R1"], 200.0, 140.0)
    s2 = render_device_box(build_device_box(mod.devices["R2"]), mod.devices["R2"], 200.0, 260.0)
    ref = refine_slots_zero_regression(mod, {"R1": s1, "R2": s2}, {}, set())
    assert ref.final_hpwl < ref.initial_hpwl
    assert ref.accepted_moves >= 1


def test_state_aware_astar_enforces_straight_passthrough_and_bridge_style() -> None:
    # Vertical foreign wire at x=5, y in [0..10]
    foreign_v = {GridPoint(5, y) for y in range(0, 11)}
    path = route_point_to_point_state_astar(
        "SIG_H",
        GridPoint(2, 5),
        GridPoint(8, 5),
        blocked_cells=set(),
        foreign_horiz=set(),
        foreign_vert=foreign_v,
        config=FlowConfig(crossing_style=CrossingStyle.BRIDGE),
    )
    assert path is not None
    assert GridPoint(5, 5) in path.points
    # Verify straight horizontal pass-through at (5, 5): prev=(4,5), next=(6,5)
    idx = path.points.index(GridPoint(5, 5))
    assert path.points[idx - 1] == GridPoint(4, 5)
    assert path.points[idx + 1] == GridPoint(6, 5)
    # Pure M/L path syntax (no A arc commands) so _audit.py parses every segment cleanly
    assert all(" A " not in p for p in path.svg_paths)

    # Multi-pass Rip-up & Reroute routes multiple nets deterministically
    sol = negotiate_ripup_reroute(
        [
            ("N1", GridPoint(0, 0), GridPoint(6, 0)),
            ("N2", GridPoint(3, -3), GridPoint(3, 3)),
        ],
        blocked_cells=set(),
        max_passes=3,
    )
    assert set(sol) == {"N1", "N2"}
    assert FlowSchematicCompiler().name == "flow"


def test_direct_route_and_junction_safe_u_z_straightening() -> None:
    from cktir_flow.layer_c import straighten_u_detours_in_path, try_direct_orthogonal_route

    # 1. Collinear 0-bend straight wire
    direct = try_direct_orthogonal_route(
        [(100.0, 200.0), (260.0, 200.0)],
        obstacles=[],
        aux_obstacles=[],
        other_pins=[],
        prior_segs=[],
    )
    assert direct is not None
    assert direct[2] == 0

    # 2. U-detour & Z-staircase collapse from 4 bends down to 1 bend while preserving clearance
    w_lines = [
        '    <path d="M 100.0 100.0 L 105.0 100.0 L 105.0 200.0 L 180.0 200.0 L 180.0 220.0 L 240.0 220.0" '
        'fill="none" stroke="#0369a1" stroke-width="1.6"/>'
    ]
    simp = straighten_u_detours_in_path(
        w_lines,
        obstacles=[],
        aux_obstacles=[],
        other_pins=[],
        prior_segs=[],
    )
    assert simp is not None
    assert simp[2] <= 1
