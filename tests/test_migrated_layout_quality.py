"""Migrated layout quality, clean routing, RF-tap, bus, and web viewer regression tests (D4)."""
from __future__ import annotations

import json
import threading
import urllib.request
from http.server import HTTPServer
from pathlib import Path

from cktir import parse_design_dict
from cktir.workbench import WorkbenchKernel

from cktir_flow import FlowSchematicCompiler, build_viewer_html
from cktir_flow.viewer import _make_handler


def _diff_stage_dict() -> dict:
    return {
        "$schema": "cktir/v0.2",
        "module": "DIFF_STAGE_TEST",
        "ports": {
            "VDD": "inout power v=1.8",
            "VSS": "inout power v=0",
            "INP": "in",
            "INN": "in",
            "VBIAS": "in bias",
            "OUT": "out",
        },
        "devices": {
            "M1": "nmos (N1 INP TAIL B=VSS) w=10u l=180n",
            "M2": "nmos (OUT INN TAIL B=VSS) w=10u l=180n",
            "M3": "pmos (N1 N1 VDD B=VDD) w=10u l=180n",
            "M4": "pmos (OUT N1 VDD B=VDD) w=10u l=180n",
            "M5": "nmos (TAIL VBIAS VSS B=VSS) w=20u l=360n",
        },
    }


def _rf_cascode_tap_dict() -> dict:
    return {
        "$schema": "cktir/v0.2",
        "module": "RF_LNA_TAP",
        "ports": {
            "VDD": "inout power v=1.2",
            "VSS": "inout power v=0",
            "RFIN": "in",
            "VBIAS": "in bias",
            "RFOUT": "out",
        },
        "devices": {
            "LG": "ind (RFIN NG) 5n",
            "LS": "ind (NS VSS) 0.5n",
            "LD": "ind (VDD RFOUT) 4n",
            "M1": "nmos (MID NG NS B=VSS) w=40u l=130n",
            "M2": "nmos (RFOUT VBIAS MID B=VSS) w=40u l=130n",
            "CB": "cap (RFOUT VSS) 200f",
        },
    }


def _bus_hierarchical_dict() -> dict:
    return {
        "$schema": "cktir/v0.2",
        "module": "BUS_TOP",
        "ports": {
            "VDD": "inout power v=1.8",
            "VSS": "inout power v=0",
            "IN": "in",
            "OUT": "out",
        },
        "instances": {
            "X0": "INV (VDD=VDD VSS=VSS A=IN Y=B0)",
            "X1": "INV (VDD=VDD VSS=VSS A=B0 Y=B1)",
            "X2": "INV (VDD=VDD VSS=VSS A=B1 Y=OUT)",
        },
    }


def test_migrated_diff_stage_clean_routing_and_dc_op() -> None:
    design = parse_design_dict(_diff_stage_dict())
    assert design.ok and design.root is not None
    compiler = FlowSchematicCompiler()
    compiled = compiler.compile(design.root, dc_op={"OUT": 0.92, "TAIL": 0.35})
    assert compiled.metrics.hard_gates_passed is True
    assert compiled.metrics.device_overlaps == 0
    assert compiled.metrics.connectivity_opens == 0
    assert compiled.metrics.connectivity_shorts == 0
    assert compiled.metrics.floating_ports == 0
    assert compiled.metrics.layout_score >= 85.0
    assert ("0.92V" in compiled.svg or "920mV" in compiled.svg)
    assert ("0.35V" in compiled.svg or "350mV" in compiled.svg)


def test_migrated_rf_lna_tap_zero_violations() -> None:
    design = parse_design_dict(_rf_cascode_tap_dict())
    assert design.ok and design.root is not None
    compiled = FlowSchematicCompiler().compile(design.root)
    assert compiled.metrics.hard_gates_passed is True
    assert compiled.metrics.connectivity_opens == 0
    assert compiled.metrics.connectivity_shorts == 0
    assert compiled.metrics.wire_device_crossings == 0


def test_migrated_hierarchical_bus_zero_violations() -> None:
    from cktir.model import Instance, Module, Port
    mod = Module(name="BUS_TOP")
    mod.ports["VDD"] = Port(name="VDD", direction="inout", category="power")
    mod.ports["VSS"] = Port(name="VSS", direction="inout", category="power", attrs={"v": "0"})
    mod.ports["IN"] = Port(name="IN", direction="in")
    mod.ports["OUT"] = Port(name="OUT", direction="out")
    mod.instances["X0"] = Instance(name="X0", module_name="INV", pin_bindings={"VDD": "VDD", "VSS": "VSS", "A": "IN", "Y": "B0"})
    mod.instances["X1"] = Instance(name="X1", module_name="INV", pin_bindings={"VDD": "VDD", "VSS": "VSS", "A": "B0", "Y": "B1"})
    mod.instances["X2"] = Instance(name="X2", module_name="INV", pin_bindings={"VDD": "VDD", "VSS": "VSS", "A": "B1", "Y": "OUT"})
    compiled = FlowSchematicCompiler().compile(mod)
    assert compiled.metrics.hard_gates_passed is True
    assert compiled.metrics.connectivity_opens == 0
    assert compiled.metrics.connectivity_shorts == 0


def test_migrated_web_viewer_html_and_live_endpoints(tmp_path: Path) -> None:
    target = tmp_path / "diff_stage.ckt.json"
    target.write_text(json.dumps(_diff_stage_dict(), indent=2), encoding="utf-8")

    html = build_viewer_html(target)
    assert "CktIR Workbench v2" in html
    assert "Sim &amp; @spec" in html
    assert "DIFF_STAGE_TEST" in html

    kernel = WorkbenchKernel()
    server = HTTPServer(("127.0.0.1", 0), _make_handler(target.resolve(), kernel))
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/metrics?solver=grid") as resp:
            metrics = json.loads(resp.read().decode("utf-8"))
        assert metrics["solver"] == "grid"
        assert metrics["hard_gates_passed"] is True

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/sim?mode=dry-run") as resp:
            sim_res = json.loads(resp.read().decode("utf-8"))
        assert sim_res["mode"] == "dry-run"
        assert sim_res["ok"] is True
    finally:
        server.shutdown()
        server.server_close()
