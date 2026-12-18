"""Unit and integration tests for underlying layout algorithm deepening (Tracks 1-3)."""
from __future__ import annotations

from cktir.model import Device, Module, Port

from cktir_flow import FlowConfig, FlowSchematicCompiler
from cktir_flow.layer_a.primitives import render_device_symbol
from cktir_flow.layer_b import (
    SPQRRole,
    SymmetryPair,
    run_3pole_spqr_decomposition,
    run_bipartite_1wl_refinement,
)
from cktir_flow.layer_c import (
    ChannelInterval,
    PathFinderConfig,
    allocate_left_edge_tracks,
    build_affine_kinematic_system,
    build_hanan_steiner_tree,
    compute_corridor_tension,
    enforce_affine_invariants,
    route_nets_pathfinder,
    run_congestion_tension_loop,
    solve_joint_2d_milp,
)


def _scrambled_five_t_ota() -> Module:
    """5T OTA with completely scrambled device & internal net names to test name-agnostic 1-WL."""
    return Module(
        name="scrambled_ota",
        kind="module",
        ports={
            "IN_A": Port("IN_A", "in"),
            "IN_B": Port("IN_B", "in"),
            "OUT_Z": Port("OUT_Z", "out"),
            "BIAS_X": Port("BIAS_X", "in"),
            "VDD": Port("VDD", "inout", category="power"),
            "VSS": Port("VSS", "inout", category="ground"),
        },
        devices={
            "X_ALPHA": Device("X_ALPHA", "nmos", "nmos_1v8", {"D": "INT_Q", "G": "IN_A", "S": "INT_K", "B": "VSS"}),
            "Z_OMEGA": Device("Z_OMEGA", "nmos", "nmos_1v8", {"D": "OUT_Z", "G": "IN_B", "S": "INT_K", "B": "VSS"}),
            "P_LEFT": Device("P_LEFT", "pmos", "pmos_1v8", {"D": "INT_Q", "G": "INT_Q", "S": "VDD", "B": "VDD"}),
            "P_RIGHT": Device("P_RIGHT", "pmos", "pmos_1v8", {"D": "OUT_Z", "G": "INT_Q", "S": "VDD", "B": "VDD"}),
            "T_TAIL": Device("T_TAIL", "nmos", "nmos_1v8", {"D": "INT_K", "G": "BIAS_X", "S": "VSS", "B": "VSS"}),
        },
    )


def _symmetric_full_diff_amp() -> Module:
    """Fully differential amp with symmetric loads and tail for exact 1-WL mirror orbits."""
    return Module(
        name="fully_diff_amp",
        kind="module",
        ports={
            "VIP": Port("VIP", "in"),
            "VIN": Port("VIN", "in"),
            "VOP": Port("VOP", "out"),
            "VON": Port("VON", "out"),
            "VBIAS": Port("VBIAS", "in"),
            "VDD": Port("VDD", "inout", category="power"),
            "VSS": Port("VSS", "inout", category="ground"),
        },
        devices={
            "Q_7": Device("Q_7", "nmos", "nmos_1v8", {"D": "VON", "G": "VIP", "S": "TAIL", "B": "VSS"}),
            "Q_2": Device("Q_2", "nmos", "nmos_1v8", {"D": "VOP", "G": "VIN", "S": "TAIL", "B": "VSS"}),
            "L_9": Device("L_9", "res", "rpoly", {"p": "VDD", "n": "VON"}),
            "L_1": Device("L_1", "res", "rpoly", {"p": "VDD", "n": "VOP"}),
            "M_TAIL": Device("M_TAIL", "nmos", "nmos_1v8", {"D": "TAIL", "G": "VBIAS", "S": "VSS", "B": "VSS"}),
        },
    )


