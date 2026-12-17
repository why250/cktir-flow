"""Tests for v0.27.0 – v0.27.1 Level 2 Progressive Override (G1 Legalizer, G2 Corridors, G3 Port Sides)."""
from __future__ import annotations

import dataclasses

import pytest
from cktir.model import Module

from cktir_flow.compiler import FlowSchematicCompiler
from cktir_flow.layer_a.primitives import count_overlaps, render_device_symbol
from cktir_flow.layer_b.legalizer import legalize_override_placements
from cktir_flow.layer_b.p4_semantic import place_from_semantic_plan
from cktir_flow.layer_b.semantic_plan import (
    SEMANTIC_PLAN_V2_SCHEMA,
    SEMANTIC_PLAN_V3_SCHEMA,
    SemanticPlanError,
    parse_semantic_plan,
)
from cktir_flow.layer_c.corridor_guide import (
    build_diff_pair_mirror_bonus,
    build_waypoint_bonus_map,
    order_nets_with_diff_pairs,
)
from cktir_flow.layer_d import audit_page


def _base_ota_plan(*, schema: str = SEMANTIC_PLAN_V2_SCHEMA) -> dict:
    return {
        "schema": schema,
        "circuit_role": "five_t_ota",
        "symmetry_pairs": [["M1", "M2"], ["M3", "M4"]],
        "placements": [
            {"ref": "M3", "col": 0, "tier": 0, "flip_x": False},
            {"ref": "M4", "col": 1, "tier": 0, "flip_x": True},
            {"ref": "M1", "col": 0, "tier": 1, "flip_x": False},
            {"ref": "M2", "col": 1, "tier": 1, "flip_x": True},
            {"ref": "M5", "col": 0.5, "tier": 2, "flip_x": False},
        ],
    }


# ---------------------------------------------------------------------------
# G1: Level 2 Placement Legalizer & grid_dx / grid_dy / grid_xy Schema
# ---------------------------------------------------------------------------


def test_g1_schema_accepts_v2_v3_grid_overrides_and_rejects_conflicts(five_t_ota_module: Module) -> None:
    plan_v3 = _base_ota_plan(schema=SEMANTIC_PLAN_V3_SCHEMA)
    plan_v3["placements"][0]["grid_dx"] = 1
    plan_v3["placements"][0]["grid_dy"] = -1
    plan_v3["placements"][4] = {"ref": "M5", "grid_xy": [4, 14], "flip_x": False}
    parsed = parse_semantic_plan(plan_v3, five_t_ota_module.devices.keys(), module=five_t_ota_module)
    by_ref = {s.ref: s for s in parsed.placements}
    assert by_ref["M3"].grid_dx == 1 and by_ref["M3"].grid_dy == -1
    assert by_ref["M5"].grid_xy == (4, 14)

    # Conflicting grid_xy + grid_dx must fail deterministically
    bad = _base_ota_plan(schema=SEMANTIC_PLAN_V2_SCHEMA)
    bad["placements"][0]["grid_xy"] = [2, 2]
    bad["placements"][0]["grid_dx"] = 1
    with pytest.raises(SemanticPlanError) as exc_info:
        parse_semantic_plan(bad, five_t_ota_module.devices.keys(), module=five_t_ota_module)
    assert exc_info.value.reason == "conflicting_override"

    # v1 plans still reject Level 2 override keys
    bad_v1 = _base_ota_plan(schema="semantic-layout-plan-v1")
    bad_v1["placements"][0]["grid_dx"] = 1
    with pytest.raises(SemanticPlanError) as exc_v1:
        parse_semantic_plan(bad_v1, five_t_ota_module.devices.keys(), module=five_t_ota_module)
    assert exc_v1.value.reason == "unknown_field"


def test_g1_legalizer_resolves_overlapping_grid_xy_with_minimal_l1_and_zero_overlaps(
    five_t_ota_module: Module,
) -> None:
    # Deliberately place M1 and M2 at the exact same coordinates
    placed = {
        "M1": render_device_symbol(five_t_ota_module.devices["M1"], 240.0, 240.0),
        "M2": render_device_symbol(five_t_ota_module.devices["M2"], 240.0, 240.0),
        "M5": render_device_symbol(five_t_ota_module.devices["M5"], 240.0, 400.0),
    }
    assert count_overlaps([s.bbox for s in placed.values()]) > 0

    legal, l1_steps = legalize_override_placements(placed, module=five_t_ota_module, grid_unit=20, min_clearance=20)
    assert count_overlaps([s.bbox for s in legal.values()]) == 0
    assert l1_steps > 0
    # M5 was already clear and should not have moved at all
    assert legal["M5"].bbox == placed["M5"].bbox

    # Calling legalizer again on already-legal placement moves 0 steps
    legal2, l1_steps2 = legalize_override_placements(legal, module=five_t_ota_module, grid_unit=20, min_clearance=20)
    assert l1_steps2 == 0
    assert legal2["M1"].bbox == legal["M1"].bbox


