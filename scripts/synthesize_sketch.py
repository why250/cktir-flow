#!/usr/bin/env python3
"""Headless live LLM schematic synthesizer & optional Phase-3 VLM label polisher (delegates to sketch.live_synth)."""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from cktir.model import Module

from cktir_flow.cli import _load_modules, build_static_html
from cktir_flow.sketch import GuardViolation
from cktir_flow.sketch.live_synth import (
    load_sketch_prompt_contract,
    make_llm_transport,
    rasterize_svg,
    run_headless_llm_synthesis,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PROMPT_PATH = REPO_ROOT / "docs" / "sketch-synthesis-prompt.md"


def _load_system_prompt(path: Path = DEFAULT_PROMPT_PATH) -> str:
    return load_sketch_prompt_contract(path)


def _rasterize_svg_to_png(svg_text: str) -> tuple[bytes, str]:
    with tempfile.TemporaryDirectory(prefix="sketch_vlm_") as tmp:
        png_p = Path(tmp) / "out.png"
        ok, _ = rasterize_svg(svg_text, png_p, fmt="png", scale=2.0)
        if ok and png_p.is_file():
            return png_p.read_bytes(), "image/png"
    return svg_text.encode("utf-8"), "image/svg+xml"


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
    """Run headless LLM synthesis via packaged cktir_flow.sketch.live_synth."""
    return run_headless_llm_synthesis(
        module,
        llm_transport=llm_transport,
        vlm_transport=vlm_transport,
        max_repairs=max_repairs,
        vlm_polish=vlm_polish,
        prompt_path=prompt_path,
        dc_op=dc_op,
    )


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
    transport = llm_transport or make_llm_transport(provider=args.provider, base_url=args.base_url, model=args.model)
    res = run_live_synthesis(
        module, llm_transport=transport, vlm_transport=vlm_transport,
        max_repairs=args.max_repairs, vlm_polish=bool(args.vlm_polish),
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
