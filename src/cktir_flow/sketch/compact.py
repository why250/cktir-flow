"""Pure-Python 10*Z^2-locked 1D/2D whitespace compactor for relational SketchSpec."""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from cktir.model import Module
from cktir.schematic import audit_svg_connectivity

from .compiler import compile_sketch
from .guard import audit_sketch_lock, compute_sketch_area_utilization
from .labels import count_label_collisions, solve_cohort_labels
from .render_svg import render_sketch_svg
from .types import (
    GRID_STEP,
    BranchSpec,
    MirrorSpec,
    Point,
    RailSpec,
    RouteSpec,
    SketchGeometryLock,
    SketchSpec,
)

if TYPE_CHECKING:
    import cktir_flow.sketch.compact  # noqa: F401  # Wave-1 standalone import-graph shim; wired in Wave 2A


@dataclass(frozen=True)
class CompactResult:
    """Before/after metrics and atomic commit status for ``compact_sketch_spec``."""

    spec: SketchSpec
    lock: SketchGeometryLock
    before_util: float
    after_util: float
    before_aspect: float
    after_aspect: float
    before_crossings: int
    after_crossings: int
    committed: bool
    reason: str


def _snap10(v: float) -> int:
    return int(round(v / GRID_STEP)) * GRID_STEP


def _count_wire_crossings(lock: SketchGeometryLock) -> int:
    horiz = [(n, y1, min(x1, x2), max(x1, x2)) for n, segs in lock.wires for x1, y1, x2, y2 in segs if y1 == y2 and x1 != x2]
    vert = [(n, x1, min(y1, y2), max(y1, y2)) for n, segs in lock.wires for x1, y1, x2, y2 in segs if x1 == x2 and y1 != y2]
    return sum(1 for hn, hy, hx1, hx2 in horiz for vn, vx, vy1, vy2 in vert if hn != vn and hx1 < vx < hx2 and vy1 < hy < vy2)


def _aspect_ratio(lock: SketchGeometryLock) -> float:
    if lock.viewbox[2] > 0 and lock.viewbox[3] > 0:
        vw, vh = float(lock.viewbox[2]), float(lock.viewbox[3])
    elif lock.elements:
        vw = float(max(e.keepout[2] for e in lock.elements) - min(e.keepout[0] for e in lock.elements) + 48)
        vh = float(max(e.keepout[3] for e in lock.elements) - min(e.keepout[1] for e in lock.elements) + 48)
    else:
        return 1.0
    return round(max(vw, vh) / max(1.0, min(vw, vh)), 3)


def _merge_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    if not intervals:
        return []
    ordered = sorted(intervals)
    merged: list[list[int]] = [[ordered[0][0], ordered[0][1]]]
    for lo, hi in ordered[1:]:
        if lo <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], hi)
        else:
            merged.append([lo, hi])
    return [(a, b) for a, b in merged]


