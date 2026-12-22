"""Clean-room Apache-2.0 serializer emitting ``analog-canvas-eda-source-v3`` payloads."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from cktir.model import Design, Module

from ..compiler import FlowSchematicCompiler, ModuleGeometryPlan, geometry_plan_from_snapshot
from ..config import GRID_UNIT, FlowConfig
from ..layer_a.device_catalog import EDA_DEVICE_CLASS_MAP as _DEVICE_CLASS_MAP
from .canvas_json import export_geometry_canvas_json

_COORDINATE_SYSTEM = "Analog Canvas source coordinates (x right, y down)"


def _orient_to_transform(orient: str) -> dict[str, Any]:
    if orient == "MY":
        return {"rotation": 0, "mirror": "horizontal"}
    if orient == "MX":
        return {"rotation": 0, "mirror": "vertical"}
    if orient == "R90":
        return {"rotation": 90, "mirror": "none"}
    if orient == "R180":
        return {"rotation": 180, "mirror": "none"}
    if orient == "R270":
        return {"rotation": 270, "mirror": "none"}
    return {"rotation": 0, "mirror": "none"}


def _normalize_port_direction(raw_dir: str | None) -> str:
    lowered = (raw_dir or "").strip().lower()
    if lowered in ("in", "input"):
        return "input"
    if lowered in ("out", "output"):
        return "output"
    return "inout"


def _normalize_source_direction(raw_dir: str | None) -> str:
    lowered = (raw_dir or "").strip().lower()
    if lowered in ("in", "input"):
        return "input"
    if lowered in ("out", "output"):
        return "output"
    if lowered in ("passive", "generated-supply"):
        return lowered
    return "inout"


def _extract_source_parameters(mod: Module, ref: str, is_subckt: bool) -> dict[str, str]:
    obj = mod.instances.get(ref) if is_subckt else mod.devices.get(ref)
    raw_params = getattr(obj, "params", None) if obj is not None else None
    if not isinstance(raw_params, dict):
        return {}
    return {str(k): str(v) for k, v in sorted(raw_params.items())}


def _extract_routes_and_junctions(
    plan: ModuleGeometryPlan,
    net_id_map: dict[str, str],
    terminal_lookup: dict[tuple[str, int, int], tuple[str, str]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Extract schema-compliant ``routes`` and route-anchor ``junctions`` from ModuleGeometryPlan.wires."""
    vb_x, vb_y, _vb_w, _vb_h = plan.viewbox
    rail_nets = set(plan.power_rails) | set(plan.ground_rails)

    junctions: list[dict[str, Any]] = []
    junction_ids: dict[tuple[str, int, int], str] = {}
    routes: list[dict[str, Any]] = []
    seen_paths: set[tuple[str, tuple[tuple[int, int], ...]]] = set()

    def _endpoint_for(net_id: str, pt: tuple[int, int]) -> dict[str, Any]:
        key = (net_id, pt[0], pt[1])
        point_obj = {"x": pt[0], "y": pt[1]}
        term = terminal_lookup.get(key)
        if term is not None:
            return {
                "kind": "terminal",
                "instanceId": term[0],
                "pinName": term[1],
                "sourcePoint": point_obj,
            }
        junc_id = junction_ids.get(key)
        if junc_id is None:
            junc_id = f"junc:{len(junctions)}"
            junction_ids[key] = junc_id
            junctions.append(
                {
                    "id": junc_id,
                    "sourcePoint": point_obj,
                    "role": "route-anchor",
                    "netId": net_id,
                }
            )
        return {
            "kind": "junction",
            "junctionId": junc_id,
            "sourcePoint": point_obj,
        }

    for raw_net, segs in sorted(plan.wires.items()):
        net_id = net_id_map.get(raw_net)
        if net_id is None:
            continue
        presentation = "power-rail" if raw_net in rail_nets else "wire"
        for x1, y1, x2, y2 in segs:
            p1 = (round(x1 - vb_x), round(y1 - vb_y))
            p2 = (round(x2 - vb_x), round(y2 - vb_y))
            if p1 == p2:
                continue
            pts = (p1, p2)
            sig = (net_id, pts)
            if sig in seen_paths:
                continue
            seen_paths.add(sig)
            route_idx = len(routes)
            routes.append(
                {
                    "id": f"route:{route_idx}",
                    "presentation": presentation,
                    "start": _endpoint_for(net_id, p1),
                    "steps": [_endpoint_for(net_id, p2)],
                    "netId": net_id,
                }
            )

    return routes, junctions


