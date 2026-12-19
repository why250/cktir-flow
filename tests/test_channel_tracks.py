"""Unit tests for deterministic Left-Edge channel track allocation (PR-3)."""
from __future__ import annotations

from cktir_flow.layer_c.channel_tracks import (
    BundleChannelInterval,
    assign_channel_tracks,
    build_channel_preferred_cells,
)


def test_left_edge_packs_non_overlapping_intervals_onto_same_track() -> None:
    """Two disjoint intervals should reuse track 0 while an overlapping interval takes track 1."""
    intervals = [
        BundleChannelInterval("net_a", 0.0, 100.0),
        BundleChannelInterval("net_b", 140.0, 240.0),
        BundleChannelInterval("net_c", 60.0, 180.0),
    ]
    res = assign_channel_tracks(intervals, base_coord=100.0, pitch=20.0, clearance=20.0)
    assert res.num_tracks == 2
    assert res.track_index["net_a"] == 0
    assert res.track_index["net_b"] == 0
    assert res.track_index["net_c"] == 1
    assert res.tracks["net_a"] == 100.0
    assert res.tracks["net_b"] == 100.0
    assert res.tracks["net_c"] == 120.0
    assert abs(res.tracks["net_c"] - res.tracks["net_a"]) >= 20.0


def test_left_edge_respects_fixed_semantic_hints_and_obstacles() -> None:
    """Fixed semantic bus hints and obstacle boxes must be avoided with >= pitch clearance."""
    intervals = [
        BundleChannelInterval("bus_fixed", 20.0, 200.0),
        BundleChannelInterval("sig_free", 40.0, 180.0),
    ]
    # Fixed bus sits at y=104 (off-grid), so track 0 (y=100, gap=4px < 20px) must be skipped.
    # Obstacle blocks track 1 (y=120), so sig_free must land cleanly on track 2 (y=140).
    res = assign_channel_tracks(
        intervals,
        base_coord=100.0,
        pitch=20.0,
        fixed_coords={"bus_fixed": 104.0},
        obstacles=[(80.0, 110.0, 140.0, 130.0)],
    )
    assert res.tracks["bus_fixed"] == 104.0
    assert res.tracks["sig_free"] == 140.0
    assert abs(res.tracks["sig_free"] - res.tracks["bus_fixed"]) >= 20.0


def test_left_edge_vertical_and_preferred_cells_deterministic() -> None:
    """Vertical channels and A* preferred_cells generation must be deterministic."""
    intervals = [
        BundleChannelInterval("v1", 20.0, 120.0, orientation="V"),
        BundleChannelInterval("v2", 40.0, 140.0, orientation="V"),
    ]
    res1 = assign_channel_tracks(intervals, base_coord=200.0, pitch=20.0, direction=-1)
    res2 = assign_channel_tracks(list(reversed(intervals)), base_coord=200.0, pitch=20.0, direction=-1)
    assert res1 == res2
    assert res1.tracks["v1"] == 200.0
    assert res1.tracks["v2"] == 180.0

    pref = build_channel_preferred_cells(intervals, res1, grid_unit=20.0, bonus=0.4)
    assert (10, 1) in pref["v1"]
    assert (9, 2) in pref["v2"]
    assert pref["v1"][(10, 1)] == 0.4


def test_count_parallel_double_line_conflicts_and_track_suggestions() -> None:
    """Conflict detector mirrors Layer D thresholds (0.5 < gap <= 10, overlap >= 20)."""
    from cktir_flow.layer_c.channel_tracks import (
        count_parallel_double_line_conflicts,
        suggest_clear_parallel_tracks,
    )

    prior_h = [(246.0, 196.0, 484.0)]
    prior_v = [(300.0, 100.0, 220.0)]

    # 9px gap with 208px overlap -> 1 conflict
    assert count_parallel_double_line_conflicts([(276.0, 237.0, 766.0, 237.0)], prior_h, prior_v) == 1
    # 12px gap -> 0 conflicts
    assert count_parallel_double_line_conflicts([(276.0, 234.0, 766.0, 234.0)], prior_h, prior_v) == 0
    # 6px vertical gap with 40px overlap -> 1 conflict
    assert count_parallel_double_line_conflicts([(306.0, 120.0, 306.0, 160.0)], prior_h, prior_v) == 1
    # Short 12px overlap (< 20px threshold) -> 0 conflicts
    assert count_parallel_double_line_conflicts([(472.0, 240.0, 520.0, 240.0)], prior_h, prior_v) == 0

    cands = suggest_clear_parallel_tracks(237.0, 276.0, 766.0, prior_h, pitch=20.0, min_gap=12.0)
    assert 234.0 in cands and 226.0 in cands


