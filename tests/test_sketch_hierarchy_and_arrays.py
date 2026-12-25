"""Wave 2A tests: hierarchical module.instances and folded arrays in sketch/."""
from __future__ import annotations

from pathlib import Path

import pytest
from cktir import audit_svg_connectivity, load_design

from cktir_flow.layer_a.bus import fold_module_arrays
from cktir_flow.layer_a.subckt_symbol import classify_subckt_pins
from cktir_flow.sketch import (
    PlaceSpec,
    SketchGeometryLock,
    SketchSpec,
    StubSpec,
    audit_sketch_lock,
    compile_sketch,
    extract_synthesis_priors,
    render_sketch_svg,
)
from cktir_flow.sketch.geom_table import resolve_subckt_geometry
from conftest import host_benchmarks_dir


def _has_pr0a_svg_audit() -> bool:
    from cktir.schematic import _audit

    return hasattr(_audit, "_vis_label")


def _bench_path(*parts: str) -> Path | None:
    root = host_benchmarks_dir()
    if root is None:
        return None
    cand = root.joinpath(*parts)
    return cand if cand.is_file() else None


def _stub_all_instances_spec(mod, *, spacing_x: int = 320, spacing_y: int = 420) -> SketchSpec:
    """Place every instance in a wide non-overlapping grid with short outward net stubs."""
    m = fold_module_arrays(mod)
    names = sorted(m.instances)
    cols = max(1, min(3, len(names)))
    places: list[PlaceSpec] = []
    stubs: list[StubSpec] = []
    for idx, name in enumerate(names):
        col, row = idx % cols, idx // cols
        cx, cy = 200 + col * spacing_x, 200 + row * spacing_y
        places.append(PlaceSpec(name, "R0", at=(cx, cy)))
    lock_tmp, _ = compile_sketch(m, SketchSpec(m.name, places=tuple(places)))
    for el in lock_tmp.elements:
        if not el.is_instance:
            continue
        inst = m.instances[el.ref]
        sides = dict(el.pin_sides)
        for pname, _ in el.pins:
            net = inst.pin_bindings.get(pname, "")
            if net:
                direction = {"left": "left", "right": "right", "top": "up", "bottom": "down"}[sides.get(pname, "left")]
                stubs.append(StubSpec(el.ref, pname, net, direction, 20))
    return SketchSpec(m.name, places=tuple(places), stubs=tuple(stubs))


def test_resolve_subckt_geometry_all_orients_on_lattice() -> None:
    layout = classify_subckt_pins(
        {"VIP": "vp", "VIN": "vn", "CLK": "clk", "VOP": "op", "VON": "on", "VDD": "VDD", "VSS": "VSS"},
        module_name="STRONGARM_COMP",
        power_rails={"VDD"},
        ground_rails={"VSS"},
    )
    for orient in ("R0", "MY", "R90", "R180", "R270", "MX"):
        g = resolve_subckt_geometry(layout, orient)
        assert g.kind == "subckt"
        assert g.keepout[2] - g.keepout[0] >= 60
        assert g.keepout[3] - g.keepout[1] >= 60
        for _, (px, py) in g.pins:
            assert px % 10 == 0 and py % 10 == 0
        for v in g.keepout:
            assert v % 10 == 0


def test_sar_adc_8b_top_hierarchy_roundtrip_and_audit() -> None:
    path = _bench_path("sar_adc", "sar_adc_top.ckt.json")
    if path is None:
        pytest.skip("SAR_ADC_8B_TOP benchmark not available")
    mod = load_design(path).root
    priors = extract_synthesis_priors(mod)
    assert len(priors["instances"]) == 7
    assert "XCOMP" in priors["instances"]

    spec = _stub_all_instances_spec(mod, spacing_x=420, spacing_y=720)
    lock, comp_v = compile_sketch(mod, spec)
    assert comp_v == ()
    assert len(lock.elements) == 7
    assert all(e.is_instance for e in lock.elements)

    # Lockfile JSON round-trip preserves instance metadata
    lock2 = SketchGeometryLock.from_dict(lock.to_dict())
    assert all(e.is_instance and e.module_name and e.pin_sides for e in lock2.elements)

    viols = audit_sketch_lock(mod, lock2)
    assert viols == (), viols

    # v1 geometry plan export keeps all 7 instances
    plan = lock2.to_v1_geometry_plan()
    assert len(plan.placements) == 7

    compiled = render_sketch_svg(mod, lock2)
    assert compiled.svg.count('class="subckt"') == 7
    for el in lock2.elements:
        for pname, _ in el.pins:
            assert (f"inst:{el.ref}", pname) in compiled.pin_coords

    if _has_pr0a_svg_audit():
        rep = audit_svg_connectivity(compiled, mod)
        assert rep.passed is True, (rep.opens, rep.shorts, rep.floating_ports)


