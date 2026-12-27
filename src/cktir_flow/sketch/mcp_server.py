"""Zero-dependency stdlib JSON-RPC 2.0 Stdio MCP server for relational sketch synthesis."""
from __future__ import annotations

import json
import sys
import tempfile
import time
import uuid
from collections import defaultdict
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, TextIO

from cktir.model import Module
from cktir.schematic import audit_svg_connectivity

from .compact import compact_sketch_spec
from .compiler import compile_sketch
from .geom_table import pin_outward_normal
from .guard import audit_sketch_aesthetics, audit_sketch_lock, compute_sketch_area_utilization
from .labels import count_label_collisions, solve_cohort_labels
from .live_synth import load_sketch_prompt_contract, rasterize_svg
from .pipeline import apply_label_overrides, patch_sketch_spec, render_from_lockfile, sketch_spec_from_dict
from .priors import extract_synthesis_priors
from .render_svg import _passive_value_text, render_sketch_svg
from .semantic_ops import SUPPORTED_SEMANTIC_ACTIONS, apply_semantic_action
from .types import PlacedSketchElement, SketchGeometryLock, SketchSpec
from .virtual_fold import VirtualCellKind, fold_virtual_cells

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "cktir-flow-sketch", "version": "1.2"}
_NORMAL_DIR = {(0, -1): "up", (0, 1): "down", (-1, 0): "left", (1, 0): "right"}


@dataclass
class _Session:
    module: Module
    lock: SketchGeometryLock | None = None
    spec: SketchSpec | None = None
    sub_modules: dict[str, Module] = field(default_factory=dict)


def _load_circuit_modules(path: Path | None, spice_text: str | None, subckt: str | None, pdk: str | None) -> tuple[Module, dict[str, Module]]:
    from ..cli import _load_modules

    if path is not None:
        _, mod, all_mods = _load_modules(path, subckt=subckt, pdk=pdk)
        return mod, {k: v for k, v in all_mods.items() if k != mod.name}
    if spice_text:
        with tempfile.NamedTemporaryFile("w", suffix=".sp", encoding="utf-8", delete=False) as tf:
            tf.write(spice_text)
            tmp_path = Path(tf.name)
        try:
            _, mod, all_mods = _load_modules(tmp_path, subckt=subckt, pdk=pdk)
            return mod, {k: v for k, v in all_mods.items() if k != mod.name}
        finally:
            tmp_path.unlink(missing_ok=True)
    raise ValueError("load_circuit requires 'path' or 'spice_text'")


def _inspect_pins_payload(module: Module, lock: SketchGeometryLock, refs: set[str] | None) -> dict[str, Any]:
    elem_out: dict[str, Any] = {}
    net_pins: dict[str, list[tuple[str, str, tuple[int, int]]]] = defaultdict(list)
    for el in lock.elements:
        pmap = module.instances[el.ref].pin_bindings if el.ref in module.instances else (module.devices[el.ref].pins if el.ref in module.devices else {})
        for pname, pt in el.pins:
            net = pmap.get(pname)
            if net:
                net_pins[net].append((el.ref, pname, pt))
        if refs is not None and el.ref not in refs:
            continue
        pins_info: dict[str, Any] = {}
        for pname, (px, py) in el.pins:
            nx, ny = pin_outward_normal(el, pname)
            pins_info[pname] = {"x": px, "y": py, "net": pmap.get(pname), "outward": [nx, ny], "dir": _NORMAL_DIR.get((nx, ny), "right")}
        elem_out[el.ref] = {"kind": el.kind, "x": el.x, "y": el.y, "orient": el.orient, "keepout": list(el.keepout), "pins": pins_info}

    unconnected: list[dict[str, Any]] = []
    for net, plist in sorted(net_pins.items()):
        if len(plist) < 2:
            continue
        parent: dict[tuple[int, int], tuple[int, int]] = {}
        def _find(pt: tuple[int, int], par: dict[tuple[int, int], tuple[int, int]] = parent) -> tuple[int, int]:
            while par.get(pt, pt) != pt:
                par[pt] = par.get(par[pt], par[pt])
                pt = par[pt]
            return pt
        def _union(a: tuple[int, int], b: tuple[int, int], par: dict[tuple[int, int], tuple[int, int]] = parent) -> None:
            ra, rb = _find(a, par), _find(b, par)
            if ra != rb:
                par[ra] = rb
        segs = [s for wnet, wsegs in lock.wires if wnet == net for s in wsegs]
        for r in lock.rails:
            if r.net == net:
                segs.append((r.x_span[0], r.y, r.x_span[1], r.y))
        pts = {pt for _, _, pt in plist} | {(x, y) for x1, y1, x2, y2 in segs for x, y in ((x1, y1), (x2, y2))}
        for x1, y1, x2, y2 in segs:
            _union((x1, y1), (x2, y2))
            for px, py in pts:
                if (x1 == x2 == px and min(y1, y2) <= py <= max(y1, y2)) or (y1 == y2 == py and min(x1, x2) <= px <= max(x1, x2)):
                    _union((x1, y1), (px, py))
        stub_pts = [p0 for snet, p0, _p1 in lock.stubs if snet == net]
        for a, b in zip(stub_pts, stub_pts[1:], strict=False):
            _union(a, b)
        if len({_find(pt) for _, _, pt in plist}) > 1:
            unconnected.append({"net": net, "pins": [[r, p] for r, p, _ in plist]})

    clear_y, clear_x = _find_clear_lanes(lock.elements)
    return {"ok": True, "elements": elem_out, "unconnected_nets": unconnected, "clear_lanes": {"horizontal_y": clear_y, "vertical_x": clear_x}}


