"""Regression tests for horizontal-band group offsets and outward-only passive corridor rays."""
from __future__ import annotations

from cktir.model import Device, Module, Port

from cktir_flow import FlowConfig, FlowSchematicCompiler, parse_semantic_plan
from cktir_flow.layer_b.p4_semantic import place_from_semantic_plan


def _build_tcoil_module() -> Module:
    ports = {
        "pad": Port(name="pad", direction="inout"),
        "core": Port(name="core", direction="inout"),
        "tap": Port(name="tap", direction="inout"),
        "sub": Port(name="sub", direction="ground"),
    }
    devs = {
        "Ra": Device(ref="Ra", kind="res", variant="ideal", pins={"P": "pad", "N": "n_la"}, params={"r": "1.906"}),
        "La": Device(ref="La", kind="ind", variant="ideal", pins={"P": "n_la", "N": "tap"}, params={"l": "233.4p"}),
        "Rb": Device(ref="Rb", kind="res", variant="ideal", pins={"P": "tap", "N": "n_lb"}, params={"r": "2.245"}),
        "Lb": Device(ref="Lb", kind="ind", variant="ideal", pins={"P": "n_lb", "N": "core"}, params={"l": "250p"}),
        "Cab_par": Device(ref="Cab_par", kind="cap", variant="ideal", pins={"P": "pad", "N": "core"}, params={"c": "9f"}),
        "Cb_ext": Device(ref="Cb_ext", kind="cap", variant="ideal", pins={"P": "pad", "N": "core"}, params={"c": "40f"}),
        "Csub_p": Device(ref="Csub_p", kind="cap", variant="ideal", pins={"P": "pad", "N": "n_sp"}, params={"c": "6.08f"}),
        "Rsub_p": Device(ref="Rsub_p", kind="res", variant="ideal", pins={"P": "n_sp", "N": "sub"}, params={"r": "120"}),
        "Csub_t": Device(ref="Csub_t", kind="cap", variant="ideal", pins={"P": "tap", "N": "n_st"}, params={"c": "3.04f"}),
        "Rsub_t": Device(ref="Rsub_t", kind="res", variant="ideal", pins={"P": "n_st", "N": "sub"}, params={"r": "120"}),
        "Csub_c": Device(ref="Csub_c", kind="cap", variant="ideal", pins={"P": "core", "N": "n_sc"}, params={"c": "6.08f"}),
        "Rsub_c": Device(ref="Rsub_c", kind="res", variant="ideal", pins={"P": "n_sc", "N": "sub"}, params={"r": "120"}),
    }
    return Module(name="hs_tcoil_test", ports=ports, devices=devs, instances={})


def test_vertically_stacked_groups_do_not_shear_horizontally() -> None:
    mod = _build_tcoil_module()
    raw_plan = {
        "schema": "semantic-layout-plan-v2",
        "circuit_role": "Bridged T-Coil",
        "port_sides": {"left": ["pad"], "right": ["core"], "top": ["tap"], "bottom": ["sub"]},
        "groups": [
            {"id": "bridge_caps", "refs": ["Cab_par", "Cb_ext"], "order": 0},
            {"id": "series_coils", "refs": ["Ra", "La", "Rb", "Lb"], "order": 1},
            {"id": "substrate_rc", "refs": ["Csub_p", "Rsub_p", "Csub_t", "Rsub_t", "Csub_c", "Rsub_c"], "order": 2},
        ],
        "placements": [
            {"ref": "Cab_par", "col": 1.0, "tier": -0.6, "horizontal": True},
            {"ref": "Cb_ext", "col": 1.0, "tier": 0.0, "horizontal": True},
            {"ref": "Ra", "col": 0.0, "tier": 1.0, "horizontal": True},
            {"ref": "La", "col": 1.0, "tier": 1.0, "horizontal": True},
            {"ref": "Rb", "col": 2.0, "tier": 1.0, "horizontal": True},
            {"ref": "Lb", "col": 3.0, "tier": 1.0, "horizontal": True},
            {"ref": "Csub_p", "col": -0.5, "tier": 2.0},
            {"ref": "Rsub_p", "col": -0.5, "tier": 3.0},
            {"ref": "Csub_t", "col": 1.5, "tier": 2.0},
            {"ref": "Rsub_t", "col": 1.5, "tier": 3.0},
            {"ref": "Csub_c", "col": 3.5, "tier": 2.0},
            {"ref": "Rsub_c", "col": 3.5, "tier": 3.0},
        ],
    }
    plan = parse_semantic_plan(raw_plan, mod.devices.keys(), module=mod)
    placed = place_from_semantic_plan(mod, plan, FlowConfig(), ground_rails={"sub"})

    la_cx = 0.5 * (placed.placed_devs["La"].bbox[0] + placed.placed_devs["La"].bbox[2])
    rb_cx = 0.5 * (placed.placed_devs["Rb"].bbox[0] + placed.placed_devs["Rb"].bbox[2])
    csub_t_x = placed.placed_devs["Csub_t"].pins["P"][0]
    cab_cx = 0.5 * (placed.placed_devs["Cab_par"].bbox[0] + placed.placed_devs["Cab_par"].bbox[2])

    assert abs(cab_cx - la_cx) < 1.0
    assert abs(csub_t_x - 0.5 * (la_cx + rb_cx)) < 1.0


