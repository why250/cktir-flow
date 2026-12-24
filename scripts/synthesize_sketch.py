#!/usr/bin/env python3
"""Headless live LLM schematic synthesizer & optional Phase-3 VLM label polisher (PR-M2-B)."""
from __future__ import annotations

import argparse
import base64
import json
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import asdict
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from cktir.model import Module  # noqa: E402
from cktir.schematic import CompiledSchematic, audit_svg_connectivity  # noqa: E402

from cktir_flow.cli import _load_modules, build_static_html  # noqa: E402
from cktir_flow.sketch import (  # noqa: E402
    GuardViolation,
    SketchGeometryLock,
    SketchSpec,
    apply_label_overrides,
    render_sketch_svg,
    synthesize_sketch_loop,
)
from cktir_flow.sketch.labels import _boxes_overlap, _seg_hits_box  # noqa: E402
from scripts._common.llm_client import extract_json_object, make_multimodal_transport  # noqa: E402

DEFAULT_PROMPT_PATH = REPO_ROOT / "docs" / "sketch-synthesis-prompt.md"

_VLM_SYSTEM_PROMPT = (
    "You are a precision analog schematic typography reviewer. "
    "Inspect the rendered schematic and current label coordinates. "
    "You may ONLY move overlapping or crowded labels using JSON "
    '{"label_overrides": {"<owner>": {"x": int, "y": int, "anchor": "start|middle|end"}}}. '
    'If all labels are already clean and legible, return {"label_overrides": {}}.'
)


def _load_system_prompt(path: Path = DEFAULT_PROMPT_PATH) -> str:
    return path.read_text(encoding="utf-8")


def _rasterize_svg_to_png(svg_text: str) -> tuple[bytes, str]:
    """Rasterize SVG to PNG via cairosvg or rsvg-convert; fallback to raw SVG bytes."""
    try:
        import cairosvg  # type: ignore[import-untyped]

        return bytes(cairosvg.svg2png(bytestring=svg_text.encode("utf-8"), scale=2.0)), "image/png"
    except Exception:
        pass
    rsvg = shutil.which("rsvg-convert")
    if rsvg:
        with tempfile.TemporaryDirectory(prefix="sketch_vlm_") as tmp:
            svg_p = Path(tmp) / "in.svg"
            png_p = Path(tmp) / "out.png"
            svg_p.write_text(svg_text, encoding="utf-8")
            proc = subprocess.run([rsvg, "-z", "2", "-o", str(png_p), str(svg_p)], capture_output=True)
            if proc.returncode == 0 and png_p.is_file():
                return png_p.read_bytes(), "image/png"
    return svg_text.encode("utf-8"), "image/svg+xml"


def _count_label_collisions(lock: SketchGeometryLock) -> int:
    """Count label-label, label-keepout, and label-conductor overlaps for VLM polish gating."""
    segs = [s for _, segs_net in lock.wires for s in segs_net]
    segs.extend((a[0], a[1], b[0], b[1]) for _, a, b in lock.stubs)
    segs.extend((m.anchor[0], m.anchor[1], m.tip[0], m.tip[1]) for m in lock.markers)
    segs.extend((r.x_span[0], r.y, r.x_span[1], r.y) for r in lock.rails)
    keepouts = [e.keepout for e in lock.elements]
    boxes = [lb.bbox for lb in lock.labels if lb.bbox != (0, 0, 0, 0)]
    hits = 0
    for i, b in enumerate(boxes):
        hits += sum(1 for j in range(i + 1, len(boxes)) if _boxes_overlap(b, boxes[j]))
        hits += sum(1 for k in keepouts if _boxes_overlap(b, k))
        hits += sum(1 for s in segs if _seg_hits_box(s, b))
    return hits


