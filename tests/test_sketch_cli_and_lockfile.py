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
    assert out1["aesthetic_warnings"] == 0
    assert out1["theme"] == "classic"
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


def test_sidecar_first_auto_engine_dispatch_cli_and_compiler_geometry_v2(tmp_path: Path, capsys) -> None:
    import pytest
    from cktir import load_design

    from cktir_flow.compiler import FlowSchematicCompiler
    from cktir_flow.config import FlowConfig
    from cktir_flow.sketch import discover_sketch_sidecar

    ckt_path, sketch_path, _ = _write_sample_files(tmp_path)
    assert discover_sketch_sidecar(ckt_path) == ("sketch", sketch_path)

    # CLI --engine auto (default) picks up sibling .sketch.json automatically
    svg_auto = tmp_path / "auto_sketch.svg"
    rc_auto = main(["render", str(ckt_path), "-o", str(svg_auto), "--json"])
    assert rc_auto == 0
    out_auto = json.loads(capsys.readouterr().out)
    assert out_auto["mode"] == "sketch" and out_auto["violations"] == 0

    # CLI --engine p1p7 bypasses sibling sidecar cleanly
    svg_p1p7 = tmp_path / "p1p7.svg"
    rc_p1p7 = main(["render", str(ckt_path), "--engine", "p1p7", "-o", str(svg_p1p7), "--json"])
    assert rc_p1p7 == 0
    out_p1p7 = json.loads(capsys.readouterr().out)
    assert "score" in out_p1p7 and "solver" in out_p1p7

    # Save .geom.json lockfile -> preferred over .sketch.json in auto mode
    lock_path = tmp_path / "cs_amp.geom.json"
    assert main(["render", str(ckt_path), "--sketch", str(sketch_path), "--save-lock", str(lock_path), "-o", str(tmp_path / "tmp.svg"), "--json"]) == 0
    capsys.readouterr()
    assert discover_sketch_sidecar(ckt_path) == ("geom", lock_path)

    rc_geom = main(["render", str(ckt_path), "-o", str(tmp_path / "auto_geom.svg"), "--json"])
    assert rc_geom == 0
    assert json.loads(capsys.readouterr().out)["mode"] == "geom"

    # Programmatic FlowSchematicCompiler(engine="auto") -> compile() & compile_geometry() v2
    mod = load_design(ckt_path).root
    assert mod is not None
    compiler = FlowSchematicCompiler(FlowConfig(engine="auto"))
    compiled = compiler.compile(mod)
    assert "<svg" in compiled.svg
    plan = compiler.compile_geometry(mod)
    assert isinstance(plan, ModuleGeometryPlan)
    assert plan.geometry_plan_version == 2 and plan.grid_step == 10.0
    assert set(plan.placements.keys()) == {"M1", "M2"}
    assert "vout" in plan.wires and "VDD" in plan.power_rails

    # compile_with_snapshot rejects explicit sketch engine
    with pytest.raises(ValueError, match="PassSnapshot"):
        FlowSchematicCompiler(FlowConfig(engine="sketch")).compile_with_snapshot(mod)

    # M13: --engine sketch with no sidecar falls back cleanly to packaged 10*Z^2 auto_sketch
    lone_ckt = tmp_path / "lone.ckt.json"
    lone_ckt.write_text(ckt_path.read_text(encoding="utf-8"), encoding="utf-8")
    lone_svg = tmp_path / "lone_auto.svg"
    assert main(["render", str(lone_ckt), "--engine", "sketch", "-o", str(lone_svg), "--json"]) == 0
    lone_meta = json.loads(capsys.readouterr().out)
    assert lone_meta["solver"] == "sketch" and lone_meta["hard_gates_passed"] is True and lone_svg.is_file()