def test_mixed_horizontal_and_vertical_groups_preserve_stage_gap_without_vertical_shear() -> None:
    ports = {
        "in": Port(name="in", direction="in"),
        "out": Port(name="out", direction="out"),
        "gnd": Port(name="gnd", direction="ground"),
    }
    devs = {
        "R1": Device(ref="R1", kind="res", variant="ideal", pins={"P": "in", "N": "n1"}, params={"r": "1k"}),
        "C1": Device(ref="C1", kind="cap", variant="ideal", pins={"P": "in", "N": "gnd"}, params={"c": "1p"}),
        "R2": Device(ref="R2", kind="res", variant="ideal", pins={"P": "n1", "N": "out"}, params={"r": "1k"}),
        "C2": Device(ref="C2", kind="cap", variant="ideal", pins={"P": "out", "N": "gnd"}, params={"c": "1p"}),
    }
    mod = Module(name="two_stage_rc", ports=ports, devices=devs, instances={})
    raw_plan = {
        "schema": "semantic-layout-plan-v2",
        "circuit_role": "Two-Stage RC",
        "groups": [
            {"id": "s1_top", "refs": ["R1"], "order": 0},
            {"id": "s1_bot", "refs": ["C1"], "order": 1},
            {"id": "s2_top", "refs": ["R2"], "order": 2},
            {"id": "s2_bot", "refs": ["C2"], "order": 3},
        ],
        "placements": [
            {"ref": "R1", "col": 0.0, "tier": 0.0, "horizontal": True},
            {"ref": "C1", "col": 0.0, "tier": 1.0},
            {"ref": "R2", "col": 1.0, "tier": 0.0, "horizontal": True},
            {"ref": "C2", "col": 1.0, "tier": 1.0},
        ],
    }
    plan = parse_semantic_plan(raw_plan, mod.devices.keys(), module=mod)
    placed = place_from_semantic_plan(mod, plan, FlowConfig(), ground_rails={"gnd"})

    r1_cx = 0.5 * (placed.placed_devs["R1"].bbox[0] + placed.placed_devs["R1"].bbox[2])
    c1_x = placed.placed_devs["C1"].pins["P"][0]
    r2_cx = 0.5 * (placed.placed_devs["R2"].bbox[0] + placed.placed_devs["R2"].bbox[2])
    c2_x = placed.placed_devs["C2"].pins["P"][0]

    # Shunt caps align directly to their connected series resistor pins (not sheared by +0.6 col)
    assert abs(placed.placed_devs["R1"].pins["P"][0] - c1_x) < 1.0
    assert abs(placed.placed_devs["R2"].pins["N"][0] - c2_x) < 1.0
    # Disjoint horizontal bands (col 0 vs col 1) still get the +0.6 inter-stage separation
    assert (r2_cx - r1_cx) > placed.col_pitch * 1.4


def test_series_horizontal_passives_stay_coaxial_with_bridged_caps_above() -> None:
    mod = _build_tcoil_module()
    raw_plan = {
        "schema": "semantic-layout-plan-v2",
        "circuit_role": "Bridged T-Coil",
        "port_sides": {"left": ["pad"], "right": ["core"], "top": ["tap"], "bottom": ["sub"]},
        "groups": [
            {"id": "bridge_caps", "refs": ["Cab_par", "Cb_ext"], "order": 0},
            {"id": "series_coils", "refs": ["Ra", "La", "Rb", "Lb"], "order": 1},
            {"id": "substrate_rc", "refs": ["Csub_p", "Rsub_p", "Csub_t", "Rsub_t", "Csub_c", "Rsub_c"], "order": 2},
        ],
        "placements": [
            {"ref": "Cab_par", "col": 1.0, "tier": -0.6, "horizontal": True},
            {"ref": "Cb_ext", "col": 1.0, "tier": 0.0, "horizontal": True},
            {"ref": "Ra", "col": 0.0, "tier": 1.0, "horizontal": True},
            {"ref": "La", "col": 1.0, "tier": 1.0, "horizontal": True},
            {"ref": "Rb", "col": 2.0, "tier": 1.0, "horizontal": True},
            {"ref": "Lb", "col": 3.0, "tier": 1.0, "horizontal": True},
            {"ref": "Csub_p", "col": -0.5, "tier": 2.0},
            {"ref": "Rsub_p", "col": -0.5, "tier": 3.0},
            {"ref": "Csub_t", "col": 1.5, "tier": 2.0},
            {"ref": "Rsub_t", "col": 1.5, "tier": 3.0},
            {"ref": "Csub_c", "col": 3.5, "tier": 2.0},
            {"ref": "Rsub_c", "col": 3.5, "tier": 3.0},
        ],
    }
    snap, _ = FlowSchematicCompiler(FlowConfig()).compile_with_snapshot(mod, semantic_plan=raw_plan)
    pmap = dict(snap.placed_devs)
    ys = [pmap[ref].pins["P"][1] for ref in ("Ra", "La", "Rb", "Lb")]
    assert max(ys) - min(ys) < 1.0
    assert snap.score_report.hard_gates.wire_device_crossings == 0
    assert snap.score_report.hard_gates.device_overlaps == 0
