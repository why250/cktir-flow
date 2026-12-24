"""Wave 1A tests: 10*Z^2 symbols, typography character-preservation, cohort labels, and monochrome SVG audit."""
from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest
from cktir import audit_svg_connectivity, parse_design_dict

from cktir_flow.sketch.geom_table import resolve_symbol_geometry
from cktir_flow.sketch.labels import solve_cohort_labels, split_math_identifier
from cktir_flow.sketch.render_svg import render_sketch_svg
from cktir_flow.sketch.symbols import render_symbol_svg
from cktir_flow.sketch.types import GRID_STEP, PlacedSketchElement, RailSpec, SketchGeometryLock


@pytest.mark.parametrize(
    ("raw", "role", "expected"),
    [
        ("XM3C", "device", ("M", "3C")),
        ("M1", "device", ("M", "1")),
        ("R_f", "device", ("R", "f")),
        ("v_bp", "net", ("v", "bp")),
        ("vinp", "port", ("v", "inp")),
        ("VDD", "power", ("V", "DD")),
        ("v_out", "port", ("v", "out")),
    ],
)
def test_split_math_identifier_and_character_preservation(raw: str, role: str, expected: tuple[str, str]) -> None:
    stem, sub = split_math_identifier(raw, role)  # type: ignore[arg-type]
    assert (stem, sub) == expected
    if role in ("net", "port", "power"):
        assert raw.replace("_", "") == (stem + sub).replace("_", "")


def test_render_symbol_svg_all_kinds_and_implicit_bulk() -> None:
    for kind in ("nmos", "pmos", "npn", "pnp", "res", "cap", "ind", "diode", "vsrc", "isrc", "port", "power", "ground"):
        geom = resolve_symbol_geometry(kind, "R0")
        el = PlacedSketchElement(ref=f"U_{kind}", kind=kind, x=100, y=100, orient="R0", pins=geom.pins, keepout=geom.keepout)
        frag = render_symbol_svg(el, tooltip=f"{kind} params")
        node = ET.fromstring(frag)
        assert node.tag == "g"
        for _, (dx, dy) in geom.pins:
            assert (100 + dx) % GRID_STEP == 0 and (100 + dy) % GRID_STEP == 0

    # Default NMOS omits bulk path; explicit_bulk=True adds M -4 0 L 20 0
    g_def = render_symbol_svg(PlacedSketchElement("M1", "nmos", 100, 100, "R0", explicit_bulk=False))
    g_blk = render_symbol_svg(PlacedSketchElement("M1", "nmos", 100, 100, "R0", explicit_bulk=True))
    assert "M -4 0 L 20 0" not in g_def
    assert "M -4 0 L 20 0" in g_blk


def test_cohort_labels_symmetric_and_strict_locality() -> None:
    g_l = resolve_symbol_geometry("nmos", "R0")
    g_r = resolve_symbol_geometry("nmos", "MY")
    el_l = PlacedSketchElement(
        "M1", "nmos", 90, 120, "R0",
        pins=tuple((p, (90 + dx, 120 + dy)) for p, (dx, dy) in g_l.pins),
        keepout=(70, 100, 106, 140), cohort="diff",
    )
    el_r = PlacedSketchElement(
        "M2", "nmos", 210, 120, "MY",
        pins=tuple((p, (210 + dx, 120 + dy)) for p, (dx, dy) in g_r.pins),
        keepout=(194, 100, 230, 140), cohort="diff",
    )
    lock = SketchGeometryLock(module_name="DIFF", elements=(el_l, el_r), wires=(("v_tail", ((100, 140, 200, 140),)),))
    labels = solve_cohort_labels(lock)
    assert len(labels) == 2
    by_owner = {lb.owner: lb for lb in labels}
    # Mirrored cohort picks opposite symmetric anchors (start vs end)
    assert {by_owner["M1"].anchor, by_owner["M2"].anchor} == {"start", "end"}
    # Strict locality: input lock elements & wires are immutable and untouched
    assert lock.elements == (el_l, el_r)



def _has_pr0a_svg_audit() -> bool:
    from cktir.schematic import _audit

    return hasattr(_audit, "_vis_label")


@pytest.mark.skipif(not _has_pr0a_svg_audit(), reason="Requires cktir PR-0A (<tspan> & theme-neutral SVG audit)")
def test_render_sketch_svg_passes_zero_trust_connectivity_audit() -> None:
    doc = {
        "$schema": "cktir/v0.2",
        "module": "CS_STAGE",
        "ports": {"v_in": "in signal", "v_out": "out signal", "v_bp": "in signal", "VDD": "inout power", "VSS": "inout power"},
        "devices": {
            "M1": "nmos (v_out v_in VSS B=VSS) w=2u l=180n",
            "M2": "pmos (v_out v_bp VDD B=VDD) w=4u l=180n",
            "M3": "pmos (v_bp v_bp VDD B=VDD) w=4u l=180n",
        },
    }
    mod = parse_design_dict(doc).root

    def _mk(ref: str, kind: str, cx: int, cy: int) -> PlacedSketchElement:
        g = resolve_symbol_geometry(kind, "R0")
        return PlacedSketchElement(
            ref=ref, kind=kind, x=cx, y=cy, orient="R0",
            pins=tuple((p, (cx + dx, cy + dy)) for p, (dx, dy) in g.pins),
            keepout=(cx + g.keepout[0], cy + g.keepout[1], cx + g.keepout[2], cy + g.keepout[3]),
        )

    lock = SketchGeometryLock(
        module_name="CS_STAGE",
        elements=(
            _mk("M1", "nmos", 90, 160),
            _mk("M2", "pmos", 90, 80),
            _mk("M3", "pmos", 190, 80),
            PlacedSketchElement("v_in", "port", 40, 160, "R0", (("P", (40, 160)),), (34, 154, 46, 166)),
            PlacedSketchElement("v_out", "port", 140, 120, "MY", (("P", (140, 120)),), (134, 114, 146, 126)),
        ),
        wires=(
            ("v_out", ((100, 100, 100, 140), (100, 120, 140, 120))),
            ("v_in", ((40, 160, 70, 160),)),
            ("v_bp", ((170, 80, 170, 100), (170, 100, 200, 100))),
        ),
        stubs=(("v_bp", (70, 80), (50, 80)), ("v_bp", (170, 80), (150, 80))),
        rails=(
            RailSpec("VDD", "power", 40, (80, 220), 150, taps=(("M2", "S"), ("M3", "S"))),
            RailSpec("VSS", "ground", 200, (80, 120), 100, taps=(("M1", "S"),)),
        ),
        implicit_ties=(("M1", "B", "VSS"), ("M2", "B", "VDD"), ("M3", "B", "VDD")),
    )
    compiled = render_sketch_svg(mod, lock, dc_op={"M1": 1e-4})
    rep = audit_svg_connectivity(compiled, mod)
    assert rep.passed is True, (rep.opens, rep.shorts, rep.floating_ports)
    # Exactly 1 degree-3 junction dot at (100, 120)
    root = ET.fromstring(compiled.svg)
    wires_g = next(el for el in root if el.attrib.get("class") == "wires")
    dots = [c for c in wires_g if c.tag.endswith("circle")]
    assert len(dots) == 1
    assert (dots[0].attrib["cx"], dots[0].attrib["cy"]) == ("100", "120")