def _find_clear_lanes(elements: tuple[PlacedSketchElement, ...]) -> tuple[list[int], list[int]]:
    if not elements:
        return [], []
    kbs = [el.keepout for el in elements]
    min_x, max_x = (min(k[0] for k in kbs) // 10 - 2) * 10, (max(k[2] for k in kbs) // 10 + 3) * 10
    min_y, max_y = (min(k[1] for k in kbs) // 10 - 2) * 10, (max(k[3] for k in kbs) // 10 + 3) * 10
    ys = [y for y in range(min_y, max_y + 1, 10) if all(not (k[1] <= y <= k[3]) for k in kbs)]
    xs = [x for x in range(min_x, max_x + 1, 10) if all(not (k[0] <= x <= k[2]) for k in kbs)]
    return ys[:16], xs[:16]


def _tool_defs() -> list[dict[str, Any]]:
    return [
        {"name": "load_circuit", "description": "Load a SPICE or CktIR circuit into a session (with optional PDK profile) and return structural priors.", "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}, "spice_text": {"type": "string"}, "subckt": {"type": "string"}, "pdk": {"type": "string"}}}},
        {"name": "compile_and_guard", "description": "Compile a SketchSpec JSON and audit lattice, keepout, crossing, short, port-terminal, SVS, continuity, and aesthetic invariants.", "inputSchema": {"type": "object", "required": ["session_id", "sketch"], "properties": {"session_id": {"type": "string"}, "sketch": {"type": "object"}, "check_port_terminals": {"type": "boolean"}, "check_signal_continuity": {"type": "boolean"}}}},
        {"name": "patch_sketch", "description": "Apply incremental upsert/remove patch onto the current session SketchSpec and re-run hard + aesthetic audits.", "inputSchema": {"type": "object", "required": ["session_id", "patch"], "properties": {"session_id": {"type": "string"}, "patch": {"type": "object"}, "check_port_terminals": {"type": "boolean"}, "check_signal_continuity": {"type": "boolean"}}}},
        {"name": "inspect_pins", "description": "Inspect resolved 10*Z^2 pin coordinates, outward departure normals, unconnected nets, and clear routing lanes after placement.", "inputSchema": {"type": "object", "required": ["session_id"], "properties": {"session_id": {"type": "string"}, "refs": {"type": "array", "items": {"type": "string"}}}}},
        {"name": "fold_virtual_cells", "description": "Fold non-analog CMOS inv/tgate/nand2/nor2 cells into SVS-verified virtual instances with drill-down sub-modules.", "inputSchema": {"type": "object", "required": ["session_id"], "properties": {"session_id": {"type": "string"}, "kinds": {"type": "array", "items": {"type": "string"}}}}},
        {"name": "compact_sketch", "description": "Compact whitespace on the current 10*Z^2 SketchSpec while locking MirrorSpec/BranchSpec invariants with atomic SVS rollback.", "inputSchema": {"type": "object", "required": ["session_id"], "properties": {"session_id": {"type": "string"}, "min_col_gap": {"type": "integer"}, "min_row_gap": {"type": "integer"}, "max_aspect_ratio": {"type": "number"}}}},
        {"name": "apply_semantic_action", "description": f"Apply a deterministic semantic layout action ({', '.join(SUPPORTED_SEMANTIC_ACTIONS)}) with atomic SVS/guard rollback.", "inputSchema": {"type": "object", "required": ["session_id", "action"], "properties": {"session_id": {"type": "string"}, "action": {"type": "string"}, "params": {"type": "object"}}}},
        {"name": "move_labels", "description": "Apply frozen-topology label overrides with zero wire or device churn.", "inputSchema": {"type": "object", "required": ["session_id", "label_overrides"], "properties": {"session_id": {"type": "string"}, "label_overrides": {"type": "object"}}}},
        {"name": "render_svg", "description": "Render current session lockfile to themed textbook SVG (plus optional PNG/PDF) and run connectivity audit.", "inputSchema": {"type": "object", "required": ["session_id"], "properties": {"session_id": {"type": "string"}, "dc_op": {"type": "object"}, "show_values": {"type": "boolean"}, "theme": {"type": "string"}, "png_path": {"type": "string"}, "pdf_path": {"type": "string"}, "scale": {"type": "number"}}}},
        {"name": "save_lockfile", "description": "Save *.geom.json lockfile (and optional themed SVG/HTML with folded sub-sheets/sketch JSON) and verify <20ms reload.", "inputSchema": {"type": "object", "required": ["session_id", "lock_path"], "properties": {"session_id": {"type": "string"}, "lock_path": {"type": "string"}, "svg_path": {"type": "string"}, "html_path": {"type": "string"}, "sketch_path": {"type": "string"}, "theme": {"type": "string"}, "show_values": {"type": "boolean"}, "dc_op": {"type": "object"}}}},
        {"name": "get_prompt_contract", "description": "Return concise 10*Z^2 sketch synthesis rules and prompt contract.", "inputSchema": {"type": "object", "properties": {}}},
    ]


def _schema_error_payload(exc: Exception) -> dict[str, Any]:
    return {
        "ok": False, "svs_equal": False,
        "violations": [{"code": "SCHEMA_ERROR", "message": str(exc), "refs": [], "coords": [], "hint": "Fix SketchSpec or patch fields"}],
        "aesthetic_warnings": [], "area_utilization": 0.0, "label_count": 0, "label_collisions": [0, 0],
    }


class SketchMCPServer:
    """Stateful in-memory handler for the 11 cktir-flow sketch MCP tools."""

    def __init__(self) -> None:
        self._sessions: dict[str, _Session] = {}

    def register_module(self, module: Module, *, sub_modules: dict[str, Module] | None = None) -> str:
        sid = uuid.uuid4().hex[:12]
        self._sessions[sid] = _Session(module=module, sub_modules=dict(sub_modules or {}))
        return sid

    def get_session_state(self, sid: str) -> tuple[Module, SketchSpec | None, SketchGeometryLock | None, dict[str, Module]]:
        s = self._get_session(sid)
        return s.module, s.spec, s.lock, dict(s.sub_modules)

    def restore_session_state(self, sid: str, *, spec: SketchSpec | None, lock: SketchGeometryLock | None) -> None:
        s = self._get_session(sid)
        s.spec, s.lock = spec, lock

    def _get_session(self, sid: str) -> _Session:
        if sid not in self._sessions:
            raise ValueError(f"Unknown session_id: {sid!r}")
        return self._sessions[sid]

    def _label_lock(self, mod: Module, lock: SketchGeometryLock) -> SketchGeometryLock:
        pvals = {e.ref: v for e in lock.elements if (d := mod.devices.get(e.ref)) and (v := _passive_value_text(d))}
        return replace(lock, labels=solve_cohort_labels(lock, device_values=pvals, port_nets=frozenset(mod.ports)))

    def _compile_session(self, sess: _Session, spec: SketchSpec, check_ports: bool, check_continuity: bool = True) -> dict[str, Any]:
        lock, comp_v = compile_sketch(sess.module, spec)
        lock = self._label_lock(sess.module, lock)
        viols = (*comp_v, *audit_sketch_lock(sess.module, lock, check_port_terminals=check_ports, check_signal_continuity=check_continuity))
        warns = audit_sketch_aesthetics(sess.module, lock)
        sess.spec, sess.lock = spec, lock
        ll_ov, lw_hit = count_label_collisions(lock, lock.labels, port_nets=frozenset(sess.module.ports))
        return {
            "ok": len(viols) == 0,
            "svs_equal": not any(v.code == "SVS_NET_DIFF" for v in viols),
            "violations": [asdict(v) for v in viols],
            "aesthetic_warnings": [asdict(w) for w in warns],
            "area_utilization": compute_sketch_area_utilization(lock),
            "label_count": len(lock.labels),
            "label_collisions": [ll_ov, lw_hit],
        }

    def call_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "get_prompt_contract":
            return {"protocol_version": PROTOCOL_VERSION, "contract": f"Lattice: 10*Z^2.\n\n{load_sketch_prompt_contract()}"}

        if name == "load_circuit":
            mod, sub_mods = _load_circuit_modules(
                Path(str(args["path"])) if args.get("path") else None,
                str(args["spice_text"]) if args.get("spice_text") else None,
                args.get("subckt"),
                args.get("pdk"),
            )
            sid = self.register_module(mod, sub_modules=sub_mods)
            return {"session_id": sid, "module_name": mod.name, "pdk": args.get("pdk"), "priors": extract_synthesis_priors(mod)}

        sess = self._get_session(str(args["session_id"]))
        if name == "fold_virtual_cells":
            raw_kinds = args.get("kinds")
            kinds: tuple[VirtualCellKind, ...] = tuple(raw_kinds) if raw_kinds else ("nand2", "nor2", "inv", "tgate")
            before = len(sess.module.devices)
            res = fold_virtual_cells(sess.module, kinds=kinds, verify=True)
            sess.module = res.top_module
            sess.sub_modules.update(res.sub_modules)
            sess.lock, sess.spec = None, None
            return {
                "ok": True, "svs_verified": True, "folded_summary": dict(res.summary),
                "device_count_before": before, "element_count_after": len(res.top_module.devices) + len(res.top_module.instances),
                "sub_modules": sorted(res.sub_modules), "priors": extract_synthesis_priors(res.top_module),
            }

        if name == "compile_and_guard":
            try:
                spec = sketch_spec_from_dict(args["sketch"])
            except Exception as exc:
                return _schema_error_payload(exc)
            return self._compile_session(sess, spec, bool(args.get("check_port_terminals", True)), bool(args.get("check_signal_continuity", True)))

        if name == "patch_sketch":
            if sess.spec is None:
                raise ValueError("No compiled SketchSpec in session; call compile_and_guard first")
            try:
                patched = patch_sketch_spec(sess.spec, args["patch"])
            except Exception as exc:
                return _schema_error_payload(exc)
            return self._compile_session(sess, patched, bool(args.get("check_port_terminals", True)), bool(args.get("check_signal_continuity", True)))

        if sess.lock is None:
            raise ValueError("No compiled lockfile in session; call compile_and_guard first")

        if name == "compact_sketch":
            if sess.spec is None:
                raise ValueError("No compiled SketchSpec in session; call compile_and_guard first")
            cres = compact_sketch_spec(
                sess.module, sess.spec,
                min_col_gap=int(args.get("min_col_gap", 30)),
                min_row_gap=int(args.get("min_row_gap", 30)),
                max_aspect_ratio=float(args.get("max_aspect_ratio", 2.8)),
            )
            if cres.committed:
                sess.spec, sess.lock = cres.spec, self._label_lock(sess.module, cres.lock)
            return {
                "ok": True, "committed": cres.committed, "reason": cres.reason,
                "before_util": cres.before_util, "after_util": cres.after_util,
                "before_aspect": cres.before_aspect, "after_aspect": cres.after_aspect,
                "before_crossings": cres.before_crossings, "after_crossings": cres.after_crossings,
            }

        if name == "apply_semantic_action":
            if sess.spec is None:
                raise ValueError("No compiled SketchSpec in session; call compile_and_guard first")
            payload = dict(args.get("params") or {})
            for k, v in args.items():
                if k not in ("session_id", "params"):
                    payload[k] = v
            sres = apply_semantic_action(sess.module, sess.spec, payload, compact_fn=compact_sketch_spec)
            if sres.committed:
                sess.spec, sess.lock = sres.spec, self._label_lock(sess.module, sres.lock)
            return {
                "ok": sres.committed, "action": sres.action, "committed": sres.committed,
                "reason": sres.reason, "violations": list(sres.violations),
                "area_utilization": compute_sketch_area_utilization(sess.lock),
            }

        if name == "inspect_pins":
            refs = {str(r) for r in args["refs"]} if args.get("refs") else None
            return _inspect_pins_payload(sess.module, sess.lock, refs)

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
            compiled = render_sketch_svg(sess.module, sess.lock, dc_op=args.get("dc_op"), show_values=bool(args.get("show_values", False)), theme=args.get("theme"))
            rep = audit_svg_connectivity(compiled, sess.module)
            out: dict[str, Any] = {"svg": compiled.svg, "audit": {"passed": bool(rep.passed), "opens": list(rep.opens), "shorts": list(rep.shorts), "floating_ports": list(rep.floating_ports)}}
            scale = float(args.get("scale", 2.0))
            for key, fmt in (("png_path", "png"), ("pdf_path", "pdf")):
                if args.get(key):
                    ok, backend = rasterize_svg(compiled.svg, Path(str(args[key])), fmt=fmt, scale=scale)  # type: ignore[arg-type]
                    out[key], out["raster_backend"] = (str(args[key]) if ok else None), backend
            return out

        if name == "save_lockfile":
            lock_path = Path(str(args["lock_path"]))
            lock_path.parent.mkdir(parents=True, exist_ok=True)
            lock_path.write_text(json.dumps(sess.lock.to_dict(), indent=2), encoding="utf-8")
            if args.get("sketch_path") and sess.spec is not None:
                sp = Path(str(args["sketch_path"]))
                sp.parent.mkdir(parents=True, exist_ok=True)
                sp.write_text(json.dumps(asdict(sess.spec), indent=2), encoding="utf-8")
            t0 = time.perf_counter()
            reloaded = render_from_lockfile(sess.module, lock_path, dc_op=args.get("dc_op"), show_values=bool(args.get("show_values", False)), theme=args.get("theme"))
            reload_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            res: dict[str, Any] = {"lock_path": str(lock_path), "reload_ms": reload_ms, "reload_under_20ms": reload_ms < 20.0}
            if args.get("svg_path"):
                svg_p = Path(str(args["svg_path"]))
                svg_p.parent.mkdir(parents=True, exist_ok=True)
                svg_p.write_text(reloaded.svg, encoding="utf-8")
            if args.get("html_path"):
                from ..compiler import FlowSchematicCompiler
                from ..config import FlowConfig
                from ..export.static_html import build_static_html

                theme_str = str(args.get("theme") or "classic")
                sub_pages = None
                if sess.sub_modules:
                    comp = FlowSchematicCompiler(config=FlowConfig(theme=theme_str))
                    sub_pages = {sn: comp.compile(sm) for sn, sm in sorted(sess.sub_modules.items()) if any(i.module_name == sn for i in sess.module.instances.values())} or None
                hp = Path(str(args["html_path"]))
                hp.parent.mkdir(parents=True, exist_ok=True)
                hp.write_text(build_static_html(sess.module, reloaded, source_label=sess.module.name, submodules=sub_pages, theme=theme_str), encoding="utf-8")
                res["html_path"] = str(hp)
            return res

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
