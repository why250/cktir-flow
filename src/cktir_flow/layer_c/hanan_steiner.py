"""Layer C: Hanan-grid Rectilinear Steiner Tree (RSMT) simplification for multi-pin nets."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from .ortho_router import segment_hits_box as _segment_hits_box

Point = tuple[float, float]
Segment = tuple[float, float, float, float]


@dataclass(frozen=True)
class SteinerTreeResult:
    """Simplified rectilinear Steiner tree on the Hanan grid."""

    pins: tuple[Point, ...]
    steiner_points: tuple[Point, ...]
    segments: tuple[Segment, ...]
    mst_length: float
    steiner_length: float

    @property
    def wirelength_saved(self) -> float:
        return round(max(0.0, self.mst_length - self.steiner_length), 4)


def _manhattan(a: Point, b: Point) -> float:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def _prim_mst(nodes: Sequence[Point]) -> tuple[list[tuple[Point, Point]], float]:
    """Compute deterministic Manhattan Prim MST over a sequence of 2D points."""
    pts = list(dict.fromkeys(nodes))
    n = len(pts)
    if n < 2:
        return [], 0.0

    in_tree = [False] * n
    in_tree[0] = True
    edges: list[tuple[Point, Point]] = []
    total = 0.0

    for _ in range(n - 1):
        best_dist = float("inf")
        best_u = -1
        best_v = -1
        for u in range(n):
            if not in_tree[u]:
                continue
            for v in range(n):
                if in_tree[v]:
                    continue
                d = _manhattan(pts[u], pts[v])
                if d < best_dist - 1e-9 or (
                    abs(d - best_dist) <= 1e-9 and (pts[u], pts[v]) < (pts[best_u], pts[best_v])
                ):
                    best_dist = d
                    best_u = u
                    best_v = v
        in_tree[best_v] = True
        edges.append((pts[best_u], pts[best_v]))
        total += best_dist

    return edges, round(total, 4)


def _edge_to_clear_l_segments(
    a: Point,
    b: Point,
    obstacles: Sequence[tuple[float, float, float, float]],
) -> list[Segment]:
    """Convert a Manhattan edge (a, b) into 1 or 2 orthogonal segments avoiding obstacles."""
    x1, y1 = a
    x2, y2 = b
    if abs(x1 - x2) < 1e-6 and abs(y1 - y2) < 1e-6:
        return []
    if abs(x1 - x2) < 1e-6 or abs(y1 - y2) < 1e-6:
        return [(x1, y1, x2, y2)]

    hv: list[Segment] = [(x1, y1, x2, y1), (x2, y1, x2, y2)]
    vh: list[Segment] = [(x1, y1, x1, y2), (x1, y2, x2, y2)]

    if not obstacles:
        return hv

    hv_hits = sum(1 for s in hv for ob in obstacles if _segment_hits_box(s[0], s[1], s[2], s[3], ob, inset=2.0))
    vh_hits = sum(1 for s in vh for ob in obstacles if _segment_hits_box(s[0], s[1], s[2], s[3], ob, inset=2.0))
    return vh if vh_hits < hv_hits else hv


def _merge_collinear_segments(segs: Sequence[Segment]) -> list[Segment]:
    """Merge overlapping or touching collinear horizontal/vertical segments."""
    horiz: dict[float, list[tuple[float, float]]] = {}
    vert: dict[float, list[tuple[float, float]]] = {}

    for x1, y1, x2, y2 in segs:
        if abs(x1 - x2) < 1e-6 and abs(y1 - y2) < 1e-6:
            continue
        if abs(y1 - y2) < 1e-6:
            yk = round(y1, 4)
            horiz.setdefault(yk, []).append((min(x1, x2), max(x1, x2)))
        elif abs(x1 - x2) < 1e-6:
            xk = round(x1, 4)
            vert.setdefault(xk, []).append((min(y1, y2), max(y1, y2)))

    merged: list[Segment] = []

    for yk in sorted(horiz):
        ivs = sorted(horiz[yk])
        cur_lo, cur_hi = ivs[0]
        for lo, hi in ivs[1:]:
            if lo <= cur_hi + 1e-6:
                cur_hi = max(cur_hi, hi)
            else:
                merged.append((cur_lo, yk, cur_hi, yk))
                cur_lo, cur_hi = lo, hi
        merged.append((cur_lo, yk, cur_hi, yk))

    for xk in sorted(vert):
        ivs = sorted(vert[xk])
        cur_lo, cur_hi = ivs[0]
        for lo, hi in ivs[1:]:
            if lo <= cur_hi + 1e-6:
                cur_hi = max(cur_hi, hi)
            else:
                merged.append((xk, cur_lo, xk, cur_hi))
                cur_lo, cur_hi = lo, hi
        merged.append((xk, cur_lo, xk, cur_hi))

    return merged


def build_hanan_steiner_tree(
    pins: Sequence[Point],
    *,
    obstacles: Sequence[tuple[float, float, float, float]] = (),
    max_steiner_points: int = 8,
) -> SteinerTreeResult:
    """Build an obstacle-aware Rectilinear Steiner Tree on the Hanan grid via iterated 1-Steiner.

    For ``|P| >= 3``, constructs the Hanan grid ``H(P) = {x_i} x {y_j}`` and iteratively
    adds the Hanan point that yields the largest strict reduction in Manhattan MST length
    (Kahng & Robins Iterated 1-Steiner heuristic), then prunes degree-1/degree-2 Steiner
    points, decomposes edges into clear orthogonal L-segments, and merges collinear overlaps.
    """
    uniq_pins = tuple(sorted(dict.fromkeys((round(float(p[0]), 4), round(float(p[1]), 4)) for p in pins)))
    if len(uniq_pins) < 2:
        return SteinerTreeResult(
            pins=uniq_pins,
            steiner_points=(),
            segments=(),
            mst_length=0.0,
            steiner_length=0.0,
        )

    base_edges, mst_len = _prim_mst(uniq_pins)
    if len(uniq_pins) == 2:
        segs = _merge_collinear_segments(_edge_to_clear_l_segments(uniq_pins[0], uniq_pins[1], obstacles))
        seg_len = round(sum(abs(x2 - x1) + abs(y2 - y1) for x1, y1, x2, y2 in segs), 4)
        return SteinerTreeResult(
            pins=uniq_pins,
            steiner_points=(),
            segments=tuple(segs),
            mst_length=mst_len,
            steiner_length=seg_len,
        )

    # Construct Hanan grid candidate set H(P) \ P, excluding points strictly inside obstacles
    xs = sorted({p[0] for p in uniq_pins})
    ys = sorted({p[1] for p in uniq_pins})
    pin_set = set(uniq_pins)

    def _inside_obstacle(pt: Point) -> bool:
        px, py = pt
        return any(x1 + 1.0 < px < x2 - 1.0 and y1 + 1.0 < py < y2 - 1.0 for x1, y1, x2, y2 in obstacles)

    hanan_candidates: list[Point] = [
        (x, y)
        for x in xs
        for y in ys
        if (x, y) not in pin_set and not _inside_obstacle((x, y))
    ]

    # Iterated 1-Steiner (I1S) greedy selection
    chosen_steiner: list[Point] = []
    cur_nodes: list[Point] = list(uniq_pins)
    cur_edges, cur_len = base_edges, mst_len

    for _ in range(max(0, max_steiner_points)):
        best_pt: Point | None = None
        best_len = cur_len
        best_edges = cur_edges
        for cand in hanan_candidates:
            if cand in chosen_steiner:
                continue
            cand_edges, cand_len = _prim_mst([*cur_nodes, cand])
            if cand_len < best_len - 1e-6:
                best_len = cand_len
                best_pt = cand
                best_edges = cand_edges
        if best_pt is None:
            break
        chosen_steiner.append(best_pt)
        cur_nodes.append(best_pt)
        cur_edges = best_edges
        cur_len = best_len

    # Prune any Steiner point with degree <= 2 in the final MST
    if chosen_steiner:
        deg: dict[Point, int] = {p: 0 for p in cur_nodes}
        for u, v in cur_edges:
            deg[u] += 1
            deg[v] += 1
        kept_steiner = [s for s in chosen_steiner if deg.get(s, 0) >= 3]
        if len(kept_steiner) != len(chosen_steiner):
            chosen_steiner = kept_steiner
            cur_edges, cur_len = _prim_mst([*uniq_pins, *chosen_steiner])

    raw_segs: list[Segment] = []
    for u, v in cur_edges:
        raw_segs.extend(_edge_to_clear_l_segments(u, v, obstacles))
    merged_segs = _merge_collinear_segments(raw_segs)
    final_len = round(sum(abs(x2 - x1) + abs(y2 - y1) for x1, y1, x2, y2 in merged_segs), 4)

    return SteinerTreeResult(
        pins=uniq_pins,
        steiner_points=tuple(sorted(chosen_steiner)),
        segments=tuple(merged_segs),
        mst_length=mst_len,
        steiner_length=final_len,
    )


__all__ = ["SteinerTreeResult", "build_hanan_steiner_tree"]
