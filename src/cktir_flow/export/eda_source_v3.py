"""Clean-room Apache-2.0 serializer emitting ``analog-canvas-eda-source-v3`` payloads."""
from __future__ import annotations

import re
from collections.abc import Mapping
from html import unescape
from typing import Any

from cktir.model import Design, Module

from ..compiler import FlowSchematicCompiler
from ..config import FlowConfig
from ..layer_b.snapshot import PassSnapshot
from .canvas_json import export_snapshot_canvas_json

_DEVICE_CLASS_MAP: dict[str, str] = {
    "nmos": "mos",
    "pmos": "mos",
    "res": "resistor",
    "cap": "capacitor",
    "ind": "inductor",
    "tcoil": "inductor",
    "vsrc": "voltage-source",
    "isrc": "current-source",
    "subckt": "subcircuit",
}

_WIRE_PATH_RE = re.compile(r'<path\b[^>]*\bd="([^"]+)"[^>]*\bdata-net="([^"]+)"')
_COORD_TOKEN_RE = re.compile(r"[ML]\s*(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)")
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
    snapshot: PassSnapshot,
    net_id_map: dict[str, str],
    terminal_lookup: dict[tuple[str, int, int], tuple[str, str]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Extract schema-compliant ``routes`` and route-anchor ``junctions`` (y-down coords)."""
    vb_x, vb_y, _vb_w, _vb_h = snapshot.viewbox
    rail_nets = set(snapshot.power_rails) | set(snapshot.ground_rails)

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

    for line in snapshot.wires_svg:
        match = _WIRE_PATH_RE.search(line)
        if not match:
            continue
        d_attr, raw_net = match.group(1), unescape(match.group(2))
        net_id = net_id_map.get(raw_net)
        if net_id is None:
            continue
        pts: list[tuple[int, int]] = []
        for m_pt in _COORD_TOKEN_RE.finditer(d_attr):
            nx = round(float(m_pt.group(1)) - vb_x)
            ny = round(float(m_pt.group(2)) - vb_y)
            pt = (nx, ny)
            if not pts or pts[-1] != pt:
                pts.append(pt)
        if len(pts) < 2:
            continue
        sig = (net_id, tuple(pts))
        if sig in seen_paths:
            continue
        seen_paths.add(sig)

        route_idx = len(routes)
        start_ep = _endpoint_for(net_id, pts[0])
        steps: list[dict[str, Any]] = [
            {
                "kind": "bend",
                "bendId": f"bend:{route_idx}:{b_idx}",
                "position": {"x": bx, "y": by},
            }
            for b_idx, (bx, by) in enumerate(pts[1:-1])
        ]
        steps.append(_endpoint_for(net_id, pts[-1]))

        routes.append(
            {
                "id": f"route:{route_idx}",
                "presentation": "power-rail" if raw_net in rail_nets else "wire",
                "start": start_ep,
                "steps": steps,
                "netId": net_id,
            }
        )

    return routes, junctions


def _build_circuit_v3(mod: Module, snapshot: PassSnapshot) -> dict[str, Any]:
    cell_doc = export_snapshot_canvas_json(mod, snapshot, invert_y=False)

    net_meta: dict[str, tuple[bool, bool]] = {}
    for net in cell_doc["nets"]:
        net_meta[net["name"]] = (bool(net["is_power"]), bool(net["is_ground"]))
    for port_name in mod.ports:
        if port_name not in net_meta:
            net_meta[port_name] = (
                port_name in snapshot.power_rails,
                port_name in snapshot.ground_rails,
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

    routes_v3, junctions_v3 = _extract_routes_and_junctions(snapshot, net_id_map, terminal_lookup)
    _vb_x, _vb_y, vb_w, vb_h = snapshot.viewbox

    return {
        "cellName": mod.name,
        "sourceDocumentId": f"cktir-flow:{mod.name}",
        "nets": nets_v3,
        "ports": ports_v3,
        "instances": instances_v3,
        "instanceGroups": [
            {
                "id": grp.group_id,
                "leaderId": f"inst:{grp.leader_ref}",
                "memberIds": [f"inst:{m}" for m in grp.member_refs],
                "collapsed": True,
            }
            for grp in snapshot.parallel_fold_groups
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
    compiled_snapshots: Mapping[str, PassSnapshot | tuple[Module, PassSnapshot]] | None = None,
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

    snapshot: PassSnapshot | None = None
    if compiled_snapshots and target_mod.name in compiled_snapshots:
        entry = compiled_snapshots[target_mod.name]
        snapshot = entry[1] if isinstance(entry, tuple) else entry
    if snapshot is None:
        compiler = FlowSchematicCompiler(config=config)
        snapshot, _compiled = compiler.compile_with_snapshot(target_mod, solver=solver)

    return {
        "schema": "analog-canvas-eda-source-v3",
        "circuits": [_build_circuit_v3(target_mod, snapshot)],
    }
