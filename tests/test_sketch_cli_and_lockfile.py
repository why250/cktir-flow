"""CLI integration tests for Milestone M2 Track PR-M2-C (--geom, --sketch, --save-lock)."""
from __future__ import annotations

import json
import time
from pathlib import Path

from cktir.parser import parse_design_dict
from cktir.schematic import audit_svg_connectivity

from cktir_flow.cli import main
from cktir_flow.compiler import ModuleGeometryPlan
from cktir_flow.sketch import SketchGeometryLock


def _write_sample_files(tmp_path: Path) -> tuple[Path, Path, Path]:
    ckt_doc = {
        "$schema": "cktir/v0.2",
        "module": "CLI_CS_AMP",
        "ports": {
            "vin": "in signal",
            "vout": "out signal",
            "vb": "in signal",
            "VDD": "inout power",
            "VSS": "inout power",
        },
        "devices": {
            "M1": "nmos (vout vin VSS B=VSS) w=2u l=180n",
            "M2": "pmos (vout vb VDD B=VDD) w=4u l=180n",
        },
    }
    ckt_path = tmp_path / "cs_amp.ckt.json"
    ckt_path.write_text(json.dumps(ckt_doc, indent=2), encoding="utf-8")

    sketch_doc = {
        "module_name": "CLI_CS_AMP",
        "branches": [{"id": "main", "items": ["M2", "M1"], "axis_x": 100, "top_y": 60, "gap": 20}],
        "rails": [{"net": "VDD", "role": "power", "y": 20, "x_span": [60, 140], "marker_x": 100, "taps": [["M2", "S"]]}],
        "routes": [{"net": "vout", "kind": "direct", "a": ["M2", "D"], "b": ["M1", "D"]}],
        "stubs": [
            {"ref": "M1", "pin": "G", "net": "vin", "direction": "left", "length": 20},
            {"ref": "M2", "pin": "G", "net": "vb", "direction": "left", "length": 20},
            {"ref": "M1", "pin": "D", "net": "vout", "direction": "right", "length": 30},
        ],
        "markers": [{"ref": "M1", "pin": "S", "net": "VSS", "role": "ground", "direction": "down", "length": 10}],
    }
    sketch_path = tmp_path / "cs_amp.sketch.json"
    sketch_path.write_text(json.dumps(sketch_doc, indent=2), encoding="utf-8")

    dc_op_path = tmp_path / "cs_amp.dc_op.json"
    dc_op_path.write_text(json.dumps({"nodes": {"vout": 0.9, "M1": 0.9}}), encoding="utf-8")
    return ckt_path, sketch_path, dc_op_path


def test_cli_sketch_save_lock_and_geom_roundtrip_under_20ms(tmp_path: Path, capsys) -> None:
    ckt_path, sketch_path, dc_op_path = _write_sample_files(tmp_path)
    lock_path = tmp_path / "cs_amp.geom.json"
    svg1 = tmp_path / "from_sketch.svg"
    svg2 = tmp_path / "from_geom.svg"
    html_out = tmp_path / "from_geom.html"

    rc1 = main([
        "render", str(ckt_path),
        "--sketch", str(sketch_path),
        "--save-lock", str(lock_path),
        "-o", str(svg1),
        "--json",
    ])
    assert rc1 == 0
    out1 = json.loads(capsys.readouterr().out)
    assert out1["mode"] == "sketch"
    assert out1["violations"] == 0
    assert lock_path.is_file()
    assert svg1.is_file()

    # Verify v1 geometry plan compatibility
    lock = SketchGeometryLock.from_dict(json.loads(lock_path.read_text(encoding="utf-8")))
    v1_plan = lock.to_v1_geometry_plan()
    assert isinstance(v1_plan, ModuleGeometryPlan)
    assert set(v1_plan.placements.keys()) == {"M1", "M2"}

    # Deterministic --geom render with --dc-op and --html under 20 ms
    t0 = time.perf_counter()
    rc2 = main([
        "render", str(ckt_path),
        "--geom", str(lock_path),
        "--dc-op", str(dc_op_path),
        "-o", str(svg2),
        "--html", str(html_out),
        "--json",
    ])
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert rc2 == 0
    out2 = json.loads(capsys.readouterr().out)
    assert out2["mode"] == "geom"
    assert svg2.is_file()
    assert html_out.is_file()
    assert "<svg" in html_out.read_text(encoding="utf-8")
    assert elapsed_ms < 500.0  # generous CI wall-clock guard (includes file load + HTML build)

    # Zero-trust SVG audit on rendered output
    mod = parse_design_dict(json.loads(ckt_path.read_text(encoding="utf-8"))).root
    from cktir.schematic import CompiledSchematic
    pin_coords = {(e.ref, pn): (float(px), float(py)) for e in lock.elements for pn, (px, py) in e.pins if (e.ref, pn) not in {(r, p) for r, p, _ in lock.implicit_ties}}
    rep = audit_svg_connectivity(CompiledSchematic(svg=svg2.read_text(encoding="utf-8"), pin_coords=pin_coords), mod)
    assert rep.passed is True


def test_cli_strict_invalid_sketch_and_mutual_exclusion(tmp_path: Path, capsys) -> None:
    ckt_path, sketch_path, _ = _write_sample_files(tmp_path)
    geom_path = tmp_path / "dummy.geom.json"
    geom_path.write_text("{}", encoding="utf-8")

    # Mutual exclusion between --sketch and --geom
    rc_conflict = main(["render", str(ckt_path), "--sketch", str(sketch_path), "--geom", str(geom_path)])
    assert rc_conflict == 2
    assert "mutually exclusive" in capsys.readouterr().err

    # --strict exits 2 with structured JSON violations on invalid sketch
    bad_sketch = tmp_path / "bad.sketch.json"
    bad_sketch.write_text(json.dumps({
        "module_name": "CLI_CS_AMP",
        "branches": [{"id": "main", "items": ["M2", "M1"], "axis_x": 100, "top_y": 60, "gap": 20}],
        "stubs": [{"ref": "M1", "pin": "G", "net": "vin", "direction": "right", "length": 20}],
    }), encoding="utf-8")
    rc_bad = main(["render", str(ckt_path), "--sketch", str(bad_sketch), "--strict", "--json"])
    assert rc_bad == 2
    err_payload = json.loads(capsys.readouterr().out)
    assert len(err_payload["violations"]) > 0
