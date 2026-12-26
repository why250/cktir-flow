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

    sidecar = tmp_path / "rc.dc_op.json"
    sidecar.write_text(json.dumps({"nodes": {"XT.X1.OUT": 0.321, "XT.X10.OUT": 0.789}}), encoding="utf-8")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "cktir.cli",
            "render",
            str(ckt_file),
            "--compiler",
            "flow",
            "--instance",
            "xt.x1",
            "--dc-op",
            str(sidecar),
            "-o",
            str(out_svg),
        ],
        check=True,
    )
    scoped = out_svg.read_text(encoding="utf-8")
    assert "321mV" in scoped and "789mV" not in scoped


def test_instance_dc_annotations_follow_host_selection(five_t_ota_module: Module) -> None:
    nodes = {
        "X10.N1": 0.987,
        "x1.N1": 0.421,
        "N1": 0.654,
        "V(X1.VOUT)": 0.713,
        "I(X1.M1)": 19e-6,
        "I(X2.M1)": 81e-6,
        "VDD": 1.8,
    }
    original = nodes.copy()
    from cktir_flow.config import FlowConfig
    p1p7 = FlowSchematicCompiler(FlowConfig(engine="p1p7"))
    first = p1p7.compile(five_t_ota_module, dc_op=nodes, instance_prefix="X1.")
    second = p1p7.compile(five_t_ota_module, dc_op=dict(reversed(nodes.items())), instance_prefix="x1")
    assert "N1" in first.svg and "421mV" in first.svg
    assert "V(VOUT)" in first.svg and "713mV" in first.svg
    assert "I(M1)" in first.svg and "19uA" in first.svg
    assert "VDD" in first.svg and "1.8V" in first.svg
    assert all(value not in first.svg for value in ("987mV", "654mV", "81uA"))
    assert first.svg == second.svg
    assert nodes == original
    assert first.metrics.hard_gates_passed
    assert audit_svg_connectivity(first, five_t_ota_module).passed


def test_f4_package_version_and_host_dependency_floor() -> None:
    """cktir-flow declares the cktir>=4.1.0 floor, aligns __version__, and exposes compiler + solver entry points."""
    import tomllib
    from pathlib import Path

    from cktir.schematic.api import API_VERSION

    import cktir_flow

    pyproject = tomllib.loads((Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["version"] == cktir_flow.__version__
    assert tuple(int(x) for x in cktir_flow.__version__.split(".")[:2]) >= (0, 7)
    assert "cktir>=4.1.0" in pyproject["project"]["dependencies"]
    assert API_VERSION == 2
    eps = pyproject["project"]["entry-points"]
    assert "flow" in eps["cktir.schematic_compilers"]
    assert "cktir.backends" not in eps
    assert {"sa", "milp"} <= set(eps["cktir.placement_solvers"])


def test_src_module_per_file_loc_ceiling() -> None:
    """Every module in src/cktir_flow/ stays at or below 600 non-blank non-comment LOC (D3 guardrail)."""
    src_root = Path(__file__).resolve().parents[1] / "src" / "cktir_flow"
    offenders: list[tuple[str, int]] = []
    for py_file in sorted(src_root.rglob("*.py")):
        loc = sum(
            1
            for line in py_file.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        )
        if loc > 600:
            offenders.append((str(py_file.relative_to(src_root)), loc))
    assert not offenders, f"Modules exceeding 600 LOC ceiling: {offenders}"


def test_ast_import_boundary_against_cktir_api_v2() -> None:
    """src/cktir_flow/ may only import from the slim cktir API v2 surface (D4 guardrail)."""
    import ast

    allowed_modules: dict[str, set[str] | None] = {
        "cktir.model": None,
        "cktir.backend": {"SpiceBackend"},
        "cktir.workbench": {"WorkbenchKernel"},
        "cktir.parser": {"load_design"},
        "cktir.import_spice": {"import_spice_file"},
        "cktir.sim": {"run_monte_carlo"},
        "cktir.motifs": {"Motif", "classify_rails", "detect_motifs"},
        "cktir.schematic": {
            "CompiledSchematic",
            "ConnectivityAuditReport",
            "LayoutMetrics",
            "SchematicCompilerPlugin",
            "audit_svg_connectivity",
            "compile_schematic",
        },
        "cktir.schematic.api": {
            "API_VERSION",
            "CompiledSchematic",
            "ConnectivityAuditReport",
            "LayoutMetrics",
            "SchematicCompilerPlugin",
            "audit_svg_connectivity",
            "classify_visual_nets",
            "compile_schematic",
            "parse_svg_path_segments",
        },
    }
    src_root = Path(__file__).resolve().parents[1] / "src" / "cktir_flow"
    violations: list[str] = []
    for py_file in sorted(src_root.rglob("*.py")):
        rel = str(py_file.relative_to(src_root))
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "cktir" or alias.name.startswith("cktir."):
                        violations.append(f"{rel}:{node.lineno}: disallowed bare import {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module and (node.module == "cktir" or node.module.startswith("cktir.")):
                    if node.module not in allowed_modules:
                        violations.append(f"{rel}:{node.lineno}: disallowed module {node.module}")
                    else:
                        allowed_names = allowed_modules[node.module]
                        if allowed_names is not None:
                            for alias in node.names:
                                if alias.name not in allowed_names:
                                    violations.append(
                                        f"{rel}:{node.lineno}: disallowed symbol {node.module}.{alias.name}"
                                    )
    assert not violations, "cktir API v2 import boundary violations:\n" + "\n".join(violations)
