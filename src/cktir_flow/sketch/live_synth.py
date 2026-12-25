"""Packaged stdlib-only live LLM/VLM sketch synthesis and cross-platform SVG rasterizer."""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import asdict
from pathlib import Path
from typing import Any, Literal

from cktir.model import Module
from cktir.schematic import audit_svg_connectivity

from .guard import audit_sketch_aesthetics
from .labels import count_label_collisions
from .pipeline import apply_label_overrides, synthesize_sketch_loop
from .render_svg import render_sketch_svg
from .types import SketchSpec

_FALLBACK_PROMPT = "Output ONLY one valid SketchSpec JSON on lattice 10*Z^2 (coords/lengths multiples of 10). R0 pins: nmos D:(+10,-20) G:(-20,0) S:(+10,+20); pmos S:(+10,-20) G:(-20,0) D:(+10,+20); npn C/B/E; pnp E/B/C; res/cap/ind P:(0,-20) N:(0,+20); diode A:(0,-20) K:(0,+20); vswitch P/N/CP/CN; mutual (); inv/buf A:(-20,0) Y:(+20,0). Multi-branch (>=3) uses top VDD + bottom VSS rails; keys: module_name, branches, mirrors, repeats, places, rails, routes, stubs, markers. Fix SCHEMA_ERROR, OFF_LATTICE_COORD, KEEP_OUT_COLLISION, FOREIGN_BODY_OR_PIN_CROSSING, UNDECLARED_WIRE_SHORT_OR_TAP, SVS_NET_DIFF, MISSING_PORT_TERMINAL, CORRIDOR_UNROUTABLE."
_VLM_PROMPT = 'Inspect schematic/labels. ONLY move crowded labels via {"label_overrides": {"<owner>": {"x": int, "y": int, "anchor": "start|middle|end"}}}, else {"label_overrides": {}}.'
_VB_RE = re.compile(r'viewBox="([^"]+)"')


def load_sketch_prompt_contract(path: Path | None = None) -> str:
    cand = path or (Path(__file__).resolve().parents[3] / "docs" / "sketch-synthesis-prompt.md")
    return cand.read_text(encoding="utf-8") if cand.is_file() else _FALLBACK_PROMPT


def extract_json_object(raw_text: str, *, source: str = "LLM") -> dict[str, Any]:
    s = raw_text.strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", s, flags=re.DOTALL | re.IGNORECASE)
    parsed = json.loads(m.group(1).strip() if m else (s[s.index("{") : s.rindex("}") + 1] if "{" in s and "}" in s else s))
    if not isinstance(parsed, dict):
        raise ValueError(f"Expected JSON object from {source}, got {type(parsed).__name__}")
    return parsed


def rasterize_svg(svg_text: str, out_path: Path, *, fmt: Literal["png", "pdf"] = "png", scale: float = 2.0) -> tuple[bool, str]:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        import cairosvg  # type: ignore[import-untyped]
        (cairosvg.svg2png(bytestring=svg_text.encode("utf-8"), write_to=str(out_path), scale=scale) if fmt == "png" else cairosvg.svg2pdf(bytestring=svg_text.encode("utf-8"), write_to=str(out_path)))
        if out_path.is_file():
            return True, "cairosvg"
    except Exception:
        pass
    with tempfile.TemporaryDirectory(prefix="cktir_rast_") as tmp:
        svg_p = Path(tmp) / "in.svg"
        svg_p.write_text(svg_text, encoding="utf-8")
        for tool, args in (("rsvg-convert", ["-f", fmt, *(["-z", str(scale)] if fmt == "png" else []), "-o", str(out_path), str(svg_p)]), ("resvg", ["--zoom", str(scale), str(svg_p), str(out_path)] if fmt == "png" else [])):
            exe = shutil.which(tool)
            if exe and args and subprocess.run([exe, *args], capture_output=True).returncode == 0 and out_path.is_file():
                return True, tool
        m = _VB_RE.search(svg_text)
        vals = [float(v) for v in m.group(1).split()] if m else [0.0, 0.0, 800.0, 600.0]
        w, h, html_p = max(200, int(vals[2] * scale) + 16), max(150, int(vals[3] * scale) + 16), Path(tmp) / "in.html"
        html_p.write_text(f'<!doctype html><meta charset="utf-8"><body style="margin:0;background:#fff">{svg_text}</body>', encoding="utf-8")
        for browser in ("msedge", "google-chrome", "chromium", "chromium-browser"):
            exe = shutil.which(browser)
            if exe and subprocess.run([exe, "--headless", "--disable-gpu", "--no-sandbox", f"--window-size={w},{h}", f"--screenshot={out_path}" if fmt == "png" else f"--print-to-pdf={out_path}", *(["--no-pdf-header-footer"] if fmt == "pdf" else []), html_p.as_uri()], capture_output=True).returncode == 0 and out_path.is_file():
                return True, browser
    return False, "unavailable"


