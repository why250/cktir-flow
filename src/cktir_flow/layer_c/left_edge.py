"""Layer C: Hashimoto-Stevens (1971) Left-Edge channel track allocation for parallel bus corridors."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from ..config import GRID_UNIT


@dataclass(frozen=True)
class ChannelInterval:
    """Single net interval [start, end] requiring a track inside a routing corridor."""

    net_name: str
    start: float
    end: float

    def __post_init__(self) -> None:
        if self.end < self.start:
            object.__setattr__(self, "start", self.end)
            object.__setattr__(self, "end", self.start)


@dataclass(frozen=True)
class TrackAssignment:
    """Assigned corridor track index and world coordinate for a single net."""

    net_name: str
    track_index: int
    track_coord: float
    start: float
    end: float


@dataclass(frozen=True)
class LeftEdgeResult:
    """Complete Left-Edge packing output for a parallel routing channel."""

    assignments: dict[str, TrackAssignment]
    tracks: tuple[tuple[str, ...], ...]
    total_tracks: int
    naive_tracks: int

    @property
    def compression_ratio(self) -> float:
        """Ratio of tracks saved relative to naive 1-track-per-net allocation."""
        if self.naive_tracks <= 0:
            return 0.0
        return round(1.0 - (self.total_tracks / self.naive_tracks), 4)


def allocate_left_edge_tracks(
    intervals: Sequence[ChannelInterval],
    *,
    base_coord: float = 0.0,
    track_pitch: float = float(GRID_UNIT),
    direction: int = 1,
    min_clearance: float = 1.0,
    vcg_edges: Sequence[tuple[str, str]] = (),
) -> LeftEdgeResult:
    """Pack horizontal (or vertical) corridor intervals into minimum non-overlapping tracks.

    Implements the classic Hashimoto & Stevens (1971) Left-Edge algorithm:
    - Sorts intervals deterministically by ``(start, end, net_name)``.
    - Greedily packs non-overlapping intervals (``next.start >= watermark + min_clearance``)
      onto each track from left to right.
    - When Vertical Constraint Graph edges ``(above_net, below_net)`` are supplied, only
      schedules a net onto the current track once all of its VCG predecessors have already
      been placed on earlier tracks (falling back gracefully on cyclic VCGs by breaking
      on deterministic net order).
    """
    if not intervals:
        return LeftEdgeResult(assignments={}, tracks=(), total_tracks=0, naive_tracks=0)

    # Deduplicate by net_name (taking full bounding interval if repeated)
    by_net: dict[str, ChannelInterval] = {}
    for iv in intervals:
        prev = by_net.get(iv.net_name)
        if prev is None:
            by_net[iv.net_name] = iv
        else:
            by_net[iv.net_name] = ChannelInterval(
                net_name=iv.net_name,
                start=min(prev.start, iv.start),
                end=max(prev.end, iv.end),
            )

    unplaced: list[ChannelInterval] = sorted(
        by_net.values(),
        key=lambda iv: (iv.start, iv.end, iv.net_name),
    )
    naive_tracks = len(unplaced)

    # Build VCG predecessor map (net -> set of nets that must appear on strictly earlier tracks)
    preds: dict[str, set[str]] = defaultdict(set)
    valid_names = set(by_net.keys())
    for u, v in vcg_edges:
        if u in valid_names and v in valid_names and u != v:
            preds[v].add(u)

    placed_earlier: set[str] = set()
    tracks: list[tuple[str, ...]] = []
    assignments: dict[str, TrackAssignment] = {}
    step = float(track_pitch) * (1.0 if direction >= 0 else -1.0)

    while unplaced:
        track_idx = len(tracks)
        track_coord = round(base_coord + track_idx * step, 4)
        watermark = float("-inf")
        placed_this_track: list[ChannelInterval] = []
        remaining: list[ChannelInterval] = []

        # Determine eligible nets whose VCG predecessors are all on strictly earlier tracks
        eligible_names = {
            iv.net_name for iv in unplaced if preds[iv.net_name].issubset(placed_earlier)
        }
        # Cycle breaker: if VCG has a cycle, unlock the leftmost unplaced net deterministically
        if not eligible_names:
            eligible_names = {unplaced[0].net_name}

        for iv in unplaced:
            if iv.net_name in eligible_names and iv.start >= watermark + min_clearance:
                placed_this_track.append(iv)
                watermark = iv.end
                assignments[iv.net_name] = TrackAssignment(
                    net_name=iv.net_name,
                    track_index=track_idx,
                    track_coord=track_coord,
                    start=iv.start,
                    end=iv.end,
                )
            else:
                remaining.append(iv)

        # Safety progress guard (always place at least one net per track)
        if not placed_this_track:
            first = remaining.pop(0)
            placed_this_track.append(first)
            assignments[first.net_name] = TrackAssignment(
                net_name=first.net_name,
                track_index=track_idx,
                track_coord=track_coord,
                start=first.start,
                end=first.end,
            )

        tracks.append(tuple(iv.net_name for iv in placed_this_track))
        placed_earlier.update(iv.net_name for iv in placed_this_track)
        unplaced = remaining

    return LeftEdgeResult(
        assignments=assignments,
        tracks=tuple(tracks),
        total_tracks=len(tracks),
        naive_tracks=naive_tracks,
    )


def intervals_from_net_pins(
    net_pins: dict[str, Sequence[tuple[float, float]]],
    *,
    horizontal: bool = True,
) -> list[ChannelInterval]:
    """Build Left-Edge ``ChannelInterval`` entries from multi-pin net world coordinates."""
    out: list[ChannelInterval] = []
    for net_name in sorted(net_pins):
        pts = net_pins[net_name]
        if len(pts) < 2:
            continue
        coords = [p[0] if horizontal else p[1] for p in pts]
        out.append(ChannelInterval(net_name=net_name, start=min(coords), end=max(coords)))
    return out


__all__ = [
    "ChannelInterval",
    "LeftEdgeResult",
    "TrackAssignment",
    "allocate_left_edge_tracks",
    "intervals_from_net_pins",
    "plan_bundle_left_edge_lanes",
]


def plan_bundle_left_edge_lanes(
    pair_bundles: dict,
    *,
    min_bus_width: int,
    base_coord: float,
    track_pitch: float,
    pad_x: float = 18.0,
    min_clearance: float = 12.0,
) -> dict[str, float]:
    """Compute Left-Edge packed corridor lane Y coordinates for multi-instance bus bundles."""
    ivs = [
        ChannelInterval(net, min(x1, x2) - pad_x, max(x1, x2) + pad_x)
        for _k, ents in sorted(pair_bundles.items())
        if len(ents) >= min_bus_width
        for _, net, (x1, _y1), (x2, _y2) in ents
    ]
    if not ivs:
        return {}
    res = allocate_left_edge_tracks(
        ivs, base_coord=base_coord, track_pitch=track_pitch, min_clearance=min_clearance
    )
    return {net: assign.track_coord for net, assign in res.assignments.items()}
