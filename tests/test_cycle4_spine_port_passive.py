"""Unit tests for Cycle 4 general invariants: spine margin clearance, aux-aware port alignment, and corridor snapping."""
from __future__ import annotations

from cktir_flow.layer_b.p6_ports import _best_edge_port_y
from cktir_flow.layer_c.ortho_router import _pick_clear_trunk_y
from cktir_flow.layer_c.stubs import _render_distant_stubs


def test_pick_clear_trunk_y_avoids_device_outer_margin_and_prefers_pin_y() -> None:
    """Horizontal bus trunk rejects y inside a device's outer 10px drain-leg margin when no pin lies there."""
    # Device body spans y=[104, 176]; its drain pin is at y=174 (not on y=166).
    # Previously inset=10.0 allowed a trunk at y=166 to slice right across the drain leg.
    mos_boxes = [
        (462.0, 104.0, 538.0, 176.0),
        (654.0, 104.0, 730.0, 176.0),
        (1062.0, 104.0, 1138.0, 176.0),
    ]
    pts = [(434.0, 140.0), (626.0, 140.0), (1084.0, 174.0), (1134.0, 140.0)]
    y = _pick_clear_trunk_y(152.0, 434.0, 1134.0, mos_boxes, pts)
    # Must NOT fall inside [105, 175] (excluding y=140 which hits mos bodies between gates)
    assert y >= 176.0 or y <= 104.0


def test_best_edge_port_y_avoids_aux_text_obstacles() -> None:
    """Edge port y snaps around an auxiliary text obstacle blocking a pin's direct horizontal ray."""
    pts = [(834.0, 260.0), (956.0, 174.0), (956.0, 526.0)]
    obstacles = [(764.0, 232.0, 836.0, 290.0), (1064.0, 252.0, 1136.0, 310.0)]
    # CBB ref label sits at y=[253, 266], blocking y=260 toward the right edge (x=1646).
    aux_obstacles = [(1086.0, 253.0, 1114.0, 266.0)]
    y = _best_edge_port_y(
        pts,
        side="right",
        edge_x=1646.0,
        obstacles=obstacles,
        aux_obstacles=aux_obstacles,
        horiz_exit_pts={(834, 260)},
    )
    assert y < 253.0 or y > 266.0


def test_stubs_taps_collinear_horizontal_pin_into_vertical_cluster() -> None:
    """An unconsumed horizontally collinear mirror gate taps directly into an already-wired vertical cluster."""
    # Vertical pair at x=1134 (y=140 and y=280) + horizontally collinear gate at (1346, 140)
    pts = [(1134.0, 140.0), (1134.0, 280.0), (1346.0, 140.0)]
    _svg, _wlen, _bends, segs = _render_distant_stubs("vbp", pts, stroke="#0369a1")
    # Expect direct horizontal bridge between (1134, 140) and (1346, 140)
    assert any(
        abs(y1 - 140.0) < 0.5
        and abs(y2 - 140.0) < 0.5
        and {round(x1, 1), round(x2, 1)} == {1134.0, 1346.0}
        for x1, y1, x2, y2 in segs
    )
