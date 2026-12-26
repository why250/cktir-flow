"""M15 Slice 1 tests: 10*Z^2 analog symbol catalog, macro SymbolHints, and pin_outward_normal."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from types import SimpleNamespace

import pytest

from cktir_flow.sketch.geom_table import (
    pin_outward_normal,
    resolve_subckt_geometry,
    resolve_symbol_geometry,
)
from cktir_flow.sketch.symbols import render_symbol_svg
from cktir_flow.sketch.types import GRID_STEP, Orient, PlacedSketchElement, SymbolHint

ALL_ORIENTS: tuple[Orient, ...] = ("R0", "MY", "MX", "R90", "R180", "R270")
NEW_AND_UPGRADED_KINDS: tuple[str, ...] = (
    "bsrc",
    "zener",
    "varactor",
    "varicap",
    "tcoil",
    "cswitch",
    "tgate",
    "vcvs",
    "ccvs",
    "vccs",
    "cccs",
)


@pytest.mark.parametrize("kind", NEW_AND_UPGRADED_KINDS)
@pytest.mark.parametrize("orient", ALL_ORIENTS)
def test_new_primitive_symbols_lattice_normals_and_svg(kind: str, orient: Orient) -> None:
    extra = ("CTRL",) if kind in ("varactor", "varicap") else (("CLK",) if kind == "cswitch" else ())
    geom = resolve_symbol_geometry(kind, orient, extra_pins=extra)
    assert geom.pins, f"{kind} should expose pins"
    for pname, (dx, dy) in geom.pins:
        assert dx % GRID_STEP == 0 and dy % GRID_STEP == 0, (kind, orient, pname, (dx, dy))
    assert geom.keepout[0] < geom.keepout[2] and geom.keepout[1] < geom.keepout[3]

    el = PlacedSketchElement(
        ref=f"X_{kind}",
        kind=kind,
        x=100,
        y=100,
        orient=orient,
        pins=tuple((p, (100 + dx, 100 + dy)) for p, (dx, dy) in geom.pins),
        keepout=(100 + geom.keepout[0], 100 + geom.keepout[1], 100 + geom.keepout[2], 100 + geom.keepout[3]),
    )
    for pname, _ in el.pins:
        nx, ny = pin_outward_normal(el, pname)
        assert abs(nx) + abs(ny) == 1, (kind, orient, pname, (nx, ny))

    svg = render_symbol_svg(el)
    root = ET.fromstring(svg)
    assert root.tag == "g"
    assert "non-scaling-stroke" not in svg


def test_controlled_sources_render_textbook_diamond_not_vswitch() -> None:
    for kind in ("vcvs", "ccvs", "vccs", "cccs"):
        geom = resolve_symbol_geometry(kind, "R0")
        el = PlacedSketchElement("E1", kind, 100, 100, "R0", tuple((p, (100 + dx, 100 + dy)) for p, (dx, dy) in geom.pins), geom.keepout)
        svg = render_symbol_svg(el)
        assert 'points="0,-12 12,0 0,12 -12,0"' in svg
        if kind in ("vccs", "cccs"):
            assert 'points="0,7 -3,2 3,2"' in svg
        else:
            assert "M -2.5 -4.5 L 2.5 -4.5" in svg


def test_terminal_outward_normals_under_orientations() -> None:
    p_r0 = PlacedSketchElement("vin", "port", 40, 100, "R0", (("P", (40, 100)),), (34, 94, 46, 106))
    p_my = PlacedSketchElement("vout", "port", 160, 100, "MY", (("P", (160, 100)),), (154, 94, 166, 106))
    vdd = PlacedSketchElement("VDD", "power", 100, 40, "R0", (("P", (100, 40)),), (94, 34, 106, 46))
    gnd = PlacedSketchElement("VSS", "ground", 100, 200, "R0", (("P", (100, 200)),), (94, 194, 106, 206))
    assert pin_outward_normal(p_r0, "P") == (1, 0)
    assert pin_outward_normal(p_my, "P") == (-1, 0)
    assert pin_outward_normal(vdd, "P") == (0, 1)
    assert pin_outward_normal(gnd, "P") == (0, -1)


@pytest.mark.parametrize(
    ("hint", "left", "right"),
    [
        ("opamp", ("INP", "INN"), ("OUT",)),
        ("ota", ("INP", "INN"), ("OUTP", "OUTN")),
        ("comp", ("INN", "INP"), ("OUT",)),
        ("gm", ("IN",), ("OUT",)),
        ("gm_diff", ("INP", "INN"), ("OUTP", "OUTN")),
    ],
)
@pytest.mark.parametrize("orient", ALL_ORIENTS)
def test_macro_symbol_hints_all_d4_poses(hint: SymbolHint, left: tuple[str, ...], right: tuple[str, ...], orient: Orient) -> None:
    layout = SimpleNamespace(left_inputs=left, left_controls=(), right_outputs=right, top_power=("VDD",), bottom_ground_neg=("VSS",))
    geom = resolve_subckt_geometry(layout, orient, symbol_hint=hint)
    assert geom.effective_hint == hint
    for _pname, (dx, dy) in geom.pins:
        assert dx % GRID_STEP == 0 and dy % GRID_STEP == 0
    pin_sides = tuple((p, "left") for p in left) + tuple((p, "right") for p in right) + (("VDD", "top"), ("VSS", "bottom"))
    el = PlacedSketchElement(
        ref=f"X_{hint}",
        kind="subckt",
        x=200,
        y=200,
        orient=orient,
        pins=tuple((p, (200 + dx, 200 + dy)) for p, (dx, dy) in geom.pins),
        keepout=(200 + geom.keepout[0], 200 + geom.keepout[1], 200 + geom.keepout[2], 200 + geom.keepout[3]),
        is_instance=True,
        module_name=hint.upper(),
        pin_sides=pin_sides,
        symbol_hint=geom.effective_hint,
    )
    for pname, _ in el.pins:
        nx, ny = pin_outward_normal(el, pname)
        assert abs(nx) + abs(ny) == 1
    svg = render_symbol_svg(el)
    assert ET.fromstring(svg).tag == "g"
    if hint in ("gm", "gm_diff"):
        assert ">g<tspan" in svg
    if hint == "comp":
        assert "M -5 5 L 1 5 L 1 -5 L 7 -5" in svg


def test_macro_symbol_hint_falls_back_to_box_on_pin_count_mismatch() -> None:
    layout = SimpleNamespace(left_inputs=("A", "B", "C"), left_controls=(), right_outputs=("Y",), top_power=(), bottom_ground_neg=())
    geom = resolve_subckt_geometry(layout, "R0", symbol_hint="opamp")
    assert geom.effective_hint == "box"
    assert len(geom.pins) == 4
