"""Tests for PR-2 (v0.11.1): horizontal analog/RF symbols, BJT/T-Coil pins, and palette regression."""
from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest
from cktir.model import Device, Module, Port
from cktir.schematic import audit_svg_connectivity

from cktir_flow import FlowSchematicCompiler
from cktir_flow.layer_a import VALID_THEMES
from cktir_flow.layer_a.palette import build_palette_entries, render_symbol_palette
from cktir_flow.layer_a.primitives import draw_two_terminal
from cktir_flow.layer_a.symbols_rf import draw_bjt, draw_tcoil


@pytest.mark.parametrize("kind", ["res", "cap", "ind", "diode", "vsrc", "isrc"])
def test_horizontal_two_terminal_vector_glyphs_no_fallback_rect(kind: str) -> None:
    sym = draw_two_terminal(100.0, 100.0, kind=kind, ref="X1", title=kind, subtitle="val", horizontal=True)
    root = ET.fromstring(sym.svg)
    rects = [el for el in root.iter() if el.tag.rsplit("}", 1)[-1] == "rect"]
    assert not rects, f"Horizontal {kind} fell back to generic rectangle!"
    expected_pins = {"A", "K"} if kind == "diode" else {"P", "N"}
    assert set(sym.pins.keys()) == expected_pins
    x1, y1, x2, y2 = sym.bbox
    for px, py in sym.pins.values():
        assert float(px).is_integer() and float(py).is_integer()
        assert x1 <= px <= x2 and y1 <= py <= y2


def test_bjt_and_tcoil_pin_geometry_and_integer_lattice() -> None:
    npn = draw_bjt(200.0, 200.0, kind="npn", ref="Q1", title="Q1", subtitle="1x")
    pnp = draw_bjt(200.0, 200.0, kind="pnp", ref="Q2", title="Q2", subtitle="1x", flip_x=True)
    tcoil = draw_tcoil(200.0, 200.0, ref="L_TC", title="T-Coil", subtitle="1.2n")

    assert set(npn.pins.keys()) == {"B", "C", "E"}
    assert set(pnp.pins.keys()) == {"B", "C", "E"}
    assert npn.pins["C"][1] < npn.pins["E"][1]
    assert pnp.pins["E"][1] < pnp.pins["C"][1]
    assert set(tcoil.pins.keys()) == {"P1", "P2", "CT"}
    assert tcoil.pins["P1"][0] < tcoil.pins["CT"][0] < tcoil.pins["P2"][0]
    assert tcoil.pins["CT"][1] > tcoil.pins["P1"][1]

    for sym in (npn, pnp, tcoil):
        x1, y1, x2, y2 = sym.bbox
        for px, py in sym.pins.values():
            assert float(px).is_integer() and float(py).is_integer()
            assert x1 <= px <= x2 and y1 <= py <= y2


@pytest.mark.parametrize("theme_name", VALID_THEMES)
def test_symbol_palette_snapshot_and_pin_bounds(theme_name: str) -> None:
    svg = render_symbol_palette(theme=theme_name)
    root = ET.fromstring(svg)
    assert root.attrib.get("data-theme") == theme_name
    entries = build_palette_entries()
    assert len(entries) >= 18
    for label, sym in entries:
        x1, y1, x2, y2 = sym.bbox
        for pname, (px, py) in sym.pins.items():
            assert float(px).is_integer() and float(py).is_integer(), f"{label}.{pname} not integer"
            assert x1 - 1.0 <= px <= x2 + 1.0 and y1 - 1.0 <= py <= y2 + 1.0, f"{label}.{pname} outside bbox"


def test_minimal_bjt_circuit_passes_connectivity_audit() -> None:
    mod = Module(
        name="BJT_CE_AMP",
        kind="module",
        desc="Minimal common-emitter BJT amplifier",
        ports={
            "VIN": Port(name="VIN", direction="in", category="signal"),
            "VOUT": Port(name="VOUT", direction="out", category="signal"),
            "VDD": Port(name="VDD", direction="inout", category="power"),
            "VSS": Port(name="VSS", direction="inout", category="power"),
        },
        devices={
            "Q1": Device(ref="Q1", kind="npn", variant="generic", pins={"C": "VOUT", "B": "VIN", "E": "VSS"}),
            "RC": Device(ref="RC", kind="res", variant="generic", pins={"P": "VDD", "N": "VOUT"}, value="2k"),
        },
    )
    compiled = FlowSchematicCompiler().compile(mod)
    assert compiled.metrics.hard_gates_passed
    assert audit_svg_connectivity(compiled, mod).passed
    assert "Q1" in compiled.svg and 'class="device bjt npn"' in compiled.svg


def test_minimal_tcoil_circuit_passes_connectivity_audit() -> None:
    mod = Module(
        name="SERDES_TCOIL_TEST",
        kind="module",
        desc="Minimal SerDes T-Coil peaking network",
        ports={
            "VIN": Port(name="VIN", direction="in", category="signal"),
            "VOUT": Port(name="VOUT", direction="out", category="signal"),
            "VSS": Port(name="VSS", direction="inout", category="power"),
        },
        devices={
            "L1": Device(ref="L1", kind="tcoil", variant="rf", pins={"P1": "VIN", "P2": "VOUT", "CT": "N_CT"}, value="1.2n"),
            "RTERM": Device(ref="RTERM", kind="res", variant="generic", pins={"P": "VOUT", "N": "VSS"}, value="50"),
            "CESD": Device(ref="CESD", kind="cap", variant="generic", pins={"P": "N_CT", "N": "VSS"}, value="200f"),
        },
    )
    compiled = FlowSchematicCompiler().compile(mod)
    assert compiled.metrics.hard_gates_passed
    assert audit_svg_connectivity(compiled, mod).passed
    assert "L1" in compiled.svg and 'class="device tcoil"' in compiled.svg
