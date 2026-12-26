"""F1 tests: compile_geometry completeness (flat, hierarchical, mixed), wires, and determinism."""
from __future__ import annotations

import math
from pathlib import Path

import pytest
from cktir import load_design, parse_design_dict

from cktir_flow.compiler import FlowSchematicCompiler, ModuleGeometryPlan, PlacedSymbolPlan
from cktir_flow.config import FlowConfig


def _assert_valid_plan(plan: ModuleGeometryPlan, expected_refs: set[str], expected_grid: float) -> None:
    assert isinstance(plan, ModuleGeometryPlan)
    assert plan.geometry_plan_version in {1, 2}
    assert plan.grid_step in {10.0, expected_grid}
    assert set(plan.placements.keys()) == expected_refs
    for ref, p in plan.placements.items():
        assert isinstance(p, PlacedSymbolPlan)
        assert p.ref == ref
        assert math.isfinite(p.x) and math.isfinite(p.y)
        assert p.orient in ("R0", "R90", "R180", "R270", "MX", "MY", "MXR90", "MYR90")
    assert len(plan.wires) > 0
    for segs in plan.wires.values():
        assert len(segs) > 0
        for x1, y1, x2, y2 in segs:
            assert all(math.isfinite(v) for v in (x1, y1, x2, y2))
            assert abs(x1 - x2) < 1e-6 or abs(y1 - y2) < 1e-6, f"Non-orthogonal segment: {(x1, y1, x2, y2)}"


def test_compile_geometry_flat_ota_and_determinism(cktir_benchmarks_dir: Path | None) -> None:
    if cktir_benchmarks_dir is None:
        pytest.skip("cktir benchmarks directory not available in environment")
    design = load_design(cktir_benchmarks_dir / "analog_ip" / "01_five_t_ota.ckt.json")
    assert design.ok
    compiler = FlowSchematicCompiler(FlowConfig(grid_unit=20))
    plan_a = compiler.compile_geometry(design.root)
    plan_b = compiler.compile_geometry(design.root)

    _assert_valid_plan(plan_a, set(design.root.devices.keys()), 20.0)
    assert len(plan_a.placements) == 5
    assert plan_a == plan_b


def test_compile_geometry_hierarchical_sar_top(cktir_benchmarks_dir: Path | None) -> None:
    if cktir_benchmarks_dir is None:
        pytest.skip("cktir benchmarks directory not available in environment")
    design = load_design(cktir_benchmarks_dir / "sar_adc" / "sar_adc_top.ckt.json")
    assert design.ok
    compiler = FlowSchematicCompiler()
    plan = compiler.compile_geometry(design.root)

    expected = set(design.root.devices.keys()) | set(design.root.instances.keys())
    _assert_valid_plan(plan, expected, float(compiler.config.grid_unit))
    assert len(plan.placements) == 7
    # Stubbed/labeled nets such as CLK_COMP must retain their stub segments
    assert "CLK_COMP" in plan.wires


def test_compile_geometry_mixed_devices_and_instances(tmp_path: Path) -> None:
    sub = tmp_path / "rc_sub.ckt.json"
    sub.write_text(
        '{"$schema":"cktir/v0.2","module":"RC_SUB","ports":{"IN":"in","OUT":"out","VSS":"inout"},'
        '"devices":{"R1":"res (IN OUT) 1k","C1":"cap (OUT VSS) 1p"}}\n',
        encoding="utf-8",
    )
    top = tmp_path / "mixed_top.ckt.json"
    top.write_text(
        '{"$schema":"cktir/v0.2","module":"MIXED_TOP","imports":{"RC_SUB":"./rc_sub.ckt.json"},'
        '"ports":{"VIN":"in","VOUT":"out","VSS":"inout"},'
        '"devices":{"R_IN":"res (VIN MID) 500","C_LOAD":"cap (VOUT VSS) 2p"},'
        '"instances":{"X1":"RC_SUB (IN=MID OUT=VOUT VSS=VSS)"}}\n',
        encoding="utf-8",
    )
    design = load_design(top)
    assert design.ok
    plan = FlowSchematicCompiler().compile_geometry(design.root)
    _assert_valid_plan(plan, {"R_IN", "C_LOAD", "X1"}, 20.0)
    assert plan.placements["X1"].orient == "R0"

    # Also verify custom grid_unit flows through instead of a hardcoded literal
    custom = FlowSchematicCompiler(FlowConfig(grid_unit=25, engine="p1p7")).compile_geometry(design.root)
    assert custom.grid_step == 25.0
    assert parse_design_dict({"$schema": "cktir/v0.2", "module": "TINY", "ports": {"A": "in", "B": "out"}, "devices": {"R1": "res (A B) 1k"}}).ok
