"""Wave 1C tests: positive control + injected counterexamples for all 5 GuardViolation codes."""
from __future__ import annotations

from cktir import parse_design_dict

from cktir_flow.sketch.geom_table import resolve_symbol_geometry
from cktir_flow.sketch.guard import audit_sketch_lock
from cktir_flow.sketch.types import PlacedSketchElement, RailSpec, SketchGeometryLock


def _make_module():
    doc = {
        "$schema": "cktir/v0.2",
        "module": "GUARD_STAGE",
        "ports": {"vin": "in", "vout": "out", "VDD": "inout", "VSS": "inout"},
        "devices": {
            "M1": "nmos (vout vin VSS B=VSS) w=2u l=180n",
            "R1": "res (VDD vout) 10k",
        },
    }
    return parse_design_dict(doc).root


def _mk_el(ref: str, kind: str, cx: int, cy: int) -> PlacedSketchElement:
    g = resolve_symbol_geometry(kind, "R0")
    return PlacedSketchElement(
        ref=ref, kind=kind, x=cx, y=cy, orient="R0",
        pins=tuple((p, (cx + dx, cy + dy)) for p, (dx, dy) in g.pins),
        keepout=(cx + g.keepout[0], cy + g.keepout[1], cx + g.keepout[2], cy + g.keepout[3]),
    )


def _clean_lock() -> SketchGeometryLock:
    return SketchGeometryLock(
        module_name="GUARD_STAGE",
        elements=(_mk_el("R1", "res", 100, 80), _mk_el("M1", "nmos", 90, 140)),
        wires=(
            ("vout", ((100, 100, 100, 120),)),
            ("VDD", ((80, 40, 120, 40), (100, 40, 100, 60))),
            ("VSS", ((80, 180, 120, 180), (100, 160, 100, 180))),
        ),
        rails=(RailSpec("VDD", "power", 40, (80, 120), 100), RailSpec("VSS", "ground", 180, (80, 120), 100)),
        implicit_ties=(("M1", "B", "VSS"),),
    )


def test_guard_positive_control_zero_violations() -> None:
    mod = _make_module()
    lock = _clean_lock()
    assert audit_sketch_lock(mod, lock) == ()


def test_guard_off_lattice_coord() -> None:
    mod = _make_module()
    bad = SketchGeometryLock(
        module_name="GUARD_STAGE",
        elements=(_mk_el("R1", "res", 105, 80), _mk_el("M1", "nmos", 90, 140)),
    )
    codes = {v.code for v in audit_sketch_lock(mod, bad)}
    assert "OFF_LATTICE_COORD" in codes


def test_guard_keepout_collision() -> None:
    mod = _make_module()
    bad = SketchGeometryLock(
        module_name="GUARD_STAGE",
        elements=(_mk_el("R1", "res", 100, 120), _mk_el("M1", "nmos", 90, 140)),
    )
    viols = [v for v in audit_sketch_lock(mod, bad) if v.code == "KEEP_OUT_COLLISION"]
    assert viols and set(viols[0].refs) == {"R1", "M1"}


def test_guard_foreign_body_or_pin_crossing() -> None:
    mod = _make_module()
    base = _clean_lock()
    bad = SketchGeometryLock(
        module_name=base.module_name,
        elements=base.elements,
        wires=(*base.wires, ("vin", ((60, 80, 140, 80),))),  # slices directly through R1 body
        rails=base.rails,
        implicit_ties=base.implicit_ties,
    )
    viols = [v for v in audit_sketch_lock(mod, bad) if v.code == "FOREIGN_BODY_OR_PIN_CROSSING"]
    assert viols and "R1" in viols[0].refs


def test_guard_undeclared_wire_short_or_tap() -> None:
    mod = _make_module()
    base = _clean_lock()
    bad = SketchGeometryLock(
        module_name=base.module_name,
        elements=base.elements,
        wires=(*base.wires, ("vin", ((100, 100, 100, 120),))),  # colinear overlap with vout
        rails=base.rails,
        implicit_ties=base.implicit_ties,
    )
    viols = [v for v in audit_sketch_lock(mod, bad) if v.code == "UNDECLARED_WIRE_SHORT_OR_TAP"]
    assert viols and set(viols[0].refs) == {"vout", "vin"}


