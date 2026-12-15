"""Clean-room Portable Canvas JSON exporter (`flow-canvas`) for cktir-flow PassSnapshots."""
from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from cktir.model import Design, Module

from ..compiler import FlowSchematicCompiler
from ..config import GRID_UNIT, FlowConfig
from ..layer_b.snapshot import PassSnapshot
from .rnl import extract_snapshot_geometry

DEFAULT_SYMBOL_MAP: dict[str, str] = {
    "nmos": "analog.nmos4",
    "pmos": "analog.pmos4",
    "res": "passive.resistor",
    "cap": "passive.capacitor",
    "ind": "passive.inductor",
    "diode": "analog.diode",
    "npn": "analog.npn",
    "pnp": "analog.pnp",
    "vsrc": "source.vdc",
    "isrc": "source.idc",
    "vcvs": "source.vcvs",
    "vccs": "source.vccs",
    "ccvs": "source.ccvs",
    "cccs": "source.cccs",
    "switch": "analog.switch",
    "tline": "passive.tline",
    "subckt": "hierarchy.block",
}


def _norm_xy(
    x: float,
    y: float,
    *,
    vb_x: float,
    vb_y: float,
    y_max: float,
    invert_y: bool,
) -> list[int]:
    nx = round(x - vb_x)
    ny = round((y_max - y) if invert_y else (y - vb_y))
    return [nx, ny]


def _norm_bbox(
    bbox: tuple[float, float, float, float],
    *,
    vb_x: float,
    vb_y: float,
    y_max: float,
    invert_y: bool,
) -> list[int]:
    x1, y1 = _norm_xy(bbox[0], bbox[1], vb_x=vb_x, vb_y=vb_y, y_max=y_max, invert_y=invert_y)
    x2, y2 = _norm_xy(bbox[2], bbox[3], vb_x=vb_x, vb_y=vb_y, y_max=y_max, invert_y=invert_y)
    return [min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)]


