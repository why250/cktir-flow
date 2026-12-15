"""Clean-room Apache-2.0 serializer emitting ``analog-canvas-eda-source-v3`` payloads."""
from __future__ import annotations

import re
from html import unescape
from typing import Any

from cktir.model import Design, Module

from ..compiler import FlowSchematicCompiler
from ..config import FlowConfig
from ..layer_b.snapshot import PassSnapshot
from .canvas_json import export_snapshot_canvas_json

_DEVICE_CLASS_MAP: dict[str, str] = {
    "nmos": "nmos",
    "pmos": "pmos",
    "res": "resistor",
    "cap": "capacitor",
    "ind": "inductor",
    "diode": "diode",
    "npn": "npn",
    "pnp": "pnp",
    "vsrc": "voltage_source",
    "isrc": "current_source",
    "vcvs": "vcvs",
    "vccs": "vccs",
    "ccvs": "ccvs",
    "cccs": "cccs",
    "switch": "switch",
    "tline": "tline",
    "tcoil": "inductor",
    "subckt": "subcircuit",
}

_WIRE_PATH_RE = re.compile(r'<path\b[^>]*\bd="([^"]+)"[^>]*\bdata-net="([^"]+)"')
_COORD_TOKEN_RE = re.compile(r"[ML]\s*(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)")


def _orient_to_transform(orient: str) -> dict[str, Any]:
    if orient == "MY":
        return {"rotation": 0, "mirror": "y"}
    if orient == "MX":
        return {"rotation": 0, "mirror": "x"}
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


def _extract_tagged_wires(
    snapshot: PassSnapshot,
    net_id_map: dict[str, str],
) -> list[dict[str, Any]]:
    """Extract normalized orthogonal wire polylines tagged with valid ``netId`` references."""
    vb_x, _vb_y, _vb_w, vb_h = snapshot.viewbox
    y_max = snapshot.viewbox[1] + vb_h

    wires: list[dict[str, Any]] = []
    seen: set[tuple[str, tuple[tuple[int, int], ...]]] = set()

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
            ny = round(y_max - float(m_pt.group(2)))
            pt = (nx, ny)
            if not pts or pts[-1] != pt:
                pts.append(pt)
        if len(pts) < 2:
            continue
        sig = (net_id, tuple(pts))
        if sig in seen:
            continue
        seen.add(sig)
        wires.append(
            {
                "id": f"wire:{len(wires)}",
                "netId": net_id,
                "points": [{"x": x, "y": y} for x, y in pts],
            }
        )
    return wires


def _build_circuit_v3(mod: Module, snapshot: PassSnapshot) -> dict[str, Any]:
    cell_doc = export_snapshot_canvas_json(mod, snapshot, invert_y=True)

    # Build canonical net catalog covering all connected nets and module ports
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
                "sourceDirection": raw_dir,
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
    for comp in cell_doc["components"]:
        ref = str(comp["ref"])
        is_subckt = comp["category"] == "instance"
        kind = str(comp["kind"])
        pos = comp["position"]
        pins_v3 = [
            {
                "pinName": pin_name,
                "sourcePinName": pin_name,
                "netId": net_id_map[pinfo["net"]],
                "sourcePoint": {
                    "x": int(pinfo["position"][0]),
                    "y": int(pinfo["position"][1]),
                },
            }
            for pin_name, pinfo in sorted(comp["pins"].items())
        ]
        instances_v3.append(
            {
                "id": f"inst:{ref}",
                "reference": ref,
                "deviceClass": _DEVICE_CLASS_MAP.get(kind, kind),
                "sourceTarget": str(comp["module"]) if is_subckt else str(comp["symbol_id"]),
                "sourceInvocationKind": "subcircuit" if is_subckt else "primitive",
                "sourcePosition": {"x": int(pos[0]), "y": int(pos[1])},
                "sourceTransform": _orient_to_transform(str(comp.get("orient", "R0"))),
                "pins": pins_v3,
            }
        )

    wires_v3 = _extract_tagged_wires(snapshot, net_id_map)

    return {
        "cellName": mod.name,
        "sourceDocumentId": f"cktir-flow:{mod.name}",
        "nets": nets_v3,
        "ports": ports_v3,
        "instances": instances_v3,
        "instanceGroups": [],
        "sourceGeometry": {
            "wires": wires_v3,
            "junctions": [],
            "labels": [],
        },
        "extractionDiagnostics": [],
    }


def export_eda_source_v3(
    design: Design,
    *,
    solver: str = "flow",
    config: FlowConfig | None = None,
) -> dict[str, Any]:
    """Clean-room Apache-2.0 serializer emitting the ``analog-canvas-eda-source-v3`` handoff schema."""
    if not design.ok:
        raise ValueError("Cannot export analog-canvas-eda-source-v3 for an invalid CktIR Design.")

    compiler = FlowSchematicCompiler(config=config)
    ordered_names = [m for m in sorted(design.modules) if m != design.root.name]
    ordered_names.append(design.root.name)

    circuits: list[dict[str, Any]] = []
    for mod_name in ordered_names:
        mod = design.modules[mod_name]
        snapshot, _compiled = compiler.compile_with_snapshot(mod, solver=solver)
        circuits.append(_build_circuit_v3(mod, snapshot))

    return {
        "schema": "analog-canvas-eda-source-v3",
        "circuits": circuits,
    }