def _build_circuit_v3(mod: Module, plan: ModuleGeometryPlan) -> dict[str, Any]:
    cell_doc = export_geometry_canvas_json(mod, plan, invert_y=False)

    net_meta: dict[str, tuple[bool, bool]] = {}
    for net in cell_doc["nets"]:
        net_meta[net["name"]] = (bool(net["is_power"]), bool(net["is_ground"]))
    for port_name in mod.ports:
        if port_name not in net_meta:
            net_meta[port_name] = (
                port_name in plan.power_rails,
                port_name in plan.ground_rails,
            )

    net_id_map: dict[str, str] = {}
    nets_v3: list[dict[str, Any]] = []
    for net_name in sorted(net_meta):
        is_power, is_ground = net_meta[net_name]
        net_id = f"net:{net_name}"
        net_id_map[net_name] = net_id
        nets_v3.append(
            {
                "id": net_id,
                "name": net_name,
                "netlistName": net_name,
                "scope": "global" if (is_power or is_ground) else "local",
                "aliases": [],
            }
        )

    ports_v3: list[dict[str, Any]] = []
    for port_name in sorted(mod.ports):
        port = mod.ports[port_name]
        raw_dir = port.direction or "inout"
        ports_v3.append(
            {
                "id": f"port:{port_name}",
                "name": port_name,
                "direction": _normalize_port_direction(raw_dir),
                "sourceDirection": _normalize_source_direction(raw_dir),
                "members": [
                    {
                        "id": f"port:{port_name}:0",
                        "name": port_name,
                        "netId": net_id_map[port_name],
                    }
                ],
            }
        )

    instances_v3: list[dict[str, Any]] = []
    terminal_lookup: dict[tuple[str, int, int], tuple[str, str]] = {}
    for comp in cell_doc["components"]:
        ref = str(comp["ref"])
        inst_id = f"inst:{ref}"
        is_subckt = comp["category"] == "instance"
        kind = str(comp["kind"]).lower()
        pos = comp["position"]
        nodes_v3: list[dict[str, Any]] = []
        for pin_name, pinfo in sorted(comp["pins"].items()):
            net_id = net_id_map[pinfo["net"]]
            px, py = int(pinfo["position"][0]), int(pinfo["position"][1])
            terminal_lookup.setdefault((net_id, px, py), (inst_id, pin_name))
            nodes_v3.append(
                {
                    "pinName": pin_name,
                    "sourcePinName": pin_name,
                    "netId": net_id,
                    "sourcePoint": {"x": px, "y": py},
                }
            )
        inst_entry: dict[str, Any] = {
            "id": inst_id,
            "reference": ref,
            "deviceClass": _DEVICE_CLASS_MAP.get(kind, "subcircuit"),
            "sourceTarget": str(comp["module"]) if is_subckt else str(comp["symbol_id"]),
            "sourceInvocationKind": "subcircuit" if is_subckt else "primitive",
            "sourcePosition": {"x": int(pos[0]), "y": int(pos[1])},
            "sourceTransform": _orient_to_transform(str(comp.get("orient", "R0"))),
            "nodes": nodes_v3,
            "sourceParameters": _extract_source_parameters(mod, ref, is_subckt),
            "sourceLengthUnit": "m",
            "sourceReviewedBinding": None,
        }
        if kind in ("nmos", "pmos"):
            inst_entry["kind"] = kind
        instances_v3.append(inst_entry)

    routes_v3, junctions_v3 = _extract_routes_and_junctions(plan, net_id_map, terminal_lookup)
    _vb_x, _vb_y, vb_w, vb_h = plan.viewbox

    return {
        "cellName": mod.name,
        "sourceDocumentId": f"cktir-flow:{mod.name}",
        "nets": nets_v3,
        "ports": ports_v3,
        "instances": instances_v3,
        "instanceGroups": [
            {
                "id": group_id,
                "leaderId": f"inst:{leader_ref}",
                "memberIds": [f"inst:{m}" for m in member_refs],
                "collapsed": True,
            }
            for group_id, leader_ref, member_refs in plan.parallel_fold_groups
        ],
        "sourceGeometry": {
            "coordinateSystem": _COORDINATE_SYSTEM,
            "bounds": {
                "minX": 0,
                "minY": 0,
                "maxX": round(vb_w),
                "maxY": round(vb_h),
            },
            "portOccurrences": [],
            "internalNetMarkers": [],
            "junctions": junctions_v3,
            "routes": routes_v3,
            "contacts": [],
            "unrouted": [],
            "omittedDrawing": [],
        },
        "extractionDiagnostics": [],
    }


def export_eda_source_v3(
    design: Design,
    *,
    module_name: str | None = None,
    solver: str = "flow",
    config: FlowConfig | None = None,
    compiled_snapshots: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Clean-room Apache-2.0 serializer emitting the ``analog-canvas-eda-source-v3`` handoff schema.

    The ``analog-canvas-eda-source-v3`` specification is a single-cell contract
    (``circuits`` has ``minItems: 1, maxItems: 1``). By default this exports
    ``design.root``; pass ``module_name`` to export a specific subcircuit cell.
    """
    if not design.ok:
        raise ValueError("Cannot export analog-canvas-eda-source-v3 for an invalid CktIR Design.")

    if module_name is None:
        target_mod = design.root
    elif module_name in design.modules:
        target_mod = design.modules[module_name]
    else:
        raise KeyError(f"Module {module_name!r} not found in design (available: {sorted(design.modules)}).")

    plan: ModuleGeometryPlan | None = None
    step = float(config.grid_unit) if config is not None else float(GRID_UNIT)
    if compiled_snapshots and target_mod.name in compiled_snapshots:
        entry = compiled_snapshots[target_mod.name]
        raw = entry[1] if isinstance(entry, tuple) else entry
        plan = raw if isinstance(raw, ModuleGeometryPlan) else geometry_plan_from_snapshot(target_mod, raw, grid_step=step)
    if plan is None:
        compiler = FlowSchematicCompiler(config=config)
        plan = compiler.compile_geometry(target_mod, solver=solver)

    return {
        "schema": "analog-canvas-eda-source-v3",
        "circuits": [_build_circuit_v3(target_mod, plan)],
    }
