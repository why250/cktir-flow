"""Layer D: General routing aesthetics anti-pattern detectors (short jog stubs & parallel double lines)."""
from __future__ import annotations

import re
from dataclasses import dataclass

_PATH_TAG_RE = re.compile(r"<path\b([^>]*)/>")
_D_ATTR_RE = re.compile(r'\bd="([^"]+)"')
_STROKE_ATTR_RE = re.compile(r'\bstroke="(#[0-9a-fA-F]{3,8})"')
_TOKEN_RE = re.compile(r"[ML]\s*(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)")
_RAIL_STROKES: frozenset[str] = frozenset({"#dc2626", "#475569", "#1e293b", "#334155", "#64748b", "#0f172a"})


@dataclass(frozen=True)
class ShortJogStub:
    """An off-grid micro-jog segment between two perpendicular wire segments."""

    x1: float
    y1: float
    x2: float
    y2: float
    length: float


@dataclass(frozen=True)
class ParallelDoubleLine:
    """Two closely spaced parallel wire segments with substantial perpendicular overlap."""

    orientation: str  # "H" or "V"
    coord_a: float
    coord_b: float
    gap: float
    overlap_start: float
    overlap_end: float


@dataclass(frozen=True)
class RoutingAestheticsReport:
    """Summary of general routing anti-patterns detected in a compiled schematic SVG."""

    short_jog_stubs: tuple[ShortJogStub, ...] = ()
    parallel_double_lines: tuple[ParallelDoubleLine, ...] = ()
    floating_mutual_boxes: tuple[str, ...] = ()

    @property
    def total_defects(self) -> int:
        return len(self.short_jog_stubs) + len(self.parallel_double_lines) + len(self.floating_mutual_boxes)


def _iter_signal_subpaths(svg: str) -> list[list[tuple[float, float]]]:
    """Extract orthogonal signal-wire polylines from SVG <path> elements."""
    subpaths: list[list[tuple[float, float]]] = []
    for match in _PATH_TAG_RE.finditer(svg):
        attrs = match.group(1)
        d_m = _D_ATTR_RE.search(attrs)
        s_m = _STROKE_ATTR_RE.search(attrs)
        if not d_m or not s_m:
            continue
        d_attr, stroke = d_m.group(1), s_m.group(1).lower()
        if stroke in _RAIL_STROKES:
            continue
        cur: list[tuple[float, float]] = []
        for tok in _TOKEN_RE.finditer(d_attr):
            cmd = tok.group(0)[0]
            pt = (float(tok.group(1)), float(tok.group(2)))
            if cmd == "M":
                if len(cur) >= 2:
                    subpaths.append(cur)
                cur = [pt]
            else:
                cur.append(pt)
        if len(cur) >= 2:
            subpaths.append(cur)
    return subpaths


def _seg_dir(a: tuple[float, float], b: tuple[float, float]) -> tuple[str, float]:
    dx = abs(b[0] - a[0])
    dy = abs(b[1] - a[1])
    if dy < 0.5 and dx >= 0.5:
        return "H", dx
    if dx < 0.5 and dy >= 0.5:
        return "V", dy
    return "D", dx + dy


def detect_short_jog_stubs(
    svg: str,
    *,
    min_jog_len: float = 2.0,
    max_jog_len: float = 18.0,
    min_neighbor_len: float = 18.0,
) -> tuple[ShortJogStub, ...]:
    """Detect off-grid A* snap stubs and micro-doglegs inside signal wire polylines.

    Flags:
    - Terminal snap stubs: a short first or last segment (``min_jog_len <= len <= max_jog_len``)
      of a multi-bend polyline (>= 4 segments) immediately followed/preceded by a perpendicular run.
    - Interior micro-jogs: a short orthogonal segment sandwiched between two perpendicular
      segments of length >= ``min_neighbor_len``.
    """
    hits: list[ShortJogStub] = []
    for pts in _iter_signal_subpaths(svg):
        segs = [(pts[i], pts[i + 1], *_seg_dir(pts[i], pts[i + 1])) for i in range(len(pts) - 1)]
        segs = [s for s in segs if s[2] in ("H", "V")]
        n = len(segs)
        if n < 3:
            continue
        for idx, (p1, p2, orient, length) in enumerate(segs):
            if not (min_jog_len <= length <= max_jog_len):
                continue
            if 0 < idx < n - 1:
                prev_o, prev_l = segs[idx - 1][2], segs[idx - 1][3]
                next_o, next_l = segs[idx + 1][2], segs[idx + 1][3]
                if prev_o != orient and next_o != orient and prev_l >= min_neighbor_len and next_l >= min_neighbor_len:
                    hits.append(ShortJogStub(p1[0], p1[1], p2[0], p2[1], round(length, 1)))
            elif n >= 4:
                nb = segs[1] if idx == 0 else segs[-2]
                if nb[2] != orient and nb[3] >= min_neighbor_len:
                    hits.append(ShortJogStub(p1[0], p1[1], p2[0], p2[1], round(length, 1)))
    return tuple(hits)


