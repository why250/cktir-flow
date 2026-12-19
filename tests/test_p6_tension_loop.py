"""Unit tests for the bounded 1-iteration P6->P4 congestion tension loop (PR-4)."""
from __future__ import annotations

from dataclasses import dataclass

from cktir_flow.layer_b.p6_tension import (
    MAX_TENSION_PASSES,
    detect_congested_row_gap,
    is_strictly_better_tension_result,
)
from cktir_flow.layer_c.congestion_feedback import CongestionHotspot


@dataclass
class _DummyMetrics:
    hard_gates_passed: bool
    distant_net_stubs: int
    total_wire_length: float
    layout_score: float


@dataclass
class _DummyPage:
    metrics: _DummyMetrics
    svg: str


def test_tension_pass_budget_is_bounded_to_one() -> None:
    assert MAX_TENSION_PASSES == 1


def test_tension_monotonic_acceptance_enforces_hard_gates_and_stubs() -> None:
    """Monotonic acceptance rejects hard-gate or stub regressions and accepts parallel-line reductions."""
    svg_two_par = (
        '<svg>'
        '<path fill="none" stroke="#16a34a" stroke-width="1.6" d="M 0 100 L 120 100"/>'
        '<path fill="none" stroke="#16a34a" stroke-width="1.6" d="M 0 106 L 120 106"/>'
        '</svg>'
    )
    svg_clean = (
        '<svg>'
        '<path fill="none" stroke="#16a34a" stroke-width="1.6" d="M 0 100 L 120 100"/>'
        '<path fill="none" stroke="#16a34a" stroke-width="1.6" d="M 0 120 L 120 120"/>'
        '</svg>'
    )
    base = _DummyPage(_DummyMetrics(True, 1, 1000.0, 90.0), svg_two_par)

    # Better: same stubs, eliminates parallel double-line
    better_aes = _DummyPage(_DummyMetrics(True, 1, 1020.0, 90.0), svg_clean)
    assert is_strictly_better_tension_result(base, better_aes) is True

    # Better: reduces stubs
    better_stubs = _DummyPage(_DummyMetrics(True, 0, 1200.0, 90.5), svg_two_par)
    assert is_strictly_better_tension_result(base, better_stubs) is True

    # Worse: breaks hard gates
    bad_gate = _DummyPage(_DummyMetrics(False, 0, 800.0, 95.0), svg_clean)
    assert is_strictly_better_tension_result(base, bad_gate) is False

    # Worse: increases stubs even if parallel double-lines dropped
    bad_stubs = _DummyPage(_DummyMetrics(True, 2, 800.0, 92.0), svg_clean)
    assert is_strictly_better_tension_result(base, bad_stubs) is False


def test_detect_congested_row_gap_selects_hottest_inter_row_band() -> None:
    """Hotspot cluster between row 0 (y=100) and row 1 (y=220) selects split_y=160."""

    class _Sym:
        def __init__(self, y: float) -> None:
            self.bbox = (0.0, y - 20.0, 40.0, y + 20.0)

    placed = {"M1": _Sym(100.0), "M2": _Sym(220.0), "M3": _Sym(340.0)}
    hotspots = [
        CongestionHotspot(x=40.0, y=160.0, grid_x=2, grid_y=8, cost=12.0, occupancy=3),
        CongestionHotspot(x=80.0, y=280.0, grid_x=4, grid_y=14, cost=2.0, occupancy=1),
    ]
    split = detect_congested_row_gap(placed, hotspots)
    assert split == 160.0