def _two_stage_miller_module() -> Module:
    """Two-stage op-amp with series RC Miller bridge, shunt load cap, and input series resistor."""
    return Module(
        name="two_stage_miller",
        kind="module",
        ports={
            "VIN": Port("VIN", "in"),
            "VOUT": Port("VOUT", "out"),
            "VBIAS": Port("VBIAS", "in"),
            "VDD": Port("VDD", "inout", category="power"),
            "VSS": Port("VSS", "inout", category="ground"),
        },
        devices={
            "R_IN": Device("R_IN", "res", "rpoly", {"p": "VIN", "n": "G1"}),
            "M1": Device("M1", "nmos", "nmos_1v8", {"D": "N_STG1", "G": "G1", "S": "VSS", "B": "VSS"}),
            "M_LOAD1": Device("M_LOAD1", "pmos", "pmos_1v8", {"D": "N_STG1", "G": "VBIAS", "S": "VDD", "B": "VDD"}),
            "M2": Device("M2", "pmos", "pmos_1v8", {"D": "VOUT", "G": "N_STG1", "S": "VDD", "B": "VDD"}),
            "M_LOAD2": Device("M_LOAD2", "nmos", "nmos_1v8", {"D": "VOUT", "G": "VBIAS", "S": "VSS", "B": "VSS"}),
            # Cross-stage RC Miller compensation bridge between N_STG1 and VOUT
            "R_Z": Device("R_Z", "res", "rpoly", {"p": "N_STG1", "n": "N_RC"}),
            "C_M": Device("C_M", "cap", "cmim", {"p": "N_RC", "n": "VOUT"}),
            # Shunt load capacitor to ground
            "C_LOAD": Device("C_LOAD", "cap", "cmim", {"p": "VOUT", "n": "VSS"}),
        },
    )


def test_bipartite_1wl_discovers_name_agnostic_mirror_orbits() -> None:
    mod = _symmetric_full_diff_amp()
    res1 = run_bipartite_1wl_refinement(mod, power_rails={"VDD"}, ground_rails={"VSS"})
    res2 = run_bipartite_1wl_refinement(mod, power_rails={"VDD"}, ground_rails={"VSS"})

    # 100% deterministic
    assert res1.device_colors == res2.device_colors
    assert res1.mirror_orbits == res2.mirror_orbits

    # Input diff-pair Q_2 and Q_7 must share exact 1-WL color and form a mirror pair
    assert res1.device_colors["Q_2"] == res1.device_colors["Q_7"]
    assert res1.device_colors["Q_2"] != res1.device_colors["M_TAIL"]
    pair_sets = {frozenset((p.left_ref, p.right_ref)) for p in res1.symmetry_pairs}
    assert frozenset(("Q_2", "Q_7")) in pair_sets

    # Load resistors L_1 and L_9 also share exact 1-WL color
    assert res1.device_colors["L_1"] == res1.device_colors["L_9"]


def test_bipartite_1wl_ignores_parallel_finger_duplicates() -> None:
    mod = Module(
        name="parallel_only",
        kind="module",
        ports={"IN": Port("IN", "in"), "OUT": Port("OUT", "out"), "VSS": Port("VSS", "inout", category="ground")},
        devices={
            "M_A": Device("M_A", "nmos", "nmos_1v8", {"D": "OUT", "G": "IN", "S": "VSS", "B": "VSS"}),
            "M_B": Device("M_B", "nmos", "nmos_1v8", {"D": "OUT", "G": "IN", "S": "VSS", "B": "VSS"}),
        },
    )
    res = run_bipartite_1wl_refinement(mod, ground_rails={"VSS"})
    assert res.device_colors["M_A"] == res.device_colors["M_B"]
    assert res.symmetry_pairs == ()


def test_3pole_spqr_separates_spine_shunt_and_bridge_chord() -> None:
    mod = _two_stage_miller_module()
    decomp = run_3pole_spqr_decomposition(mod, power_rails={"VDD"}, ground_rails={"VSS"})

    assert "C_LOAD" in decomp.shunt_refs
    assert {"R_Z", "C_M"}.issubset(decomp.bridge_refs)
    assert "R_IN" in decomp.spine_refs

    bridge_comps = [c for c in decomp.components if c.role is SPQRRole.BRIDGE_CHORD]
    assert len(bridge_comps) == 1
    assert set(bridge_comps[0].member_refs) == {"R_Z", "C_M"}
    assert bridge_comps[0].is_series is True


