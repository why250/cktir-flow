"""v0.20 regression tests: B1 general flow backbone, B2 V1/V2/V3 slot actions, and B3 multi-objective MILP."""
from __future__ import annotations

from cktir.model import Device, Module, Port

from cktir_flow import FlowConfig, FlowSchematicCompiler
from cktir_flow.layer_a.primitives import render_device_symbol
from cktir_flow.layer_b.snapshot import QuotientBox
from cktir_flow.layer_c import (
    DiscreteActionStats,
    apply_v1_floating_row_shifts,
    apply_v2_column_series_swaps,
    build_general_flow_columns,
    refine_slots_zero_regression,
    solve_vertical_jog_milp,
)
from cktir_flow.layer_c.dc_stratify import _compute_dc_potential_rows
from cktir_flow.layer_c.grid_placer import GridSlotPlacementSolver
from cktir_flow.layer_c.slot_actions import rerender_shifted_symbol


def _build_general_rc_and_stack_module(*, reversed_order: bool = False) -> Module:
    """Build a non-motif general circuit with a DC conduction stack and a series RC QuotientBox."""
    devs = [
        ("R_LOAD", Device(ref="R_LOAD", kind="res", variant="", pins={"P": "VDD", "N": "N_DRAIN"}, value="10k")),
        ("Q1", Device(ref="Q1", kind="npn", variant="", pins={"C": "N_DRAIN", "B": "IN", "E": "N_EMIT"}, value="2N2222")),
        ("R_DEG", Device(ref="R_DEG", kind="res", variant="", pins={"P": "N_EMIT", "N": "VSS"}, value="1k")),
        ("R_COMP", Device(ref="R_COMP", kind="res", variant="", pins={"P": "N_DRAIN", "N": "N_RC"}, value="2k")),
        ("C_COMP", Device(ref="C_COMP", kind="cap", variant="", pins={"P": "N_RC", "N": "OUT"}, value="10p")),
        ("R_OUT", Device(ref="R_OUT", kind="res", variant="", pins={"P": "OUT", "N": "VSS"}, value="100k")),
    ]
    if reversed_order:
        devs = list(reversed(devs))
    return Module(
        name="GEN_FLOW_TEST",
        ports={
            "VDD": Port(name="VDD", direction="inout"),
            "VSS": Port(name="VSS", direction="inout"),
            "IN": Port(name="IN", direction="in"),
            "OUT": Port(name="OUT", direction="out"),
        },
        devices=dict(devs),
        instances={},
    )


def test_b1_general_flow_columns_groups_qbox_and_coaxial_stack() -> None:
    mod = _build_general_rc_and_stack_module()
    power_rails = {"VDD"}
    ground_rails = {"VSS"}
    col_map = {"R_LOAD": 0, "Q1": 0, "R_DEG": 0, "R_COMP": 1, "C_COMP": 1, "R_OUT": 2}
    qbox = QuotientBox(
        box_id="qbox_rc_C_COMP_R_COMP",
        kind="rc_series",
        member_refs=("C_COMP", "R_COMP"),
        terminal_nets=("N_DRAIN", "OUT"),
    )
    dc_rows = _compute_dc_potential_rows(mod, [], power_rails, ground_rails)
    slots = build_general_flow_columns(
        mod,
        set(),
        col_map,
        [qbox],
        dc_rows,
        power_rails,
        ground_rails,
    )

    slot_ref_sets = [set(s.refs) for s in slots]
    assert {"R_COMP", "C_COMP"} in slot_ref_sets
    # Vertical coaxial stack should group at least 2 of (R_LOAD, Q1, R_DEG)
    assert any(len(s.refs) >= 2 and "Q1" in s.refs for s in slots)


def test_b1_general_flow_determinism_and_opt_out_toggle() -> None:
    mod_a = _build_general_rc_and_stack_module(reversed_order=False)
    mod_b = _build_general_rc_and_stack_module(reversed_order=True)

    res_a = FlowSchematicCompiler(config=FlowConfig(enable_general_flow_backbone=True)).compile(mod_a)
    res_b = FlowSchematicCompiler(config=FlowConfig(enable_general_flow_backbone=True)).compile(mod_b)
    assert res_a.svg == res_b.svg
    assert res_a.metrics.hard_gates_passed

    # Opt-out toggle and backward-compatible GridSlotPlacementSolver.solve() without col_map
    res_legacy = FlowSchematicCompiler(config=FlowConfig(enable_general_flow_backbone=False)).compile(mod_a)
    assert res_legacy.metrics.hard_gates_passed

    direct = GridSlotPlacementSolver().solve(mod_a, [], [], {"VDD"}, {"VSS"})
    assert len(direct.placed_devs) == len(mod_a.devices)


