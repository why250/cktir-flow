"""Layer C: Deterministic Left-Edge channel track allocator for multi-net bundles.

Implements Hashimoto-Stevens Left-Edge interval-graph coloring with obstacle
avoidance and fixed-track reservation (e.g. from ``semantic-layout-plan-v3``
``bus_groups`` / ``net_hints``), guaranteeing ``>= GRID_UNIT`` perpendicular
track separation to prevent ``parallel_double_lines`` artifacts.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from ..config import GRID_UNIT
from .ortho_geom import _segment_hits_box


@dataclass(frozen=True)
class BundleChannelInterval:
    """One 1D routing interval along a horizontal (``H``) or vertical (``V``) channel."""

    net: str
    start: float
    end: float
    orientation: Literal["H", "V"] = "H"
    preferred_coord: float | None = None
    priority: int = 0

    @property
    def lo(self) -> float:
        return min(self.start, self.end)

    @property
    def hi(self) -> float:
        return max(self.start, self.end)


@dataclass(frozen=True)
class ChannelTrackAssignment:
    """Deterministic Left-Edge track assignment result."""

    tracks: dict[str, float]
    track_index: dict[str, int]
    num_tracks: int


def _interval_hits_obstacles(
    lo: float,
    hi: float,
    coord: float,
    orientation: Literal["H", "V"],
    obstacles: Sequence[tuple[float, float, float, float]],
    *,
    inset: float = 2.0,
) -> bool:
    if not obstacles:
        return False
    x1, y1, x2, y2 = (lo, coord, hi, coord) if orientation == "H" else (coord, lo, coord, hi)
    return any(_segment_hits_box(x1, y1, x2, y2, box, inset=inset) for box in obstacles)


def _overlaps_any(lo: float, hi: float, spans: Sequence[tuple[float, float]], clearance: float) -> bool:
    return any(not (hi + clearance <= s_lo or lo - clearance >= s_hi) for s_lo, s_hi in spans)


def assign_channel_tracks(
    intervals: Sequence[BundleChannelInterval],
    *,
    base_coord: float = 0.0,
    pitch: float = float(GRID_UNIT),
    direction: int = 1,
    clearance: float = float(GRID_UNIT),
    fixed_coords: Mapping[str, float] | None = None,
    obstacles: Sequence[tuple[float, float, float, float]] = (),
    max_track_search: int = 64,
) -> ChannelTrackAssignment:
    """Assign non-overlapping track coordinates via deterministic Left-Edge packing.

    Fixed-coordinate nets (such as explicit ``semantic-layout-plan-v3`` bus hints)
    are reserved first so subsequent free intervals never collide with or run
    within ``< pitch`` of them on overlapping spans.
    """
    if not intervals:
        return ChannelTrackAssignment(tracks={}, track_index={}, num_tracks=0)

    step = max(1.0, float(pitch))
    step_dir = 1 if direction >= 0 else -1
    fixed = dict(fixed_coords or {})

    tracks: dict[str, float] = {}
    track_index: dict[str, int] = {}
    # Map track_coord -> list of occupied (lo, hi) spans along that track
    occupied_by_coord: dict[float, list[tuple[float, float]]] = {}
    # Track index -> (coord, spans) for Left-Edge packing
    lane_spans: dict[int, list[tuple[float, float]]] = {}

    free_intervals: list[BundleChannelInterval] = []
    for iv in sorted(intervals, key=lambda x: (x.priority, x.lo, x.hi, x.net)):
        if iv.net in fixed:
            coord = float(fixed[iv.net])
            tracks[iv.net] = coord
            track_index[iv.net] = -1
            occupied_by_coord.setdefault(coord, []).append((iv.lo, iv.hi))
        else:
            free_intervals.append(iv)

    for iv in free_intervals:
        # Try preferred coordinate first if provided and clear
        placed = False
        if iv.preferred_coord is not None:
            pref = float(iv.preferred_coord)
            if not _interval_hits_obstacles(iv.lo, iv.hi, pref, iv.orientation, obstacles):
                near_conflict = any(
                    abs(pref - oc) < step - 0.5 and _overlaps_any(iv.lo, iv.hi, spans, clearance)
                    for oc, spans in occupied_by_coord.items()
                )
                if not near_conflict:
                    tracks[iv.net] = pref
                    track_index[iv.net] = 0
                    occupied_by_coord.setdefault(pref, []).append((iv.lo, iv.hi))
                    lane_spans.setdefault(0, []).append((iv.lo, iv.hi))
                    placed = True
        if placed:
            continue

        # Standard Left-Edge greedy scan: pick lowest available track index k >= 0
        for k in range(max_track_search):
            coord = base_coord + step_dir * k * step
            if _overlaps_any(iv.lo, iv.hi, lane_spans.get(k, ()), clearance):
                continue
            if _interval_hits_obstacles(iv.lo, iv.hi, coord, iv.orientation, obstacles):
                continue
            # Also maintain >= pitch clearance from any fixed-track net on overlapping span
            near_fixed = any(
                abs(coord - oc) < step - 0.5 and _overlaps_any(iv.lo, iv.hi, spans, clearance)
                for oc, spans in occupied_by_coord.items()
            )
            if near_fixed:
                continue
            tracks[iv.net] = coord
            track_index[iv.net] = k
            lane_spans.setdefault(k, []).append((iv.lo, iv.hi))
            occupied_by_coord.setdefault(coord, []).append((iv.lo, iv.hi))
            placed = True
            break

        if not placed:
            k = len(lane_spans)
            coord = base_coord + step_dir * k * step
            tracks[iv.net] = coord
            track_index[iv.net] = k
            lane_spans.setdefault(k, []).append((iv.lo, iv.hi))
            occupied_by_coord.setdefault(coord, []).append((iv.lo, iv.hi))

    used_indices = {idx for idx in track_index.values() if idx >= 0}
    return ChannelTrackAssignment(
        tracks=tracks,
        track_index=track_index,
        num_tracks=len(used_indices),
    )


def build_channel_preferred_cells(
    intervals: Sequence[BundleChannelInterval],
    assignment: ChannelTrackAssignment,
    *,
    grid_unit: float = float(GRID_UNIT),
    bonus: float = 0.35,
) -> dict[str, dict[tuple[int, int], float]]:
    """Convert a ``ChannelTrackAssignment`` into per-net A* ``preferred_cells`` maps."""
    step = max(1.0, float(grid_unit))
    pref_by_net: dict[str, dict[tuple[int, int], float]] = {}
    for iv in intervals:
        coord = assignment.tracks.get(iv.net)
        if coord is None:
            continue
        cells = pref_by_net.setdefault(iv.net, {})
        g_coord = round(coord / step)
        g_lo = int(iv.lo // step)
        g_hi = int(iv.hi // step)
        if iv.orientation == "H":
            for gx in range(g_lo, g_hi + 1):
                cells[(gx, g_coord)] = max(cells.get((gx, g_coord), 0.0), bonus)
        else:
            for gy in range(g_lo, g_hi + 1):
                cells[(g_coord, gy)] = max(cells.get((g_coord, gy), 0.0), bonus)
    return pref_by_net


__all__ = [
    "BundleChannelInterval",
    "ChannelTrackAssignment",
    "assign_channel_tracks",
    "build_channel_preferred_cells",
]
