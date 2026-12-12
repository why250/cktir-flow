"""Tests for PR-F2 FlowCanvasJsonBackend (flow-canvas) Portable Canvas JSON exporter."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from cktir import load_design

from cktir_flow import (
    DEFAULT_SYMBOL_MAP,
    FlowCanvasJsonBackend,
    FlowSchematicCompiler,
    export_snapshot_canvas_json,
)


@pytest.mark.parametrize(
    "rel_path",
    [
        "analog_ip/01_five_t_ota.ckt.json",
        "analog_ip/04_folded_cascode_ota.ckt.json",
        "analog_ip/08_bandgap_ref.ckt.json",
        "sar_adc/strongarm_comp.ckt.json",
        "sar_adc/cdac_array_8b.ckt.json",
        "sar_adc/sar_adc_top.ckt.json",
    ],
)
def test_flow_canvas_json_completeness_and_determinism(
    cktir_benchmarks_dir: Path,
    rel_path: str,
    tmp_path: Path,
) -> None:
    design = load_design(cktir_benchmarks_dir / rel_path)
    assert design.ok, design.diagnostics

    backend = FlowCanvasJsonBackend(solver="fast")
    text_a = backend.emit_netlist(design)
    text_b = backend.emit_netlist(design)
    assert text_a == text_b, f"Non-deterministic JSON output for {rel_path}"

    written = backend.materialize(design, tmp_path / "canvas_out")
    assert len(written) == 1
    out_path = written[0]
    assert out_path.name == f"{design.root.name}.canvas.json"
    assert out_path.read_text(encoding="utf-8") == text_a

    bundle = json.loads(text_a)
    assert bundle["format"] == "cktir-flow.portable-canvas-bundle"
    assert bundle["version"] == "1.0"
    assert bundle["root"] == design.root.name
    assert set(bundle["cells"]) == set(design.modules)

    root_cell = bundle["cells"][design.root.name]
    assert root_cell["format"] == "cktir-flow.portable-canvas"
    assert root_cell["module"] == design.root.name
    assert root_cell["coordinate_system"]["y_axis"] == "down"
    assert len(root_cell["wires"]) > 0

    # Zero dropped devices, instances, or pins
    comp_by_ref = {c["ref"]: c for c in root_cell["components"]}
    expected_refs = set(design.root.devices) | set(design.root.instances)
    assert set(comp_by_ref) == expected_refs

    for ref, dev in design.root.devices.items():
        comp = comp_by_ref[ref]
        assert comp["category"] == "device"
        assert comp["kind"] == dev.kind
        assert comp["symbol_id"] == DEFAULT_SYMBOL_MAP.get(dev.kind, f"custom.{dev.kind}")
        assert set(comp["pins"]) == set(dev.pins)
        for pin_name, net_name in dev.pins.items():
            assert comp["pins"][pin_name]["net"] == net_name

    for iname, inst in design.root.instances.items():
        comp = comp_by_ref[iname]
        assert comp["category"] == "instance"
        assert comp["module"] == inst.module_name
        assert set(comp["pins"]) == set(inst.pin_bindings)
        for pin_name, net_name in inst.pin_bindings.items():
            assert comp["pins"][pin_name]["net"] == net_name

    # Ports and nets consistency
    assert {p["name"] for p in root_cell["ports"]} == set(design.root.ports)
    expected_nets = {
        net
        for dev in design.root.devices.values()
        for net in dev.pins.values()
    } | {
        net
        for inst in design.root.instances.values()
        for net in inst.pin_bindings.values()
    }
    assert {n["name"] for n in root_cell["nets"]} == expected_nets


def test_export_snapshot_canvas_json_custom_symbol_map_and_invert_y(cktir_benchmarks_dir: Path) -> None:
    design = load_design(cktir_benchmarks_dir / "analog_ip/01_five_t_ota.ckt.json")
    assert design.ok

    compiler = FlowSchematicCompiler()
    snapshot, _compiled = compiler.compile_with_snapshot(design.root, solver="fast")

    custom_map = {"nmos": "analog_canvas.nmos_razavi", "pmos": "analog_canvas.pmos_razavi"}
    doc_down = export_snapshot_canvas_json(design.root, snapshot, symbol_map=custom_map, invert_y=False)
    doc_up = export_snapshot_canvas_json(design.root, snapshot, symbol_map=custom_map, invert_y=True)

    assert doc_down["coordinate_system"]["y_axis"] == "down"
    assert doc_up["coordinate_system"]["y_axis"] == "up"

    nmos_comps = [c for c in doc_down["components"] if c["kind"] == "nmos"]
    pmos_comps = [c for c in doc_down["components"] if c["kind"] == "pmos"]
    assert nmos_comps and all(c["symbol_id"] == "analog_canvas.nmos_razavi" for c in nmos_comps)
    assert pmos_comps and all(c["symbol_id"] == "analog_canvas.pmos_razavi" for c in pmos_comps)

    pos_down = {c["ref"]: c["position"] for c in doc_down["components"]}
    pos_up = {c["ref"]: c["position"] for c in doc_up["components"]}
    assert pos_down != pos_up


def test_q4_flow_canvas_json_bindings_and_determinism_across_all_23_benchmarks(
    cktir_benchmarks_dir: Path | None,
) -> None:
    """Q4: verify Canvas JSON determinism and exact component pin bindings across all 23 benchmarks."""
    if cktir_benchmarks_dir is None:
        pytest.skip("cktir benchmarks directory not available in environment")

    files = sorted(
        [
            *(cktir_benchmarks_dir / "analog_ip").glob("*.ckt.json"),
            *(cktir_benchmarks_dir / "sar_adc").glob("*.ckt.json"),
        ]
    )
    assert len(files) == 23

    backend = FlowCanvasJsonBackend(solver="fast")
    for path in files:
        rel = path.relative_to(cktir_benchmarks_dir).as_posix()
        design = load_design(path)
        assert design.ok, f"{rel}: {design.diagnostics}"

        text_a = backend.emit_netlist(design)
        text_b = backend.emit_netlist(design)
        assert text_a == text_b, f"{rel}: non-deterministic Canvas JSON"

        bundle = json.loads(text_a)
        assert set(bundle["cells"]) == set(design.modules), f"{rel}: cell set mismatch"
        for mod_name, mod in design.modules.items():
            cell = bundle["cells"][mod_name]
            comp_by_ref = {c["ref"]: c for c in cell["components"]}
            assert set(comp_by_ref) == (set(mod.devices) | set(mod.instances)), f"{rel}/{mod_name}: ref mismatch"
            for ref, dev in mod.devices.items():
                assert set(comp_by_ref[ref]["pins"]) == set(dev.pins), f"{rel}/{mod_name}/{ref}: device pins mismatch"
                for pname, net in dev.pins.items():
                    assert comp_by_ref[ref]["pins"][pname]["net"] == net
            for iname, inst in mod.instances.items():
                assert set(comp_by_ref[iname]["pins"]) == set(inst.pin_bindings), f"{rel}/{mod_name}/{iname}: inst pins mismatch"
                for pname, net in inst.pin_bindings.items():
                    assert comp_by_ref[iname]["pins"][pname]["net"] == net
