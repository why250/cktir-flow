"""Wave 0B tests: relational sketch types, lockfile round-trip, and 10*Z^2 geometry table."""
from __future__ import annotations

import pytest

from cktir_flow.sketch import (
    GRID_STEP,
    BranchSpec,
    GuardViolation,
    LabelPlacement,
    MirrorSpec,
    Orient,
    PlacedSketchElement,
    PlaceSpec,
    RailSpec,
    RouteSpec,
    SketchGeometryLock,
    SketchSpec,
    StubSpec,
    resolve_symbol_geometry,
)

ALL_ORIENTS: tuple[Orient, ...] = ("R0", "MY", "R90", "R180", "R270", "MX")
ALL_KINDS: tuple[str, ...] = ("nmos", "pmos", "npn", "pnp", "res", "cap", "ind", "diode", "vsrc", "isrc", "port", "power", "ground")


@pytest.mark.parametrize("kind", ALL_KINDS)
@pytest.mark.parametrize("orient", ALL_ORIENTS)
def test_resolve_symbol_geometry_all_pins_exact_on_lattice(kind: str, orient: Orient) -> None:
    geom = resolve_symbol_geometry(kind, orient)
    assert geom.pins
    for pname, (px, py) in geom.pins:
        assert px % GRID_STEP == 0, f"{kind}@{orient}.{pname} x={px} off 10*Z^2"
        assert py % GRID_STEP == 0, f"{kind}@{orient}.{pname} y={py} off 10*Z^2"
    x1, y1, x2, y2 = geom.keepout
    assert x1 < x2 and y1 < y2


def test_mos_eccentricity_and_passive_orientation_invariants() -> None:
    nmos_r0 = dict(resolve_symbol_geometry("nmos", "R0").pins)
    nmos_my = dict(resolve_symbol_geometry("nmos", "MY").pins)
    assert nmos_r0 == {"D": (10, -20), "G": (-20, 0), "S": (10, 20)}
    assert nmos_my == {"D": (-10, -20), "G": (20, 0), "S": (-10, 20)}

    nmos_bulk = dict(resolve_symbol_geometry("nmos", "R0", explicit_bulk=True).pins)
    assert nmos_bulk["B"] == (20, 0)

    res_v = dict(resolve_symbol_geometry("res", "R0").pins)
    res_h = dict(resolve_symbol_geometry("res", "R90").pins)
    assert res_v == {"P": (0, -20), "N": (0, 20)}
    assert res_h == {"P": (-20, 0), "N": (20, 0)}


def test_sketch_geometry_lock_roundtrip_and_v1_plan_conversion() -> None:
    nmos_g = resolve_symbol_geometry("nmos", "R0")
    el = PlacedSketchElement(
        ref="M1",
        kind="nmos",
        x=90,
        y=160,
        orient="R0",
        pins=tuple((p, (90 + dx, 160 + dy)) for p, (dx, dy) in nmos_g.pins),
        keepout=(90 + nmos_g.keepout[0], 160 + nmos_g.keepout[1], 90 + nmos_g.keepout[2], 160 + nmos_g.keepout[3]),
        cohort="diff_pair",
    )
    lock = SketchGeometryLock(
        module_name="OTA_5T",
        elements=(el,),
        wires=(("v_out", ((100, 140, 100, 100),)),),
        junctions=(("v_out", (100, 120)),),
        stubs=(("v_bp", (70, 80), (50, 80)),),
        rails=(RailSpec(net="VDD", role="power", y=40, x_span=(60, 220), marker_x=140, taps=(("M2", "S"),)),),
        labels=(LabelPlacement(owner="M1", text="M1", role="device", x=112, y=156, anchor="start", bbox=(112, 146, 130, 160)),),
        implicit_ties=(("M1", "B", "VSS"),),
        viewbox=(0, 0, 260, 240),
    )
    raw = lock.to_dict()
    assert SketchGeometryLock.from_dict(raw) == lock

    v1 = lock.to_v1_geometry_plan()
    assert v1.geometry_plan_version == 1
    assert v1.module_name == "OTA_5T"
    assert v1.grid_step == 10.0
    assert "M1" in v1.placements
    assert v1.placements["M1"].x == 90.0 and v1.placements["M1"].y == 160.0
    assert v1.wires["v_out"] == ((100.0, 140.0, 100.0, 100.0),)
    assert v1.power_rails == frozenset({"VDD"})


def test_sketch_spec_and_guard_violation_dataclasses() -> None:
    spec = SketchSpec(
        module_name="DEMO",
        branches=(BranchSpec(id="b1", items=("M1", "M2"), axis_x=100, top_y=60),),
        mirrors=(MirrorSpec(id="b2", source_id="b1", symmetry_x=160, ref_map=(("M1", "M3"),)),),
        places=(PlaceSpec(ref="C1", orient="R90", align_pin=("P", "M1", "D", 20, 0)),),
        rails=(RailSpec(net="VSS", role="ground", y=220, x_span=(60, 260), marker_x=160),),
        routes=(RouteSpec(net="v_fb", kind="corridor", a=("M1", "D"), b=("C1", "P"), side="top", pad_grids=4, max_bends=4),),
        stubs=(StubSpec(ref="M2", pin="G", net="v_bp", direction="left", length=20),),
    )
    assert spec.routes[0].kind == "corridor"
    v = GuardViolation(code="OFF_LATTICE_COORD", message="off-grid", refs=("M1",), coords=(95, 160), hint="snap to 10")
    assert v.code == "OFF_LATTICE_COORD"
