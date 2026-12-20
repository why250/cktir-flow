"""Regression tests for PR-2: SymbolRender pose contract, Bugs #2-#4, and device_catalog."""
from __future__ import annotations

from cktir.model import Device, Module, Port

from cktir_flow.export.canvas_json import DEFAULT_SYMBOL_MAP
from cktir_flow.export.eda_source_v3 import _DEVICE_CLASS_MAP
from cktir_flow.export.rnl import _SPICE_PIN_ORDER
from cktir_flow.layer_a.box import build_device_box
from cktir_flow.layer_a.device_catalog import (
    CANVAS_SYMBOL_MAP,
    EDA_DEVICE_CLASS_MAP,
    IMPLICIT_BULK_PINS,
    SPICE_PIN_ORDER,
)
from cktir_flow.layer_a.primitives import (
    render_device_symbol,
    rerender_symbol,
    symbol_center,
)
from cktir_flow.layer_a.symbols import render_device_box
from cktir_flow.layer_b.p1_topology import run_p1_topology
from cktir_flow.layer_b.p2_symmetry import run_p2_symmetry
from cktir_flow.layer_c.congestion_feedback import widen_congested_columns
from cktir_flow.layer_d.scorer import _IMPLICIT_BULK_PINS


def test_bug2_vertical_two_terminal_zero_drift_on_rerender() -> None:
    """Bug #2: vertical 2-terminal asymmetric bbox must not drift +23px on re-render."""
    res = Device(ref="R1", kind="res", variant="res", pins={"P": "a", "N": "b"}, value="1k")
    sym = render_device_symbol(res, 100.0, 200.0, horizontal=False, swap_pn=True)
    assert sym.cx == 100.0
    assert sym.cy == 200.0
    assert sym.horizontal is False
    assert sym.swap_pn is True
    # Asymmetric bbox has midpoint x=123.0, but symbol_center returns exact anchor (100.0, 200.0)
    assert (sym.bbox[0] + sym.bbox[2]) * 0.5 == 123.0
    assert symbol_center(sym) == (100.0, 200.0)

    re_sym = rerender_symbol(res, sym)
    assert re_sym.cx == 100.0
    assert re_sym.cy == 200.0
    assert re_sym.horizontal is False
    assert re_sym.swap_pn is True
    assert re_sym.pins == sym.pins


def test_bug3_widen_congested_columns_preserves_flip_x_and_swap_pn() -> None:
    """Bug #3: congestion column widening must preserve flip_x and swap_pn via SymbolRender pose."""
    m1 = Device(ref="M1", kind="nmos", variant="nmos", pins={"D": "out", "G": "in", "S": "vss", "B": "vss"})
    r1 = Device(ref="R1", kind="res", variant="res", pins={"P": "vdd", "N": "out"}, value="1k")
    mod = Module(
        name="bug3_test",
        ports={"in": Port(name="in", direction="in"), "out": Port(name="out", direction="out")},
        devices={"M1": m1, "R1": r1},
    )
    placed = {
        "M1": render_device_symbol(m1, 240.0, 200.0, flip_x=True),
        "R1": render_device_symbol(r1, 240.0, 80.0, horizontal=False, swap_pn=True),
    }
    widened = widen_congested_columns(mod, placed, (1,), delta_px=32)
    assert widened["M1"].flip_x is True
    assert widened["M1"].pins["G"][0] > widened["M1"].pins["D"][0]
    assert widened["R1"].horizontal is False
    assert widened["R1"].swap_pn is True
    assert widened["R1"].cx == 280.0


def test_bug4_cross_coupled_pair_registered_in_p1_and_p2_symmetry() -> None:
    """Bug #4: canonical cross_coupled_pair motifs must populate P2 symmetry_pairs."""
    m1 = Device(ref="M1", kind="nmos", variant="nmos", pins={"D": "q", "G": "qb", "S": "vss", "B": "vss"})
    m2 = Device(ref="M2", kind="nmos", variant="nmos", pins={"D": "qb", "G": "q", "S": "vss", "B": "vss"})
    r1 = Device(ref="R1", kind="res", variant="res", pins={"P": "vdd", "N": "q"}, value="1k")
    r2 = Device(ref="R2", kind="res", variant="res", pins={"P": "vdd", "N": "qb"}, value="1k")
    mod = Module(
        name="bug4_latch",
        ports={"q": Port(name="q", direction="out"), "qb": Port(name="qb", direction="out")},
        devices={"M1": m1, "M2": m2, "R1": r1, "R2": r2},
    )
    snap1 = run_p1_topology(mod)
    assert any(m.kind == "cross_coupled_pair" for m in snap1.motifs)
    snap2 = run_p2_symmetry(mod, snap1)
    assert any(
        pair.kind == "cross_coupled_pair" and {pair.left_ref, pair.right_ref} == {"M1", "M2"}
        for pair in snap2.symmetry_pairs
    )


