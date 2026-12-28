"""Wave 1A & textbook-v1 contract tests: 10*Z^2 symbols, typography, unified labels, markers, and zero-trust SVG audit."""
from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest
from cktir import audit_svg_connectivity, parse_design_dict

from cktir_flow.sketch.compiler import compile_sketch
from cktir_flow.sketch.geom_table import resolve_symbol_geometry
from cktir_flow.sketch.guard import audit_sketch_lock
from cktir_flow.sketch.labels import format_math_text_svg, solve_cohort_labels, split_math_identifier
from cktir_flow.sketch.render_svg import render_sketch_svg
from cktir_flow.sketch.symbols import render_symbol_svg
from cktir_flow.sketch.types import (
    GRID_STEP,
    BranchSpec,
    MarkerSpec,
    PlacedSketchElement,
    PlaceSpec,
    RailSpec,
    RouteSpec,
    SketchGeometryLock,
    SketchSpec,
    StubSpec,
)


@pytest.mark.parametrize(
    ("raw", "role", "expected"),
    [
        ("XM3C", "device", ("M", "3C")),
        ("M1", "device", ("M", "1")),
        ("R_f", "device", ("R", "f")),
        ("XMBC", "device", ("M", "BC")),
        ("XMS1", "device", ("M", "S1")),
        ("XMB1", "device", ("M", "B1")),
        ("XMT", "device", ("M", "T")),
        ("XR1", "device", ("R", "1")),
        ("Xind", "device", ("X", "ind")),
        ("Xeq0", "device", ("X", "eq0")),
        ("Xcas", "device", ("X", "cas")),
        ("XLDO", "device", ("X", "LDO")),
        ("CC", "device", ("C", "C")),
        ("CBB", "device", ("C", "BB")),
        ("RCP", "device", ("R", "CP")),
        ("v_bp", "net", ("v", "bp")),
        ("vinp", "port", ("v", "inp")),
        ("VDD", "power", ("V", "DD")),
        ("v_out", "port", ("v", "out")),
        ("clk", "net", ("clk", "")),
        ("phi", "port", ("phi", "")),
        ("b0", "net", ("b", "0")),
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
        assert 'stroke-linecap="round"' not in frag
        assert 'stroke-linecap="butt"' in frag
        node = ET.fromstring(frag)
        assert node.tag == "g"
        for _, (dx, dy) in geom.pins:
            assert (100 + dx) % GRID_STEP == 0 and (100 + dy) % GRID_STEP == 0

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
    assert {by_owner["M1"].anchor, by_owner["M2"].anchor} == {"start", "end"}
    assert lock.elements == (el_l, el_r)


def _has_pr0a_svg_audit() -> bool:
    from cktir.schematic import _audit

    return hasattr(_audit, "_vis_label")


def _assert_textbook_svg_contract(svg: str) -> None:
    assert 'stroke-linecap="round"' not in svg
    assert 'font-family="serif"' not in svg
    assert 'stroke-linecap="butt"' in svg
    assert 'stroke-linejoin="miter"' in svg
    root = ET.fromstring(svg)
    for elem in root.iter():
        if elem.tag.endswith("text"):
            has_dy_tspan = any(c.tag.endswith("tspan") and "dy" in c.attrib for c in elem)
            if has_dy_tspan:
                assert elem.attrib.get("text-anchor") == "start"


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
    _assert_textbook_svg_contract(compiled.svg)
    if _has_pr0a_svg_audit():
        rep = audit_svg_connectivity(compiled, mod)
        assert rep.passed is True, (rep.opens, rep.shorts, rep.floating_ports)
    root = ET.fromstring(compiled.svg)
    wires_g = next(el for el in root if el.attrib.get("class") == "wires")
    dots = [c for c in wires_g if c.tag.endswith("circle")]
    dot_pts = {(c.attrib["cx"], c.attrib["cy"]) for c in dots}
    assert ("100", "120") in dot_pts  # v_out T-junction
    assert ("100", "200") in dot_pts  # VSS ground-bus T-tap keeps solder dot
    assert ("100", "40") not in dot_pts and ("200", "40") not in dot_pts  # thick VDD power-rail T-taps are dotless (M15 G2)
    assert ("170", "80") in dot_pts  # diode-tie + stub T-junction at M3.G


@pytest.mark.skipif(not _has_pr0a_svg_audit(), reason="Requires cktir PR-0A (<tspan> & theme-neutral SVG audit)")
def test_local_markers_roundtrip_and_guard_to_svg_audit_parity() -> None:
    doc = {
        "$schema": "cktir/v0.2",
        "module": "LOCAL_MARKER_CS",
        "ports": {"vin": "in signal", "vout": "out signal", "vbp": "in signal", "VDD": "inout power", "VSS": "inout power"},
        "devices": {
            "XMT": "nmos (vout vin VSS B=VSS) w=2u l=180n",
            "XMBC": "pmos (vout vbp VDD B=VDD) w=4u l=180n",
        },
    }
    mod = parse_design_dict(doc).root
    spec = SketchSpec(
        module_name="LOCAL_MARKER_CS",
        branches=(BranchSpec("main", ("XMBC", "XMT"), axis_x=100, top_y=60, gap=20),),
        places=(PlaceSpec("vin", "R0", at=(40, 140)), PlaceSpec("vout", "MY", at=(150, 110))),
        routes=(
            RouteSpec("vin", "direct", a=("vin", "P"), b=("XMT", "G")),
            RouteSpec("vout", "direct", a=(100, 110), b=("vout", "P")),
        ),
        stubs=(StubSpec("XMBC", "G", "vbp", "left", 20),),
        markers=(
            MarkerSpec("XMBC", "S", "VDD", "power", "up", 10),
            MarkerSpec("XMT", "S", "VSS", "ground", "down", 10),
        ),
    )
    lock, comp_viols = compile_sketch(mod, spec)
    assert comp_viols == ()
    assert audit_sketch_lock(mod, lock) == ()

    # Lockfile round-trip preserves markers
    lock_rt = SketchGeometryLock.from_dict(lock.to_dict())
    assert lock_rt.markers == lock.markers
    assert len(lock_rt.markers) == 2

    # Unified label solver covers all roles (device, port, stub, marker)
    labels = solve_cohort_labels(lock_rt)
    owners = {lb.owner for lb in labels}
    assert {"XMBC", "XMT", "port:vin", "port:vout", "stub:0", "marker:0"} <= owners
    assert "marker:1" not in owners  # Option B: single-ground ground-flag omits repeated VSS text

    # Guard == () => audit_svg_connectivity.passed == True
    compiled = render_sketch_svg(mod, lock_rt)
    _assert_textbook_svg_contract(compiled.svg)
    assert 'class="power-flag"' in compiled.svg
    assert 'class="ground-flag"' in compiled.svg
    rep = audit_svg_connectivity(compiled, mod)
    assert rep.passed is True, (rep.opens, rep.shorts, rep.floating_ports)


def test_analog_pmos_has_no_gate_bubble_and_bold_textbook_typography() -> None:
    el = PlacedSketchElement("XM3", "pmos", 100, 100, "R0")
    pmos_svg = render_symbol_svg(el)
    assert "<circle" not in pmos_svg  # pure analog textbook PMOS: source arrow only, no digital bubble
    assert "<polygon" in pmos_svg
    txt = format_math_text_svg("XM3C", "device", x=120, y=100, anchor="start")
    assert 'font-weight="700"' in txt


def test_guard_catches_inward_stub_crossing_own_device_body() -> None:
    doc = {
        "$schema": "cktir/v0.2",
        "module": "STUB_BODY_CHECK",
        "ports": {"vin": "in signal", "vout": "out signal", "VDD": "inout power", "VSS": "inout power"},
        "devices": {"M1": "nmos (vout vin VSS B=VSS) w=2u l=180n"},
    }
    mod = parse_design_dict(doc).root
    # M1 is R0 (gate on left at x=70); a 'right' stub goes inward across M1 body!
    bad_spec = SketchSpec(
        "STUB_BODY_CHECK",
        branches=(BranchSpec("b", ("M1",), axis_x=100, top_y=60),),
        stubs=(StubSpec("M1", "G", "vin", "right", 20),),
    )
    lock, _ = compile_sketch(mod, bad_spec)
    viols = audit_sketch_lock(mod, lock)
    assert any(v.code == "FOREIGN_BODY_OR_PIN_CROSSING" and "M1" in v.refs for v in viols)


def test_route_midpoint_label_and_passive_value_sublabel() -> None:
    doc = {
        "$schema": "cktir/v0.2",
        "module": "RC_LABELED",
        "ports": {"vin": "in signal", "vout": "out signal", "VSS": "inout power"},
        "devices": {
            "R1": "res (vin vout) value=10k",
            "C1": "cap (vout VSS) value=2pF",
        },
    }
    mod = parse_design_dict(doc).root
    spec = SketchSpec(
        "RC_LABELED",
        places=(
            PlaceSpec("vin", "R0", at=(40, 80)),
            PlaceSpec("R1", "R90", at=(100, 80)),
            PlaceSpec("C1", "R0", at=(160, 120)),
            PlaceSpec("vout", "MY", at=(210, 80)),
        ),
        routes=(
            RouteSpec("vin", "direct", a=("vin", "P"), b=("R1", "P")),
            RouteSpec("vout", "ortho", a=("R1", "N"), b=("vout", "P"), label=True),
            RouteSpec("vout", "direct", a=(160, 80), b=("C1", "P")),
        ),
        markers=(MarkerSpec("C1", "N", "VSS", "ground", "down", 10),),
    )
    lock, comp_viols = compile_sketch(mod, spec)
    assert comp_viols == ()
    assert audit_sketch_lock(mod, lock) == ()
    assert len(lock.route_labels) == 1
    assert lock.route_labels[0][0] == "vout"
    compiled = render_sketch_svg(mod, lock)
    assert "10k&#937;" in compiled.svg and "Ω" not in compiled.svg
    assert "2pF" in compiled.svg
    assert 'font-weight="700"' in compiled.svg


def test_port_stub_emits_hollow_circle_while_internal_stub_omits_it() -> None:
    doc = {
        "$schema": "cktir/v0.2",
        "module": "PORT_STUB_CHECK",
        "ports": {"vin": "in signal", "vout": "out signal", "VSS": "inout power"},
        "devices": {
            "R1": "res (vin n_mid) value=1k",
            "R2": "res (n_mid vout) value=1k",
        },
    }
    mod = parse_design_dict(doc).root
    spec = SketchSpec(
        "PORT_STUB_CHECK",
        places=(PlaceSpec("R1", "R90", at=(100, 100)), PlaceSpec("R2", "R90", at=(220, 100))),
        stubs=(
            StubSpec("R1", "P", "vin", "left", 20),
            StubSpec("R1", "N", "n_mid", "right", 20),
            StubSpec("R2", "P", "n_mid", "left", 20),
            StubSpec("R2", "N", "vout", "right", 20),
        ),
    )
    lock, comp_viols = compile_sketch(mod, spec)
    assert comp_viols == ()
    assert audit_sketch_lock(mod, lock) == ()
    compiled = render_sketch_svg(mod, lock)
    _assert_textbook_svg_contract(compiled.svg)
    # Exactly 2 external port stubs (vin, vout) get hollow port-terminal circles; internal n_mid stubs do not.
    assert compiled.svg.count('class="port-terminal"') == 2
    if _has_pr0a_svg_audit():
        rep = audit_svg_connectivity(compiled, mod)
        assert rep.passed is True, (rep.opens, rep.shorts, rep.floating_ports)


def test_solve_cohort_labels_avoids_intra_cohort_mirrored_overlap() -> None:
    from cktir_flow.sketch.labels import count_label_collisions, solve_cohort_labels
    from cktir_flow.sketch.types import BranchSpec, MirrorSpec

    doc = {
        "$schema": "cktir/v0.2",
        "module": "TIGHT_PAIR",
        "ports": {"VDD": "inout", "VSS": "inout"},
        "devices": {
            "M1": "nmos (d1 g1 VSS B=VSS) w=2u l=180n",
            "M2": "nmos (d2 g2 VSS B=VSS) w=2u l=180n",
        },
    }
    mod = parse_design_dict(doc).root
    # Tight symmetry axis where inner slots of M1/M2 collide if intra-cohort overlap is ignored.
    spec = SketchSpec(
        "TIGHT_PAIR",
        branches=(BranchSpec("left", ("M1",), axis_x=100, top_y=60, gap=20, orients=("MY",)),),
        mirrors=(MirrorSpec("right", "left", symmetry_x=120, ref_map=(("M1", "M2"),)),),
    )
    lock, viols = compile_sketch(mod, spec)
    assert viols == ()
    labels = solve_cohort_labels(lock, port_nets=frozenset(mod.ports))
    ll, lw = count_label_collisions(lock, labels, port_nets=frozenset(mod.ports))
    assert ll == 0 and lw == 0


def test_solve_cohort_labels_stepped_fallback_clears_stub_wire_collision() -> None:
    from cktir_flow.sketch.labels import count_label_collisions, solve_cohort_labels
    from cktir_flow.sketch.types import BranchSpec, MirrorSpec, RouteSpec

    doc = {
        "$schema": "cktir/v0.2",
        "module": "STUB_NEAR_WIRE",
        "ports": {"vop": "out", "von": "out", "VDD": "inout", "VSS": "inout"},
        "devices": {
            "MP1": "pmos (vop von VDD B=VDD) w=4u l=180n",
            "MP2": "pmos (von vop VDD B=VDD) w=4u l=180n",
            "MN1": "nmos (vop von VSS B=VSS) w=2u l=180n",
            "MN2": "nmos (von vop VSS B=VSS) w=2u l=180n",
        },
    }
    mod = parse_design_dict(doc).root
    spec = SketchSpec(
        "STUB_NEAR_WIRE",
        branches=(BranchSpec("left", ("MP1", "MN1"), axis_x=100, top_y=60, gap=20),),
        mirrors=(MirrorSpec("right", "left", symmetry_x=160, ref_map=(("MP1", "MP2"), ("MN1", "MN2"))),),
        routes=(
            RouteSpec("vop", "direct", a=("MP1", "D"), b=("MN1", "D")),
            RouteSpec("von", "direct", a=("MP2", "D"), b=("MN2", "D")),
        ),
        stubs=(
            StubSpec("MP1", "D", "vop", "left", 20),
            StubSpec("MP2", "D", "von", "right", 20),
        ),
    )
    lock, viols = compile_sketch(mod, spec)
    assert viols == ()
    labels = solve_cohort_labels(lock, port_nets=frozenset(mod.ports))
    ll, lw = count_label_collisions(lock, labels, port_nets=frozenset(mod.ports))
    assert ll == 0 and lw == 0


def test_count_label_collisions_detects_injected_overlap_and_wire_hit() -> None:
    from cktir_flow.sketch.labels import count_label_collisions
    from cktir_flow.sketch.types import LabelPlacement, SketchGeometryLock

    lock = SketchGeometryLock(
        module_name="COLLISION_CHECK",
        wires=(("net1", ((0, 50, 100, 50),)),),
    )
    overlapping = (
        LabelPlacement("a", "M1", "device", 20, 50, "start", (20, 40, 40, 55)),
        LabelPlacement("b", "M2", "device", 30, 50, "start", (30, 40, 50, 55)),
    )
    ll, lw = count_label_collisions(lock, overlapping)
    assert ll == 1 and lw == 2


def test_apply_label_overrides_supports_dx_dy_and_rejects_malformed() -> None:
    from cktir_flow.sketch.pipeline import apply_label_overrides
    from cktir_flow.sketch.types import LabelPlacement

    lock = SketchGeometryLock(
        module_name="OV_TEST",
        elements=(PlacedSketchElement("M1", "nmos", 100, 100, "R0"),),
        wires=(("vout", ((100, 80, 140, 80),)),),
        labels=(LabelPlacement(owner="M1", text="M1", role="device", x=120, y=100, anchor="start", bbox=(120, 88, 142, 105)),),
    )
    shifted = apply_label_overrides(lock, {"M1": {"dx": 10, "dy": -10, "anchor": "middle"}})
    assert shifted.labels[0].x == 130 and shifted.labels[0].y == 90 and shifted.labels[0].anchor == "middle"
    assert shifted.wires == lock.wires and shifted.elements == lock.elements

    abs_moved = apply_label_overrides(lock, {"M1": {"x": 200, "y": 50}})
    assert (abs_moved.labels[0].x, abs_moved.labels[0].y) == (200, 50)

    with pytest.raises(ValueError):
        apply_label_overrides(lock, {"M1": {"bogus": 1}})
    with pytest.raises(ValueError):
        apply_label_overrides(lock, {"M1": {"dx": 5, "anchor": "center"}})


def test_replay_skips_label_solver_byte_identically_and_handles_partial_locks(monkeypatch: pytest.MonkeyPatch) -> None:
    """PR-M6-1: complete lockfile (including single-ground Option B) skips solve_cohort_labels byte-identically."""
    from dataclasses import replace

    import cktir_flow.sketch.render_svg as render_mod

    doc = {
        "$schema": "cktir/v0.2",
        "module": "REPLAY_FASTPATH",
        "ports": {"vin": "in signal", "vout": "out signal", "vbp": "in signal", "VDD": "inout power", "VSS": "inout power"},
        "devices": {
            "XMT": "nmos (vout vin VSS B=VSS) w=2u l=180n",
            "XMBC": "pmos (vout vbp VDD B=VDD) w=4u l=180n",
        },
    }
    mod = parse_design_dict(doc).root
    spec = SketchSpec(
        module_name="REPLAY_FASTPATH",
        branches=(BranchSpec("main", ("XMBC", "XMT"), axis_x=100, top_y=60, gap=20),),
        places=(PlaceSpec("vin", "R0", at=(40, 140)), PlaceSpec("vout", "MY", at=(150, 110))),
        routes=(
            RouteSpec("vin", "direct", a=("vin", "P"), b=("XMT", "G"), label=True),
            RouteSpec("vout", "direct", a=(100, 110), b=("vout", "P")),
        ),
        stubs=(StubSpec("XMBC", "G", "vbp", "left", 20),),
        markers=(
            MarkerSpec("XMBC", "S", "VDD", "power", "up", 10),
            MarkerSpec("XMT", "S", "VSS", "ground", "down", 10),
        ),
    )
    lock, viols = compile_sketch(mod, spec)
    assert viols == ()
    lock = replace(lock, labels=solve_cohort_labels(lock, port_nets=frozenset(mod.ports)))
    compiled_ref = render_sketch_svg(mod, lock)
    assert any(lp.owner == "route:0" for lp in lock.labels)
    assert all(lp.owner != "marker:1" for lp in lock.labels)  # single-ground Option B

    # (a) Forced re-solve baseline (empty labels) vs fast-path replay must be byte-identical
    forced_svg = render_sketch_svg(mod, replace(lock, labels=())).svg
    assert forced_svg == compiled_ref.svg

    # (b) Complete single-ground lockfile hits fast path without invoking solve_cohort_labels
    def _boom(*_args, **_kwargs):
        raise AssertionError("solve_cohort_labels must not run on complete lockfile replay")

    monkeypatch.setattr(render_mod, "solve_cohort_labels", _boom)
    fast_svg = render_sketch_svg(mod, lock).svg
    assert fast_svg == compiled_ref.svg
    monkeypatch.undo()

    # (c) Empty labels, strict subset, and missing route:0 all fall back cleanly without KeyError
    assert render_sketch_svg(mod, replace(lock, labels=())).svg == compiled_ref.svg
    subset = tuple(lp for lp in lock.labels if lp.owner != "stub:0")
    assert render_sketch_svg(mod, replace(lock, labels=subset)).svg
    no_route = tuple(lp for lp in lock.labels if not lp.owner.startswith("route:"))
    assert render_sketch_svg(mod, replace(lock, labels=no_route)).svg == compiled_ref.svg


def test_m7_port_circle_dedup_and_legacy_lockfile_compat() -> None:
    """PR-M7-2: at most one port-terminal circle per external port net; legacy 3-tuple lockfiles stay valid."""
    doc = {
        "$schema": "cktir/v0.2",
        "module": "IREF_DEDUP",
        "ports": {"iref": "in signal", "vout": "out signal", "VDD": "inout power", "VSS": "inout power"},
        "devices": {
            "MB1": "nmos (iref iref VSS B=VSS) w=2u l=180n",
            "MT": "nmos (vout iref VSS B=VSS) w=2u l=180n",
            "ML": "pmos (vout vout VDD B=VDD) w=4u l=180n",
        },
    }
    mod = parse_design_dict(doc).root
    spec = SketchSpec(
        module_name="IREF_DEDUP",
        branches=(
            BranchSpec("b1", ("MB1",), axis_x=100, top_y=120),
            BranchSpec("b2", ("ML", "MT"), axis_x=220, top_y=60, gap=20),
        ),
        rails=(
            RailSpec("VDD", "power", 40, (80, 260), 170, taps=(("ML", "S"),)),
            RailSpec("VSS", "ground", 220, (80, 260), 170, taps=(("MB1", "S"), ("MT", "S"))),
        ),
        routes=(RouteSpec("vout", "diode", diode_ref="ML"),),
        stubs=(
            StubSpec("MB1", "D", "iref", "up", 20),
            StubSpec("MB1", "G", "iref", "left", 20),
            StubSpec("MT", "G", "iref", "left", 20),
            StubSpec("MT", "D", "vout", "right", 20),
        ),
    )
    lock, viols = compile_sketch(mod, spec)
    assert viols == ()
    assert audit_sketch_lock(mod, lock, check_port_terminals=True) == ()
    svg = render_sketch_svg(mod, lock).svg
    # 3 stubs on iref -> exactly 1 port-terminal circle for iref + 1 for vout = 2 total
    assert svg.count('class="port-terminal"') == 2

    # Legacy pre-M7 lockfile dict (without stub_port_circles / symbol_hint) loads and renders identically
    d = lock.to_dict()
    d.pop("stub_port_circles", None)
    for e in d["elements"]:
        e.pop("symbol_hint", None)
    lock_legacy = SketchGeometryLock.from_dict(d)
    assert render_sketch_svg(mod, lock_legacy).svg == svg

    # Explicit show_port_circle=False suppresses circle even for a single stub
    spec_no_circle = SketchSpec(
        module_name=spec.module_name, branches=spec.branches, rails=spec.rails, routes=spec.routes,
        stubs=(
            StubSpec("MB1", "D", "iref", "up", 20, show_port_circle=False),
            StubSpec("MB1", "G", "iref", "left", 20, show_port_circle=True),
            StubSpec("MT", "G", "iref", "left", 20),
            StubSpec("MT", "D", "vout", "right", 20),
        ),
    )
    lock2, _ = compile_sketch(mod, spec_no_circle)
    svg2 = render_sketch_svg(mod, lock2).svg
    assert svg2.count('class="port-terminal"') == 2


def test_m7_serdes_primitives_diode_sub_ties_mutual_and_vswitch() -> None:
    """PR-M7-2: diode A/K (+ P/N alias), SUB/DNW/ISO implicit ties, zero-pin mutual, and 4-pin vswitch on 10*Z^2."""
    from cktir.model import Device, Module, Port

    mod = Module(
        name="SERDES_PRIMS",
        ports={
            "in0": Port("in0", "in", "signal"),
            "out0": Port("out0", "out", "signal"),
            "ctrl": Port("ctrl", "in", "signal"),
            "VSS": Port("VSS", "inout", "power"),
        },
        devices={
            "D1": Device("D1", "diode", "d", {"A": "in0", "K": "out0", "SUB": "VSS"}),
            "S1": Device("S1", "vswitch", "sw", {"P": "out0", "N": "VSS", "CP": "ctrl", "CN": "VSS"}),
            "K1": Device("K1", "mutual", "k", {}),
        },
    )
    spec = SketchSpec(
        module_name="SERDES_PRIMS",
        places=(
            PlaceSpec("D1", "R0", at=(100, 100)),
            PlaceSpec("S1", "R0", at=(200, 100)),
            PlaceSpec("K1", "R0", at=(300, 100)),
        ),
        routes=(
            RouteSpec("out0", "ortho", a=("D1", "K"), b=("S1", "P"), via=((100, 140), (150, 140), (150, 60), (200, 60))),
        ),
        stubs=(
            StubSpec("D1", "A", "in0", "up", 20),
            StubSpec("S1", "CP", "ctrl", "left", 20),
        ),
        markers=(
            MarkerSpec("S1", "N", "VSS", "ground", "down", 10),
            MarkerSpec("S1", "CN", "VSS", "ground", "left", 10),
        ),
    )
    lock, viols = compile_sketch(mod, spec)
    assert viols == ()
    assert ("D1", "SUB", "VSS") in lock.implicit_ties
    assert audit_sketch_lock(mod, lock) == ()
    svg = render_sketch_svg(mod, lock).svg
    assert 'data-ref="D1"' in svg and 'data-ref="S1"' in svg and 'data-ref="K1"' in svg
    assert 'stroke-dasharray="2,2"' in svg  # vswitch control arrow

    # Diode P/N alias also compiles cleanly via canonical A/K mapping
    mod_pn = Module(
        name="DIODE_PN",
        ports={"in0": Port("in0", "in", "signal"), "VSS": Port("VSS", "inout", "power")},
        devices={"D2": Device("D2", "diode", "d", {"P": "in0", "N": "VSS", "DNW": "VSS"})},
    )
    spec_pn = SketchSpec(
        module_name="DIODE_PN",
        places=(PlaceSpec("D2", "R0", at=(100, 100)),),
        stubs=(StubSpec("D2", "P", "in0", "up", 20),),
        markers=(MarkerSpec("D2", "N", "VSS", "ground", "down", 10),),
    )
    lock_pn, viols_pn = compile_sketch(mod_pn, spec_pn)
    assert viols_pn == () and ("D2", "DNW", "VSS") in lock_pn.implicit_ties
    assert audit_sketch_lock(mod_pn, lock_pn) == ()


def test_subckt_box_header_avoids_top_pin_and_clamps_long_name() -> None:
    el_top = PlacedSketchElement(
        ref="Xind",
        kind="subckt",
        x=100,
        y=100,
        orient="R0",
        pins=(("pa", (60, 100)), ("pb", (140, 100)), ("ct", (100, 70))),
        keepout=(60, 70, 140, 130),
        is_instance=True,
        module_name="serdes_ind_oct_10g_center_tap",
        pin_sides=(("pa", "left"), ("pb", "right"), ("ct", "top")),
    )
    svg_top = render_symbol_svg(el_top)
    assert 'y="2.5"' in svg_top  # vertically centered away from top pin label at y=-16
    assert 'font-size="5.5"' in svg_top
    assert "…</text>" in svg_top

    el_plain = PlacedSketchElement(
        ref="Xldo",
        kind="subckt",
        x=100,
        y=100,
        orient="R0",
        pins=(("in", (60, 100)), ("out", (140, 100))),
        keepout=(60, 70, 140, 130),
        is_instance=True,
        module_name="LDO",
        pin_sides=(("in", "left"), ("out", "right")),
    )
    svg_plain = render_symbol_svg(el_plain)
    assert 'y="-19"' in svg_plain
    assert 'font-size="8"' in svg_plain
    assert ">LDO</text>" in svg_plain


def test_passive_value_text_filters_pdk_geometry_and_spice_templates() -> None:
    from cktir.model import Device

    from cktir_flow.sketch.render_svg import _passive_value_text

    assert _passive_value_text(Device("R1", "res", "r", {"P": "a", "N": "b"}, params={"r": "10k"})) == "10kΩ"
    assert _passive_value_text(Device("C1", "cap", "c", {"P": "a", "N": "b"}, params={"c": "2p"})) == "2pF"
    assert _passive_value_text(Device("L1", "ind", "l", {"P": "a", "N": "b"}, params={"l": "1.2n"})) == "1.2nH"
    assert _passive_value_text(Device("C2", "cap", "sky130_fd_pr__cap_mim_m3_1", {"P": "a", "N": "b"}, params={"l": "32", "w": "32", "mult": "1"})) == ""
    assert _passive_value_text(Device("R2", "res", "sky130_fd_pr__res_high_po", {"P": "a", "N": "b"}, params={"l": "{l_rload}", "w": "0.35"})) == ""
    assert _passive_value_text(Device("C3", "cap", "c", {"P": "a", "N": "b"}, params={"c": "{c_l}"})) == ""


def test_subckt_box_header_clears_middle_side_pin_label() -> None:
    el = PlacedSketchElement(
        ref="Xind",
        kind="subckt",
        x=540,
        y=220,
        orient="R0",
        pins=(("ct", (500, 220)), ("p", (540, 190)), ("n", (530, 250)), ("sub", (550, 250))),
        keepout=(500, 190, 580, 250),
        is_instance=True,
        module_name="vco5g_ind_oct_2n5_pdk",
        pin_sides=(("ct", "left"), ("p", "top"), ("n", "bottom"), ("sub", "bottom")),
    )
    svg = render_symbol_svg(el)
    assert 'y="2.5"' in svg
    assert 'x="0"' not in svg.split("</text>")[0]  # shifted right to clear left-edge 'ct' label
    assert "…</text>" in svg
