"""Layer B — Export a compiled schematic PassSnapshot to a round-trippable semantic-layout-plan-v3 JSON."""
from __future__ import annotations

from typing import Any

from cktir.model import Module

from ..config import GRID_UNIT
from .p4_orient import _infer_symbol_orientation, _symbol_center
from .semantic_plan import SEMANTIC_PLAN_V3_SCHEMA, _is_eligible_stub_net
from .snapshot import PassSnapshot

_ORIGIN_X: int = 180
_ORIGIN_Y: int = 140
_DEFAULT_COL_PITCH: float = 160.0
_DEFAULT_ROW_PITCH: float = 140.0


def _infer_port_sides(
    module: Module,
    snapshot: PassSnapshot,
) -> dict[str, list[str]]:
    """Infer left/right port_sides from snapshot local ports and module signal port directions."""
    all_rails = set(snapshot.power_rails | snapshot.ground_rails)
    left_ports: list[str] = []
    right_ports: list[str] = []
    local_left = {p for p, _ in snapshot.local_left_ports}
    local_right = {p for p, _ in snapshot.local_right_ports}

    for pname in sorted(module.ports):
        if pname in all_rails:
            continue
        port = module.ports[pname]
        if pname in local_left:
            left_ports.append(pname)
        elif pname in local_right or port.direction == "out":
            right_ports.append(pname)
        elif port.direction == "in" and getattr(port, "category", "signal") == "signal":
            left_ports.append(pname)

    out: dict[str, list[str]] = {}
    if left_ports:
        out["left"] = left_ports
    if right_ports:
        out["right"] = right_ports
    return out


def export_semantic_plan(
    module: Module,
    snapshot: PassSnapshot,
    *,
    schema: str = SEMANTIC_PLAN_V3_SCHEMA,
    circuit_role: str = "",
    grid_unit: int = GRID_UNIT,
    include_grid_xy: bool = True,
) -> dict[str, Any]:
    """Export a compiled ``PassSnapshot`` into a valid, round-trippable ``plan.json`` dict.

    Enables the compiler-first workflow: compile a deterministic baseline schematic, export
    its equivalent ``semantic-layout-plan-v3`` JSON (including ``grid_xy`` coordinates), and
    let an LLM/VLM apply targeted delta overrides instead of synthesizing every slot cold.
    """
    step = max(1, int(grid_unit))
    dev_map = dict(snapshot.placed_devs)
    inst_map = dict(snapshot.placed_insts)
    dev_set = set(module.devices.keys())

    all_centers: list[tuple[float, float]] = [
        _symbol_center(sr) for sr in (*dev_map.values(), *inst_map.values())
    ]
    min_x = min((c[0] for c in all_centers), default=float(_ORIGIN_X))
    min_y = min((c[1] for c in all_centers), default=float(_ORIGIN_Y))

    placements: list[dict[str, Any]] = []
    for ref in sorted(module.devices):
        sr = dev_map.get(ref)
        if sr is None:
            continue
        cx, cy = _symbol_center(sr)
        flip_x, horizontal, _ = _infer_symbol_orientation(module.devices[ref], sr)
        col = round((cx - min_x) / _DEFAULT_COL_PITCH, 2)
        tier = round((cy - min_y) / _DEFAULT_ROW_PITCH, 2)
        entry: dict[str, Any] = {
            "ref": ref,
            "col": col,
            "tier": tier,
            "flip_x": bool(flip_x),
            "horizontal": bool(horizontal),
        }
        if include_grid_xy:
            gx = int(round((cx - min_x) / step))
            gy = int(round((cy - min_y) / step))
            entry["grid_xy"] = [gx, gy]
        placements.append(entry)

    for ref in sorted(module.instances):
        sr = inst_map.get(ref)
        if sr is None:
            continue
        cx, cy = _symbol_center(sr)
        col = round((cx - min_x) / _DEFAULT_COL_PITCH, 2)
        tier = round((cy - min_y) / _DEFAULT_ROW_PITCH, 2)
        entry = {
            "ref": f"inst:{ref}" if ref in dev_set else ref,
            "col": col,
            "tier": tier,
            "flip_x": False,
            "horizontal": False,
        }
        if include_grid_xy:
            gx = int(round((cx - min_x) / step))
            gy = int(round((cy - min_y) / step))
            entry["grid_xy"] = [gx, gy]
        placements.append(entry)

    placements.sort(key=lambda item: (item["col"], item["tier"], item["ref"]))

    sym_pairs: list[list[str]] = []
    valid_refs = dev_set | set(module.instances.keys())
    seen_sym: set[frozenset[str]] = set()
    for sp in snapshot.symmetry_pairs:
        if sp.left_ref in valid_refs and sp.right_ref in valid_refs and sp.left_ref != sp.right_ref:
            key = frozenset((sp.left_ref, sp.right_ref))
            if key not in seen_sym:
                seen_sym.add(key)
                sym_pairs.append([sp.left_ref, sp.right_ref])

    out: dict[str, Any] = {
        "schema": schema,
        "circuit_role": circuit_role or snapshot.placement_strategy or module.name.lower(),
        "symmetry_pairs": sym_pairs,
        "placements": placements,
    }

    eligible_stubs = [
        n for n in sorted(set(snapshot.stubbed_nets))
        if _is_eligible_stub_net(n, module)
    ]
    if eligible_stubs:
        out["net_hints"] = {"stub_nets": eligible_stubs}

    port_sides = _infer_port_sides(module, snapshot)
    if port_sides:
        out["port_sides"] = port_sides

    return out


__all__ = ["export_semantic_plan"]