def test_guard_svs_net_diff_open() -> None:
    mod = _make_module()
    base = _clean_lock()
    # Drop vout wire -> R1.N and M1.D are disconnected
    bad = SketchGeometryLock(
        module_name=base.module_name,
        elements=base.elements,
        wires=tuple((n, s) for n, s in base.wires if n != "vout"),
        rails=base.rails,
        implicit_ties=base.implicit_ties,
    )
    viols = [v for v in audit_sketch_lock(mod, bad) if v.code == "SVS_NET_DIFF"]
    assert viols and "vout" in viols[0].message


def test_guard_missing_port_terminal_flags_only_connected_non_rail_ports() -> None:
    from cktir_flow.sketch.priors import extract_synthesis_priors

    doc = {
        "$schema": "cktir/v0.2",
        "module": "PORT_GUARD_STAGE",
        "ports": {"vin": "in", "vout": "out", "unused_aux": "in", "VDD": "inout", "VSS": "inout"},
        "devices": {
            "M1": "nmos (vout vin VSS B=VSS) w=2u l=180n",
            "R1": "res (VDD vout) 10k",
        },
    }
    mod = parse_design_dict(doc).root
    lock = _clean_lock()
    # Backward-compatible default does not fail existing minimal locks without stubs.
    assert audit_sketch_lock(mod, lock) == ()
    # Opt-in port coverage flags connected signal ports (vin, vout) but ignores rails (VDD/VSS) & unused_aux.
    viols = audit_sketch_lock(mod, lock, check_port_terminals=True)
    missing = {v.refs[0] for v in viols if v.code == "MISSING_PORT_TERMINAL"}
    assert missing == {"vin", "vout"}
    # Adding stubs for vin and vout clears all MISSING_PORT_TERMINAL violations.
    with_stubs = SketchGeometryLock(
        module_name=lock.module_name,
        elements=lock.elements,
        wires=lock.wires,
        rails=lock.rails,
        implicit_ties=lock.implicit_ties,
        stubs=(
            ("vin", (70, 140), (50, 140)),
            ("vout", (100, 110), (120, 110)),
        ),
    )
    assert [v for v in audit_sketch_lock(mod, with_stubs, check_port_terminals=True) if v.code == "MISSING_PORT_TERMINAL"] == []
    # Priors explicitly list connected non-rail ports requiring stubs.
    priors = extract_synthesis_priors(mod)
    assert priors["required_port_stubs"] == ["vin", "vout"]