def export_snapshot_canvas_json(
    module: Module,
    snapshot: PassSnapshot,
    *,
    symbol_map: Mapping[str, str] | None = None,
    invert_y: bool = False,
) -> dict[str, Any]:
    """Serialize a solved cktir-flow PassSnapshot into a clean-room Portable Canvas JSON dict.

    Preserves 100% of module devices, hierarchical instances, pin-to-net bindings,
    module ports, power/ground rail classifications, and orthogonal routed wire segments.
    """
    resolved_symbols = dict(DEFAULT_SYMBOL_MAP)
    if symbol_map:
        resolved_symbols.update(symbol_map)

    vb_x, vb_y, vb_w, vb_h = snapshot.viewbox
    y_max = vb_y + vb_h

    placements, wires = extract_snapshot_geometry(snapshot, invert_y=invert_y)
    placed_dev_map = dict(snapshot.placed_devs)
    placed_inst_map = dict(snapshot.placed_insts)

    components: list[dict[str, Any]] = []
    nets_map: dict[str, list[dict[str, str]]] = {}

    for ref in sorted(module.devices):
        dev = module.devices[ref]
        sym = placed_dev_map.get(ref)
        x, y, orient, role = placements.get(ref, (0, 0, "R0", "general"))
        bbox = (
            _norm_bbox(sym.bbox, vb_x=vb_x, vb_y=vb_y, y_max=y_max, invert_y=invert_y)
            if sym is not None
            else [x, y, x, y]
        )

        pins: dict[str, dict[str, Any]] = {}
        for pin_name in sorted(dev.pins):
            net_name = dev.pins[pin_name]
            pin_xy = (
                _norm_xy(*sym.pins[pin_name], vb_x=vb_x, vb_y=vb_y, y_max=y_max, invert_y=invert_y)
                if sym is not None and pin_name in sym.pins
                else [x, y]
            )
            pins[pin_name] = {
                "net": net_name,
                "position": pin_xy,
            }
            nets_map.setdefault(net_name, []).append({"ref": ref, "pin": pin_name})

        symbol_id = resolved_symbols.get(dev.kind, f"custom.{dev.kind}")
        comp: dict[str, Any] = {
            "ref": ref,
            "category": "device",
            "kind": dev.kind,
            "symbol_id": symbol_id,
            "position": [x, y],
            "bbox": bbox,
            "orient": orient,
            "role": role,
            "params": {k: dev.params[k] for k in sorted(dev.params)},
            "pins": pins,
        }
        if dev.variant:
            comp["variant"] = dev.variant
        if dev.value is not None:
            comp["value"] = dev.value
        components.append(comp)

    for iname in sorted(module.instances):
        inst = module.instances[iname]
        sym = placed_inst_map.get(iname)
        x, y, orient, role = placements.get(iname, (0, 0, "R0", "instance"))
        bbox = (
            _norm_bbox(sym.bbox, vb_x=vb_x, vb_y=vb_y, y_max=y_max, invert_y=invert_y)
            if sym is not None
            else [x, y, x, y]
        )

        pins = {}
        for pin_name in sorted(inst.pin_bindings):
            net_name = inst.pin_bindings[pin_name]
            pin_xy = (
                _norm_xy(*sym.pins[pin_name], vb_x=vb_x, vb_y=vb_y, y_max=y_max, invert_y=invert_y)
                if sym is not None and pin_name in sym.pins
                else [x, y]
            )
            pins[pin_name] = {
                "net": net_name,
                "position": pin_xy,
            }
            nets_map.setdefault(net_name, []).append({"ref": iname, "pin": pin_name})

        components.append(
            {
                "ref": iname,
                "category": "instance",
                "kind": "subckt",
                "module": inst.module_name,
                "symbol_id": resolved_symbols.get("subckt", "hierarchy.block"),
                "position": [x, y],
                "bbox": bbox,
                "orient": orient,
                "role": role,
                "params": {k: inst.param_bindings[k] for k in sorted(inst.param_bindings)},
                "pins": pins,
            }
        )

    left_port_xy = dict(snapshot.local_left_ports)
    right_port_xy = dict(snapshot.local_right_ports)
    ports: list[dict[str, Any]] = []
    for port_name in sorted(module.ports):
        port = module.ports[port_name]
        if port_name in left_port_xy:
            side = "left"
            pos = _norm_xy(*left_port_xy[port_name], vb_x=vb_x, vb_y=vb_y, y_max=y_max, invert_y=invert_y)
        elif port_name in right_port_xy:
            side = "right"
            pos = _norm_xy(*right_port_xy[port_name], vb_x=vb_x, vb_y=vb_y, y_max=y_max, invert_y=invert_y)
        else:
            side = "rail" if (port_name in snapshot.power_rails or port_name in snapshot.ground_rails) else "unplaced"
            pos = [0, 0]
        ports.append(
            {
                "name": port_name,
                "direction": port.direction,
                "category": port.category,
                "side": side,
                "position": pos,
            }
        )

    nets = [
        {
            "name": net_name,
            "is_power": net_name in snapshot.power_rails,
            "is_ground": net_name in snapshot.ground_rails,
            "connections": sorted(conns, key=lambda c: (c["ref"], c["pin"])),
        }
        for net_name, conns in sorted(nets_map.items())
    ]

    wire_objs = [
        {"x1": x1, "y1": y1, "x2": x2, "y2": y2}
        for x1, y1, x2, y2 in wires
    ]

    return {
        "format": "cktir-flow.portable-canvas",
        "version": "1.0",
        "generator": "cktir-flow",
        "module": module.name,
        "coordinate_system": {
            "grid_unit": GRID_UNIT,
            "origin": [0, 0],
            "y_axis": "up" if invert_y else "down",
            "width": round(vb_w),
            "height": round(vb_h),
        },
        "rails": {
            "power": sorted(snapshot.power_rails),
            "ground": sorted(snapshot.ground_rails),
        },
        "ports": ports,
        "components": components,
        "nets": nets,
        "wires": wire_objs,
    }