def test_device_catalog_single_source_of_truth_and_box_support() -> None:
    """Export/scorer maps share device_catalog and box/symbols support 4-terminal & mutual."""
    assert DEFAULT_SYMBOL_MAP is CANVAS_SYMBOL_MAP
    assert _DEVICE_CLASS_MAP is EDA_DEVICE_CLASS_MAP
    assert _SPICE_PIN_ORDER is SPICE_PIN_ORDER
    assert _IMPLICIT_BULK_PINS is IMPLICIT_BULK_PINS
    assert SPICE_PIN_ORDER["tcoil"]["CT"] == 3

    e1 = Device(ref="E1", kind="vcvs", variant="vcvs", pins={"P": "outp", "N": "outn", "CP": "inp", "CN": "inn"})
    box_e = build_device_box(e1)
    sym_e = render_device_box(box_e, e1, 160.0, 120.0)
    assert set(sym_e.pins.keys()) == {"CP", "CN", "P", "N"}
    assert sym_e.cx == 160.0 and sym_e.cy == 120.0

    k1 = Device(ref="K1", kind="mutual", variant="mutual", pins={}, value="0.8")
    box_k = build_device_box(k1)
    sym_k = render_device_box(box_k, k1, 200.0, 140.0)
    assert sym_k.pins == {}
    assert sym_k.cx == 200.0 and sym_k.cy == 140.0


def test_trunk_deconflict_emits_same_net_cross_junction_dot() -> None:
    """Interior HxV crossings of the same net must emit a junction dot to avoid opens."""
    from cktir_flow.layer_c.trunk_deconflict import _render_ortho_segments

    segs = [
        (531.0, 268.0, 531.0, 739.0),
        (474.0, 335.0, 541.0, 335.0),
    ]
    svg_lines, _total_len, _bends = _render_ortho_segments(segs, stroke="#0284c7")
    assert any('cx="531.0" cy="335.0"' in line and "<circle" in line for line in svg_lines)


def test_p6_closure_side_jogs_ground_flag_colliding_with_pin() -> None:
    """Ground flags whose default downward bbox hits another pin side-jog cleanly."""
    from cktir_flow.layer_a.primitives import render_device_symbol
    from cktir_flow.layer_b.p6_closure import run_p6_closure
    from cktir_flow.layer_b.snapshot import PassSnapshot

    c1 = Device(ref="C1", kind="cap", variant="cap", pins={"P": "n1", "N": "VSS"}, value="1p")
    c2 = Device(ref="C2", kind="cap", variant="cap", pins={"P": "n2", "N": "VSS"}, value="1p")
    mod = Module(
        name="stacked_caps_gnd",
        ports={
            "n1": Port(name="n1", direction="in"),
            "n2": Port(name="n2", direction="out"),
            "VSS": Port(name="VSS", direction="inout"),
        },
        devices={"C1": c1, "C2": c2},
    )
    s1 = render_device_symbol(c1, 200.0, 140.0, horizontal=False)
    s2 = render_device_symbol(c2, 200.0, 225.0, horizontal=False)
    snap_in = PassSnapshot(
        stage="P4",
        module_name=mod.name,
        ground_rails=("VSS",),
        placed_devs=(("C1", s1), ("C2", s2)),
    )
    snap_out = run_p6_closure(mod, snap_in)
    p2 = s2.pins["P"]
    assert not any(
        ob[0] <= p2[0] <= ob[2] and ob[1] <= p2[1] <= ob[3]
        for ob in snap_out.aux_obstacles
    )
    assert any('x1="200.0" y1="174.0"' in line for line in snap_out.rail_flags_svg)
