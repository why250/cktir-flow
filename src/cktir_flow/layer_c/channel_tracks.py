"""Layer C: Parallel double-line conflict detection and clear track suggestions."""
from __future__ import annotations

from collections.abc import Sequence

from ..config import GRID_UNIT


def count_parallel_double_line_conflicts(
    segs: Sequence[tuple[float, float, float, float]],
    prior_h: Sequence[tuple[float, float, float]],
    prior_v: Sequence[tuple[float, float, float]],
    *,
    min_gap: float = 0.5,
    max_gap: float = 10.0,
    min_overlap: float = 20.0,
) -> int:
    """Count candidate segments running closely parallel to already-routed wires.

    Mirrors ``layer_d.routing_aesthetics.detect_parallel_double_lines`` thresholds
    (``min_gap < gap <= max_gap`` with ``overlap >= min_overlap``) so Layer C
    trunk/bus selectors avoid emitting parallel double-line defects.
    """
    if not segs or (not prior_h and not prior_v):
        return 0
    conflicts = 0
    for x1, y1, x2, y2 in segs:
        if abs(y1 - y2) <= 0.5 and abs(x2 - x1) >= min_overlap:
            lo, hi = (x1, x2) if x1 <= x2 else (x2, x1)
            for py, px1, px2 in prior_h:
                gap = abs(y1 - py)
                if min_gap < gap <= max_gap and min(hi, px2) - max(lo, px1) >= min_overlap:
                    conflicts += 1
        elif abs(x1 - x2) <= 0.5 and abs(y2 - y1) >= min_overlap:
            lo, hi = (y1, y2) if y1 <= y2 else (y2, y1)
            for px, py1, py2 in prior_v:
                gap = abs(x1 - px)
                if min_gap < gap <= max_gap and min(hi, py2) - max(lo, py1) >= min_overlap:
                    conflicts += 1
    return conflicts


def suggest_clear_parallel_tracks(
    base_coord: float,
    lo: float,
    hi: float,
    prior_axis_segs: Sequence[tuple[float, float, float]],
    *,
    pitch: float = float(GRID_UNIT),
    min_gap: float = 12.0,
    max_gap: float = 10.0,
    min_overlap: float = 20.0,
) -> list[float]:
    """Propose Left-Edge separated track coordinates clear of overlapping parallel wires."""
    if not prior_axis_segs or hi - lo < min_overlap:
        return []
    step = max(float(min_gap), float(pitch))
    near_coords: list[float] = []
    for pc, plo, phi in prior_axis_segs:
        if min(hi, phi) - max(lo, plo) >= min_overlap and abs(base_coord - pc) <= max_gap + step:
            near_coords.append(pc)
    if not near_coords:
        return []
    cands: list[float] = []
    for pc in near_coords:
        for delta in (min_gap, -min_gap, step, -step, step + min_gap, -(step + min_gap)):
            cands.append(round(pc + delta, 1))
    # Sort by proximity to base_coord while deduplicating deterministically
    unique = sorted(set(cands), key=lambda c: (abs(c - base_coord), c))
    return unique



__all__ = [
    "count_parallel_double_line_conflicts",
    "suggest_clear_parallel_tracks",
]
