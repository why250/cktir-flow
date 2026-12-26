"""Unified stateful multi-turn MCP-backed sketch synthesis loop & structural VLM critique."""
from __future__ import annotations

import base64
import json
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import asdict
from pathlib import Path
from typing import Any

from cktir.model import Module
from cktir.schematic import audit_svg_connectivity

from .guard import audit_sketch_aesthetics, audit_sketch_lock
from .labels import count_label_collisions
from .live_synth import extract_json_object, load_sketch_prompt_contract, rasterize_svg
from .mcp_server import SketchMCPServer
from .priors import extract_synthesis_priors
from .render_svg import render_sketch_svg
from .types import GuardViolation, SketchGeometryLock

_STRUCTURAL_VLM_PROMPT = (
    'Inspect schematic PNG, metrics, aesthetic_warnings, labels, and pin coordinates. '
    'Return ONLY one JSON object: {"done": bool, "rationale": str, "patch": {...}?, "label_overrides": {...}?}. '
    'Use "patch" (upsert/remove) for structural spacing/auto_net improvements, "label_overrides" for label tweaks, '
    'or {"done": true} when clean.'
)


def _dict_to_violation(d: Mapping[str, Any]) -> GuardViolation:
    return GuardViolation(
        code=str(d.get("code", "SCHEMA_ERROR")),
        message=str(d.get("message", "")),
        refs=tuple(str(r) for r in d.get("refs", ())),
        coords=tuple(int(v) for c in d.get("coords", ()) for v in (c if isinstance(c, (list, tuple)) else (c,))),
        hint=str(d.get("hint", "")),
    )


def _vlm_image_part(svg_text: str) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="cktir_vlm_") as tmp:
        png_p = Path(tmp) / "vlm.png"
        ok, _ = rasterize_svg(svg_text, png_p, fmt="png", scale=2.0)
        if ok:
            return {"type": "image_b64", "mime_type": "image/png", "data": base64.b64encode(png_p.read_bytes()).decode("ascii")}
    return {"type": "text", "text": svg_text[:12000]}


