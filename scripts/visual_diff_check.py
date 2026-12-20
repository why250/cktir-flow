#!/usr/bin/env python3
"""Whole-schematic Before/After visual diff & routing aesthetics check for Layer B/C PRs."""
from __future__ import annotations

import argparse
from pathlib import Path

from cktir.motifs import classify_rails

from cktir_flow import FlowSchematicCompiler
from cktir_flow.layer_d import (
    audit_micro_geometry,
    audit_routing_aesthetics,
    extract_svg_wire_segments,
    render_visual_diff_png,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Compile a circuit and audit micro-geometry + routing aesthetics.")
    parser.add_argument("netlist", type=Path, help="Path to .ckt.json or .sp netlist")
    parser.add_argument("--plan", type=Path, default=None, help="Optional semantic-layout-plan JSON")
    parser.add_argument("--before-svg", type=Path, default=None, help="Optional baseline SVG for side-by-side PNG diff")
    parser.add_argument("--out-svg", type=Path, default=None, help="Optional path to write compiled SVG")
    parser.add_argument("--out-diff-png", type=Path, default=None, help="Optional path to write side-by-side PNG diff")
    args = parser.parse_args()

    import json
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from golden_diff_critic import _load_root_module

    mod = _load_root_module(args.netlist)
    if mod is None:
        raise SystemExit(f"Failed to load root module from {args.netlist}")
    plan = json.loads(args.plan.read_text(encoding="utf-8")) if args.plan else None

    snap, res = FlowSchematicCompiler().compile_with_snapshot(mod, semantic_plan=plan)
    if args.out_svg:
        args.out_svg.parent.mkdir(parents=True, exist_ok=True)
        args.out_svg.write_text(res.svg, encoding="utf-8")

    power_rails, ground_rails = classify_rails(mod)
    segs = extract_svg_wire_segments(res.svg)
    port_anchors = {k[1]: v for k, v in res.pin_coords.items() if k[0] == "__port__"}
    micro = audit_micro_geometry(mod, dict(snap.placed_devs), segs, port_anchors, power_rails, ground_rails)
    aes = audit_routing_aesthetics(res.svg)

    print(
        f"module={mod.name} score={res.metrics.layout_score:.1f} bends={res.metrics.wire_bends} "
        f"hard_gates={res.metrics.hard_gates_passed} stubs={len(snap.stubbed_nets)} "
        f"micro_defects={micro.total_defects} short_jogs={len(aes.short_jog_stubs)} "
        f"parallel_doubles={len(aes.parallel_double_lines)}"
    )

    if args.before_svg and args.out_diff_png:
        args.out_diff_png.parent.mkdir(parents=True, exist_ok=True)
        ok = render_visual_diff_png(
            args.before_svg.read_text(encoding="utf-8"),
            res.svg,
            args.out_diff_png,
            title=f"{mod.name} (BEFORE -> AFTER)",
            flow_score=float(res.metrics.layout_score),
        )
        if ok:
            print(f"wrote diff png: {args.out_diff_png}")
        else:
            print("skipped diff png (optional cairosvg/Pillow not installed)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