def _build_axis_mapper(
    bands: list[tuple[int, int]], lock: SketchGeometryLock, *, axis: str, min_gap: int,
) -> tuple[list[tuple[int, int, int]], bool]:
    if len(bands) <= 1:
        return ([(b[0], b[1], 0) for b in bands], False)
    shifts, changed = [0], False
    for idx in range(len(bands) - 1):
        prev_hi, next_lo = bands[idx][1], bands[idx + 1][0]
        cut = (prev_hi + next_lo) // 2
        if axis == "x":
            n_cross = sum(1 for _, segs in lock.wires for x1, y1, x2, y2 in segs if y1 == y2 and min(x1, x2) < cut < max(x1, x2))
        else:
            n_cross = sum(1 for _, segs in lock.wires for x1, y1, x2, y2 in segs if x1 == x2 and min(y1, y2) < cut < max(y1, y2))
        req_gap = _snap10(min_gap + GRID_STEP * min(4, n_cross // 2))
        excess = (next_lo - prev_hi) - req_gap
        delta = -((excess // GRID_STEP) * GRID_STEP) if excess >= GRID_STEP else 0
        if delta < 0:
            changed = True
        shifts.append(shifts[-1] + delta)
    return ([(bands[i][0], bands[i][1], shifts[i]) for i in range(len(bands))], changed)


def _map_coord(val: int, table: list[tuple[int, int, int]]) -> int:
    if not table:
        return val
    if val <= table[0][1]:
        return val + table[0][2]
    for i in range(len(table) - 1):
        lo_i, hi_i, sh_i = table[i]
        lo_n, _hi_n, sh_n = table[i + 1]
        if lo_i <= val <= hi_i:
            return val + sh_i
        if hi_i < val < lo_n:
            frac = (val - hi_i) / max(1, lo_n - hi_i)
            return _snap10((hi_i + sh_i) + frac * ((lo_n + sh_n) - (hi_i + sh_i)))
    return val + table[-1][2]


def _remap_point(pt: Point, xt: list[tuple[int, int, int]], yt: list[tuple[int, int, int]]) -> Point:
    return (_map_coord(pt[0], xt), _map_coord(pt[1], yt))


def _is_raw_point(val: object) -> bool:
    return isinstance(val, tuple) and len(val) == 2 and isinstance(val[0], int)


def _apply_compaction_transform(
    spec: SketchSpec, lock: SketchGeometryLock, *, compact_x: bool, compact_y: bool, min_col_gap: int, min_row_gap: int,
) -> SketchSpec | None:
    if not lock.elements:
        return None
    x_bands = _merge_intervals([(e.keepout[0], e.keepout[2]) for e in lock.elements])
    y_bands = _merge_intervals([(e.keepout[1], e.keepout[3]) for e in lock.elements])
    xt, x_changed = _build_axis_mapper(x_bands, lock, axis="x", min_gap=min_col_gap) if compact_x else ([(b[0], b[1], 0) for b in x_bands], False)
    yt, y_changed = _build_axis_mapper(y_bands, lock, axis="y", min_gap=min_row_gap) if compact_y else ([(b[0], b[1], 0) for b in y_bands], False)
    if not x_changed and not y_changed:
        return None

    branch_map: dict[str, BranchSpec] = {}
    new_branches: list[BranchSpec] = []
    for br in spec.branches:
        nbr = replace(br, axis_x=_map_coord(br.axis_x, xt), top_y=_map_coord(br.top_y, yt))
        branch_map[br.id] = nbr
        new_branches.append(nbr)

    new_mirrors: list[MirrorSpec] = []
    for mir in spec.mirrors:
        old_src = next((b for b in spec.branches if b.id == mir.source_id), None)
        if old_src is not None and mir.source_id in branch_map:
            new_src_x = branch_map[mir.source_id].axis_x
            new_dst_x = _map_coord(2 * mir.symmetry_x - old_src.axis_x, xt)
            sym_x = _snap10((new_src_x + new_dst_x) / 2.0)
            if abs(new_src_x - sym_x) < max(GRID_STEP, min_col_gap // 2):
                sym_x = _map_coord(mir.symmetry_x, xt)
            new_mirrors.append(replace(mir, symmetry_x=sym_x))
        else:
            new_mirrors.append(replace(mir, symmetry_x=_map_coord(mir.symmetry_x, xt)))

    new_places = tuple(replace(pl, at=_remap_point(pl.at, xt, yt)) if pl.at is not None else pl for pl in spec.places)
    new_repeats = tuple(replace(rp, start_x=_map_coord(rp.start_x, xt), start_y=_map_coord(rp.start_y, yt)) for rp in spec.repeats)

    new_rails: list[RailSpec] = []
    for rl in spec.rails:
        x1, x2 = _map_coord(rl.x_span[0], xt), _map_coord(rl.x_span[1], xt)
        if x2 <= x1:
            x2 = x1 + GRID_STEP * 4
        new_rails.append(replace(rl, y=_map_coord(rl.y, yt), x_span=(x1, x2), marker_x=max(x1, min(x2, _map_coord(rl.marker_x, xt)))))

    new_routes: list[RouteSpec] = []
    for rt in spec.routes:
        na = _remap_point(rt.a, xt, yt) if _is_raw_point(rt.a) else rt.a  # type: ignore[arg-type]
        nb = _remap_point(rt.b, xt, yt) if _is_raw_point(rt.b) else rt.b  # type: ignore[arg-type]
        nvia = tuple(_remap_point(v, xt, yt) for v in rt.via)
        ntaps = tuple(_remap_point(t, xt, yt) if _is_raw_point(t) else t for t in rt.taps)  # type: ignore[arg-type]
        ncoord = (_map_coord(rt.coord, yt) if rt.axis == "h" else _map_coord(rt.coord, xt)) if rt.kind == "trunk" else rt.coord
        new_routes.append(replace(rt, a=na, b=nb, via=nvia, taps=ntaps, coord=ncoord))

    return replace(
        spec, branches=tuple(new_branches), mirrors=tuple(new_mirrors),
        places=new_places, repeats=new_repeats, rails=tuple(new_rails), routes=tuple(new_routes),
    )


def compact_sketch_spec(
    module: Module, spec: SketchSpec, *, min_col_gap: int = 30, min_row_gap: int = 30, max_aspect_ratio: float = 2.8,
) -> CompactResult:
    """Compact whitespace in a SketchSpec on 10*Z^2 with strict monotonic SVS & crossing rollback."""
    before_lock, before_viols = compile_sketch(module, spec)
    b_util, b_ar, b_cross = compute_sketch_area_utilization(before_lock), _aspect_ratio(before_lock), _count_wire_crossings(before_lock)
    if before_viols or audit_sketch_lock(module, before_lock, check_port_terminals=True, check_signal_continuity=True):
        return CompactResult(spec, before_lock, b_util, b_util, b_ar, b_ar, b_cross, b_cross, False, "initial_violations")

    port_nets = frozenset(module.ports)
    b_labels = before_lock.labels or solve_cohort_labels(before_lock, port_nets=port_nets)
    b_ll, _ = count_label_collisions(before_lock, b_labels, port_nets=port_nets, min_gap=0)
    b_audit = audit_svg_connectivity(render_sketch_svg(module, before_lock), module)

    best: tuple[tuple[int, float, float], SketchSpec, SketchGeometryLock, float, float, int, str] | None = None
    last_reject = "no_compaction_opportunity"

    for label, cx, cy in (("2d", True, True), ("x_only", True, False), ("y_only", False, True)):
        cand = _apply_compaction_transform(spec, before_lock, compact_x=cx, compact_y=cy, min_col_gap=min_col_gap, min_row_gap=min_row_gap)
        if cand is None:
            continue
        a_lock, a_viols = compile_sketch(module, cand)
        if a_viols:
            last_reject = f"{label}:guard_violations"
            continue
        if audit_sketch_lock(module, a_lock, check_port_terminals=True, check_signal_continuity=True):
            last_reject = f"{label}:lock_audit_failed"
            continue
        a_cross = _count_wire_crossings(a_lock)
        if a_cross > b_cross:
            last_reject = f"{label}:crossings_increased"
            continue
        a_labels = solve_cohort_labels(a_lock, port_nets=port_nets)
        a_ll, _ = count_label_collisions(a_lock, a_labels, port_nets=port_nets, min_gap=0)
        if a_ll > b_ll:
            last_reject = f"{label}:label_overlap_increased"
            continue
        a_audit = audit_svg_connectivity(render_sketch_svg(module, a_lock), module)
        if (b_audit.passed and not a_audit.passed) or len(a_audit.shorts) > 0 or len(a_audit.opens) > len(b_audit.opens):
            last_reject = f"{label}:svs_regression"
            continue
        a_util, a_ar = compute_sketch_area_utilization(a_lock), _aspect_ratio(a_lock)
        if not (a_util > b_util + 1e-4 or a_ar < b_ar - 1e-3):
            last_reject = f"{label}:no_metric_improvement"
            continue
        rank = (1 if a_ar <= max_aspect_ratio else 0, a_util, -a_ar)
        if best is None or rank > best[0]:
            best = (rank, cand, replace(a_lock, labels=a_labels), a_util, a_ar, a_cross, f"compacted_{label}")

    if best is None:
        return CompactResult(spec, before_lock, b_util, b_util, b_ar, b_ar, b_cross, b_cross, False, last_reject)
    _, b_spec, b_lock, util, ar, cross, reason = best
    return CompactResult(b_spec, b_lock, b_util, util, b_ar, ar, b_cross, cross, True, reason)