def run_agentic_sketch_synthesis(
    module: Module,
    *,
    llm_transport: Callable[[list[dict[str, Any]]], str],
    vlm_transport: Callable[[list[dict[str, Any]]], str] | None = None,
    max_repairs: int = 3,
    vlm_polish: bool = False,
    max_vlm_rounds: int = 2,
    auto_fold: bool = False,
    check_signal_continuity: bool = True,
    prompt_path: Path | None = None,
    dc_op: Mapping[str, float] | None = None,
    theme: str | None = None,
    show_values: bool = False,
) -> dict[str, Any]:
    """Run unified MCP-backed multi-turn placement -> inspect_pins -> patch_sketch -> structural VLM loop."""
    srv = SketchMCPServer()
    sid = srv.register_module(module)
    folded_summary: dict[str, int] = {"inv": 0, "tgate": 0, "nand2": 0, "nor2": 0}
    if auto_fold:
        fres = srv.call_tool("fold_virtual_cells", {"session_id": sid})
        folded_summary = dict(fres["folded_summary"])
        priors = fres["priors"]
    else:
        priors = extract_synthesis_priors(module)

    hist: list[dict[str, Any]] = [{"role": "system", "content": load_sketch_prompt_contract(prompt_path)}]
    attempts, last_raw, last_res = 0, None, {"ok": False, "violations": []}

    for attempt in range(max_repairs + 1):
        attempts += 1
        if attempt == 0:
            user_msg: dict[str, Any] = {"task": "Synthesize a valid SketchSpec JSON (or placement-only SketchSpec to inspect pins first).", "priors": priors}
        else:
            _, _, cur_lock, _ = srv.get_session_state(sid)
            insp = srv.call_tool("inspect_pins", {"session_id": sid}) if cur_lock is not None else None
            user_msg = {"task": "Repair all violations below via incremental {'patch': {'upsert': ..., 'remove': ...}} or a complete updated SketchSpec JSON.", "attempt": attempt, "violations": last_res.get("violations", []), **({"inspect_pins": insp} if insp is not None else {})}
        hist.append({"role": "user", "content": json.dumps(user_msg, ensure_ascii=False)})
        reply = llm_transport(list(hist))
        hist.append({"role": "assistant", "content": reply})
        try:
            payload = extract_json_object(reply, source="sketch-llm")
        except Exception as exc:
            last_res = {"ok": False, "violations": [{"code": "SCHEMA_ERROR", "message": str(exc), "refs": [], "coords": [], "hint": "Return a single valid JSON object"}]}
            continue
        last_raw = payload
        _, cur_spec, _, _ = srv.get_session_state(sid)
        is_patch = cur_spec is not None and ("patch" in payload or (("upsert" in payload or "remove" in payload) and "module_name" not in payload))
        if is_patch:
            patch_obj = payload["patch"] if isinstance(payload.get("patch"), Mapping) else payload
            last_res = srv.call_tool("patch_sketch", {"session_id": sid, "patch": dict(patch_obj), "check_port_terminals": True, "check_signal_continuity": check_signal_continuity})
        else:
            last_res = srv.call_tool("compile_and_guard", {"session_id": sid, "sketch": payload, "check_port_terminals": True, "check_signal_continuity": check_signal_continuity})
        if last_res.get("ok"):
            break

    active_mod, spec, lock, sub_mods = srv.get_session_state(sid)
    if lock is None:
        lock = SketchGeometryLock(module_name=active_mod.name)
    viols = tuple(_dict_to_violation(v) for v in last_res.get("violations", ()))
    compiled = render_sketch_svg(active_mod, lock, dc_op=dc_op, show_values=show_values, theme=theme)
    audit = audit_svg_connectivity(compiled, active_mod)
    warns = audit_sketch_aesthetics(active_mod, lock)
    vlm_ok, vlm_telemetry = False, {"rounds": 0, "accepted_patches": 0, "errors": []}

    if vlm_polish and max_vlm_rounds > 0 and not viols and audit.passed:
        pnets = frozenset(active_mod.ports)
        vlm_fn = vlm_transport or llm_transport
        for _ in range(max_vlm_rounds):
            vlm_telemetry["rounds"] += 1
            snap_spec, snap_lock = spec, lock
            base_colls = sum(count_label_collisions(lock, lock.labels, port_nets=pnets))
            insp_summary = srv.call_tool("inspect_pins", {"session_id": sid})
            text_part = json.dumps({"module_name": active_mod.name, "labels": [asdict(lb) for lb in lock.labels], "aesthetic_warnings": [asdict(w) for w in warns], "clear_lanes": insp_summary["clear_lanes"], "elements": insp_summary["elements"]}, ensure_ascii=False)
            try:
                raw_vlm = extract_json_object(vlm_fn([{"role": "system", "content": _STRUCTURAL_VLM_PROMPT}, {"role": "user", "content": [{"type": "text", "text": text_part}, _vlm_image_part(compiled.svg)]}]), source="sketch-vlm")
            except Exception as exc:
                vlm_telemetry["errors"].append(f"round {vlm_telemetry['rounds']}: {exc}")
                continue
            if raw_vlm.get("done") is True:
                break
            patch_obj = raw_vlm.get("patch")
            label_ov = raw_vlm.get("label_overrides")
            has_patch = isinstance(patch_obj, Mapping) and bool(patch_obj)
            has_ov = isinstance(label_ov, Mapping) and bool(label_ov)
            if not has_patch and not has_ov:
                break
            try:
                if has_patch:
                    pres = srv.call_tool("patch_sketch", {"session_id": sid, "patch": dict(patch_obj), "check_port_terminals": True, "check_signal_continuity": check_signal_continuity})
                    if not pres.get("ok"):
                        raise ValueError(f"structural patch rejected: {[v.get('code') for v in pres.get('violations', ())]}")
                if has_ov:
                    lres = srv.call_tool("move_labels", {"session_id": sid, "label_overrides": dict(label_ov)})
                    if not lres.get("ok"):
                        raise ValueError(f"label_overrides rejected: {[v.get('code') for v in lres.get('violations', ())]}")
                _, cand_spec, cand_lock, _ = srv.get_session_state(sid)
                assert cand_lock is not None
                cand_viols = audit_sketch_lock(active_mod, cand_lock, check_port_terminals=True, check_signal_continuity=check_signal_continuity)
                cand_comp = render_sketch_svg(active_mod, cand_lock, dc_op=dc_op, show_values=show_values, theme=theme)
                cand_aud = audit_svg_connectivity(cand_comp, active_mod)
                cand_warns = audit_sketch_aesthetics(active_mod, cand_lock)
                cand_colls = sum(count_label_collisions(cand_lock, cand_lock.labels, port_nets=pnets))
                if cand_viols or not cand_aud.passed or cand_colls > base_colls or len(cand_warns) > len(warns):
                    raise ValueError(f"monotonic gate rejected (viols={len(cand_viols)}, svg={cand_aud.passed}, colls={cand_colls}>{base_colls}, warns={len(cand_warns)}>{len(warns)})")
                changed = (cand_lock != snap_lock)
                spec, lock, compiled, audit, warns = cand_spec, cand_lock, cand_comp, cand_aud, cand_warns
                if changed:
                    vlm_ok = True
                    vlm_telemetry["accepted_patches"] += 1
                else:
                    break
            except Exception as exc:
                srv.restore_session_state(sid, spec=snap_spec, lock=snap_lock)
                vlm_telemetry["errors"].append(f"round {vlm_telemetry['rounds']}: {exc}")

    return {
        "lock": lock,
        "compiled": compiled,
        "violations": viols,
        "aesthetic_warnings": warns,
        "audit": audit,
        "attempts": attempts,
        "raw_spec": asdict(spec) if spec is not None else last_raw,
        "vlm_polished": vlm_ok,
        "vlm_telemetry": vlm_telemetry,
        "module": active_mod,
        "sub_modules": sub_mods,
        "virtual_cells_folded": folded_summary,
    }


__all__ = ["run_agentic_sketch_synthesis"]
