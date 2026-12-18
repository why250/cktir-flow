"""Unit test verifying same-row multi-gate bias buses are kept continuously routed."""
from __future__ import annotations

from cktir_flow.layer_b.p6_svg_emit import select_crossing_stub_candidates


def test_select_crossing_stub_candidates_preserves_collinear_bias_bus() -> None:
    """A bias net driving >=3 collinear pins on the same row must not be promoted into stubs."""
    # vbp drives 5 PMOS gates along y=140.0 and crosses 5 vertical lines
    wires_svg = [
        '<path d="M 434.0 186.0 L 1346.0 186.0" data-net="vbp" data-net-class="signal"/>',
        '<path d="M 500.0 100.0 L 500.0 300.0" data-net="a" data-net-class="signal"/>',
        '<path d="M 650.0 100.0 L 650.0 300.0" data-net="b" data-net-class="signal"/>',
        '<path d="M 800.0 100.0 L 800.0 300.0" data-net="c" data-net-class="signal"/>',
        '<path d="M 950.0 100.0 L 950.0 300.0" data-net="d" data-net-class="signal"/>',
        '<path d="M 1100.0 100.0 L 1100.0 300.0" data-net="e" data-net-class="signal"/>',
    ]
    net_points = {
        "vbp": [(434.0, 140.0), (626.0, 140.0), (906.0, 140.0), (1134.0, 140.0), (1346.0, 140.0)],
    }
    promoted = select_crossing_stub_candidates(
        wires_svg,
        net_points,
        [],
        span_threshold=420.0,
        budget=3,
    )
    assert "vbp" not in promoted
