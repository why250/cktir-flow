"""Tests for cktir>=3.0.0 SchematicCompilerPlugin contract, entry_points, and CLI integration."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from cktir.model import Module
from cktir.schematic import (
    SchematicCompilerPlugin,
    audit_svg_connectivity,
    compile_schematic,
    discover_schematic_compilers,
    get_schematic_compiler,
    list_schematic_compilers,
)

from cktir_flow import FlowSchematicCompiler


def test_plugin_protocol_and_entry_point_discovery() -> None:
    compiler = FlowSchematicCompiler()
    assert compiler.name == "flow"
    assert isinstance(compiler, SchematicCompilerPlugin)

    registered = discover_schematic_compilers(force=True)
    assert "flow" in registered
    assert "flow" in list_schematic_compilers()
    resolved = get_schematic_compiler("flow")
    assert isinstance(resolved, FlowSchematicCompiler)


def test_compile_schematic_via_host_plugin_dispatch(five_t_ota_module: Module) -> None:
    for solver in ("default", "flow", "milp", "fast"):
        compiled = compile_schematic(five_t_ota_module, compiler="flow", solver=solver)
        assert "<svg" in compiled.svg
        assert compiled.metrics.device_count == 5
        assert compiled.metrics.connectivity_opens == 0
        assert compiled.metrics.connectivity_shorts == 0
        assert compiled.metrics.floating_ports == 0
        audit = audit_svg_connectivity(compiled, five_t_ota_module)
        assert audit.passed
        # pin_coords keys must strictly follow (ref, pname)
        assert ("M1", "G") in compiled.pin_coords
        assert ("M5", "S") in compiled.pin_coords


def test_unknown_solver_raises_value_error(five_t_ota_module: Module) -> None:
    compiler = FlowSchematicCompiler()
    with pytest.raises(ValueError, match="Unknown flow solver"):
        compiler.compile(five_t_ota_module, solver="nonexistent_solver")


def test_cli_cktir_info_and_render_flow(tmp_path: Path) -> None:
    info_proc = subprocess.run(
        [sys.executable, "-m", "cktir.cli", "info"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "flow" in info_proc.stdout

    ckt_file = tmp_path / "rc_filter.ckt.json"
    ckt_file.write_text(
        json.dumps(
            {
                "$schema": "cktir/v0.1",
                "module": "RC_LPF",
                "kind": "module",
                "desc": "Simple RC low-pass filter",
                "ports": {
                    "IN": "in signal",
                    "OUT": "out signal",
                    "VSS": "inout power v=0",
                },
                "devices": {
                    "R1": "res (IN OUT) 10k",
                    "C1": "cap (OUT VSS) 1p",
                },
            }
        ),
        encoding="utf-8",
    )
    out_svg = tmp_path / "rc_filter.svg"
    render_proc = subprocess.run(
        [sys.executable, "-m", "cktir.cli", "render", str(ckt_file), "--compiler", "flow", "-o", str(out_svg)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert render_proc.returncode == 0
    assert out_svg.is_file()
    svg_text = out_svg.read_text(encoding="utf-8")
    assert "<svg" in svg_text and "R1" in svg_text and "C1" in svg_text
