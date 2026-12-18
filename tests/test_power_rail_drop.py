"""Tests for vertical power-rail drop capping in render_vdd_safe_power_rails."""

from __future__ import annotations

import re

from cktir import Device, Module, Port

from cktir_flow import FlowConfig, FlowSchematicCompiler
from cktir_flow.layer_b.p6_svg_emit import render_vdd_safe_power_rails


def _vertical_power_drops(svg: str) -> list[float]:
    drops: list[float] = []
    for match in re.finditer(r'<path d="([^"]+)"[^>]*data-net-class="power"', svg):
        for seg in re.finditer(
            r"M\s+([-\d.]+)\s+([-\d.]+)\s+L\s+([-\d.]+)\s+([-\d.]+)",
            match.group(1),
        ):
            x1, y1, x2, y2 = map(float, seg.groups())
            if abs(x1 - x2) < 0.5:
                drops.append(abs(y2 - y1))
    return drops


def test_lower_row_power_pins_use_local_flags_instead_of_long_drops() -> None:
    """Power pins deeper than max_power_rail_drop below rail_y emit local flags."""
    flag_bboxes: list[tuple[float, float, float, float]] = []
    vdd_label_boxes: list[tuple[float, float, float, float]] = []
    lines = render_vdd_safe_power_rails(
        {"vdd": [(100.0, 100.0), (200.0, 100.0), (150.0, 500.0)]},
        obstacles=[],
        other_pins=[],
        flag_bboxes=flag_bboxes,
        vdd_label_boxes=vdd_label_boxes,
        min_active_y=80.0,
        max_power_rail_drop=220.0,
    )
    drops = _vertical_power_drops("\n".join(lines))
    assert drops, "Expected top-row unified bus drops"
    assert max(drops) <= 220.0
    assert len(flag_bboxes) == 1


def test_max_power_rail_drop_zero_disables_cap() -> None:
    """Setting max_power_rail_drop=0.0 preserves legacy unbounded vertical drops."""
    flag_bboxes: list[tuple[float, float, float, float]] = []
    vdd_label_boxes: list[tuple[float, float, float, float]] = []
    lines = render_vdd_safe_power_rails(
        {"vdd": [(100.0, 100.0), (200.0, 100.0), (150.0, 500.0)]},
        obstacles=[],
        other_pins=[],
        flag_bboxes=flag_bboxes,
        vdd_label_boxes=vdd_label_boxes,
        min_active_y=80.0,
        max_power_rail_drop=0.0,
    )
    drops = _vertical_power_drops("\n".join(lines))
    assert max(drops) > 400.0
    assert len(flag_bboxes) == 0


def test_multirow_semantic_plan_auto_caps_power_drops() -> None:
    """Multi-row semantic plans cap cross-row vertical VDD drops while keeping 0 opens/shorts."""
    mod = Module(
        name="multirow_pmos_demo",
        ports={
            "in1": Port(name="in1", direction="in"),
            "in2": Port(name="in2", direction="in"),
            "out1": Port(name="out1", direction="out"),
            "out2": Port(name="out2", direction="out"),
            "vdd": Port(name="vdd", direction="inout"),
            "vss": Port(name="vss", direction="inout"),
        },
        devices={
            "Mp1": Device(ref="Mp1", kind="pmos", variant="", pins={"D": "out1", "G": "in1", "S": "vdd", "B": "vdd"}),
            "Mp2": Device(ref="Mp2", kind="pmos", variant="", pins={"D": "out1", "G": "in1", "S": "vdd", "B": "vdd"}),
            "Mn1": Device(ref="Mn1", kind="nmos", variant="", pins={"D": "out1", "G": "in1", "S": "vss", "B": "vss"}),
            "Mp3": Device(ref="Mp3", kind="pmos", variant="", pins={"D": "out2", "G": "in2", "S": "vdd", "B": "vdd"}),
            "Mn2": Device(ref="Mn2", kind="nmos", variant="", pins={"D": "out2", "G": "in2", "S": "vss", "B": "vss"}),
        },
    )
    plan = {
        "schema": "semantic-layout-plan-v2",
        "placements": [
            {"ref": "Mp1", "col": 0, "tier": 0},
            {"ref": "Mp2", "col": 1, "tier": 0},
            {"ref": "Mn1", "col": 0, "tier": 1},
            {"ref": "Mp3", "col": 2, "tier": 3},
            {"ref": "Mn2", "col": 2, "tier": 4},
        ],
    }
    cfg = FlowConfig(theme="xschem", semantic_plan_col_pitch=200, semantic_plan_row_pitch=200)
    cs = FlowSchematicCompiler(cfg).compile(mod, semantic_plan=plan, strict_semantic_plan=True)
    assert cs.metrics.hard_gates_passed
    assert cs.metrics.connectivity_opens == 0
    assert cs.metrics.connectivity_shorts == 0
    drops = _vertical_power_drops(cs.svg)
    assert all(d <= cfg.semantic_plan_row_pitch * 1.25 + 1e-3 for d in drops)
