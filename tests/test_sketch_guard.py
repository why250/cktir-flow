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
