"""Tests for Milestone M18 Wave 1B — 10*Z^2-locked whitespace compactor (compact.py)."""
from __future__ import annotations

from cktir.model import Device, Module, Port

from cktir_flow.sketch.compact import CompactResult, compact_sketch_spec
from cktir_flow.sketch.guard import audit_sketch_lock
from cktir_flow.sketch.types import (
    BranchSpec,
    MirrorSpec,
    PlaceSpec,
    RailSpec,
    RouteSpec,
    SketchSpec,
    StubSpec,
)


def _make_sparse_diff_pair_module() -> tuple[Module, SketchSpec]:
    """Sparse 4-MOS diff-pair + active load with oversized whitespace gaps."""
    mod = Module(
        name="sparse_diff_pair",
        ports={
            "VDD": Port(name="VDD", direction="inout"),
            "VSS": Port(name="VSS", direction="inout"),
            "VINP": Port(name="VINP", direction="in"),
            "VINN": Port(name="VINN", direction="in"),
            "VOUT": Port(name="VOUT", direction="out"),
        },
        devices={
            "M1": Device(ref="M1", kind="nmos", variant="nfet", pins={"D": "n1", "G": "VINP", "S": "VSS", "B": "VSS"}),
            "M2": Device(ref="M2", kind="nmos", variant="nfet", pins={"D": "VOUT", "G": "VINN", "S": "VSS", "B": "VSS"}),
            "M3": Device(ref="M3", kind="pmos", variant="pfet", pins={"D": "n1", "G": "n1", "S": "VDD", "B": "VDD"}),
            "M4": Device(ref="M4", kind="pmos", variant="pfet", pins={"D": "VOUT", "G": "n1", "S": "VDD", "B": "VDD"}),
        },
    )
    spec = SketchSpec(
        module_name="sparse_diff_pair",
        branches=(
            BranchSpec(id="left", items=("M3", "M1"), axis_x=100, top_y=120, gap=60, orients=("R0", "R0")),
        ),
        mirrors=(
            MirrorSpec(id="right", source_id="left", symmetry_x=400, ref_map=(("M3", "M4"), ("M1", "M2"))),
        ),
        rails=(
            RailSpec(net="VDD", role="power", y=40, x_span=(60, 740), marker_x=400, taps=(("M3", "S"), ("M4", "S"))),
            RailSpec(net="VSS", role="ground", y=380, x_span=(60, 740), marker_x=400, taps=(("M1", "S"), ("M2", "S"))),
        ),
        routes=(
            RouteSpec(net="n1", kind="diode", diode_ref="M3", diode_side="inner"),
            RouteSpec(net="n1", kind="auto_net", taps=(("M3", "D"), ("M3", "G"), ("M4", "G"), ("M1", "D"))),
            RouteSpec(net="VOUT", kind="auto_net", taps=(("M4", "D"), ("M2", "D"))),
        ),
        stubs=(
            StubSpec(ref="M1", pin="G", net="VINP", direction="left", length=20),
            StubSpec(ref="M2", pin="G", net="VINN", direction="right", length=20),
            StubSpec(ref="M4", pin="D", net="VOUT", direction="right", length=20),
        ),
    )
    return mod, spec


def test_compact_improves_utilization_preserves_mirror_symmetry_and_10z2() -> None:
    mod, spec = _make_sparse_diff_pair_module()
    res = compact_sketch_spec(mod, spec, min_col_gap=30, min_row_gap=30, max_aspect_ratio=2.8)
    assert isinstance(res, CompactResult)
    assert res.committed is True
    assert res.after_util > res.before_util
    assert res.after_crossings <= res.before_crossings
    assert audit_sketch_lock(mod, res.lock, check_port_terminals=True, check_signal_continuity=True) == ()

    # Mirror symmetry invariant: x_left + x_right == 2 * symmetry_x on 10*Z^2
    elems = {e.ref: e for e in res.lock.elements}
    sym_x = res.spec.mirrors[0].symmetry_x
    assert sym_x % 10 == 0
    assert elems["M1"].x + elems["M2"].x == 2 * sym_x
    assert elems["M3"].x + elems["M4"].x == 2 * sym_x
    # Branch coaxial alignment preserved
    assert elems["M1"].x == elems["M3"].x
    assert elems["M2"].x == elems["M4"].x
    for e in res.lock.elements:
        assert e.x % 10 == 0 and e.y % 10 == 0


def test_compact_rolls_back_on_initial_violations() -> None:
    mod, spec = _make_sparse_diff_pair_module()
    bad_spec = SketchSpec(
        module_name=spec.module_name,
        places=(
            PlaceSpec(ref="M1", at=(100, 100)),
            PlaceSpec(ref="M2", at=(100, 100)),
            PlaceSpec(ref="M3", at=(100, 100)),
            PlaceSpec(ref="M4", at=(100, 100)),
        ),
    )
    res = compact_sketch_spec(mod, bad_spec)
    assert res.committed is False
    assert res.reason == "initial_violations"
    assert res.spec == bad_spec


def test_compact_remaps_explicit_ortho_vias_monotonically() -> None:
    mod = Module(
        name="sparse_res_chain",
        ports={"IN": Port(name="IN", direction="in"), "OUT": Port(name="OUT", direction="out")},
        devices={
            "R1": Device(ref="R1", kind="res", variant="ideal", pins={"P": "IN", "N": "mid"}),
            "R2": Device(ref="R2", kind="res", variant="ideal", pins={"P": "mid", "N": "OUT"}),
        },
    )
    spec = SketchSpec(
        module_name="sparse_res_chain",
        places=(
            PlaceSpec(ref="R1", orient="R90", at=(100, 120)),
            PlaceSpec(ref="R2", orient="R90", at=(500, 120)),
        ),
        routes=(
            RouteSpec(net="mid", kind="ortho", a=("R1", "N"), b=("R2", "P"), via=((300, 120),)),
        ),
        stubs=(
            StubSpec(ref="R1", pin="P", net="IN", direction="left", length=20),
            StubSpec(ref="R2", pin="N", net="OUT", direction="right", length=20),
        ),
    )
    res = compact_sketch_spec(mod, spec, min_col_gap=30, min_row_gap=30)
    assert res.committed is True
    assert res.after_util > res.before_util
    assert res.after_aspect < res.before_aspect
    assert audit_sketch_lock(mod, res.lock, check_port_terminals=True, check_signal_continuity=True) == ()
    elems = {e.ref: e for e in res.lock.elements}
    via_x = res.spec.routes[0].via[0][0]
    assert elems["R1"].x < via_x < elems["R2"].x
    assert via_x % 10 == 0
