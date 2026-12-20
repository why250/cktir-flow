"""Layer B — Serialization helpers for SemanticLayoutPlan."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

_EXTENDED_SCHEMAS = ("semantic-layout-plan-v2", "semantic-layout-plan-v3")
_V3_SCHEMA = "semantic-layout-plan-v3"

if TYPE_CHECKING:
    from .semantic_plan import SemanticLayoutPlan


def _plan_to_raw_dict(raw: SemanticLayoutPlan, dev_set: set[str]) -> dict[str, Any]:
    inst_collisions = {s.ref for s in raw.placements if s.is_instance and s.ref in dev_set}

    def _fmt_ref(ref: str, *, is_inst: bool | None = None) -> str:
        if is_inst is True and ref in dev_set:
            return f"inst:{ref}"
        if is_inst is None and ref in inst_collisions:
            return f"inst:{ref}"
        return ref

    placements: list[dict[str, Any]] = []
    for s in raw.placements:
        item: dict[str, Any] = {
            "ref": _fmt_ref(s.ref, is_inst=s.is_instance),
            "col": s.col,
            "tier": s.tier,
            "flip_x": s.flip_x,
            "horizontal": s.horizontal,
        }
        if s.grid_xy is not None:
            item["grid_xy"] = [s.grid_xy[0], s.grid_xy[1]]
        elif s.grid_dx or s.grid_dy:
            item["grid_dx"] = s.grid_dx
            item["grid_dy"] = s.grid_dy
        if s.lock:
            item["lock"] = True
        placements.append(item)
    out: dict[str, Any] = {
        "schema": raw.schema,
        "circuit_role": raw.circuit_role,
        "symmetry_pairs": [[_fmt_ref(a), _fmt_ref(b)] for a, b in raw.symmetry_pairs],
        "placements": placements,
    }
    if raw.schema in _EXTENDED_SCHEMAS:
        is_v3 = raw.schema == _V3_SCHEMA
        if raw.partial:
            out["partial"] = True
        if raw.density and raw.density != "normal":
            out["density"] = raw.density
        if raw.groups:
            out["groups"] = [
                {"id": g.id, "refs": [_fmt_ref(r) for r in g.refs], "order": g.order}
                for g in raw.groups
            ]
        if raw.align_x:
            out["align_x"] = [[_fmt_ref(r) for r in a] for a in raw.align_x]
        nh = raw.net_hints
        has_feedback = is_v3 and bool(nh.feedback_nets)
        if (
            nh.stub_nets
            or nh.must_route_nets
            or nh.diff_pairs
            or nh.corridors
            or nh.waypoints
            or has_feedback
        ):
            hints: dict[str, Any] = {
                "stub_nets": list(nh.stub_nets),
                "diff_pairs": [list(p) for p in nh.diff_pairs],
                "corridors": [{"net": n, "side": s} for n, s in nh.corridors],
            }
            if nh.must_route_nets:
                hints["must_route_nets"] = list(nh.must_route_nets)
            if nh.waypoints:
                hints["waypoints"] = [
                    {"net": n, "points": [[gx, gy] for gx, gy in pts]} for n, pts in nh.waypoints
                ]
            if has_feedback:
                hints["feedback_nets"] = list(nh.feedback_nets)
            out["net_hints"] = hints
        if raw.port_sides:
            out["port_sides"] = {side: list(ports) for side, ports in raw.port_sides}
        if raw.port_anchors:
            out["port_anchors"] = {p: [xy[0], xy[1]] for p, xy in raw.port_anchors}
        if is_v3:
            if not raw.rails.is_empty:
                out["rails"] = raw.rails.to_dict()
            if raw.signal_paths:
                out["signal_paths"] = [[_fmt_ref(r) for r in chain] for chain in raw.signal_paths]
    return out
