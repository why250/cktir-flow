"""Tests for Layer D: 8-dimensional zero-defect vector and 3-tier asymmetric hard gates."""
from __future__ import annotations

import pytest

from cktir_flow.layer_d import (
    DefectVector,
    HardGateViolations,
    audit_devices_above_vdd,
    audit_svg_viewbox_clipping,
    audit_vdd_label_crossings,
    compute_tiered_score,
)


def test_zero_defect_vector_scores_100_and_rejects_negative() -> None:
    report = compute_tiered_score(HardGateViolations(), DefectVector(), aspect_ratio=2.0, area_utilization=0.4)
    assert report.tier == 2
    assert report.score == 100.0

    with pytest.raises(ValueError, match="must be >= 0.0"):
        DefectVector(wire=-0.1)


def test_hard_gate_violations_force_tier0_zero_score() -> None:
    for field_name in (
        "connectivity_opens",
        "connectivity_shorts",
        "floating_ports",
        "device_overlaps",
        "wire_device_crossings",
        "label_collisions",
        "vdd_label_crossings",
        "inverted_above_vdd",
        "viewbox_clipping",
    ):
        hg = HardGateViolations(**{field_name: 1})
        assert not hg.passed
        report = compute_tiered_score(hg, DefectVector(), aspect_ratio=1.5)
        assert report.tier == 0
        assert report.score == 0.0


def test_tier1_aspect_ratio_plateau_caps_flat_strip_layouts() -> None:
    report = compute_tiered_score(HardGateViolations(), DefectVector(), aspect_ratio=12.0)
    assert report.tier == 1
    assert report.score <= 60.0


def test_svg_viewbox_clipping_and_vdd_label_crossing_audits() -> None:
    clipped_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200">'
        '  <g class="wires"><path d="M 10 10 L 250 10"/></g>'
        "</svg>"
    )
    assert audit_svg_viewbox_clipping(clipped_svg) >= 1

    clean_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200">'
        '  <g class="wires"><path d="M 10 10 L 180 10"/></g>'
        "</svg>"
    )
    assert audit_svg_viewbox_clipping(clean_svg) == 0

    vdd_crossed_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 200">'
        '  <path d="M 40 80 L 260 80" stroke="#dc2626"/>'
        '  <text x="150" y="73" fill="#dc2626">VDD</text>'
        '  <g class="wires"><path d="M 100 70 L 200 70"/></g>'
        "</svg>"
    )
    assert audit_vdd_label_crossings(vdd_crossed_svg) == 1
    assert audit_devices_above_vdd(vdd_crossed_svg, [(100.0, 40.0, 160.0, 70.0)]) == 1
    assert audit_devices_above_vdd(vdd_crossed_svg, [(100.0, 100.0, 160.0, 160.0)]) == 0