def make_llm_transport(*, provider: str = "auto", api_key: str | None = None, base_url: str | None = None, model: str | None = None, temperature: float = 0.0, json_mode: bool = True, timeout_s: float = 120.0) -> Callable[[list[dict[str, Any]]], str]:
    key = api_key or os.environ.get("LLM_API_KEY") or os.environ.get("GEMINI_API_KEY") or ""
    if not key:
        raise RuntimeError("Missing LLM API key. Set LLM_API_KEY or GEMINI_API_KEY.")
    base, mod, prov = (base_url or os.environ.get("LLM_BASE_URL") or "").strip().rstrip("/"), (model or os.environ.get("LLM_MODEL") or "").strip(), provider.strip().lower()
    use_gem = prov == "gemini" or (prov == "auto" and ((not base and bool(os.environ.get("GEMINI_API_KEY")) and not os.environ.get("LLM_API_KEY")) or (not base and mod.lower().startswith("gemini")) or "generativelanguage.googleapis.com" in base))
    def _post(url: str, body: dict[str, Any], hdrs: dict[str, str]) -> dict[str, Any]:
        with urllib.request.urlopen(urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=hdrs, method="POST"), timeout=timeout_s) as resp:
            return dict(json.loads(resp.read().decode("utf-8")))
    if use_gem:
        url = f"{base or 'https://generativelanguage.googleapis.com/v1beta'}/models/{mod or 'gemini-2.5-pro'}:generateContent?key={key}"
        def _gem(msgs: list[dict[str, Any]]) -> str:
            sys_t = [str(m.get("content", "")) for m in msgs if m.get("role") == "system"]
            cont = [{"role": "model" if m.get("role") == "assistant" else "user", "parts": [{"text": m.get("content", "")}] if isinstance(m.get("content", ""), str) else [{"text": str(x.get("text", ""))} if x.get("type") == "text" else {"inlineData": {"mimeType": str(x.get("mime_type", "image/png")), "data": str(x.get("data", ""))}} for x in m["content"]]} for m in msgs if m.get("role") != "system"]
            body: dict[str, Any] = {"contents": cont, "generationConfig": {"temperature": temperature, **({"responseMimeType": "application/json"} if json_mode else {})}, **({"systemInstruction": {"parts": [{"text": "\n\n".join(sys_t)}]}} if sys_t else {})}
            return str(_post(url, body, {"Content-Type": "application/json", "User-Agent": "cktir-flow/0.29"})["candidates"][0]["content"]["parts"][0]["text"])
        return _gem
    oai_url, oai_mod = f"{base or 'https://api.openai.com/v1'}/chat/completions", mod or "gpt-4o"
    def _oai(msgs: list[dict[str, Any]]) -> str:
        om = [{"role": str(m.get("role", "user")), "content": str(m.get("content", "")) if not isinstance(m.get("content"), list) else [{"type": "text", "text": str(x.get("text", ""))} if x.get("type") == "text" else {"type": "image_url", "image_url": {"url": f"data:{x.get('mime_type', 'image/png')};base64,{x.get('data', '')}"}} for x in m["content"]]} for m in msgs]
        return str(_post(oai_url, {"model": oai_mod, "temperature": temperature, "messages": om, **({"response_format": {"type": "json_object"}} if json_mode else {})}, {"Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": "cktir-flow/0.29"})["choices"][0]["message"]["content"])
    return _oai


