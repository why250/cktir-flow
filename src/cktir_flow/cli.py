"""Standalone cktir-flow CLI for direct SPICE / CktIR -> SVG & offline HTML rendering."""
from __future__ import annotations

import argparse
import inspect
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

from cktir.import_spice import import_spice_file
from cktir.model import Module
from cktir.parser import load_design
from cktir.schematic import compile_schematic

from .export.static_html import build_static_html

SPICE_SUFFIXES = frozenset({".sp", ".spice", ".cir", ".net", ".cdl"})


def _load_dc_op(path: Path | None) -> dict[str, float] | None:
    if path is None:
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    nodes = raw.get("nodes", raw) if isinstance(raw, dict) else raw
    if not isinstance(nodes, dict):
        raise ValueError(f"Invalid --dc-op JSON format in {path}")
    return {str(k): float(v) for k, v in nodes.items() if isinstance(v, int | float)}


def _import_spice_modules(input_path: Path, pdk: str | None) -> tuple[Module, dict[str, Module]]:
    sig = inspect.signature(import_spice_file)
    kwargs: dict[str, Any] = {}
    if pdk:
        if "pdk_profile" in sig.parameters:
            kwargs["pdk_profile"] = pdk
        elif "pdk" in sig.parameters:
            kwargs["pdk"] = pdk

    with tempfile.TemporaryDirectory(prefix="cktir_flow_spice_") as tmp:
        out_dir = Path(tmp)
        written = import_spice_file(input_path, out_dir, **kwargs)
        if not written:
            raise ValueError(f"No modules imported from SPICE file: {input_path}")
        all_modules: dict[str, Module] = {}
        root_module: Module | None = None
        for ckt_file in written:
            design = load_design(ckt_file)
            all_modules.update(design.modules)
            root_module = design.root
        assert root_module is not None
        return root_module, all_modules


def _load_module(input_path: Path, *, subckt: str | None, pdk: str | None) -> Module:
    if input_path.suffix.lower() in SPICE_SUFFIXES:
        root_module, modules = _import_spice_modules(input_path, pdk)
    else:
        design = load_design(input_path)
        root_module, modules = design.root, dict(design.modules)

    if not subckt:
        return root_module
    if subckt in modules:
        return modules[subckt]
    ci_matches = [name for name in modules if name.lower() == subckt.lower()]
    if len(ci_matches) == 1:
        return modules[ci_matches[0]]
    available = ", ".join(sorted(modules.keys())) or "(none)"
    raise LookupError(f"Subcircuit/module '{subckt}' not found in {input_path.name}. Available: {available}")


def _cmd_render(args: argparse.Namespace) -> int:
    input_path: Path = args.input
    if not input_path.exists():
        print(f"error: input file not found: {input_path}", file=sys.stderr)
        return 2

    try:
        module = _load_module(input_path, subckt=args.subckt, pdk=args.pdk)
        dc_op = _load_dc_op(args.dc_op)
    except LookupError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"error: failed to load {input_path}: {exc}", file=sys.stderr)
        return 2

    page = compile_schematic(
        module,
        compiler="flow",
        solver=args.solver,
        dc_op=dc_op,
        instance_prefix=args.instance or "",
    )

    svg_out: Path | None = args.output
    html_out: Path | None = args.html
    if svg_out is None and html_out is None:
        svg_out = Path(f"{input_path.stem}.svg")

    if svg_out is not None:
        svg_out.parent.mkdir(parents=True, exist_ok=True)
        svg_out.write_text(page.svg, encoding="utf-8")

    if html_out is not None:
        html_out.parent.mkdir(parents=True, exist_ok=True)
        html_doc = build_static_html(module, page, source_label=input_path.name)
        html_out.write_text(html_doc, encoding="utf-8")

    summary = {
        "module": module.name,
        "score": round(float(page.metrics.layout_score), 2),
        "hard_gates_passed": bool(page.metrics.hard_gates_passed),
        "solver": str(page.solver_used),
        "svg": str(svg_out) if svg_out is not None else None,
        "html": str(html_out) if html_out is not None else None,
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False))
    else:
        gate_str = "PASS" if summary["hard_gates_passed"] else "FAIL"
        outputs = [f"svg={svg_out}" if svg_out else "", f"html={html_out}" if html_out else ""]
        out_desc = " ".join(x for x in outputs if x)
        print(f"{summary['module']} score={summary['score']:.1f} gates={gate_str} solver={summary['solver']} {out_desc}")

    if args.strict and not summary["hard_gates_passed"]:
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="cktir-flow", description="Standalone SPICE/CktIR deterministic schematic compiler.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_render = sub.add_parser("render", help="Compile a SPICE (.sp/.spice/.cir/.net/.cdl) or CktIR file to SVG and/or offline HTML.")
    p_render.add_argument("input", type=Path, help="Input .ckt.json/.ckt.jsonc/.ckt.yaml or SPICE netlist file.")
    p_render.add_argument("-o", "--output", type=Path, default=None, help="Output SVG path (defaults to <stem>.svg if --html is omitted).")
    p_render.add_argument("--html", type=Path, default=None, help="Output self-contained offline HTML viewer path.")
    p_render.add_argument("--subckt", default=None, help="Target subcircuit/module name (defaults to top/root module).")
    p_render.add_argument("--pdk", default=None, choices=["auto", "sky130", "gf180mcu", "ihp_sg13g2"], help="PDK profile for SPICE import.")
    p_render.add_argument("--solver", default="flow", choices=["flow", "milp", "fast"], help="Placement/alignment solver mode.")
    p_render.add_argument("--dc-op", type=Path, default=None, help="Optional .dc_op.json operating-point sidecar file.")
    p_render.add_argument("--instance", default="", help="Optional hierarchical instance prefix for DC-OP overlay filtering.")
    p_render.add_argument("--strict", action="store_true", help="Exit with code 1 if any schematic hard gate fails.")
    p_render.add_argument("--json", action="store_true", help="Emit machine-readable single-line JSON summary.")
    p_render.set_defaults(func=_cmd_render)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