def test_g1_end_to_end_overlapping_grid_xy_compiles_svs_clean(five_t_ota_module: Module) -> None:
    raw = _base_ota_plan(schema=SEMANTIC_PLAN_V3_SCHEMA)
    # Deliberately force M1 and M2 onto the same grid_xy; legalizer must separate them cleanly
    raw["placements"] = [
        {"ref": "M3", "grid_xy": [0, 0], "flip_x": False},
        {"ref": "M4", "grid_xy": [10, 0], "flip_x": True},
        {"ref": "M1", "grid_xy": [0, 8], "flip_x": False},
        {"ref": "M2", "grid_xy": [0, 8], "flip_x": True},
        {"ref": "M5", "grid_xy": [5, 16], "flip_x": False},
    ]
    parsed = parse_semantic_plan(raw, five_t_ota_module.devices.keys(), module=five_t_ota_module)
    p4_res = place_from_semantic_plan(five_t_ota_module, parsed)
    assert p4_res.overlaps == 0
    assert p4_res.legalizer_l1_steps > 0

    page = FlowSchematicCompiler().compile(five_t_ota_module, semantic_plan=raw)
    audit = audit_page(page, five_t_ota_module)
    assert page.metrics.device_overlaps == 0
    assert page.metrics.hard_gates_passed
    assert all(v == 0 for v in audit.values())


# ---------------------------------------------------------------------------
# G2: Level 2 Soft Routing Corridors (net_hints.waypoints & diff_pairs)
# ---------------------------------------------------------------------------


def test_g2_waypoint_bonus_and_diff_pair_ordering() -> None:
    bonus = build_waypoint_bonus_map([(2, 4), (6, 4)], grid_unit=20)
    assert bonus
    assert all(0.0 < v <= 0.45 for v in bonus.values())

    ordered = order_nets_with_diff_pairs(["TAIL", "VINP", "N1", "VINN", "VOUT"], [("VINP", "VINN")])
    assert ordered.index("VINN") == ordered.index("VINP") + 1

    mirror = build_diff_pair_mirror_bonus(
        [(180.0, 200.0, 260.0, 200.0)],
        [(200.0, 200.0)],
        [(400.0, 200.0)],
        grid_unit=20,
    )
    assert mirror
    assert all(0.0 < v <= 0.45 for v in mirror.values())


def test_g2_soft_waypoints_and_diff_pairs_preserve_svs_even_inside_obstacle(
    five_t_ota_module: Module,
) -> None:
    raw = _base_ota_plan(schema=SEMANTIC_PLAN_V2_SCHEMA)
    raw["net_hints"] = {
        "diff_pairs": [["VINP", "VINN"]],
        "waypoints": [
            {"net": "N1", "points": [[2, 4], [4, 4]]},
            # Intentionally place a waypoint directly on top of M1's body to verify soft fallback
            {"net": "TAIL", "points": [[0, 7]]},
        ],
    }
    page = FlowSchematicCompiler().compile(five_t_ota_module, semantic_plan=raw, strict_semantic_plan=True)
    audit = audit_page(page, five_t_ota_module)
    assert page.metrics.hard_gates_passed
    assert page.metrics.wire_device_crossings == 0
    assert all(v == 0 for v in audit.values())


# ---------------------------------------------------------------------------
# G3: Explicit port_sides / port_anchors & ModuleGeometryPlan Roundtrip
# ---------------------------------------------------------------------------


def test_g3_explicit_port_sides_and_port_anchors_honor_and_geometry_roundtrip(
    five_t_ota_module: Module,
) -> None:
    raw = _base_ota_plan(schema=SEMANTIC_PLAN_V2_SCHEMA)
    raw["port_sides"] = {
        "left": ["VINP", "VINN"],
        "right": ["VOUT"],
        "bottom": ["VBIAS"],
    }
    compiler = FlowSchematicCompiler()
    page = compiler.compile(five_t_ota_module, semantic_plan=raw)
    audit = audit_page(page, five_t_ota_module)
    assert page.metrics.hard_gates_passed
    assert all(v == 0 for v in audit.values())
    # All declared signal ports appear in SVG
    for pname in ("VINP", "VINN", "VOUT", "VBIAS"):
        assert f">{pname}</text>" in page.svg

    # Verify compile_geometry roundtrip with port_anchors override
    raw_anchored = _base_ota_plan(schema=SEMANTIC_PLAN_V2_SCHEMA)
    raw_anchored["port_sides"] = {"left": ["VINP", "VINN", "VBIAS"], "right": ["VOUT"]}
    raw_anchored["port_anchors"] = {"VOUT": [22, 6]}
    mod_with_hint = dataclasses.replace(
        five_t_ota_module, hints={**five_t_ota_module.hints, "semantic_plan": raw_anchored}
    )
    geom = compiler.compile_geometry(mod_with_hint)
    assert len(geom.placements) == len(five_t_ota_module.devices)
    assert len(geom.wires) > 0
