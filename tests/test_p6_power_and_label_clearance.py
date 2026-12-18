"""Unit tests for Cycle 3 general invariants: VDD foreign-box clearance and device-ref label avoidance."""
from __future__ import annotations

from cktir_flow.layer_b.p6_svg_emit import render_vdd_safe_power_rails
from cktir_flow.layer_d.defects import extract_symbol_text_obstacles


def test_power_rail_drop_avoids_foreign_device_margin_and_text_obstacles() -> None:
    """Vertical power rail drops fall back to local flags when grazing a foreign device box or text box."""
    # Pin at (866, 280) sits below a foreign device box (862, 104, 938, 176).
    # With inset=10.0 on foreign boxes, 866 < 872 would previously miss the box and slash right through it.
    own_box = (864.0, 252.0, 936.0, 310.0)
    foreign_box = (862.0, 104.0, 938.0, 176.0)
    top_box_left = (460.0, 104.0, 520.0, 176.0)
    top_box_right = (660.0, 104.0, 720.0, 176.0)

    flag_bboxes: list[tuple[float, float, float, float]] = []
    vdd_label_boxes: list[tuple[float, float, float, float]] = []
    lines = render_vdd_safe_power_rails(
        {"VDD": [(484.0, 106.0), (684.0, 106.0), (866.0, 280.0)]},
        obstacles=[own_box, foreign_box, top_box_left, top_box_right],
        other_pins=[(484.0, 106.0), (684.0, 106.0), (866.0, 280.0)],
        flag_bboxes=flag_bboxes,
        vdd_label_boxes=vdd_label_boxes,
        min_active_y=104.0,
    )
    svg = "\n".join(lines)
    # Top-tier pins connect to the unified VDD rail; obstructed lower pin gets a local VDD flag instead.
    assert "M 484.0 106.0 L 484.0 82.0" in svg
    assert "M 684.0 106.0 L 684.0 82.0" in svg
    assert "M 866.0 280.0 L 866.0 82.0" not in svg
    assert len(flag_bboxes) == 1

    # Also verify explicit text_obstacles block a vertical drop even outside device bboxes.
    flag_bboxes_txt: list[tuple[float, float, float, float]] = []
    vdd_label_boxes_txt: list[tuple[float, float, float, float]] = []
    lines_txt = render_vdd_safe_power_rails(
        {"VDD": [(484.0, 106.0), (684.0, 106.0), (584.0, 240.0)]},
        obstacles=[top_box_left, top_box_right],
        other_pins=[(484.0, 106.0), (684.0, 106.0), (584.0, 240.0)],
        flag_bboxes=flag_bboxes_txt,
        vdd_label_boxes=vdd_label_boxes_txt,
        min_active_y=104.0,
        text_obstacles=[(568.0, 140.0, 600.0, 154.0)],
    )
    svg_txt = "\n".join(lines_txt)
    assert "M 584.0 240.0 L 584.0 82.0" not in svg_txt
    assert len(flag_bboxes_txt) == 1


def test_extract_symbol_text_obstacles_includes_device_refs_when_enabled() -> None:
    """extract_symbol_text_obstacles includes device-ref text boxes when include_device_refs=True."""
    frag = (
        '<g class="device device-capacitor" data-ref="CBB">'
        '<text class="device-ref" x="1100.0" y="264.0" text-anchor="middle" font-size="10" fill="#0f172a">CBB</text>'
        '<text class="device-value" x="1100.0" y="302.0" text-anchor="middle" font-size="9" fill="#2563eb">2pF</text>'
        "</g>"
    )
    vals_only = extract_symbol_text_obstacles([frag], include_device_values=True, include_device_refs=False)
    refs_and_vals = extract_symbol_text_obstacles([frag], include_device_values=True, include_device_refs=True)
    assert len(vals_only) == 1
    assert len(refs_and_vals) == 2
    # The CBB ref box covers y=260.0 (where a horizontal wire at y=260 would otherwise slice through "CBB").
    assert any(b[0] < 1100.0 < b[2] and b[1] <= 260.0 <= b[3] for b in refs_and_vals)