def detect_parallel_double_lines(
    svg: str,
    *,
    min_gap: float = 0.5,
    max_gap: float = 10.0,
    min_overlap: float = 20.0,
) -> tuple[ParallelDoubleLine, ...]:
    """Detect closely spaced parallel signal wire segments that visually blur into double lines."""
    h_segs: list[tuple[float, float, float]] = []
    v_segs: list[tuple[float, float, float]] = []
    for pts in _iter_signal_subpaths(svg):
        for i in range(len(pts) - 1):
            p1, p2 = pts[i], pts[i + 1]
            orient, length = _seg_dir(p1, p2)
            if length < min_overlap:
                continue
            if orient == "H":
                h_segs.append((p1[1], min(p1[0], p2[0]), max(p1[0], p2[0])))
            elif orient == "V":
                v_segs.append((p1[0], min(p1[1], p2[1]), max(p1[1], p2[1])))

    hits: list[ParallelDoubleLine] = []
    seen: set[tuple[str, float, float, float, float]] = set()
    for orient, bucket in (("H", h_segs), ("V", v_segs)):
        for i in range(len(bucket)):
            c1, lo1, hi1 = bucket[i]
            for j in range(i + 1, len(bucket)):
                c2, lo2, hi2 = bucket[j]
                gap = abs(c1 - c2)
                if not (min_gap < gap <= max_gap):
                    continue
                ov_lo = max(lo1, lo2)
                ov_hi = min(hi1, hi2)
                if ov_hi - ov_lo < min_overlap:
                    continue
                ca, cb = (c1, c2) if c1 <= c2 else (c2, c1)
                key = (orient, round(ca, 1), round(cb, 1), round(ov_lo, 1), round(ov_hi, 1))
                if key not in seen:
                    seen.add(key)
                    hits.append(
                        ParallelDoubleLine(
                            orientation=orient,
                            coord_a=round(ca, 1),
                            coord_b=round(cb, 1),
                            gap=round(gap, 1),
                            overlap_start=round(ov_lo, 1),
                            overlap_end=round(ov_hi, 1),
                        )
                    )
    return tuple(hits)



_MUTUAL_GROUP_RE = re.compile(r'<g\s+class="device mutual"\s+data-ref="([^"]+)"[^>]*>(.*?)</g>', re.DOTALL)


def detect_floating_mutual_boxes(svg: str) -> tuple[str, ...]:
    """Detect ``mutual`` (K) coupling devices rendered as floating 2-pin boxes instead of coupling arcs/badges."""
    hits: list[str] = []
    for m in _MUTUAL_GROUP_RE.finditer(svg):
        ref, body = m.group(1), m.group(2)
        if "<rect " in body and "<line " in body and "mutual-coupling" not in body:
            hits.append(ref)
    return tuple(hits)


def audit_routing_aesthetics(
    svg: str,
    *,
    max_jog_len: float = 18.0,
    max_parallel_gap: float = 10.0,
    min_parallel_overlap: float = 20.0,
) -> RoutingAestheticsReport:
    """Run all general routing aesthetic anti-pattern checks on a compiled schematic SVG."""
    return RoutingAestheticsReport(
        short_jog_stubs=detect_short_jog_stubs(svg, max_jog_len=max_jog_len),
        parallel_double_lines=detect_parallel_double_lines(
            svg, max_gap=max_parallel_gap, min_overlap=min_parallel_overlap
        ),
        floating_mutual_boxes=detect_floating_mutual_boxes(svg),
    )