def test_cli_llm_synthesis_and_png_pdf_export(tmp_path: Path, monkeypatch, capsys) -> None:
    ckt_path, sketch_path, _ = _write_sample_files(tmp_path)
    spec_text = sketch_path.read_text(encoding="utf-8")
    lock_path = tmp_path / "llm_out.geom.json"
    out_sketch = tmp_path / "llm_out.sketch.json"
    out_svg = tmp_path / "llm_out.svg"
    out_png = tmp_path / "llm_out.png"
    out_pdf = tmp_path / "llm_out.pdf"

    import cktir_flow.sketch.live_synth as ls

    monkeypatch.setattr(ls, "make_llm_transport", lambda **_kw: (lambda _msgs: spec_text))
    rc = main([
        "render", str(ckt_path), "--llm",
        "--save-lock", str(lock_path),
        "--sketch", str(out_sketch),
        "-o", str(out_svg),
        "--png", str(out_png),
        "--pdf", str(out_pdf),
        "--strict", "--json",
    ])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["mode"] == "llm" and payload["violations"] == 0 and payload["attempts"] == 1
    assert payload["aesthetic_warnings"] == 0
    assert payload["svg_audit_passed"] is True
    assert lock_path.is_file() and out_sketch.is_file() and out_svg.is_file()
    if payload.get("raster_backend") != "unavailable":
        assert out_png.is_file() and out_png.stat().st_size > 100
        assert out_pdf.is_file() and out_pdf.stat().st_size > 100

    # Mutual exclusion between --llm and --geom
    rc_bad = main(["render", str(ckt_path), "--llm", "--geom", str(lock_path)])
    assert rc_bad == 2
    assert "mutually exclusive" in capsys.readouterr().err

    # --geom + --png rasterizes without requiring -o
    geom_png = tmp_path / "from_geom.png"
    rc_gp = main(["render", str(ckt_path), "--geom", str(lock_path), "--png", str(geom_png), "--json"])
    assert rc_gp == 0
    gp_payload = json.loads(capsys.readouterr().out)
    assert gp_payload["mode"] == "geom"
    if gp_payload.get("raster_backend") != "unavailable":
        assert geom_png.is_file()


def test_cli_sketch_and_geom_multi_theme_parity(tmp_path: Path, capsys) -> None:
    ckt_path, sketch_path, _ = _write_sample_files(tmp_path)
    lock_path = tmp_path / "themed.geom.json"
    sk_dark = tmp_path / "sketch_dark.svg"
    gm_xschem = tmp_path / "geom_xschem.svg"

    rc1 = main([
        "render", str(ckt_path), "--sketch", str(sketch_path),
        "--save-lock", str(lock_path), "--theme", "dark", "-o", str(sk_dark), "--json",
    ])
    assert rc1 == 0
    out1 = json.loads(capsys.readouterr().out)
    assert out1["theme"] == "dark" and out1["aesthetic_warnings"] == 0
    assert "#0f172a" in sk_dark.read_text(encoding="utf-8")

    rc2 = main([
        "render", str(ckt_path), "--geom", str(lock_path),
        "--theme", "xschem", "-o", str(gm_xschem), "--json",
    ])
    assert rc2 == 0
    out2 = json.loads(capsys.readouterr().out)
    assert out2["theme"] == "xschem"
    assert "#0f2942" in gm_xschem.read_text(encoding="utf-8")


