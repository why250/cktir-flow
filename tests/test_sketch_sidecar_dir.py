"""Tests for FlowConfig.sketch_dir and discover_sketch_sidecar fallback (M12 Track A)."""
from __future__ import annotations

import json
from pathlib import Path

from cktir.model import Device, Module, Port

from cktir_flow import FlowConfig, FlowSchematicCompiler
from cktir_flow.sketch import compile_sketch, discover_sketch_sidecar, sketch_spec_from_dict


def _simple_inv_module(name: str = "inv_unit") -> Module:
    return Module(
        name=name,
        ports={k: Port(name=k, direction="inout") for k in ("IN", "OUT", "VDD", "VSS")},
        devices={
            "MP1": Device(ref="MP1", kind="pmos", variant="svt", pins={"G": "IN", "D": "OUT", "S": "VDD", "B": "VDD"}),
            "MN1": Device(ref="MN1", kind="nmos", variant="svt", pins={"G": "IN", "D": "OUT", "S": "VSS", "B": "VSS"}),
        },
    )


def _simple_inv_spec(name: str = "inv_unit"):
    return sketch_spec_from_dict(
        {
            "module_name": name,
            "rails": [
                {"net": "VDD", "y": 0, "x_span": [40, 160], "marker_x": 100, "role": "power"},
                {"net": "VSS", "y": 200, "x_span": [40, 160], "marker_x": 100, "role": "ground"},
            ],
            "branches": [{"id": "inv", "items": ["MP1", "MN1"], "axis_x": 100, "top_y": 60, "gap": 20}],
            "routes": [
                {"net": "IN", "kind": "direct", "a": ["MP1", "G"], "b": ["MN1", "G"]},
                {"net": "OUT", "kind": "direct", "a": ["MP1", "D"], "b": ["MN1", "D"]},
            ],
        }
    )


def test_discover_sketch_sidecar_dir_fallback_and_precedence(tmp_path: Path) -> None:
    sdir = tmp_path / "locks"
    sdir.mkdir()
    geom_p = sdir / "inv_unit.geom.json"
    sketch_p = sdir / "inv_unit.sketch.json"
    sketch_p.write_text("{}", encoding="utf-8")

    # Finds .sketch.json when source_path is None
    assert discover_sketch_sidecar(None, module_name="inv_unit", sketch_dir=sdir) == ("sketch", sketch_p)

    # Prefers .geom.json over .sketch.json inside sketch_dir
    geom_p.write_text("{}", encoding="utf-8")
    assert discover_sketch_sidecar(None, module_name="inv_unit", sketch_dir=sdir) == ("geom", geom_p)

    # Sibling sidecar next to source_path takes precedence over sketch_dir
    src = tmp_path / "local_inv.ckt.json"
    src.write_text("{}", encoding="utf-8")
    sib = tmp_path / "local_inv.geom.json"
    sib.write_text("{}", encoding="utf-8")
    assert discover_sketch_sidecar(src, module_name="inv_unit", sketch_dir=sdir) == ("geom", sib)

    # Returns None when neither sibling nor sketch_dir has a match
    assert discover_sketch_sidecar(None, module_name="missing_mod", sketch_dir=sdir) is None


def test_compiler_auto_and_geometry_use_sketch_dir_for_in_memory_module(tmp_path: Path) -> None:
    mod = _simple_inv_module("inv_mem")
    assert getattr(mod, "source_path", None) is None

    lock, viols = compile_sketch(mod, _simple_inv_spec("inv_mem"))
    assert viols == ()

    sdir = tmp_path / "serdes_locks"
    sdir.mkdir()
    (sdir / "inv_mem.geom.json").write_text(json.dumps(lock.to_dict(), indent=2), encoding="utf-8")

    compiler = FlowSchematicCompiler(FlowConfig(engine="auto", sketch_dir=sdir))
    compiled = compiler.compile(mod)
    assert 'data-ref="MP1"' in compiled.svg
    assert 'data-ref="MN1"' in compiled.svg

    plan = compiler.compile_geometry(mod)
    assert plan.grid_step == 10.0
    assert set(plan.placements) == {"MP1", "MN1"}


def test_explicit_sketch_engine_falls_back_to_auto_sketch_when_missing_in_sketch_dir(tmp_path: Path) -> None:
    mod = _simple_inv_module("inv_missing")
    compiler = FlowSchematicCompiler(FlowConfig(engine="sketch", sketch_dir=tmp_path))
    compiled = compiler.compile(mod)
    assert compiled.solver_used == "sketch"
    assert compiled.metrics.hard_gates_passed is True
    assert "connectivity_opens" in compiled.metrics.audited_metrics
