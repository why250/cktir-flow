"""Unit tests for PR4 autonomous P0 compaction, dummy-dock anchor guard, and Audit-First bus-bend audit."""
from __future__ import annotations

from types import SimpleNamespace

from cktir.model import Device, Module, Port

from cktir_flow.layer_a.primitives import render_device_symbol
from cktir_flow.layer_b.p4_dummy_dock import _pick_safe_anchor_stub
from cktir_flow.layer_c.visibility_compact import compact_excess_canyons_2d
from cktir_flow.layer_d.semantic_audit import audit_intercolumn_bus_excess_bends


def test_audit_intercolumn_bus_excess_bends_detects_detours_and_ignores_clean_nets() -> None:
    """Audit-First detector flags long-span nets with > max_bends_per_net and skips short/clean nets."""
    segs_by_net = {
        "CLEAN_BUS": [
            (100.0, 100.0, 260.0, 100.0),
            (260.0, 100.0, 260.0, 180.0),
        ],
        "SHORT_ZIGZAG": [
            (100.0, 100.0, 120.0, 100.0),
            (120.0, 100.0, 120.0, 110.0),
            (120.0, 110.0, 140.0, 110.0),
            (140.0, 110.0, 140.0, 120.0),
            (140.0, 120.0, 150.0, 120.0),
        ],
        "EXCESS_BUS": [
            (100.0, 100.0, 160.0, 100.0),
            (160.0, 100.0, 160.0, 140.0),
            (160.0, 140.0, 220.0, 140.0),
            (220.0, 140.0, 220.0, 180.0),
            (220.0, 180.0, 300.0, 180.0),
        ],
    }
    findings = audit_intercolumn_bus_excess_bends(segs_by_net, max_bends_per_net=3, min_span_px=80.0)
    assert findings == (("EXCESS_BUS", 4),)


def test_compact_excess_canyons_2d_reduces_hpwl_and_preserves_symmetry() -> None:
    """2D HPWL-guided visibility compaction closes inter-stage canyons while keeping symmetry pairs rigid."""
    mod = Module(
        name="CANYON_TEST",
        kind="subckt",
        ports={
            "INP": Port(name="INP", direction="in"),
            "INN": Port(name="INN", direction="in"),
            "OUT": Port(name="OUT", direction="out"),
            "VDD": Port(name="VDD", direction="inout"),
            "VSS": Port(name="VSS", direction="inout"),
        },
        devices={
            "M1": Device(ref="M1", kind="nmos", variant="nmos", pins={"G": "INP", "D": "N1", "S": "TAIL", "B": "VSS"}),
            "M2": Device(ref="M2", kind="nmos", variant="nmos", pins={"G": "INN", "D": "N2", "S": "TAIL", "B": "VSS"}),
            "M3": Device(ref="M3", kind="nmos", variant="nmos", pins={"G": "N2", "D": "OUT", "S": "VSS", "B": "VSS"}),
            "R1": Device(ref="R1", kind="resistor", variant="resistor", pins={"P": "VDD", "N": "OUT"}),
        },
    )
    placed = {
        "M1": render_device_symbol(mod.devices["M1"], 160.0, 300.0, flip_x=False),
        "M2": render_device_symbol(mod.devices["M2"], 280.0, 300.0, flip_x=True),
        "M3": render_device_symbol(mod.devices["M3"], 620.0, 300.0, flip_x=False),
        "R1": render_device_symbol(mod.devices["R1"], 620.0, 120.0, flip_x=False),
    }
    sym = (SimpleNamespace(left_ref="M1", right_ref="M2"),)
    comp, moved = compact_excess_canyons_2d(
        placed, mod, sym, grid_unit=20, power_rails={"VDD"}, ground_rails={"VSS"}
    )
    assert moved is True
    # M1-M2 internal X-spacing must stay strictly invariant (rigid symmetry pair)
    orig_pair_dx = placed["M2"].bbox[0] - placed["M1"].bbox[0]
    new_pair_dx = comp["M2"].bbox[0] - comp["M1"].bbox[0]
    assert abs(orig_pair_dx - new_pair_dx) < 1e-6
    # Inter-stage canyon between M2 and M3 must shrink substantially
    orig_gap = placed["M3"].bbox[0] - placed["M2"].bbox[2]
    new_gap = comp["M3"].bbox[0] - comp["M2"].bbox[2]
    assert new_gap < orig_gap - 80.0
    # Deterministic second run
    comp2, moved2 = compact_excess_canyons_2d(
        placed, mod, sym, grid_unit=20, power_rails={"VDD"}, ground_rails={"VSS"}
    )
    assert moved2 == moved
    assert {k: v.bbox for k, v in comp.items()} == {k: v.bbox for k, v in comp2.items()}


def test_pick_safe_anchor_stub_avoids_foreign_wire_above_anchor() -> None:
    """Dummy-dock anchor stub selects a non-colliding direction when a foreign wire runs above (ax, ay)."""
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg">'
        '<path d="M 466.0 292.0 L 870.0 292.0 M 591.0 400.0 L 591.0 292.0" data-net="EN_Z"/>'
        '<path d="M 516.0 299.0 L 516.0 366.0" data-net="Vbottom"/>'
        "</svg>"
    )
    tip_x, tip_y, side = _pick_safe_anchor_stub(svg, "Vbottom", 516.0, 299.0)
    # Upward (516, 293) is within 4px of EN_Z at y=292, so it must pick downward (516, 305)
    assert (tip_x, tip_y, side) == (516.0, 305.0, "right")