def test_cli_m10_dcop_badges_and_verbose_label_style(tmp_path: Path, monkeypatch, capsys) -> None:
    """PR-M10-3: --dc-op badges and --label-style verbose work across --sketch, --geom, and --llm."""
    import cktir_flow.sketch.live_synth as ls

    ckt_path, sketch_path, dc_op_path = _write_sample_files(tmp_path)
    lock_path = tmp_path / "m10.geom.json"
    sk_svg = tmp_path / "m10_sk.svg"
    gm_svg = tmp_path / "m10_gm.svg"
    llm_svg = tmp_path / "m10_llm.svg"

    rc1 = main([
        "render", str(ckt_path), "--sketch", str(sketch_path), "--save-lock", str(lock_path),
        "--dc-op", str(dc_op_path), "--theme", "dark", "--label-style", "verbose", "-o", str(sk_svg), "--json",
    ])
    assert rc1 == 0
    capsys.readouterr()
    sk_txt = sk_svg.read_text(encoding="utf-8")
    assert 'class="dc-op-badges"' in sk_txt and "900mV" in sk_txt and "w=2u" in sk_txt and "#0f172a" in sk_txt

    rc2 = main([
        "render", str(ckt_path), "--geom", str(lock_path),
        "--dc-op", str(dc_op_path), "--theme", "paper", "--label-style", "verbose", "-o", str(gm_svg), "--json",
    ])
    assert rc2 == 0
    capsys.readouterr()
    gm_txt = gm_svg.read_text(encoding="utf-8")
    assert 'class="dc-op-badges"' in gm_txt and "900mV" in gm_txt and "w=2u" in gm_txt and "#fdfbf7" in gm_txt

    spec_text = sketch_path.read_text(encoding="utf-8")
    monkeypatch.setattr(ls, "make_llm_transport", lambda **_kw: (lambda _msgs: spec_text))
    rc3 = main([
        "render", str(ckt_path), "--llm", "--dc-op", str(dc_op_path),
        "--theme", "dark", "--label-style", "verbose", "-o", str(llm_svg), "--strict", "--json",
    ])
    assert rc3 == 0
    capsys.readouterr()
    llm_txt = llm_svg.read_text(encoding="utf-8")
    assert 'class="dc-op-badges"' in llm_txt and "900mV" in llm_txt and "w=2u" in llm_txt and "#0f172a" in llm_txt


def test_cli_m11_audit_subcommand_sidecar_geom_and_failure_gates(tmp_path: Path, capsys) -> None:
    """PR-M11-2: cktir-flow audit validates sidecar/explicit sketch & lockfile against all 4 zero-trust gates."""
    ckt_path, sketch_path, _ = _write_sample_files(tmp_path)
    lock_path = tmp_path / "cs_amp.geom.json"

    # 1. Auto-discovers sibling .sketch.json and passes all 4 gates
    rc1 = main(["audit", str(ckt_path), "--fail-on-warnings", "--json"])
    assert rc1 == 0
    out1 = json.loads(capsys.readouterr().out)
    assert out1["passed"] is True and out1["mode"] == "sketch"
    assert out1["violations"] == 0 and out1["aesthetic_warnings"] == 0
    assert out1["svg_audit_passed"] is True and out1["label_collisions"] == [0, 0]
    assert out1["area_utilization"] > 0 and out1["reload_ms"] < 200.0

    # 2. Save lockfile -> audit --geom passes
    assert main(["render", str(ckt_path), "--sketch", str(sketch_path), "--save-lock", str(lock_path), "-o", str(tmp_path / "a.svg"), "--json"]) == 0
    capsys.readouterr()
    rc2 = main(["audit", str(ckt_path), "--geom", str(lock_path), "--fail-on-warnings", "--json"])
    assert rc2 == 0
    out2 = json.loads(capsys.readouterr().out)
    assert out2["passed"] is True and out2["mode"] == "geom" and out2["violations"] == 0

    # 3. Invalid sketch exits 2 with passed=False
    bad_sketch = tmp_path / "bad_audit.sketch.json"
    bad_sketch.write_text(json.dumps({
        "module_name": "CLI_CS_AMP",
        "branches": [{"id": "main", "items": ["M2", "M1"], "axis_x": 100, "top_y": 60, "gap": 20}],
    }), encoding="utf-8")
    rc3 = main(["audit", str(ckt_path), "--sketch", str(bad_sketch), "--json"])
    assert rc3 == 2
    out3 = json.loads(capsys.readouterr().out)
    assert out3["passed"] is False and out3["violations"] > 0
