"""Tests for vertical power-rail drop capping in render_vdd_safe_power_rails."""

from __future__ import annotations

import re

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
