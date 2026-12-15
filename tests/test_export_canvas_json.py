"""Tests for FlowCanvasJsonBackend (flow-canvas) and strict analog-canvas-eda-source-v3 exporter."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from cktir import load_design

from cktir_flow import (
    DEFAULT_SYMBOL_MAP,
    FlowCanvasJsonBackend,
    FlowSchematicCompiler,
    export_eda_source_v3,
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

    assert {p["name"] for p in root_cell["ports"]} == set(design.root.ports)
    expected_nets = {
        net for dev in design.root.devices.values() for net in dev.pins.values()
    } | {
        net for inst in design.root.instances.values() for net in inst.pin_bindings.values()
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


@pytest.mark.parametrize(
    "rel_path",
    [
        "analog_ip/01_five_t_ota.ckt.json",
        "sar_adc/cdac_array_8b.ckt.json",
        "sar_adc/sar_adc_top.ckt.json",
    ],
)
def test_export_eda_source_v3_strict_schema_contract(
    cktir_benchmarks_dir: Path | None,
    rel_path: str,
) -> None:
    if cktir_benchmarks_dir is None:
        pytest.skip("cktir benchmarks directory not available")

    design = load_design(cktir_benchmarks_dir / rel_path)
    assert design.ok, design.diagnostics

    payload = export_eda_source_v3(design, solver="fast")
    assert set(payload.keys()) == {"schema", "circuits"}
    assert payload["schema"] == "analog-canvas-eda-source-v3"
    assert len(payload["circuits"]) == 1

    required_circuit_keys = {
        "cellName",
        "sourceDocumentId",
        "nets",
        "ports",
        "instances",
        "instanceGroups",
        "sourceGeometry",
        "extractionDiagnostics",
    }
    valid_device_classes = {
        "mos",
        "resistor",
        "capacitor",
        "inductor",
        "voltage-source",
        "current-source",
        "subcircuit",
    }
    for circuit in payload["circuits"]:
        assert set(circuit.keys()) == required_circuit_keys
        mod = design.modules[circuit["cellName"]]
        assert circuit["cellName"] == design.root.name
        assert circuit["sourceDocumentId"] == f"cktir-flow:{mod.name}"

        net_ids = {n["id"] for n in circuit["nets"]}
        for net in circuit["nets"]:
            assert set(net.keys()) == {"id", "name", "netlistName", "scope", "aliases"}
            assert net["scope"] in {"local", "global"}
            assert isinstance(net["aliases"], list)

        assert {p["name"] for p in circuit["ports"]} == set(mod.ports)
        for port in circuit["ports"]:
            assert set(port.keys()) == {"id", "name", "direction", "sourceDirection", "members"}
            assert port["direction"] in {"input", "output", "inout"}
            assert port["sourceDirection"] in {"input", "output", "inout", "passive", "generated-supply"}
            assert len(port["members"]) == 1
            member = port["members"][0]
            assert set(member.keys()) == {"id", "name", "netId"}
            assert member["netId"] in net_ids

        expected_refs = set(mod.devices) | set(mod.instances)
        assert {inst["reference"] for inst in circuit["instances"]} == expected_refs
        required_inst_keys = {
            "id",
            "reference",
            "deviceClass",
            "sourceTarget",
            "sourceInvocationKind",
            "sourcePosition",
            "sourceTransform",
            "nodes",
            "sourceParameters",
            "sourceLengthUnit",
            "sourceReviewedBinding",
        }
        for inst in circuit["instances"]:
            assert required_inst_keys.issubset(inst.keys())
            assert inst["deviceClass"] in valid_device_classes
            if inst["deviceClass"] == "mos":
                assert inst.get("kind") in {"nmos", "pmos"}
            assert inst["sourceInvocationKind"] in {"primitive", "subcircuit"}
            assert inst["sourceLengthUnit"] in {"m", "um"}
            assert isinstance(inst["sourceParameters"], dict)
            assert isinstance(inst["sourcePosition"]["x"], int)
            assert isinstance(inst["sourcePosition"]["y"], int)
            tr = inst["sourceTransform"]
            assert set(tr.keys()) == {"rotation", "mirror"}
            assert tr["rotation"] in {0, 45, 90, 135, 180, 225, 270, 315}
            assert tr["mirror"] in {"none", "horizontal", "vertical", "both"}
            assert isinstance(inst["nodes"], list) and len(inst["nodes"]) > 0
            for node in inst["nodes"]:
                assert set(node.keys()) == {"pinName", "sourcePinName", "netId", "sourcePoint"}
                assert node["netId"] in net_ids
                assert isinstance(node["sourcePoint"]["x"], int)
                assert isinstance(node["sourcePoint"]["y"], int)

        geom = circuit["sourceGeometry"]
        assert set(geom.keys()) == {
            "coordinateSystem",
            "bounds",
            "portOccurrences",
            "internalNetMarkers",
            "junctions",
            "routes",
            "contacts",
            "unrouted",
            "omittedDrawing",
        }
        assert geom["coordinateSystem"] == "Analog Canvas source coordinates (x right, y down)"
        assert set(geom["bounds"].keys()) == {"minX", "minY", "maxX", "maxY"}
        for route in geom["routes"]:
            assert set(route.keys()) == {"id", "presentation", "start", "steps", "netId"}
            assert route["presentation"] in {"wire", "bulk-dashed", "power-rail"}
            assert route["netId"] in net_ids
            assert len(route["steps"]) >= 1

    # Optional external Draft-2020-12 schema check when jsonschema & local fixture are provided
    schema_path = os.environ.get("ANALOG_CANVAS_EDA_SOURCE_V3_SCHEMA")
    if schema_path and Path(schema_path).is_file():
        jsonschema = pytest.importorskip("jsonschema")
        schema = json.loads(Path(schema_path).read_text(encoding="utf-8"))
        validator = jsonschema.Draft202012Validator(schema)
        errors = list(validator.iter_errors(payload))
        assert errors == [], f"Schema validation errors for {rel_path}: {errors[:5]}"


def test_export_eda_source_v3_and_cli_handoff(
    cktir_benchmarks_dir: Path | None,
    tmp_path: Path,
) -> None:
    import subprocess
    import sys

    if cktir_benchmarks_dir is None:
        pytest.skip("cktir benchmarks directory not available")

    src = cktir_benchmarks_dir / "analog_ip/01_five_t_ota.ckt.json"
    design = load_design(src)
    payload_a = export_eda_source_v3(design, solver="flow")
    payload_b = export_eda_source_v3(design, solver="flow")
    assert payload_a == payload_b
    assert set(payload_a.keys()) == {"schema", "circuits"}
    assert payload_a["schema"] == "analog-canvas-eda-source-v3"
    assert len(payload_a["circuits"]) == 1

    svg_out = tmp_path / "ota_paper.svg"
    rnl_out = tmp_path / "ota.rnl.sp"
    eda_out = tmp_path / "ota.eda.json"
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "cktir_flow.cli",
            "render",
            str(src),
            "--theme",
            "paper",
            "--no-header",
            "-o",
            str(svg_out),
            "--rnl",
            str(rnl_out),
            "--eda-source",
            str(eda_out),
            "--strict",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.returncode == 0
    assert svg_out.is_file() and 'data-theme="paper"' in svg_out.read_text(encoding="utf-8")
    assert rnl_out.is_file() and '@RNL(type="header")' in rnl_out.read_text(encoding="utf-8")
    eda_disk = json.loads(eda_out.read_text(encoding="utf-8"))
    assert set(eda_disk.keys()) == {"schema", "circuits"}
    assert eda_disk["schema"] == "analog-canvas-eda-source-v3"


@pytest.mark.parametrize(
    ("orient", "expected"),
    [
        ("R0", {"rotation": 0, "mirror": "none"}),
        ("MY", {"rotation": 0, "mirror": "horizontal"}),
        ("MX", {"rotation": 0, "mirror": "vertical"}),
        ("R90", {"rotation": 90, "mirror": "none"}),
        ("R180", {"rotation": 180, "mirror": "none"}),
        ("R270", {"rotation": 270, "mirror": "none"}),
    ],
)
def test_eda_source_v3_orient_to_transform(orient: str, expected: dict[str, object]) -> None:
    from cktir_flow.export.eda_source_v3 import _orient_to_transform

    assert _orient_to_transform(orient) == expected


def test_export_eda_source_v3_module_name_selection(cktir_benchmarks_dir: Path | None) -> None:
    if cktir_benchmarks_dir is None:
        pytest.skip("cktir benchmarks directory not available")

    design = load_design(cktir_benchmarks_dir / "sar_adc/sar_adc_top.ckt.json")
    assert design.ok
    sub_name = next(m for m in sorted(design.modules) if m != design.root.name)
    sub_payload = export_eda_source_v3(design, module_name=sub_name, solver="fast")
    assert len(sub_payload["circuits"]) == 1
    assert sub_payload["circuits"][0]["cellName"] == sub_name

    with pytest.raises(KeyError, match="not found in design"):
        export_eda_source_v3(design, module_name="NON_EXISTENT_CELL", solver="fast")