def test_b2_v1_floating_row_shift_and_lock_guard() -> None:
    mod = Module(
        name="V1_TEST",
        ports={},
        devices={
            "R_LEFT": Device(ref="R_LEFT", kind="res", variant="", pins={"P": "N1", "N": "VSS"}, value="1k"),
            "R_RIGHT": Device(ref="R_RIGHT", kind="res", variant="", pins={"P": "N2", "N": "VSS"}, value="1k"),
            "R_FLOAT": Device(ref="R_FLOAT", kind="res", variant="", pins={"P": "N1", "N": "N2"}, value="2k"),
        },
        instances={},
    )
    placed = {
        "R_LEFT": render_device_symbol(mod.devices["R_LEFT"], 160.0, 170.0),
        "R_RIGHT": render_device_symbol(mod.devices["R_RIGHT"], 460.0, 170.0),
        "R_FLOAT": render_device_symbol(mod.devices["R_FLOAT"], 310.0, 440.0, horizontal=True),
    }

    # Unlocked: R_FLOAT should shift upward toward y=170 row
    updated, shifts = apply_v1_floating_row_shifts(
        mod, placed, {}, {"VSS"}, locked_refs=frozenset(), grid_unit=20, row_step=135.0
    )
    assert shifts == 1
    assert updated["R_FLOAT"].bbox[1] < placed["R_FLOAT"].bbox[1]

    # Locked: R_FLOAT must remain untouched
    locked_out, locked_shifts = apply_v1_floating_row_shifts(
        mod, placed, {}, {"VSS"}, locked_refs=frozenset({"R_FLOAT"}), grid_unit=20, row_step=135.0
    )
    assert locked_shifts == 0
    assert locked_out["R_FLOAT"].bbox == placed["R_FLOAT"].bbox


def test_b2_v2_column_series_swap_untangles_crossings() -> None:
    mod = Module(
        name="V2_TEST",
        ports={},
        devices={
            "R_TOP_ANCHOR": Device(ref="R_TOP_ANCHOR", kind="res", variant="", pins={"P": "TOP_SIG", "N": "VSS"}, value="1k"),
            "R_BOT_ANCHOR": Device(ref="R_BOT_ANCHOR", kind="res", variant="", pins={"P": "BOT_SIG", "N": "VSS"}, value="1k"),
            "R_A": Device(ref="R_A", kind="res", variant="", pins={"P": "BOT_SIG", "N": "MID"}, value="2k"),
            "R_B": Device(ref="R_B", kind="res", variant="", pins={"P": "MID", "N": "TOP_SIG"}, value="2k"),
        },
        instances={},
    )
    # Place R_A (connected to BOT_SIG) at top and R_B (connected to TOP_SIG) at bottom -> crossed!
    placed = {
        "R_TOP_ANCHOR": render_device_symbol(mod.devices["R_TOP_ANCHOR"], 160.0, 170.0),
        "R_BOT_ANCHOR": render_device_symbol(mod.devices["R_BOT_ANCHOR"], 160.0, 440.0),
        "R_A": render_device_symbol(mod.devices["R_A"], 340.0, 170.0),
        "R_B": render_device_symbol(mod.devices["R_B"], 340.0, 440.0),
    }

    updated, swaps = apply_v2_column_series_swaps(
        mod, placed, {}, {"VSS"}, locked_refs=frozenset({"R_TOP_ANCHOR", "R_BOT_ANCHOR"})
    )
    assert swaps == 1
    # R_B should now sit above R_A
    assert updated["R_B"].bbox[1] < updated["R_A"].bbox[1]

    ref_res = refine_slots_zero_regression(
        mod, placed, {}, {"VSS"}, locked_refs=frozenset({"R_TOP_ANCHOR", "R_BOT_ANCHOR"})
    )
    assert isinstance(ref_res.action_stats, DiscreteActionStats)
    assert ref_res.final_hpwl <= ref_res.initial_hpwl