def test_vector_bus_thick_lead_and_folded_arrays_parity() -> None:
    from cktir.model import Instance, Module, Port

    mod = Module(
        name="BUS_BLOCK_TOP",
        ports={
            "DIN<0:3>": Port("DIN<0:3>", "in"),
            "DOUT<0:3>": Port("DOUT<0:3>", "out"),
            "VDD": Port("VDD", "inout", category="power"),
            "VSS": Port("VSS", "inout", category="power"),
        },
        instances={
            "XREG": Instance("XREG", "REG4", {"D": "DIN<0:3>", "Q": "DOUT<0:3>", "VDD": "VDD", "VSS": "VSS"}),
        },
    )
    priors = extract_synthesis_priors(mod)
    assert "XREG" in priors["instances"]
    assert "arrays" in priors

    spec = SketchSpec(
        "BUS_BLOCK_TOP",
        places=(PlaceSpec("XREG", "R0", at=(200, 200)),),
        stubs=(
            StubSpec("XREG", "D", "DIN<0:3>", "left", 20),
            StubSpec("XREG", "Q", "DOUT<0:3>", "right", 20),
            StubSpec("XREG", "VDD", "VDD", "up", 20),
            StubSpec("XREG", "VSS", "VSS", "down", 20),
        ),
    )
    lock, comp_v = compile_sketch(mod, spec)
    assert comp_v == ()
    assert audit_sketch_lock(mod, lock) == ()
    compiled = render_sketch_svg(mod, lock)
    assert 'stroke-width="2.2"' in compiled.svg
    assert ("inst:XREG", "D") in compiled.pin_coords


def test_m7_compact_inv_buf_gate_symbols_and_repeat_spec() -> None:
    """PR-M7-2: compact 40x30 inv/buf gate symbols and RepeatSpec slice expansion on 10*Z^2."""
    from cktir.model import Instance, Module, Port

    from cktir_flow.sketch.pipeline import sketch_spec_from_dict
    from cktir_flow.sketch.types import RepeatSpec

    mod = Module(
        name="INV_CHAIN_TOP",
        ports={
            "din": Port("din", "in", "signal"),
            "dout": Port("dout", "out", "signal"),
            "VDD": Port("VDD", "inout", "power"),
            "VSS": Port("VSS", "inout", "power"),
        },
        instances={
            "XI0": Instance("XI0", "INVX1", {"A": "din", "Y": "n1", "VDD": "VDD", "VSS": "VSS"}),
            "XI1": Instance("XI1", "INVX1", {"A": "n1", "Y": "dout", "VDD": "VDD", "VSS": "VSS"}),
        },
    )
    spec = sketch_spec_from_dict({
        "module_name": "INV_CHAIN_TOP",
        "repeats": [{"id": "chain", "refs": ["XI0", "XI1"], "start_x": 100, "start_y": 100, "dx": 80, "dy": 0, "orient": "R0", "symbol_hint": "inv"}],
        "routes": [{"net": "n1", "kind": "direct", "a": ["XI0", "Y"], "b": ["XI1", "A"]}],
        "stubs": [
            {"ref": "XI0", "pin": "A", "net": "din", "direction": "left", "length": 20},
            {"ref": "XI1", "pin": "Y", "net": "dout", "direction": "right", "length": 20},
        ],
        "rails": [
            {"net": "VDD", "role": "power", "y": 40, "x_span": [60, 220], "marker_x": 140, "taps": [["XI0", "VDD"], ["XI1", "VDD"]]},
            {"net": "VSS", "role": "ground", "y": 160, "x_span": [60, 220], "marker_x": 140, "taps": [["XI0", "VSS"], ["XI1", "VSS"]]},
        ],
    })
    assert len(spec.repeats) == 1 and isinstance(spec.repeats[0], RepeatSpec)
    lock, viols = compile_sketch(mod, spec)
    assert viols == ()
    assert audit_sketch_lock(mod, lock, check_port_terminals=True) == ()
    xi0 = next(e for e in lock.elements if e.ref == "XI0")
    xi1 = next(e for e in lock.elements if e.ref == "XI1")
    assert xi0.symbol_hint == "inv" and xi1.x - xi0.x == 80
    assert dict(xi0.pins)["A"] == (80, 100) and dict(xi0.pins)["Y"] == (120, 100)
    svg = render_sketch_svg(mod, lock).svg
    assert svg.count("<polygon") >= 2 and '<circle cx="13" cy="0" r="3"' in svg