def test_affine_kinematics_locks_mirror_pairs_and_bias_rows() -> None:
    mod = _scrambled_five_t_ota()
    # Deliberately skew mirror pair Y and bias-row Y
    placed = {
        "X_ALPHA": render_device_symbol(mod.devices["X_ALPHA"], 120.0, 200.0),
        "Z_OMEGA": render_device_symbol(mod.devices["Z_OMEGA"], 280.0, 240.0),
        "P_LEFT": render_device_symbol(mod.devices["P_LEFT"], 120.0, 80.0),
        "P_RIGHT": render_device_symbol(mod.devices["P_RIGHT"], 280.0, 120.0),
        "T_TAIL": render_device_symbol(mod.devices["T_TAIL"], 200.0, 340.0),
    }
    sym_pairs = (SymmetryPair("X_ALPHA", "Z_OMEGA", "diff_pair"),)
    system = build_affine_kinematic_system(mod, placed, sym_pairs, {"VDD", "VSS"})

    # Reduced DOF count must be strictly smaller than 2*N = 10
    assert system.num_dofs < 2 * system.num_devices
    assert ("X_ALPHA", "Z_OMEGA") in system.mirror_pairs
    assert ("P_LEFT", "P_RIGHT") in system.bias_rows

    # Project skewed positions onto exact affine manifold
    updated, _, report = enforce_affine_invariants(mod, placed, sym_pairs, {"VDD", "VSS"})
    assert report.passed is True
    assert report.max_mirror_y_skew == 0.0
    assert report.max_bias_row_y_skew == 0.0

    # Verify algebraic mirror equality in rendered coordinates
    y_alpha = 0.5 * (updated["X_ALPHA"].bbox[1] + updated["X_ALPHA"].bbox[3])
    y_omega = 0.5 * (updated["Z_OMEGA"].bbox[1] + updated["Z_OMEGA"].bbox[3])
    y_pleft = 0.5 * (updated["P_LEFT"].bbox[1] + updated["P_LEFT"].bbox[3])
    y_pright = 0.5 * (updated["P_RIGHT"].bbox[1] + updated["P_RIGHT"].bbox[3])
    assert abs(y_alpha - y_omega) < 1e-6
    assert abs(y_pleft - y_pright) < 1e-6


def test_joint_2d_milp_reduces_hpwl_while_preserving_affine_invariants() -> None:
    mod = _symmetric_full_diff_amp()
    # Place tail far off-center horizontally & vertically so 2D MILP can pull it closer
    placed = {
        "Q_2": render_device_symbol(mod.devices["Q_2"], 160.0, 220.0),
        "Q_7": render_device_symbol(mod.devices["Q_7"], 280.0, 220.0),
        "L_1": render_device_symbol(mod.devices["L_1"], 160.0, 100.0),
        "L_9": render_device_symbol(mod.devices["L_9"], 280.0, 100.0),
        "M_TAIL": render_device_symbol(mod.devices["M_TAIL"], 340.0, 380.0),
    }
    sym_pairs = (SymmetryPair("Q_2", "Q_7", "wl_mirror"),)
    res1 = solve_joint_2d_milp(
        mod,
        placed,
        {"VDD", "VSS"},
        symmetry_pairs=sym_pairs,
        max_step_x=4,
        max_step_y=4,
    )
    res2 = solve_joint_2d_milp(
        mod,
        placed,
        {"VDD", "VSS"},
        symmetry_pairs=sym_pairs,
        max_step_x=4,
        max_step_y=4,
    )

    assert res1.solver_used == "highspy_2d"
    assert res1.hpwl_after <= res1.hpwl_before
    assert res1.invariants.passed is True
    assert res1.hpwl_after == res2.hpwl_after
    assert res1.moved_devices == res2.moved_devices


def test_left_edge_track_allocation_packs_disjoint_intervals_and_respects_vcg() -> None:
    intervals = [
        ChannelInterval("NET_A", 0.0, 60.0),
        ChannelInterval("NET_B", 80.0, 160.0),
        ChannelInterval("NET_C", 20.0, 120.0),
        ChannelInterval("NET_D", 140.0, 220.0),
    ]
    res = allocate_left_edge_tracks(intervals, base_coord=100.0, track_pitch=20.0)
    assert res.total_tracks == 2
    assert res.naive_tracks == 4
    assert res.compression_ratio == 0.5

    # Verify zero overlap on any single track
    for track in res.tracks:
        track_ivs = sorted(
            (res.assignments[n].start, res.assignments[n].end) for n in track
        )
        for i in range(len(track_ivs) - 1):
            assert track_ivs[i][1] < track_ivs[i + 1][0]

    # Verify VCG precedence constraint: NET_C must be strictly above NET_A
    res_vcg = allocate_left_edge_tracks(
        intervals,
        base_coord=100.0,
        track_pitch=20.0,
        vcg_edges=[("NET_C", "NET_A")],
    )
    assert res_vcg.assignments["NET_C"].track_index < res_vcg.assignments["NET_A"].track_index


def test_pathfinder_negotiates_congestion_to_zero_overuse() -> None:
    # Two crossing nets in a narrow obstacle-bounded corridor
    net_pins = {
        "N1": [(0.0, 40.0), (160.0, 40.0)],
        "N2": [(0.0, 40.0 + 20.0), (160.0, 40.0 + 20.0)],
        "N3": [(40.0, 0.0), (120.0, 100.0)],
    }
    obstacles = [(60.0, 20.0, 100.0, 40.0)]
    res = route_nets_pathfinder(
        net_pins,
        obstacles,
        grid_unit=20,
        config=PathFinderConfig(max_iterations=10),
    )
    assert set(res.routes.keys()) == {"N1", "N2", "N3"}
    assert res.remaining_overuse == 0
    assert res.total_wirelength > 0.0
    for route in res.routes.values():
        assert len(route.segments) >= 1