def test_trunk_bus_avoids_parallel_double_line_with_prior_wire() -> None:
    """try_orthogonal_trunk_bus_route selects a >=12px separated track over a conflicting pin-level trunk."""
    from cktir_flow.layer_c.channel_tracks import count_parallel_double_line_conflicts
    from cktir_flow.layer_c.trunk_bus import try_orthogonal_trunk_bus_route

    pins = [(100.0, 240.0), (220.0, 240.0), (340.0, 240.0), (460.0, 160.0)]
    prior_segs = [(80.0, 246.0, 480.0, 246.0)]
    prior_h = [(246.0, 80.0, 480.0)]
    res = try_orthogonal_trunk_bus_route(
        pins,
        obstacles=[],
        prior_hv=(prior_h, []),
        other_pins=[],
        prior_segs=prior_segs,
    )
    assert res is not None
    _svg, _tlen, _bends, segs = res
    assert count_parallel_double_line_conflicts(segs, prior_h, []) == 0


def test_deconflict_parallel_trunks_slides_trunk_and_preserves_pins() -> None:
    """deconflict_parallel_trunks eliminates a 9px horizontal parallel conflict while keeping all pins connected."""
    from cktir_flow.layer_c.channel_tracks import count_parallel_double_line_conflicts
    from cktir_flow.layer_c.trunk_deconflict import deconflict_parallel_trunks

    net0_segs = [(100.0, 246.0, 400.0, 246.0)]
    net3_segs = [
        (160.0, 237.0, 460.0, 237.0),
        (160.0, 340.0, 160.0, 237.0),
        (320.0, 160.0, 320.0, 237.0),
    ]
    records = [
        ("net0", ['    <path d="M 100.0 246.0 L 400.0 246.0" stroke="#0369a1"/>'], 300.0, 0, False, list(net0_segs)),
        ("net3", ['    <path d="M 160.0 237.0 L 460.0 237.0" stroke="#0369a1"/>'], 480.0, 2, False, list(net3_segs)),
    ]
    net_points = {
        "net0": [(100.0, 246.0), (400.0, 246.0)],
        "net3": [(460.0, 237.0), (160.0, 340.0), (320.0, 160.0)],
    }
    all_pins = [pt for pts in net_points.values() for pt in pts]
    improved = deconflict_parallel_trunks(
        records,
        net_points=net_points,
        base_prior_segs=[],
        obstacles=[],
        aux_obstacles=[],
        all_pin_pts=all_pins,
    )
    assert improved >= 1
    # Parallel conflict between net0 and net3 must now be zero
    s0 = records[0][5]
    s3 = records[1][5]
    h0 = [(y1, min(x1, x2), max(x1, x2)) for x1, y1, x2, y2 in s0 if abs(y1 - y2) <= 0.5]
    assert count_parallel_double_line_conflicts(s3, h0, []) == 0
    # Every pin of net3 (including (460.0, 237.0) on the original trunk) must still touch a segment
    for px, py in net_points["net3"]:
        assert any(
            (abs(y1 - y2) <= 0.5 and abs(py - y1) <= 0.6 and min(x1, x2) - 0.6 <= px <= max(x1, x2) + 0.6)
            or (abs(x1 - x2) <= 0.5 and abs(px - x1) <= 0.6 and min(y1, y2) - 0.6 <= py <= max(y1, y2) + 0.6)
            for x1, y1, x2, y2 in s3
        )
