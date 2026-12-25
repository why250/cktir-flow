"""Tests for Milestone M7 Track PR-M7-1 (geom_export dedup/is_instance & label breathing gap)."""
from __future__ import annotations

from cktir import parse_design_dict

from cktir_flow.layer_a.primitives import SymbolRender, symbol_center_xy
from cktir_flow.sketch import (
    BranchSpec,
    PlacedSketchElement,
    RailSpec,
    SketchGeometryLock,
    SketchSpec,
    compile_sketch,
    lock_to_geometry_plan,
    solve_cohort_labels,
)
from cktir_flow.sketch.labels import count_label_collisions


def test_lock_to_geometry_plan_dedups_rail_segments_and_classifies_instance_arrays() -> None:
    doc = {
        "$schema": "cktir/v0.2",
        "module": "RAIL_AND_ARRAY_TEST",
        "ports": {"in0": "in signal", "out0": "out signal", "VDD": "inout power", "VSS": "inout power"},
        "devices": {
            "M1": "nmos (out0 in0 VSS B=VSS) w=2u l=180n",
            "M2": "pmos (out0 in0 VDD B=VDD) w=4u l=180n",
        },
    }
    mod = parse_design_dict(doc).root
    spec = SketchSpec(
        module_name="RAIL_AND_ARRAY_TEST",
        branches=(BranchSpec("b0", ("M2", "M1"), axis_x=100, top_y=80, gap=20),),
        rails=(
            RailSpec("VDD", "power", y=40, x_span=(60, 140), marker_x=100, taps=(("M2", "S"),)),
            RailSpec("VSS", "ground", y=200, x_span=(60, 140), marker_x=100, taps=(("M1", "S"),)),
        ),
    )
    lock, viols = compile_sketch(mod, spec)
    assert viols == ()

    # Add a synthetic folded InstanceArray element whose ref is absent from scalar mod.instances
    folded_inst = PlacedSketchElement(
        ref="XSW[0:7]", kind="subckt", x=240, y=120, orient="R0",
        pins=(("A", (200, 120)), ("Y", (280, 120))), keepout=(200, 100, 280, 140),
        is_instance=True, module_name="TGATE",
    )
    lock_with_arr = SketchGeometryLock(
        module_name=lock.module_name, grid_step=lock.grid_step,
        elements=(*lock.elements, folded_inst),
        wires=lock.wires, stubs=lock.stubs, rails=lock.rails,
        markers=lock.markers, junctions=lock.junctions,
        implicit_ties=lock.implicit_ties, labels=lock.labels,
    )
    plan = lock_to_geometry_plan(mod, lock_with_arr)
    assert plan.geometry_plan_version == 2
    assert plan.placements["XSW[0:7]"].role == "instance"
    assert plan.placements["M1"].role == "general"

    # Rail bus segments must appear at most once per net (no duplicate (60,40,140,40) from lock.wires + lock.rails)
    for net in ("VDD", "VSS"):
        segs = plan.wires[net]
        canon = [((s[0], s[1], s[2], s[3]) if (s[0], s[1]) <= (s[2], s[3]) else (s[2], s[3], s[0], s[1])) for s in segs]
        assert len(canon) == len(set(canon)), f"Duplicate segments on {net}: {segs}"


def test_label_solver_enforces_breathing_gap_on_mirrored_diff_pair() -> None:
    from scripts.eval_sketch_live_benchmark import _build_ahuja_ota_24dev

    mod, spec = _build_ahuja_ota_24dev()
    lock, viols = compile_sketch(mod, spec)
    assert viols == ()
    labels = solve_cohort_labels(lock, port_nets=frozenset(mod.ports))
    ll_strict, lw_hits = count_label_collisions(lock, labels, port_nets=frozenset(mod.ports), min_gap=0)
    ll_gap, _ = count_label_collisions(lock, labels, port_nets=frozenset(mod.ports), min_gap=2)
    assert ll_strict == 0
    assert lw_hits == 0
    assert ll_gap == 0


def test_symbol_center_xy_matches_bbox_midpoint() -> None:
    sym = SymbolRender(svg="", pins={}, bbox=(10.0, 20.0, 50.0, 80.0))
    assert symbol_center_xy(sym) == (30.0, 50.0)