def test_hanan_steiner_tree_reduces_wirelength_vs_mst() -> None:
    # 3-pin triangle: MST length = (100+40) + (60+60) = 260, Steiner at (100, 40) = 200
    pins = [(0.0, 40.0), (100.0, 0.0), (160.0, 60.0)]
    res = build_hanan_steiner_tree(pins)
    assert res.steiner_length < res.mst_length
    assert res.wirelength_saved > 0.0
    assert len(res.steiner_points) >= 1
    # Every segment must be strictly orthogonal
    for x1, y1, x2, y2 in res.segments:
        assert abs(x1 - x2) < 1e-6 or abs(y1 - y2) < 1e-6


def test_congestion_tension_loop_and_end_to_end_pipeline(five_t_ota_module: Module) -> None:
    compiler = FlowSchematicCompiler(FlowConfig(enable_joint_milp_2d=True))
    snap, compiled = compiler.compile_with_snapshot(five_t_ota_module)

    assert compiled.metrics.hard_gates_passed is True
    assert snap.stage == "P7"
    assert isinstance(snap.wl_mirror_orbits, tuple)
    assert isinstance(snap.spqr_components, tuple)

    # Run PathFinder tension loop directly on placed devices
    placed = dict(snap.placed_devs)
    all_rails = set(snap.power_rails | snap.ground_rails)
    loop_res = run_congestion_tension_loop(
        five_t_ota_module,
        placed,
        all_rails,
        symmetry_pairs=snap.symmetry_pairs,
        max_rounds=2,
    )
    assert loop_res.final_overuse <= loop_res.initial_overuse
    # Verify corridor tension helper handles synthetic heatmaps cleanly
    tensions = compute_corridor_tension({(6, 4): 2.5, (10, 4): 1.0}, placed)
    assert sum(tensions.values()) == 3.5


def test_vpsc_1d_separation_constraints_exact_and_minimum_displacement() -> None:
    from cktir_flow.layer_c import SeparationConstraint, solve_vpsc_1d

    # Three colliding points near x=100 requiring gap >= 40
    desired = [100.0, 105.0, 110.0]
    constraints = [
        SeparationConstraint(left=0, right=1, gap=40.0),
        SeparationConstraint(left=1, right=2, gap=40.0),
    ]
    sol = solve_vpsc_1d(desired, constraints)
    assert sol[1] - sol[0] >= 40.0 - 1e-6
    assert sol[2] - sol[1] >= 40.0 - 1e-6
    # Weighted mean of desired positions is 105.0 -> symmetric spread [65, 105, 145]
    assert abs(sol[1] - 105.0) < 1e-5
    assert abs(sol[0] - 65.0) < 1e-5
    assert abs(sol[2] - 145.0) < 1e-5


def test_legalize_2d_vpsc_eliminates_tight_clearance_without_overlaps() -> None:
    from cktir_flow.layer_a.primitives import count_overlaps, render_device_symbol
    from cktir_flow.layer_c import legalize_2d_vpsc

    mod = Module(
        name="vpsc_pair",
        kind="circuit",
        ports={"VDD": Port(name="VDD", direction="in"), "VSS": Port(name="VSS", direction="in")},
        devices={
            "R1": Device(ref="R1", kind="res", variant="ideal", pins={"p": "VDD", "n": "mid"}),
            "R2": Device(ref="R2", kind="res", variant="ideal", pins={"p": "mid", "n": "VSS"}),
            "R3": Device(ref="R3", kind="res", variant="ideal", pins={"p": "VDD", "n": "VSS"}),
        },
    )
    placed = {
        "R1": render_device_symbol(mod.devices["R1"], 100.0, 100.0),
        "R2": render_device_symbol(mod.devices["R2"], 100.0, 110.0),
        "R3": render_device_symbol(mod.devices["R3"], 120.0, 100.0),
    }
    legal = legalize_2d_vpsc(mod, placed, min_gap_x=60.0, min_gap_y=40.0, grid_unit=20)
    assert count_overlaps([s.bbox for s in legal.values()]) == 0
    # R2 must remain strictly below R1 with >= 40px clearance
    assert legal["R2"].bbox[1] - legal["R1"].bbox[3] >= 39.0


