"""Deterministic 10*Z^2 semantic layout actions with atomic guard & SVS rollback."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from cktir.model import Module
from cktir.schematic import audit_svg_connectivity

from .compiler import compile_sketch
from .guard import audit_sketch_lock
from .render_svg import render_sketch_svg
from .types import GRID_STEP, Orient, PlaceSpec, SketchGeometryLock, SketchSpec

SUPPORTED_SEMANTIC_ACTIONS: tuple[str, ...] = (
    "compact_layout",
    "swap_columns",
    "align_row",
    "align_column",
    "flip_device",
    "shift_group",
)

_FLIP_H: dict[Orient, Orient] = {"R0": "MY", "MY": "R0", "R90": "R270", "R270": "R90", "R180": "MX", "MX": "R180"}
_FLIP_V: dict[Orient, Orient] = {"R0": "MX", "MX": "R0", "R90": "R270", "R270": "R90", "R180": "MY", "MY": "R180"}


@dataclass(frozen=True)
class SemanticActionResult:
    """Outcome of a single atomic semantic layout action."""

    action: str
    spec: SketchSpec
    lock: SketchGeometryLock
    committed: bool
    reason: str
    violations: tuple[str, ...] = ()


def _snap10(v: float) -> int:
    return int(round(v / GRID_STEP)) * GRID_STEP


def _materialize_places(spec: SketchSpec, lock: SketchGeometryLock, refs: set[str]) -> SketchSpec:
    """Ensure every ref in ``refs`` has an explicit PlaceSpec when detached from a branch/mirror/repeat."""
    elem_map = {e.ref: e for e in lock.elements}
    existing = {p.ref for p in spec.places}
    extra = [
        PlaceSpec(ref=r, orient=elem_map[r].orient, at=(elem_map[r].x, elem_map[r].y),
                  explicit_bulk=elem_map[r].explicit_bulk, symbol_hint=elem_map[r].symbol_hint)
        for r in sorted(refs) if r in elem_map and r not in existing
    ]
    if not extra:
        return spec
    new_branches = tuple(
        replace(b, items=tuple(it for it in b.items if it not in refs))
        for b in spec.branches
    )
    new_branches = tuple(b for b in new_branches if b.items)
    new_mirrors = tuple(
        replace(m, ref_map=tuple((s, d) for s, d in m.ref_map if s not in refs and d not in refs))
        for m in spec.mirrors
    )
    new_mirrors = tuple(m for m in new_mirrors if m.ref_map and any(b.id == m.source_id for b in new_branches))
    new_repeats = tuple(
        replace(rp, refs=tuple(r for r in rp.refs if r not in refs))
        for rp in spec.repeats
    )
    new_repeats = tuple(rp for rp in new_repeats if rp.refs)
    return replace(spec, branches=new_branches, mirrors=new_mirrors, repeats=new_repeats, places=(*spec.places, *extra))


def _set_positions(spec: SketchSpec, lock: SketchGeometryLock, new_xy: dict[str, tuple[int, int]]) -> SketchSpec:
    # Fast path: if all moved refs belong to whole branches with uniform dx/dy, shift branches directly
    branch_shifts: dict[str, tuple[int, int]] = {}
    elem_map = {e.ref: e for e in lock.elements}
    covered: set[str] = set()
    for br in spec.branches:
        if all(it in new_xy and it in elem_map for it in br.items):
            deltas = {(new_xy[it][0] - elem_map[it].x, new_xy[it][1] - elem_map[it].y) for it in br.items}
            if len(deltas) == 1:
                branch_shifts[br.id] = next(iter(deltas))
                covered.update(br.items)
    remaining = set(new_xy) - covered
    cur = _materialize_places(spec, lock, remaining) if remaining else spec
    new_branches = tuple(
        replace(b, axis_x=b.axis_x + branch_shifts[b.id][0], top_y=b.top_y + branch_shifts[b.id][1])
        if b.id in branch_shifts else b
        for b in cur.branches
    )
    new_places = tuple(
        replace(p, at=new_xy[p.ref], align_pin=None) if p.ref in remaining else p
        for p in cur.places
    )
    return replace(cur, branches=new_branches, places=new_places)


def _anchor_value(coords: list[int], anchor: str, elem_map: Mapping[str, Any], axis: int) -> int | None:
    if anchor == "median":
        s = sorted(coords)
        return _snap10(s[len(s) // 2])
    if anchor in ("top", "left"):
        return min(coords)
    if anchor in ("bottom", "right"):
        return max(coords)
    if anchor in elem_map:
        el = elem_map[anchor]
        return el.x if axis == 0 else el.y
    return None


def _build_candidate(
    spec: SketchSpec, lock: SketchGeometryLock, action: str, payload: Mapping[str, Any],
) -> tuple[SketchSpec | None, str]:
    elem_map = {e.ref: e for e in lock.elements}
    if action == "swap_columns":
        ra, rb = str(payload.get("ref_a", "")), str(payload.get("ref_b", ""))
        if ra not in elem_map or rb not in elem_map or ra == rb:
            return None, "invalid_swap_refs"
        xa, xb = elem_map[ra].x, elem_map[rb].x
        if xa == xb:
            return None, "already_same_column"
        # Swap full columns (preserving symmetry/branch coaxial partners on the same X)
        moves = {e.ref: (xb if e.x == xa else xa, e.y) for e in lock.elements if e.x in (xa, xb)}
        return _set_positions(spec, lock, moves), ""

    if action in ("align_row", "align_column"):
        axis = 1 if action == "align_row" else 0
        refs = [str(r) for r in payload.get("refs", ()) if str(r) in elem_map]
        if len(refs) < 2:
            return None, "requires_at_least_two_refs"
        anchor = str(payload.get("anchor", "median"))
        vals = [elem_map[r].y if axis == 1 else elem_map[r].x for r in refs]
        tgt = _anchor_value(vals, anchor, elem_map, axis)
        if tgt is None:
            return None, f"invalid_anchor:{anchor}"
        moves = {r: (elem_map[r].x, tgt) if axis == 1 else (tgt, elem_map[r].y) for r in refs}
        return _set_positions(spec, lock, moves), ""

    if action == "flip_device":
        ref = str(payload.get("ref", ""))
        axis_s = str(payload.get("axis", "h")).lower()
        if ref not in elem_map or axis_s not in ("h", "v"):
            return None, "invalid_flip_params"
        table = _FLIP_H if axis_s == "h" else _FLIP_V
        new_orient = table.get(elem_map[ref].orient, "R0")
        cur = _materialize_places(spec, lock, {ref})
        new_places = tuple(replace(p, orient=new_orient) if p.ref == ref else p for p in cur.places)
        dir_flip = {"left": "right", "right": "left"} if axis_s == "h" else {"up": "down", "down": "up"}
        new_stubs = tuple(replace(s, direction=dir_flip.get(s.direction, s.direction)) if s.ref == ref else s for s in cur.stubs)  # type: ignore[arg-type]
        new_markers = tuple(replace(m, direction=dir_flip.get(m.direction, m.direction)) if m.ref == ref else m for m in cur.markers)  # type: ignore[arg-type]
        return replace(cur, places=new_places, stubs=new_stubs, markers=new_markers), ""

    if action == "shift_group":
        refs = [str(r) for r in payload.get("refs", ()) if str(r) in elem_map]
        dx, dy = int(payload.get("dx", 0)), int(payload.get("dy", 0))
        if not refs or (dx == 0 and dy == 0):
            return None, "empty_shift"
        if dx % GRID_STEP != 0 or dy % GRID_STEP != 0:
            return None, "off_lattice_shift"
        moves = {r: (elem_map[r].x + dx, elem_map[r].y + dy) for r in refs}
        return _set_positions(spec, lock, moves), ""

    return None, f"unsupported_action:{action}"


def apply_semantic_action(
    module: Module,
    spec: SketchSpec,
    payload: Mapping[str, Any],
    *,
    compact_fn: Callable[..., Any] | None = None,
) -> SemanticActionResult:
    """Apply a single deterministic semantic layout action with atomic guard & SVS rollback."""
    action = str(payload.get("action", "")).strip()
    before_lock, before_viols = compile_sketch(module, spec)
    if action not in SUPPORTED_SEMANTIC_ACTIONS:
        return SemanticActionResult(action, spec, before_lock, False, f"unsupported_action:{action}")

    if action == "compact_layout":
        if compact_fn is None:
            return SemanticActionResult(action, spec, before_lock, False, "compact_fn_unavailable")
        res = compact_fn(
            module,
            spec,
            min_col_gap=int(payload.get("min_col_gap", 30)),
            min_row_gap=int(payload.get("min_row_gap", 30)),
            max_aspect_ratio=float(payload.get("max_aspect_ratio", 2.8)),
        )
        return SemanticActionResult(action, res.spec, res.lock, bool(res.committed), str(res.reason))

    cand, err = _build_candidate(spec, before_lock, action, payload)
    if cand is None:
        return SemanticActionResult(action, spec, before_lock, False, err)

    after_lock, after_viols = compile_sketch(module, cand)
    if after_viols:
        return SemanticActionResult(action, spec, before_lock, False, "compile_violations", tuple(v.code for v in after_viols))

    lock_viols = audit_sketch_lock(module, after_lock, check_port_terminals=True, check_signal_continuity=True)
    if lock_viols:
        return SemanticActionResult(action, spec, before_lock, False, "guard_violations", tuple(v.code for v in lock_viols))

    b_audit = audit_svg_connectivity(render_sketch_svg(module, before_lock), module)
    a_audit = audit_svg_connectivity(render_sketch_svg(module, after_lock), module)
    if (b_audit.passed and not a_audit.passed) or len(a_audit.shorts) > 0 or len(a_audit.opens) > len(b_audit.opens):
        return SemanticActionResult(action, spec, before_lock, False, "svs_regression")

    return SemanticActionResult(action, cand, after_lock, True, f"applied_{action}")
