"""Zero-dependency stdlib JSON-RPC 2.0 Stdio MCP server for relational sketch synthesis."""
from __future__ import annotations

import json
import sys
import tempfile
import time
import uuid
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, TextIO

from cktir.model import Module
from cktir.parser import load_design
from cktir.schematic import audit_svg_connectivity

from .compiler import compile_sketch
from .guard import audit_sketch_lock
from .labels import count_label_collisions, solve_cohort_labels
from .pipeline import apply_label_overrides, render_from_lockfile, sketch_spec_from_dict
from .priors import extract_synthesis_priors
from .render_svg import _passive_value_text, render_sketch_svg
from .types import SketchGeometryLock, SketchSpec

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "cktir-flow-sketch", "version": "1.0"}


@dataclass
class _Session:
    module: Module
    lock: SketchGeometryLock | None = None
    spec: SketchSpec | None = None


def _prompt_contract_text() -> str:
    prompt_path = Path(__file__).resolve().parents[3] / "docs" / "sketch-synthesis-prompt.md"
    rules = "Lattice: 10*Z^2. Zero overlaps/crossings/shorts. Output JSON SketchSpec matching priors."
    if prompt_path.is_file():
        return f"{rules}\n\n{prompt_path.read_text(encoding='utf-8')}"
    return rules


def _area_utilization(lock: SketchGeometryLock) -> float:
    if not lock.elements:
        return 0.0
    xs = [c for e in lock.elements for c in (e.keepout[0], e.keepout[2])]
    ys = [c for e in lock.elements for c in (e.keepout[1], e.keepout[3])]
    total = max(1, (max(xs) - min(xs)) * (max(ys) - min(ys)))
    used = sum(max(0, e.keepout[2] - e.keepout[0]) * max(0, e.keepout[3] - e.keepout[1]) for e in lock.elements)
    return round(min(1.0, used / total), 4)


def _select_module(design: Any, subckt: str | None) -> Module:
    if subckt and subckt in getattr(design, "modules", {}):
        return design.modules[subckt]
    if subckt and design.root.name != subckt:
        raise ValueError(f"Subcircuit {subckt!r} not found in design")
    return design.root