def test_sugiyama_sweep_reduces_crossings_while_preserving_dc_tiers_and_locks() -> None:
    from cktir_flow.layer_a.primitives import render_device_symbol
    from cktir_flow.layer_c import minimize_column_crossings_barycenter

    # Two columns of passives (same DC tier=1) whose wires cross:
    # Col 0: R1 (top, y=100) -> net_bot -> R4 (bottom, y=220)
    # Col 0: R2 (bot, y=220) -> net_top -> R3 (top, y=100)
    mod = Module(
        name="sugiyama_crossing",
        kind="circuit",
        ports={"IN": Port(name="IN", direction="in"), "OUT": Port(name="OUT", direction="out")},
        devices={
            "R1": Device(ref="R1", kind="res", variant="ideal", pins={"p": "IN", "n": "n_bot"}),
            "R2": Device(ref="R2", kind="res", variant="ideal", pins={"p": "IN", "n": "n_top"}),
            "R3": Device(ref="R3", kind="res", variant="ideal", pins={"p": "n_top", "n": "OUT"}),
            "R4": Device(ref="R4", kind="res", variant="ideal", pins={"p": "n_bot", "n": "OUT"}),
        },
    )
    placed = {
        "R1": render_device_symbol(mod.devices["R1"], 100.0, 100.0),
        "R2": render_device_symbol(mod.devices["R2"], 100.0, 220.0),
        "R3": render_device_symbol(mod.devices["R3"], 260.0, 100.0),
        "R4": render_device_symbol(mod.devices["R4"], 260.0, 220.0),
    }
    res = minimize_column_crossings_barycenter(mod, placed, {"VDD"}, {"VSS"})
    assert res.crossings_before == 1
    assert res.crossings_after == 0
    assert res.swaps_applied >= 1
    # Determinism check
    res2 = minimize_column_crossings_barycenter(mod, placed, {"VDD"}, {"VSS"})
    assert {k: v.bbox for k, v in res.placed_devs.items()} == {k: v.bbox for k, v in res2.placed_devs.items()}


def test_pipeline_default_enables_sugiyama_and_vpsc_deterministically(five_t_ota_module: Module) -> None:
    cfg = FlowConfig()
    assert cfg.enable_sugiyama_sweep is True
    assert cfg.enable_vpsc_repair is True
    compiler = FlowSchematicCompiler(cfg)
    _, page1 = compiler.compile_with_snapshot(five_t_ota_module)
    _, page2 = compiler.compile_with_snapshot(five_t_ota_module)
    assert page1.metrics.hard_gates_passed is True
    assert page1.svg == page2.svg


def test_trunk_bus_router_supports_both_horizontal_and_vertical_spines() -> None:
    from cktir_flow.layer_c import try_orthogonal_trunk_bus_route

    # 1. Horizontal bus: 4 pins spread along X near y=100..120
    h_pins = [(60.0, 100.0), (140.0, 120.0), (220.0, 100.0), (300.0, 120.0)]
    h_res = try_orthogonal_trunk_bus_route(h_pins, obstacles=[], prior_hv=([], []), other_pins=[])
    assert h_res is not None
    h_svg, h_len, h_bends, h_segs = h_res
    assert h_len > 0.0
    assert h_bends <= 4
    assert any("<circle" in line for line in h_svg)
    assert all(abs(x1 - x2) < 0.5 or abs(y1 - y2) < 0.5 for x1, y1, x2, y2 in h_segs)

    # 2. Vertical bus: 5 pins stacked along Y near x=100..120
    v_pins = [(100.0, 60.0), (120.0, 140.0), (100.0, 220.0), (120.0, 300.0), (100.0, 380.0)]
    v_res = try_orthogonal_trunk_bus_route(v_pins, obstacles=[], prior_hv=([], []), other_pins=[])
    assert v_res is not None
    v_svg, v_len, v_bends, v_segs = v_res
    assert v_len <= 400.0
    assert v_bends <= 5
    # Verify vertical spine exists (a segment spanning 60..380)
    assert any(abs(x1 - x2) < 0.5 and abs(y2 - y1) >= 300.0 for x1, y1, x2, y2 in v_segs)
    # Rejects foreign-wire T-touch cleanly
    v_blocked = try_orthogonal_trunk_bus_route(
        v_pins,
        obstacles=[],
        prior_hv=([(140.0, 80.0, 160.0)], []),
        other_pins=[],
        prior_segs=[(80.0, 140.0, 160.0, 140.0)],
    )
    assert v_blocked is None or all(
        not (abs(y1 - 140.0) < 0.5 and abs(y2 - 140.0) < 0.5) for _, y1, _, y2 in v_blocked[3]
    )