def export_design_canvas_json(
    design: Design,
    *,
    solver: str = "flow",
    symbol_map: Mapping[str, str] | None = None,
    invert_y: bool = False,
    config: FlowConfig | None = None,
) -> dict[str, Any]:
    """Compile every module in a CktIR Design with cktir-flow and emit a multi-cell Portable Canvas JSON bundle."""
    if not design.ok:
        raise ValueError("Cannot export Portable Canvas JSON for an invalid CktIR Design.")

    compiler = FlowSchematicCompiler(config=config)
    ordered_names = [m for m in sorted(design.modules) if m != design.root.name]
    ordered_names.append(design.root.name)

    cells: dict[str, dict[str, Any]] = {}
    for mod_name in ordered_names:
        mod = design.modules[mod_name]
        snapshot, _compiled = compiler.compile_with_snapshot(mod, solver=solver)
        cells[mod_name] = export_snapshot_canvas_json(
            mod,
            snapshot,
            symbol_map=symbol_map,
            invert_y=invert_y,
        )

    return {
        "format": "cktir-flow.portable-canvas-bundle",
        "version": "1.0",
        "generator": "cktir-flow",
        "root": design.root.name,
        "cells": cells,
    }



def _orient_to_transform(orient: str) -> dict[str, Any]:
    if orient == "MY":
        return {"rotation": 0, "mirrorX": True, "orient": "MY"}
    if orient == "MX":
        return {"rotation": 180, "mirrorX": True, "orient": "MX"}
    if orient == "R90":
        return {"rotation": 90, "mirrorX": False, "orient": "R90"}
    if orient == "R180":
        return {"rotation": 180, "mirrorX": False, "orient": "R180"}
    if orient == "R270":
        return {"rotation": 270, "mirrorX": False, "orient": "R270"}
    return {"rotation": 0, "mirrorX": False, "orient": "R0"}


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
        cell_doc = export_snapshot_canvas_json(mod, snapshot, invert_y=True)

        instances_v3: list[dict[str, Any]] = []
        for comp in cell_doc["components"]:
            pos = comp["position"]
            instances_v3.append(
                {
                    "ref": comp["ref"],
                    "cellName": comp.get("module") if comp["category"] == "instance" else comp["symbol_id"],
                    "category": comp["category"],
                    "kind": comp["kind"],
                    "sourcePosition": {"x": int(pos[0]), "y": int(pos[1])},
                    "sourceTransform": _orient_to_transform(str(comp.get("orient", "R0"))),
                    "pins": {pname: pinfo["net"] for pname, pinfo in comp["pins"].items()},
                    "params": dict(comp.get("params", {})),
                    **({"value": comp["value"]} if "value" in comp else {}),
                }
            )

        circuits.append(
            {
                "cellName": mod.name,
                "sourceDocumentId": f"cktir-flow:{mod.name}",
                "nets": [
                    {
                        "name": n["name"],
                        "isPower": bool(n["is_power"]),
                        "isGround": bool(n["is_ground"]),
                        "connections": n["connections"],
                    }
                    for n in cell_doc["nets"]
                ],
                "ports": [
                    {
                        "name": p["name"],
                        "direction": p["direction"],
                        "category": p["category"],
                        "side": p["side"],
                        "sourcePosition": {"x": int(p["position"][0]), "y": int(p["position"][1])},
                    }
                    for p in cell_doc["ports"]
                ],
                "instances": instances_v3,
            }
        )

    return {
        "schema": "analog-canvas-eda-source-v3",
        "version": 3,
        "generator": "cktir-flow",
        "rootCell": design.root.name,
        "circuits": circuits,
    }


class FlowCanvasJsonBackend:
    """CktIR backend plugin (`flow-canvas`) exporting cktir-flow geometry as Portable Canvas JSON (.canvas.json)."""

    name: str = "flow-canvas"

    def __init__(
        self,
        *,
        solver: str = "flow",
        symbol_map: Mapping[str, str] | None = None,
        invert_y: bool = False,
        config: FlowConfig | None = None,
    ) -> None:
        self.solver = solver
        self.symbol_map = dict(symbol_map) if symbol_map is not None else None
        self.invert_y = invert_y
        self.config = config

    def emit_netlist(self, design: Design) -> str:
        payload = export_design_canvas_json(
            design,
            solver=self.solver,
            symbol_map=self.symbol_map,
            invert_y=self.invert_y,
            config=self.config,
        )
        return json.dumps(payload, sort_keys=True, indent=2) + "\n"

    def materialize(self, design: Design, out_dir: Path) -> list[Path]:
        if not design.ok:
            raise ValueError("Cannot materialize flow-canvas file for invalid design.")
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"{design.root.name}.canvas.json"
        out_path.write_text(self.emit_netlist(design), encoding="utf-8")
        return [out_path]