def _tool_defs() -> list[dict[str, Any]]:
    return [
        {"name": "load_circuit", "description": "Load a SPICE or CktIR circuit into a session and return structural priors.", "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}, "spice_text": {"type": "string"}, "subckt": {"type": "string"}, "pdk": {"type": "string"}}}},
        {"name": "compile_and_guard", "description": "Compile a SketchSpec JSON and audit lattice, keepout, crossing, short, port-terminal, and SVS invariants.", "inputSchema": {"type": "object", "required": ["session_id", "sketch"], "properties": {"session_id": {"type": "string"}, "sketch": {"type": "object"}, "check_port_terminals": {"type": "boolean"}}}},
        {"name": "move_labels", "description": "Apply frozen-topology label overrides with zero wire or device churn.", "inputSchema": {"type": "object", "required": ["session_id", "label_overrides"], "properties": {"session_id": {"type": "string"}, "label_overrides": {"type": "object"}}}},
        {"name": "render_svg", "description": "Render current session lockfile to monochrome textbook SVG and run connectivity audit.", "inputSchema": {"type": "object", "required": ["session_id"], "properties": {"session_id": {"type": "string"}, "dc_op": {"type": "object"}, "show_values": {"type": "boolean"}}}},
        {"name": "save_lockfile", "description": "Save *.geom.json lockfile (and optional SVG/sketch JSON) and verify <20ms reload.", "inputSchema": {"type": "object", "required": ["session_id", "lock_path"], "properties": {"session_id": {"type": "string"}, "lock_path": {"type": "string"}, "svg_path": {"type": "string"}, "sketch_path": {"type": "string"}}}},
        {"name": "get_prompt_contract", "description": "Return concise 10*Z^2 sketch synthesis rules and prompt contract.", "inputSchema": {"type": "object", "properties": {}}},
    ]


class SketchMCPServer:
    """Stateful in-memory handler for the 6 cktir-flow sketch MCP tools."""

    def __init__(self) -> None:
        self._sessions: dict[str, _Session] = {}

    def _get_session(self, sid: str) -> _Session:
        if sid not in self._sessions:
            raise ValueError(f"Unknown session_id: {sid!r}")
        return self._sessions[sid]

    def call_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "get_prompt_contract":
            return {"protocol_version": PROTOCOL_VERSION, "contract": _prompt_contract_text()}

        if name == "load_circuit":
            subckt, pdk = args.get("subckt"), args.get("pdk")
            if args.get("path"):
                design = load_design(Path(str(args["path"])))
            elif args.get("spice_text"):
                with tempfile.NamedTemporaryFile("w", suffix=".sp", encoding="utf-8", delete=False) as tf:
                    tf.write(str(args["spice_text"]))
                    tmp_path = Path(tf.name)
                try:
                    design = load_design(tmp_path)
                finally:
                    tmp_path.unlink(missing_ok=True)
            else:
                raise ValueError("load_circuit requires 'path' or 'spice_text'")
            _ = pdk
            mod = _select_module(design, subckt)
            sid = uuid.uuid4().hex[:12]
            self._sessions[sid] = _Session(module=mod)
            return {"session_id": sid, "module_name": mod.name, "priors": extract_synthesis_priors(mod)}

        sess = self._get_session(str(args["session_id"]))
        if name == "compile_and_guard":
            try:
                spec = sketch_spec_from_dict(args["sketch"])
            except Exception as exc:
                return {"ok": False, "svs_equal": False, "violations": [{"code": "SCHEMA_ERROR", "message": str(exc), "refs": [], "coords": [], "hint": "Fix SketchSpec fields"}], "area_utilization": 0.0, "label_count": 0, "label_collisions": [0, 0]}
            lock, comp_v = compile_sketch(sess.module, spec)
            pvals = {e.ref: v for e in lock.elements if (d := sess.module.devices.get(e.ref)) and (v := _passive_value_text(d))}
            pnets = frozenset(sess.module.ports)
            lock = replace(lock, labels=solve_cohort_labels(lock, device_values=pvals, port_nets=pnets))
            check_ports = bool(args.get("check_port_terminals", True))
            viols = (*comp_v, *audit_sketch_lock(sess.module, lock, check_port_terminals=check_ports))
            sess.spec, sess.lock = spec, lock
            svs_eq = not any(v.code == "SVS_NET_DIFF" for v in viols)
            ll_ov, lw_hit = count_label_collisions(lock, lock.labels, port_nets=pnets)
            return {"ok": len(viols) == 0, "svs_equal": svs_eq, "violations": [asdict(v) for v in viols], "area_utilization": _area_utilization(lock), "label_count": len(lock.labels), "label_collisions": [ll_ov, lw_hit]}

        if sess.lock is None:
            raise ValueError("No compiled lockfile in session; call compile_and_guard first")

        if name == "move_labels":
            overrides = args["label_overrides"]
            if overrides and not ({lb.owner for lb in sess.lock.labels} & set(overrides)):
                raise ValueError(f"No matching label owners for overrides: {sorted(overrides)}")
            updated = apply_label_overrides(sess.lock, overrides)
            pnets = frozenset(sess.module.ports)
            viols = audit_sketch_lock(sess.module, updated, check_port_terminals=True)
            sess.lock = updated
            ll_ov, lw_hit = count_label_collisions(updated, updated.labels, port_nets=pnets)
            return {"ok": len(viols) == 0, "label_count": len(updated.labels), "label_collisions": [ll_ov, lw_hit], "violations": [asdict(v) for v in viols]}

        if name == "render_svg":
            compiled = render_sketch_svg(sess.module, sess.lock, dc_op=args.get("dc_op"), show_values=bool(args.get("show_values", False)))
            rep = audit_svg_connectivity(compiled, sess.module)
            return {"svg": compiled.svg, "audit": {"passed": bool(rep.passed), "opens": list(rep.opens), "shorts": list(rep.shorts), "floating_ports": list(rep.floating_ports)}}

        if name == "save_lockfile":
            lock_path = Path(str(args["lock_path"]))
            lock_path.parent.mkdir(parents=True, exist_ok=True)
            lock_path.write_text(json.dumps(sess.lock.to_dict(), indent=2), encoding="utf-8")
            if args.get("sketch_path") and sess.spec is not None:
                sp = Path(str(args["sketch_path"]))
                sp.parent.mkdir(parents=True, exist_ok=True)
                sp.write_text(json.dumps(asdict(sess.spec), indent=2), encoding="utf-8")
            t0 = time.perf_counter()
            reloaded = render_from_lockfile(sess.module, lock_path)
            reload_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            if args.get("svg_path"):
                svg_p = Path(str(args["svg_path"]))
                svg_p.parent.mkdir(parents=True, exist_ok=True)
                svg_p.write_text(reloaded.svg, encoding="utf-8")
            return {"lock_path": str(lock_path), "reload_ms": reload_ms, "reload_under_20ms": reload_ms < 20.0}

        raise ValueError(f"Unknown tool: {name!r}")

    def handle_message(self, msg: dict[str, Any]) -> dict[str, Any] | None:
        mid, method, params = msg.get("id"), msg.get("method", ""), msg.get("params") or {}
        if mid is None or method.startswith("notifications/"):
            return None
        try:
            if method == "initialize":
                res: Any = {"protocolVersion": PROTOCOL_VERSION, "capabilities": {"tools": {}}, "serverInfo": SERVER_INFO}
            elif method == "tools/list":
                res = {"tools": _tool_defs()}
            elif method == "tools/call":
                payload = self.call_tool(str(params["name"]), dict(params.get("arguments") or {}))
                res = {"content": [{"type": "text", "text": json.dumps(payload)}], "isError": False}
            else:
                return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Method not found: {method}"}}
            return {"jsonrpc": "2.0", "id": mid, "result": res}
        except Exception as exc:
            return {"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": json.dumps({"error": str(exc)})}], "isError": True}}


def serve_stdio(in_stream: TextIO | None = None, out_stream: TextIO | None = None) -> int:
    """Run newline-delimited JSON-RPC 2.0 MCP server over stdio until EOF."""
    src = in_stream if in_stream is not None else sys.stdin
    dst = out_stream if out_stream is not None else sys.stdout
    server = SketchMCPServer()
    for raw_line in src:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as exc:
            dst.write(json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}}) + "\n")
            dst.flush()
            continue
        resp = server.handle_message(msg)
        if resp is not None:
            dst.write(json.dumps(resp) + "\n")
            dst.flush()
    return 0
