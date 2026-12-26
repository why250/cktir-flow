"""M13 cutover tests: zero-LLM 10*Z^2 auto_sketch fallback, honest LayoutMetrics, CLI & EDA bridges."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from cktir import load_design
from cktir.model import Module
from cktir.schematic import audit_svg_connectivity, compile_schematic

from cktir_flow.cli import main as cli_main
from cktir_flow.compiler import FlowSchematicCompiler
from cktir_flow.config import FlowConfig
from cktir_flow.sketch import (
    audit_sketch_lock,
    build_auto_sketch_spec,
    compile_auto_sketch,
)
from cktir_flow.sketch.guard import SKETCH_AUDITED_METRICS


def _has_tspan_svg_audit() -> bool:
    from cktir.schematic import _audit

    return hasattr(_audit, "_vis_label")


def test_auto_sketch_flat_ota_honest_metrics_and_determinism(five_t_ota_module: Module) -> None:
    lock1, comp1 = compile_auto_sketch(five_t_ota_module)
    lock2, comp2 = compile_auto_sketch(five_t_ota_module)
    assert comp1.svg == comp2.svg
    assert lock1.to_dict() == lock2.to_dict()
    assert audit_sketch_lock(five_t_ota_module, lock1, check_port_terminals=True) == ()
    assert comp1.solver_used == "sketch"
    assert comp1.metrics.device_count == len(five_t_ota_module.devices)
    assert comp1.metrics.instance_count == 0
    assert comp1.metrics.total_wire_length > 0.0
    assert comp1.metrics.hard_gates_passed is True
    assert set(SKETCH_AUDITED_METRICS) <= set(comp1.metrics.audited_metrics)
    if _has_tspan_svg_audit():
        assert audit_svg_connectivity(comp1, five_t_ota_module).passed


@pytest.mark.skipif(not _has_tspan_svg_audit(), reason="Default auto-sketch cutover requires host cktir with <tspan> SVG audit")
def test_default_compiler_cutover_and_p1p7_opt_in(five_t_ota_module: Module) -> None:
    # Default FlowSchematicCompiler() / host compile_schematic() uses 10*Z^2 sketch kernel
    comp_default = compile_schematic(five_t_ota_module, compiler="flow", solver="grid")
    assert comp_default.solver_used == "sketch"
    assert comp_default.metrics.hard_gates_passed is True
    assert "connectivity_opens" in comp_default.metrics.audited_metrics

    plan = FlowSchematicCompiler().compile_geometry(five_t_ota_module)
    assert plan.geometry_plan_version == 2
    assert plan.grid_step == 10.0
    assert set(plan.placements.keys()) == set(five_t_ota_module.devices.keys())

    # Transitional M13 opt-in: engine="p1p7" still uses legacy 20*Z^2 stack
    plan_legacy = FlowSchematicCompiler(FlowConfig(engine="p1p7")).compile_geometry(five_t_ota_module)
    assert plan_legacy.geometry_plan_version == 1
    assert plan_legacy.grid_step == 20.0


def test_auto_sketch_hierarchical_and_array_folded_benchmarks(cktir_benchmarks_dir: Path | None) -> None:
    if cktir_benchmarks_dir is None:
        pytest.skip("cktir benchmarks directory not available")
    for rel in (
        "analog_ip/02_two_stage_miller_ota.ckt.json",
        "sar_adc/cdac_array_8b.ckt.json",
        "sar_adc/sar_adc_top.ckt.json",
    ):
        path = cktir_benchmarks_dir / rel
        if not path.is_file():
            continue
        mod = load_design(path).root
        spec = build_auto_sketch_spec(mod)
        assert spec.module_name == mod.name
        comp = FlowSchematicCompiler(FlowConfig() if _has_tspan_svg_audit() else FlowConfig(engine="sketch")).compile(mod)
        assert comp.solver_used == "sketch"
        assert comp.metrics.hard_gates_passed is True, f"{rel}: {comp.metrics}"
        if _has_tspan_svg_audit():
            assert audit_svg_connectivity(comp, mod).passed, f"{rel}: SVG connectivity failed"
        plan = FlowSchematicCompiler(FlowConfig() if _has_tspan_svg_audit() else FlowConfig(engine="sketch")).compile_geometry(mod)
        assert plan.geometry_plan_version == 2 and plan.grid_step == 10.0


def test_cli_recursive_rnl_and_eda_source_cutover_on_10z2(cktir_benchmarks_dir: Path | None, tmp_path: Path, capsys) -> None:
    if cktir_benchmarks_dir is None:
        pytest.skip("cktir benchmarks directory not available")
    pytest.importorskip("cktir_eda")
    sar_path = cktir_benchmarks_dir / "sar_adc" / "sar_adc_top.ckt.json"
    if not sar_path.is_file():
        pytest.skip("sar_adc_top benchmark not found")

    html_out = tmp_path / "sar_top.html"
    rnl_out = tmp_path / "sar_top.rnl.sp"
    eda_out = tmp_path / "sar_top.eda.json"
    rc = cli_main(
        [
            "render",
            str(sar_path),
            "--html",
            str(html_out),
            "--recursive",
            "--rnl",
            str(rnl_out),
            "--eda-source",
            str(eda_out),
            "--strict",
            "--json",
        ]
    )
    assert rc == 0
    meta = json.loads(capsys.readouterr().out)
    assert meta["solver"] == "sketch"
    assert meta["hard_gates_passed"] is True
    assert html_out.is_file() and rnl_out.is_file() and eda_out.is_file()
    eda_payload = json.loads(eda_out.read_text(encoding="utf-8"))
    assert eda_payload.get("cells") or eda_payload.get("schema")
