"""Tests for PR-1 (v0.11.0): CSS theme skins, --no-header minimal_frame mode, and theme-aware audits."""
from __future__ import annotations

import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from cktir.model import Module
from cktir.schematic import audit_svg_connectivity

from cktir_flow import FlowConfig, FlowSchematicCompiler
from cktir_flow.layer_a import VALID_THEMES, SchematicTheme, get_theme
from cktir_flow.layer_d.defects import (
    audit_devices_above_vdd,
    audit_svg_viewbox_clipping,
    audit_vdd_label_crossings,
)


def test_get_theme_builtin_and_invalid() -> None:
    assert VALID_THEMES == ("classic", "paper", "dark", "xschem")
    for name in VALID_THEMES:
        theme = get_theme(name)
        assert isinstance(theme, SchematicTheme)
        assert theme.name == name
        style_block = theme.to_svg_style_block()
        assert "<style>" in style_block and "</style>" in style_block
    assert get_theme("PAPER").name == "paper"
    with pytest.raises(ValueError, match="Unknown schematic theme"):
        get_theme("neon_vaporwave")
    with pytest.raises(ValueError, match="Unknown schematic theme"):
        FlowConfig(theme="invalid_theme")


@pytest.mark.parametrize("theme_name", VALID_THEMES)
def test_all_themes_compile_clean_and_pass_hard_gates(five_t_ota_module: Module, theme_name: str) -> None:
    compiler = FlowSchematicCompiler(config=FlowConfig(theme=theme_name, engine="p1p7"))
    compiled = compiler.compile(five_t_ota_module)
    assert f'data-theme="{theme_name}"' in compiled.svg
    assert compiled.metrics.hard_gates_passed
    assert compiled.metrics.layout_score >= 85.0
    assert audit_svg_connectivity(compiled, five_t_ota_module).passed
    assert audit_svg_viewbox_clipping(compiled.svg) == 0
    assert audit_vdd_label_crossings(compiled.svg) == 0
    if theme_name == "classic":
        assert "<style>" not in compiled.svg
    else:
        assert "<style>" in compiled.svg
        assert get_theme(theme_name).canvas_bg in compiled.svg


def test_minimal_frame_omits_header_chrome_and_passes_audits(five_t_ota_module: Module) -> None:
    normal = FlowSchematicCompiler(config=FlowConfig(theme="paper", minimal_frame=False, engine="p1p7")).compile(five_t_ota_module)
    minimal = FlowSchematicCompiler(config=FlowConfig(theme="paper", minimal_frame=True, engine="p1p7")).compile(five_t_ota_module)

    assert "schematic-header-title" in normal.svg
    assert "schematic-header-subtitle" in normal.svg
    assert "schematic-header-meta" in normal.svg

    assert "schematic-header-title" not in minimal.svg
    assert "schematic-header-subtitle" not in minimal.svg
    assert "schematic-header-meta" not in minimal.svg
    assert "schematic-header-divider" not in minimal.svg

    assert minimal.metrics.hard_gates_passed
    assert audit_svg_connectivity(minimal, five_t_ota_module).passed
    assert audit_svg_viewbox_clipping(minimal.svg) == 0

    normal_h = float(ET.fromstring(normal.svg).attrib["height"])
    minimal_h = float(ET.fromstring(minimal.svg).attrib["height"])
    assert minimal_h <= normal_h


def test_theme_aware_vdd_audits_without_hardcoded_red() -> None:
    svg_paper = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200">
  <path data-net="VDD" data-net-class="power" d="M 20,60 L 180,60" stroke="#111827"/>
  <text data-net-class="power" x="100" y="50" fill="#111827">VDD</text>
  <g class="wires">
    <path data-net="SIG" data-net-class="signal" d="M 100,20 L 100,80" stroke="#000000"/>
  </g>
</svg>"""
    assert audit_vdd_label_crossings(svg_paper) >= 1
    assert audit_devices_above_vdd(svg_paper, [(40.0, 10.0, 80.0, 50.0)]) == 1
    assert audit_devices_above_vdd(svg_paper, [(40.0, 80.0, 80.0, 140.0)]) == 0


def test_cli_render_theme_and_no_header(tmp_path: Path, cktir_benchmarks_dir: Path | None) -> None:
    if cktir_benchmarks_dir is None:
        pytest.skip("cktir benchmarks directory not available")
    src = cktir_benchmarks_dir / "analog_ip/01_five_t_ota.ckt.json"
    out_svg = tmp_path / "ota_paper.svg"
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
            str(out_svg),
            "--strict",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.returncode == 0
    svg_text = out_svg.read_text(encoding="utf-8")
    assert 'data-theme="paper"' in svg_text
    assert "schematic-header-title" not in svg_text
