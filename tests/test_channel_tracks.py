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