def test_m8_audit_sketch_aesthetics_and_area_utilization() -> None:
    """PR-M8-1: verify all 4 non-blocking aesthetic warnings and canonical area utilization."""
    from dataclasses import replace

    from cktir import parse_design_dict

    from cktir_flow.sketch.compiler import compile_sketch
    from cktir_flow.sketch.guard import audit_sketch_aesthetics, compute_sketch_area_utilization
    from cktir_flow.sketch.types import (
        BranchSpec,
        LabelPlacement,
        MarkerSpec,
        PlaceSpec,
        RailSpec,
        RouteSpec,
        SketchGeometryLock,
        SketchSpec,
        StubSpec,
    )

    assert compute_sketch_area_utilization(SketchGeometryLock("EMPTY")) == 0.0

    doc = {
        "$schema": "cktir/v0.2",
        "module": "AESTHETIC_TEST",
        "ports": {"vin": "in signal", "vout": "out signal", "VDD": "inout power", "VSS": "inout power"},
        "devices": {
            "M1": "nmos (n1 vin VSS B=VSS) w=2u l=180n",
            "M2": "nmos (n1 n1 VSS B=VSS) w=2u l=180n",
            "M3": "nmos (vout n1 VSS B=VSS) w=2u l=180n",
        },
    }
    mod = parse_design_dict(doc).root
    # 1. Ragged ground floor + duplicate port stub + dangling 10px label tick + crowded labels
    bad_spec = SketchSpec(
        module_name="AESTHETIC_TEST",
        places=(
            PlaceSpec("M1", "R0", at=(100, 120)),
            PlaceSpec("M2", "R0", at=(200, 140)),
            PlaceSpec("M3", "R0", at=(300, 160)),
        ),
        routes=(RouteSpec("n1", "ortho", a=("M1", "D"), b=("M2", "D"), via=((110, 80), (210, 80))),),
        stubs=(
            StubSpec("M1", "G", "vin", "left", 20),
            StubSpec("M2", "G", "vin", "left", 20),
            StubSpec("M1", "D", "n1", "up", 10),
        ),
        markers=(
            MarkerSpec("M1", "S", "VSS", "ground", "down", 10),
            MarkerSpec("M2", "S", "VSS", "ground", "down", 10),
            MarkerSpec("M3", "S", "VSS", "ground", "down", 10),
        ),
    )
    bad_lock, _ = compile_sketch(mod, bad_spec)
    crowded_lock = replace(
        bad_lock,
        labels=(
            LabelPlacement("M1", "M1", "device", 100, 100, "start", (100, 90, 120, 105)),
            LabelPlacement("M2", "M2", "device", 121, 100, "start", (121, 90, 141, 105)),
        ),
    )
    codes = {w.code for w in audit_sketch_aesthetics(mod, crowded_lock)}
    assert {"CROWDED_LABELS", "DANGLING_LABEL_TICK", "DUPLICATE_PORT_STUB", "RAGGED_GROUND_FLOOR"} <= codes
    util = compute_sketch_area_utilization(bad_lock)
    assert 0.0 < util <= 1.0

    # 2. Clean dual-rail layout returns zero aesthetic warnings
    clean_spec = SketchSpec(
        module_name="AESTHETIC_TEST",
        branches=(
            BranchSpec("b1", ("M1",), axis_x=100, top_y=100),
            BranchSpec("b2", ("M2",), axis_x=200, top_y=100),
            BranchSpec("b3", ("M3",), axis_x=300, top_y=100),
        ),
        rails=(RailSpec("VSS", "ground", 160, (80, 320), 200, taps=(("M1", "S"), ("M2", "S"), ("M3", "S"))),),
        routes=(RouteSpec("n1", "ortho", a=("M1", "D"), b=("M2", "D"), via=((100, 60), (200, 60)), label=True),),
        stubs=(
            StubSpec("M1", "G", "vin", "left", 20),
            StubSpec("M3", "D", "vout", "right", 20),
        ),
    )
    clean_lock, _ = compile_sketch(mod, clean_spec)
    assert audit_sketch_aesthetics(mod, clean_lock) == ()


def test_m8_patch_sketch_spec_upsert_remove_and_validation() -> None:
    """PR-M8-1: patch_sketch_spec applies deterministic upsert/remove without mutating base."""
    import pytest

    from cktir_flow.sketch.pipeline import patch_sketch_spec
    from cktir_flow.sketch.types import PlaceSpec, RailSpec, RouteSpec, SketchSpec, StubSpec

    base = SketchSpec(
        module_name="PATCH_TEST",
        places=(PlaceSpec("M1", "R0", at=(100, 100)), PlaceSpec("M2", "MY", at=(200, 100))),
        rails=(RailSpec("VDD", "power", 40, (80, 220), 150, taps=(("M1", "S"),)),),
        routes=(RouteSpec("n1", "direct", a=("M1", "D"), b=("M2", "D")),),
        stubs=(StubSpec("M1", "G", "vin", "left", 20), StubSpec("M2", "G", "vout", "right", 20)),
    )
    patched = patch_sketch_spec(
        base,
        {
            "upsert": {
                "places": [{"ref": "M1", "orient": "MY", "at": [120, 100]}],
                "stubs": [{"ref": "M2", "pin": "D", "net": "n2", "direction": "up", "length": 20}],
            },
            "remove": {
                "places": ["M2"],
                "stubs": [["M2", "G", "vout"]],
                "routes": [0],
            },
        },
    )
    assert len(base.places) == 2 and base.places[0].orient == "R0"  # base untouched
    assert len(patched.places) == 1 and patched.places[0].orient == "MY" and patched.places[0].at == (120, 100)
    assert patched.routes == ()
    assert [(s.ref, s.pin, s.net) for s in patched.stubs] == [("M1", "G", "vin"), ("M2", "D", "n2")]
    assert patched.rails == base.rails

    with pytest.raises(ValueError):
        patch_sketch_spec(base, {"bogus": {}})
    with pytest.raises(ValueError):
        patch_sketch_spec(base, {"upsert": {"unknown_coll": []}})