def run_live_synthesis(
    module: Module,
    *,
    llm_transport: Callable[[list[dict[str, Any]]], str],
    vlm_transport: Callable[[list[dict[str, Any]]], str] | None = None,
    max_repairs: int = 3,
    vlm_polish: bool = False,
    prompt_path: Path = DEFAULT_PROMPT_PATH,
    dc_op: Mapping[str, float] | None = None,
) -> dict[str, Any]:
    """Run headless LLM synthesis with bounded repair turns and optional frozen-topology VLM polish."""
    system_prompt = _load_system_prompt(prompt_path)
    history: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    last_raw_spec: dict[str, Any] | None = None
    attempts = 0

    def _sketch_transport(payload: dict[str, Any]) -> Mapping[str, Any] | SketchSpec:
        nonlocal attempts, last_raw_spec
        attempts += 1
        user_msg = (
            json.dumps(
                {
                    "task": "Synthesize a valid SketchSpec JSON for this module.",
                    "priors": payload["priors"],
                },
                ensure_ascii=False,
            )
            if payload["attempt"] == 0
            else json.dumps(
                {
                    "task": "Repair all violations below and return a complete updated SketchSpec JSON.",
                    "attempt": payload["attempt"],
                    "violations": payload["violations"],
                },
                ensure_ascii=False,
            )
        )
        history.append({"role": "user", "content": user_msg})
        reply = llm_transport(list(history))
        history.append({"role": "assistant", "content": reply})
        parsed = extract_json_object(reply, source="sketch-llm")
        last_raw_spec = parsed
        return parsed

    lock, compiled, violations = synthesize_sketch_loop(
        module,
        _sketch_transport,
        max_repairs=max_repairs,
        dc_op=dc_op,
    )
    audit = audit_svg_connectivity(compiled, module)
    vlm_applied = False

    if vlm_polish and not violations and audit.passed:
        vlm_fn = vlm_transport or llm_transport
        img_bytes, img_mime = _rasterize_svg_to_png(compiled.svg)
        ctx = {
            "module_name": module.name,
            "labels": [asdict(lb) for lb in lock.labels],
        }
        parts: list[dict[str, Any]] = [{"type": "text", "text": json.dumps(ctx, ensure_ascii=False)}]
        if img_mime == "image/png":
            parts.append(
                {"type": "image_b64", "mime_type": img_mime, "data": base64.b64encode(img_bytes).decode("ascii")}
            )
        else:
            parts.append({"type": "text", "text": img_bytes.decode("utf-8", errors="replace")[:12000]})
        try:
            vlm_reply = vlm_fn([{"role": "system", "content": _VLM_SYSTEM_PROMPT}, {"role": "user", "content": parts}])
            vlm_obj = extract_json_object(vlm_reply, source="sketch-vlm")
            overrides = vlm_obj.get("label_overrides", {})
            if isinstance(overrides, Mapping) and overrides:
                before_hits = _count_label_collisions(lock)
                cand_lock = apply_label_overrides(lock, overrides)
                cand_compiled: CompiledSchematic = render_sketch_svg(module, cand_lock, dc_op=dc_op)
                cand_audit = audit_svg_connectivity(cand_compiled, module)
                after_hits = _count_label_collisions(cand_lock)
                if cand_audit.passed and after_hits <= before_hits:
                    lock, compiled, audit = cand_lock, cand_compiled, cand_audit
                    vlm_applied = True
        except Exception:
            pass

    return {
        "lock": lock,
        "compiled": compiled,
        "violations": violations,
        "audit": audit,
        "attempts": attempts,
        "raw_spec": last_raw_spec,
        "vlm_polished": vlm_applied,
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Headless live LLM SketchSpec synthesizer.")
    p.add_argument("input", type=Path, help="Input SPICE (.sp/.spice/.cir/.net/.cdl) or CktIR (.ckt.json) file.")
    p.add_argument("-o", "--output", type=Path, default=None, help="Output SVG path (default: <stem>.svg).")
    p.add_argument("--save-lock", type=Path, default=None, help="Save compiled SketchGeometryLock (*.geom.json).")
    p.add_argument("--save-sketch", type=Path, default=None, help="Save raw synthesized SketchSpec (*.sketch.json).")
    p.add_argument("--html", type=Path, default=None, help="Save self-contained offline HTML viewer.")
    p.add_argument("--subckt", default=None, help="Target subcircuit/module name.")
    p.add_argument("--pdk", default="auto", choices=["auto", "sky130", "gf180mcu", "ihp_sg13g2"], help="SPICE PDK.")
    p.add_argument("--provider", default="auto", choices=["auto", "gemini", "openai"], help="LLM provider.")
    p.add_argument("--model", default=None, help="LLM/VLM model name override.")
    p.add_argument("--base-url", default=None, help="OpenAI/Gemini-compatible API base URL override.")
    p.add_argument("--max-repairs", type=int, default=3, help="Maximum bounded repair turns (default: 3).")
    p.add_argument("--vlm-polish", action="store_true", help="Enable optional Phase-3 frozen-topology VLM label polish.")
    p.add_argument("--json", action="store_true", help="Print machine-readable JSON summary.")
    return p


def main(
    argv: list[str] | None = None,
    *,
    llm_transport: Callable[[list[dict[str, Any]]], str] | None = None,
    vlm_transport: Callable[[list[dict[str, Any]]], str] | None = None,
) -> int:
    args = build_parser().parse_args(argv)
    if not args.input.exists():
        print(f"error: input file not found: {args.input}", file=sys.stderr)
        return 2
    _, module, _ = _load_modules(args.input, subckt=args.subckt, pdk=None if args.pdk == "auto" else args.pdk)
    transport = llm_transport or make_multimodal_transport(
        provider=args.provider,
        base_url=args.base_url,
        model=args.model,
    )
    res = run_live_synthesis(
        module,
        llm_transport=transport,
        vlm_transport=vlm_transport,
        max_repairs=args.max_repairs,
        vlm_polish=bool(args.vlm_polish),
    )
    svg_out = args.output if (args.output is not None or args.html is not None) else Path(f"{args.input.stem}.svg")
    if svg_out is not None:
        svg_out.parent.mkdir(parents=True, exist_ok=True)
        svg_out.write_text(res["compiled"].svg, encoding="utf-8")
    if args.save_lock is not None:
        args.save_lock.parent.mkdir(parents=True, exist_ok=True)
        args.save_lock.write_text(json.dumps(res["lock"].to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if args.save_sketch is not None and res["raw_spec"] is not None:
        args.save_sketch.parent.mkdir(parents=True, exist_ok=True)
        args.save_sketch.write_text(json.dumps(res["raw_spec"], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if args.html is not None:
        args.html.parent.mkdir(parents=True, exist_ok=True)
        args.html.write_text(build_static_html(module, res["compiled"], source_label=args.input.name), encoding="utf-8")

    viols: tuple[GuardViolation, ...] = res["violations"]
    summary = {
        "module": module.name,
        "attempts": res["attempts"],
        "violations": len(viols),
        "violation_codes": [v.code for v in viols],
        "svg_audit_passed": bool(res["audit"].passed),
        "vlm_polished": bool(res["vlm_polished"]),
        "svg": str(svg_out) if svg_out else None,
        "lock": str(args.save_lock) if args.save_lock else None,
        "sketch": str(args.save_sketch) if args.save_sketch else None,
        "html": str(args.html) if args.html else None,
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False))
    else:
        print(
            f"{summary['module']} attempts={summary['attempts']} violations={summary['violations']} "
            f"audit={'PASS' if summary['svg_audit_passed'] else 'FAIL'} vlm={summary['vlm_polished']} svg={svg_out or '-'}"
        )
    return 0 if (not viols and res["audit"].passed) else 1


if __name__ == "__main__":
    raise SystemExit(main())