def run_headless_llm_synthesis(module: Module, *, llm_transport: Callable[[list[dict[str, Any]]], str], vlm_transport: Callable[[list[dict[str, Any]]], str] | None = None, max_repairs: int = 3, vlm_polish: bool = False, prompt_path: Path | None = None, dc_op: Mapping[str, float] | None = None, theme: str | None = None, show_values: bool = False) -> dict[str, Any]:
    hist, attempts, last_raw = [{"role": "system", "content": load_sketch_prompt_contract(prompt_path)}], 0, None
    def _tr(payload: dict[str, Any]) -> Mapping[str, Any] | SketchSpec:
        nonlocal attempts, last_raw
        attempts += 1
        hist.append({"role": "user", "content": json.dumps({"task": "Synthesize a valid SketchSpec JSON for this module.", "priors": payload["priors"]} if payload["attempt"] == 0 else {"task": "Repair all violations below and return a complete updated SketchSpec JSON.", "attempt": payload["attempt"], "violations": payload["violations"]}, ensure_ascii=False)})
        reply = llm_transport(list(hist))
        hist.append({"role": "assistant", "content": reply})
        last_raw = extract_json_object(reply, source="sketch-llm")
        return last_raw
    lock, compiled, viols = synthesize_sketch_loop(module, _tr, max_repairs=max_repairs, dc_op=dc_op, show_values=show_values, check_port_terminals=True)
    if theme is not None:
        compiled = render_sketch_svg(module, lock, dc_op=dc_op, show_values=show_values, theme=theme)
    audit, warns, vlm_ok = audit_svg_connectivity(compiled, module), audit_sketch_aesthetics(module, lock), False
    if vlm_polish and not viols and audit.passed:
        parts: list[dict[str, Any]] = [{"type": "text", "text": json.dumps({"module_name": module.name, "labels": [asdict(lb) for lb in lock.labels], "aesthetic_warnings": [asdict(w) for w in warns]}, ensure_ascii=False)}]
        with tempfile.TemporaryDirectory(prefix="cktir_vlm_") as tmp:
            png_p = Path(tmp) / "vlm.png"
            ok, _ = rasterize_svg(compiled.svg, png_p, fmt="png", scale=2.0)
            parts.append({"type": "image_b64", "mime_type": "image/png", "data": base64.b64encode(png_p.read_bytes()).decode("ascii")} if ok else {"type": "text", "text": compiled.svg[:12000]})
        try:
            ov = extract_json_object((vlm_transport or llm_transport)([{"role": "system", "content": _VLM_PROMPT}, {"role": "user", "content": parts}]), source="sketch-vlm").get("label_overrides", {})
            if isinstance(ov, Mapping) and ov:
                pnets, cand_lock = frozenset(module.ports), apply_label_overrides(lock, ov)
                cand_comp = render_sketch_svg(module, cand_lock, dc_op=dc_op, show_values=show_values, theme=theme)
                cand_aud = audit_svg_connectivity(cand_comp, module)
                if cand_aud.passed and sum(count_label_collisions(cand_lock, cand_lock.labels, port_nets=pnets)) <= sum(count_label_collisions(lock, lock.labels, port_nets=pnets)):
                    lock, compiled, audit, warns, vlm_ok = cand_lock, cand_comp, cand_aud, audit_sketch_aesthetics(module, cand_lock), True
        except Exception:
            pass
    return {"lock": lock, "compiled": compiled, "violations": viols, "aesthetic_warnings": warns, "audit": audit, "attempts": attempts, "raw_spec": last_raw, "vlm_polished": vlm_ok}