def test_audit_sketch_lock_flags_primitive_vs_subckt_instance_mismatch() -> None:
    """Issue #253 invariant: lockfile primitive vs IR subckt instance mismatch must fail SVS_NET_DIFF."""
    from dataclasses import replace

    from cktir.model import Instance, Module, Port

    from cktir_flow.sketch.guard import audit_sketch_lock
    from cktir_flow.sketch.types import PlacedSketchElement, SketchGeometryLock

    mod = Module(
        name="SUBCKT_PARITY_TEST",
        ports={
            "a": Port("a", "inout", "signal"),
            "b": Port("b", "inout", "signal"),
            "vss": Port("vss", "inout", "power"),
        },
        instances={
            "Xrzero": Instance("Xrzero", "r5k_wrap", {"a": "a", "b": "b", "sub": "vss"}),
        },
    )
    bad_el = PlacedSketchElement(
        ref="Xrzero",
        kind="res",
        x=100,
        y=100,
        orient="R90",
        pins=(("P", (80, 100)), ("N", (120, 100))),
        keepout=(80, 92, 120, 108),
        is_instance=False,
        module_name="",
    )
    bad_lock = SketchGeometryLock("SUBCKT_PARITY_TEST", elements=(bad_el,))
    viols = audit_sketch_lock(mod, bad_lock)
    assert any(v.code == "SVS_NET_DIFF" and "Xrzero" in v.refs and "subckt instance" in v.message for v in viols)

    wrong_mod_el = replace(bad_el, kind="subckt", is_instance=True, module_name="wrong_subckt")
    wrong_mod_lock = SketchGeometryLock("SUBCKT_PARITY_TEST", elements=(wrong_mod_el,))
    viols2 = audit_sketch_lock(mod, wrong_mod_lock)
    assert any(v.code == "SVS_NET_DIFF" and "Xrzero" in v.refs and "mismatches IR module" in v.message for v in viols2)


def test_audit_sketch_lock_allows_4pin_mos_wrapper_but_rejects_polarity_mismatch() -> None:
    """4-pin MOSFET passthrough wrappers (e.g., serdes_nfet) may render as MOSFET symbols; polarity mismatch must fail."""
    from cktir.model import Instance, Module, Port

    from cktir_flow.sketch.guard import audit_sketch_lock
    from cktir_flow.sketch.types import PlacedSketchElement, SketchGeometryLock

    mod = Module(
        name="MOS_WRAPPER_TEST",
        ports={
            "d": Port("d", "inout", "signal"),
            "g": Port("g", "inout", "signal"),
            "s": Port("s", "inout", "signal"),
            "vss": Port("vss", "inout", "power"),
        },
        instances={
            "Xbd": Instance("Xbd", "serdes_nfet", {"P1": "d", "P2": "g", "P3": "s", "P4": "vss"}),
        },
    )
    ok_el = PlacedSketchElement(
        ref="Xbd", kind="nmos", x=100, y=100, orient="R0",
        pins=(("D", (110, 80)), ("G", (80, 100)), ("S", (110, 120))),
        keepout=(80, 80, 110, 120), is_instance=False, module_name="",
    )
    ok_viols = audit_sketch_lock(mod, SketchGeometryLock("MOS_WRAPPER_TEST", elements=(ok_el,)))
    assert not any(v.code == "SVS_NET_DIFF" and "Xbd" in v.refs for v in ok_viols)

    bad_el = PlacedSketchElement(
        ref="Xbd", kind="pmos", x=100, y=100, orient="R0",
        pins=(("D", (110, 80)), ("G", (80, 100)), ("S", (110, 120))),
        keepout=(80, 80, 110, 120), is_instance=False, module_name="",
    )
    bad_viols = audit_sketch_lock(mod, SketchGeometryLock("MOS_WRAPPER_TEST", elements=(bad_el,)))
    assert any(v.code == "SVS_NET_DIFF" and "Xbd" in v.refs for v in bad_viols)