def test_b2_rerender_shifted_symbol_preserves_four_terminal_pins() -> None:
    dev = Device(ref="E1", kind="vcvs", variant="", pins={"P": "OUT", "N": "VSS", "CP": "INP", "CN": "INM"}, value="1e3")
    orig = render_device_symbol(dev, 200.0, 200.0)
    shifted = rerender_shifted_symbol(dev, orig, 200.0, 260.0)
    assert set(shifted.pins.keys()) == {"P", "N", "CP", "CN"}


def test_b3_milp_selective_mosfet_unlock_and_multi_grid_span() -> None:
    mod = Module(
        name="MILP_B3_TEST",
        ports={},
        devices={
            # Common-gate pair (must stay LOCKED)
            "M_BIAS1": Device(ref="M_BIAS1", kind="nmos", variant="", pins={"D": "NB1", "G": "VBIAS", "S": "VSS"}),
            "M_BIAS2": Device(ref="M_BIAS2", kind="nmos", variant="", pins={"D": "NB2", "G": "VBIAS", "S": "VSS"}),
            # Isolated switch MOSFET (unlocked when milp_unlock_isolated_mosfets=True)
            "M_ISO": Device(ref="M_ISO", kind="nmos", variant="", pins={"D": "SIG", "G": "CTRL", "S": "VSS"}),
            # Anchor resistor connected to SIG at y=240 (60px jog vs M_ISO at y=300)
            "R_ANCHOR": Device(ref="R_ANCHOR", kind="res", variant="", pins={"P": "SIG", "N": "VDD"}, value="10k"),
        },
        instances={},
    )
    placed = {
        "M_BIAS1": render_device_symbol(mod.devices["M_BIAS1"], 160.0, 300.0),
        "M_BIAS2": render_device_symbol(mod.devices["M_BIAS2"], 300.0, 300.0),
        "M_ISO": render_device_symbol(mod.devices["M_ISO"], 460.0, 300.0),
        "R_ANCHOR": render_device_symbol(mod.devices["R_ANCHOR"], 620.0, 240.0),
    }

    res_unlocked = solve_vertical_jog_milp(
        mod,
        placed,
        {"VDD", "VSS"},
        config=FlowConfig(milp_max_step_k=4, milp_unlock_isolated_mosfets=True),
        bias_locked_refs=frozenset({"R_ANCHOR"}),
    )
    assert res_unlocked.locked_mosfets == 2
    assert res_unlocked.unlocked_mosfets == 1
    assert res_unlocked.placed_devs["M_BIAS1"].bbox == placed["M_BIAS1"].bbox
    assert res_unlocked.placed_devs["M_BIAS2"].bbox == placed["M_BIAS2"].bbox
    assert res_unlocked.jogs_eliminated >= 1
    # M_ISO.D should now align with R_ANCHOR.P (60px jog eliminated by k=3 within [-4, 4])
    assert abs(res_unlocked.placed_devs["M_ISO"].pins["D"][1] - res_unlocked.placed_devs["R_ANCHOR"].pins["P"][1]) < 1.0

    # Opt-out: milp_unlock_isolated_mosfets=False locks all 3 MOSFETs
    res_locked = solve_vertical_jog_milp(
        mod,
        placed,
        {"VDD", "VSS"},
        config=FlowConfig(milp_max_step_k=4, milp_unlock_isolated_mosfets=False),
        bias_locked_refs=frozenset({"R_ANCHOR"}),
    )
    assert res_locked.locked_mosfets == 3
    assert res_locked.unlocked_mosfets == 0
    assert res_locked.placed_devs["M_ISO"].bbox == placed["M_ISO"].bbox


def test_milp_immune_to_prior_default_highs_scheduler() -> None:
    import highspy  # type: ignore[import-untyped]

    h0 = highspy.Highs()
    h0.setOptionValue("output_flag", False)
    h0.addVariable(0.0, 1.0, 1.0)
    h0.changeColIntegrality(0, highspy.HighsVarType.kInteger)
    h0.run()

    test_b3_milp_selective_mosfet_unlock_and_multi_grid_span()
