"""Layer B — Serialization helpers for SemanticLayoutPlan."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

_EXTENDED_SCHEMAS = ("semantic-layout-plan-v2", "semantic-layout-plan-v3")

if TYPE_CHECKING:
    from .semantic_plan import SemanticLayoutPlan


def _plan_to_raw_dict(raw: SemanticLayoutPlan, dev_set: set[str]) -> dict[str, Any]:
    placements: list[dict[str, Any]] = []
    for s in raw.placements:
        item: dict[str, Any] = {
            "ref": f"inst:{s.ref}" if s.is_instance and s.ref in dev_set else s.ref,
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
        "symmetry_pairs": [list(p) for p in raw.symmetry_pairs],
        "placements": placements,
    }
    if raw.schema in _EXTENDED_SCHEMAS:
        if raw.partial:
            out["partial"] = True
        if raw.groups:
            out["groups"] = [{"id": g.id, "refs": list(g.refs), "order": g.order} for g in raw.groups]
        if raw.align_x:
            out["align_x"] = [list(a) for a in raw.align_x]
        nh = raw.net_hints
        if nh.stub_nets or nh.must_route_nets or nh.diff_pairs or nh.corridors or nh.waypoints:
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
            out["net_hints"] = hints
        if raw.port_sides:
            out["port_sides"] = {side: list(ports) for side, ports in raw.port_sides}
        if raw.port_anchors:
            out["port_anchors"] = {p: [xy[0], xy[1]] for p, xy in raw.port_anchors}
    return out

