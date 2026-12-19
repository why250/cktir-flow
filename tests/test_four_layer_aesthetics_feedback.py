"""Unit tests for Layer D -> Layer C routing-aesthetics cost feedback in orthogonal A*."""
from __future__ import annotations

from cktir_flow.layer_c.astar import _astar_pair_orthogonal
from cktir_flow.layer_d.routing_aesthetics import detect_parallel_double_lines


def _path_to_segments(pts: list[tuple[float, float]]) -> list[tuple[float, float, float, float]]:
    return [(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1]) for i in range(len(pts) - 1)]


def test_astar_avoids_parallel_double_line_lane_when_clear_lane_exists() -> None:
    """When an off-grid prior wire sits 8px from a 20px grid track, A* should shift to a clear track."""
    # Prior horizontal wire at y=108 spanning x=40..200 creates an 8px parallel-double-line hazard on y=100.
    prior_segs = [(40.0, 108.0, 200.0, 108.0)]
    bounds = (0.0, 0.0, 260.0, 220.0)

    # With aesthetic feedback enabled (default), A* shifts off y=100 onto a clear track (e.g. y=80 or y=120).
    pts_aware = _astar_pair_orthogonal(
        (20.0, 100.0),
        (220.0, 100.0),
        obstacles=[],
        occupancy={},
        bounds=bounds,
        prior_segs=prior_segs,
    )
    assert pts_aware is not None

    # Compare against legacy zero-penalty mode, which runs directly along y=100 (8px parallel double-line).
    pts_legacy = _astar_pair_orthogonal(
        (20.0, 100.0),
        (220.0, 100.0),
        obstacles=[],
        occupancy={},
        bounds=bounds,
        prior_segs=prior_segs,
        parallel_proximity_penalty=0.0,
    )
    assert pts_legacy is not None

    def _has_close_parallel_overlap(pts: list[tuple[float, float]]) -> bool:
        for x1, y1, x2, y2 in _path_to_segments(pts):
            if abs(y1 - y2) < 0.5 and 0.5 < abs(y1 - 108.0) <= 10.0:
                overlap = min(max(x1, x2), 200.0) - max(min(x1, x2), 40.0)
                if overlap >= 20.0:
                    return True
        return False

    assert _has_close_parallel_overlap(pts_legacy) is True
    assert _has_close_parallel_overlap(pts_aware) is False


def test_astar_parallel_penalty_is_soft_and_never_blocks_sole_corridor() -> None:
    """When only one corridor is physically available, soft proximity cost still routes cleanly."""
    prior_segs = [(40.0, 108.0, 160.0, 108.0)]
    # Block both adjacent tracks (y=80 and y=120) so y=100 is the only open lane.
    obstacles = [
        (40.0, 50.0, 160.0, 95.0),
        (40.0, 112.0, 160.0, 160.0),
    ]
    pts = _astar_pair_orthogonal(
        (20.0, 100.0),
        (180.0, 100.0),
        obstacles=obstacles,
        occupancy={},
        bounds=(0.0, 0.0, 220.0, 200.0),
        prior_segs=prior_segs,
    )
    assert pts is not None
    assert pts[0] == (20.0, 100.0)
    assert pts[-1] == (180.0, 100.0)


def test_astar_snap_prefers_collinear_over_short_jog_stub() -> None:
    """Off-grid start/goal aligned horizontally should prefer a clean collinear snap without micro-jog stubs."""
    # Both pins share y=104 (4px off the 20px grid); A* should produce a clean orthogonal path with no extra jogs.
    pts = _astar_pair_orthogonal(
        (20.0, 104.0),
        (120.0, 104.0),
        obstacles=[],
        occupancy={},
        bounds=(0.0, 0.0, 180.0, 200.0),
    )
    assert pts is not None
    assert pts[0] == (20.0, 104.0)
    assert pts[-1] == (120.0, 104.0)
    d_attr = " ".join(f"{'M' if i == 0 else 'L'} {x:g} {y:g}" for i, (x, y) in enumerate(pts))
    svg = f'<svg><path class="ckt-wire" d="{d_attr}"/></svg>'
    assert detect_parallel_double_lines(svg) == ()
