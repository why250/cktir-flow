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
from cktir.model import Design, Module
from cktir.parser import load_design

from .compiler import FlowSchematicCompiler
from .config import FlowConfig
from .export.static_html import build_static_html
from .layer_a.theme import VALID_THEMES
from .layer_b.plan_export import export_semantic_plan
from .layer_b.semantic_plan import SemanticPlanError

SPICE_SUFFIXES = frozenset({".sp", ".spice", ".cir", ".net", ".cdl"})
_COMPOUND_CKT_SUFFIXES = (".ckt.jsonc", ".ckt.json", ".ckt.yaml", ".ckt.yml")


def _base_stem(path: Path) -> str:
    lower = path.name.lower()
    for suf in _COMPOUND_CKT_SUFFIXES:
        if lower.endswith(suf):
            return path.name[: -len(suf)]
    return path.stem


def _load_plan_json(plan_path: Path) -> dict[str, Any]:
    loaded = json.loads(plan_path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        raise ValueError(f"semantic plan in {plan_path} must be a JSON object")
    return loaded


def _discover_sidecar_plan(
    input_path: Path,
    *,
    explicit_plan: Path | None,
    no_auto_plan: bool,
) -> tuple[dict[str, Any] | None, Path | None]:
    """Resolve semantic plan: explicit --plan > sibling <stem>.plan.json (unless --no-auto-plan) > None."""
    if explicit_plan is not None:
        if not explicit_plan.exists():
            raise FileNotFoundError(f"semantic plan file not found: {explicit_plan}")
        return _load_plan_json(explicit_plan), explicit_plan
    if no_auto_plan:
        return None, None
    cand = input_path.with_name(f"{_base_stem(input_path)}.plan.json")
    if cand.is_file():
        return _load_plan_json(cand), cand
    return None, None


def _find_plan_in_dir(plan_dir: Path | None, module_name: str) -> dict[str, Any] | None:
    if plan_dir is None or not plan_dir.is_dir():
        return None
    exact = plan_dir / f"{module_name}.plan.json"
    if exact.is_file():
        return _load_plan_json(exact)
    target = f"{module_name.lower()}.plan.json"
    matches = [p for p in sorted(plan_dir.iterdir()) if p.is_file() and p.name.lower() == target]
    if len(matches) == 1:
        return _load_plan_json(matches[0])
    return None


def _load_dc_op(path: Path | None) -> dict[str, float] | None:
    if path is None:
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    nodes = raw.get("nodes", raw) if isinstance(raw, dict) else raw
    if not isinstance(nodes, dict):
        raise ValueError(f"Invalid --dc-op JSON format in {path}")
    return {str(k): float(v) for k, v in nodes.items() if isinstance(v, int | float)}


def _import_spice_modules(input_path: Path, pdk: str | None) -> tuple[Design, Module, dict[str, Module]]:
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
        return Design(root=root_module, modules=all_modules), root_module, all_modules


def _load_modules(input_path: Path, *, subckt: str | None, pdk: str | None) -> tuple[Design, Module, dict[str, Module]]:
    if input_path.suffix.lower() in SPICE_SUFFIXES:
        design, root_module, modules = _import_spice_modules(input_path, pdk)
    else:
        design = load_design(input_path)
        root_module, modules = design.root, dict(design.modules)

    if not subckt:
        return design, root_module, modules
    if subckt in modules:
        return Design(root=modules[subckt], modules=modules), modules[subckt], modules
    ci_matches = [name for name in modules if name.lower() == subckt.lower()]
    if len(ci_matches) == 1:
        return Design(root=modules[ci_matches[0]], modules=modules), modules[ci_matches[0]], modules
    available = ", ".join(sorted(modules.keys())) or "(none)"
    raise LookupError(f"Subcircuit/module '{subckt}' not found in {input_path.name}. Available: {available}")


def _resolve_module_name(requested: str, all_modules: dict[str, Module], input_name: str) -> str:
    if requested in all_modules:
        return requested
    ci_matches = [name for name in all_modules if name.lower() == requested.lower()]
    if len(ci_matches) == 1:
        return ci_matches[0]
    available = ", ".join(sorted(all_modules.keys())) or "(none)"
    raise LookupError(f"Module '{requested}' not found in {input_name}. Available: {available}")


def _compile_recursive_submodules(
    root: Module,
    all_modules: dict[str, Module],
    *,
    compiler: FlowSchematicCompiler,
    solver: str,
    plan_dir: Path | None = None,
    strict_semantic_plan: bool = False,
    use_cktir_semantics: bool = False,
    snapshots_out: dict[str, Any] | None = None,
) -> dict[str, Any]:
    compiled_subs: dict[str, Any] = {}
    queue: list[Module] = [root]
    seen: set[str] = {root.name}
    while queue:
        cur = queue.pop(0)
        for inst in cur.instances.values():
            sub_name = inst.module_name
            if sub_name in seen:
                continue
            sub_mod = all_modules.get(sub_name)
            if sub_mod is None:
                continue
            seen.add(sub_name)
            sub_plan = _find_plan_in_dir(plan_dir, sub_name)
            sub_snap, sub_page = compiler.compile_with_snapshot(
                sub_mod,
                solver=solver,
                semantic_plan=sub_plan,
                strict_semantic_plan=strict_semantic_plan,
                use_cktir_semantics=use_cktir_semantics,
            )
            compiled_subs[sub_name] = sub_page
            if snapshots_out is not None:
                snapshots_out[sub_name] = sub_snap
            queue.append(sub_mod)
    return compiled_subs


def _cmd_render_sketch(args: argparse.Namespace, input_path: Path, module: Module, dc_op: dict[str, float] | None) -> int:
    from dataclasses import asdict, replace

    from . import sketch as sk
    geom_path, sketch_path, save_lock = args.geom, args.sketch, args.save_lock
    if (geom_path and sketch_path) or args.plan is not None or (save_lock is not None and sketch_path is None):
        print("error: --geom/--sketch are mutually exclusive with each other and --plan (--save-lock requires --sketch)", file=sys.stderr)
        return 2
    viols: tuple[Any, ...] = ()
    try:
        if geom_path is not None:
            page = sk.render_from_lockfile(module, geom_path, dc_op=dc_op)
        else:
            spec = sk.sketch_spec_from_dict(json.loads(sketch_path.read_text(encoding="utf-8")))
            lock, c_viols = sk.compile_sketch(module, spec)
            viols = c_viols + sk.audit_sketch_lock(module, lock)
            if args.strict and viols:
                print(json.dumps({"module": module.name, "violations": [asdict(v) for v in viols]}, ensure_ascii=False) if args.json else f"error: sketch guard failed ({len(viols)} violations)", file=sys.stdout if args.json else sys.stderr)
                return 2
            lock = replace(lock, labels=sk.solve_cohort_labels(lock, port_nets=frozenset(module.ports)))
            if save_lock is not None:
                save_lock.parent.mkdir(parents=True, exist_ok=True)
                save_lock.write_text(json.dumps(lock.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            page = sk.render_sketch_svg(module, lock, dc_op=dc_op)
    except Exception as exc:
        print(json.dumps({"module": module.name, "error": str(exc)}, ensure_ascii=False) if args.json else f"error: {exc}", file=sys.stdout if args.json else sys.stderr)
        return 2
    svg_out = args.output if (args.output is not None or args.html is not None) else Path(f"{input_path.stem}.svg")
    if svg_out is not None:
        svg_out.parent.mkdir(parents=True, exist_ok=True)
        svg_out.write_text(page.svg, encoding="utf-8")
    if args.html is not None:
        args.html.parent.mkdir(parents=True, exist_ok=True)
        args.html.write_text(build_static_html(module, page, source_label=input_path.name, theme=args.theme), encoding="utf-8")
    summary = {"module": module.name, "mode": "geom" if geom_path else "sketch", "violations": len(viols), "svg": str(svg_out) if svg_out else None, "html": str(args.html) if args.html else None, "lock": str(save_lock or geom_path) if (save_lock or geom_path) else None}
    print(json.dumps(summary, ensure_ascii=False) if args.json else f"{module.name} mode={summary['mode']} violations={len(viols)} svg={svg_out or '-'}")
    return 0


def _cmd_render(args: argparse.Namespace) -> int:
    input_path: Path = args.input
    if not input_path.exists():
        print(f"error: input file not found: {input_path}", file=sys.stderr)
        return 2

    try:
        design, module, all_modules = _load_modules(input_path, subckt=args.subckt, pdk=args.pdk)
        dc_op = _load_dc_op(args.dc_op)
        semantic_plan_raw, used_plan_path = _discover_sidecar_plan(
            input_path,
            explicit_plan=args.plan,
            no_auto_plan=bool(getattr(args, "no_auto_plan", False)),
        )
        plan_dir: Path | None = getattr(args, "plan_dir", None)
        if plan_dir is not None and not plan_dir.is_dir():
            print(f"error: semantic plan directory not found: {plan_dir}", file=sys.stderr)
            return 2
        eda_module_name: str | None = (
            _resolve_module_name(args.module, all_modules, input_path.name) if args.module else None
        )
    except (LookupError, FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"error: failed to load {input_path}: {exc}", file=sys.stderr)
        return 2

    if any(getattr(args, f, None) is not None for f in ("geom", "sketch", "save_lock")):
        return _cmd_render_sketch(args, input_path, module, dc_op)
    cfg = FlowConfig(
        theme=args.theme,
        minimal_frame=bool(args.no_header),
        label_style=args.label_style,
        candidate_search_k=int(getattr(args, "candidates", 1)),
    )
    compiler = FlowSchematicCompiler(config=cfg)
    use_sem = bool(getattr(args, "use_cktir_semantics", False))
    try:
        snapshot, page = compiler.compile_with_snapshot(
            module,
            solver=args.solver,
            dc_op=dc_op,
            instance_prefix=args.instance or "",
            semantic_plan=semantic_plan_raw,
            strict_semantic_plan=bool(args.strict_plan),
            use_cktir_semantics=use_sem,
        )
        compiled_snapshots: dict[str, Any] = {module.name: snapshot}
        submodules = (
            _compile_recursive_submodules(
                module,
                all_modules,
                compiler=compiler,
                solver=args.solver,
                plan_dir=plan_dir,
                strict_semantic_plan=bool(args.strict_plan),
                use_cktir_semantics=use_sem,
                snapshots_out=compiled_snapshots,
            )
            if args.html is not None and args.recursive
            else None
        )
    except SemanticPlanError as exc:
        if args.json:
            print(json.dumps(exc.to_dict(), ensure_ascii=False))
        else:
            print(f"error: semantic plan failed ({exc.reason}): {exc}", file=sys.stderr)
        return 2

    svg_out: Path | None = args.output
    html_out: Path | None = args.html
    rnl_out: Path | None = args.rnl
    eda_out: Path | None = args.eda_source
    eda_dir: Path | None = args.eda_source_dir
    export_plan_out: Path | None = getattr(args, "export_plan", None)
    if (
        svg_out is None
        and html_out is None
        and rnl_out is None
        and eda_out is None
        and eda_dir is None
        and export_plan_out is None
    ):
        svg_out = Path(f"{input_path.stem}.svg")

    if svg_out is not None:
        svg_out.parent.mkdir(parents=True, exist_ok=True)
        svg_out.write_text(page.svg, encoding="utf-8")

    if html_out is not None:
        html_out.parent.mkdir(parents=True, exist_ok=True)
        html_doc = build_static_html(
            module, page, source_label=input_path.name, submodules=submodules, theme=args.theme
        )
        html_out.write_text(html_doc, encoding="utf-8")

    def _ensure_compiled(mod_name: str) -> None:
        if mod_name in compiled_snapshots:
            return
        target_mod = all_modules.get(mod_name) or design.modules[mod_name]
        sub_plan = _find_plan_in_dir(plan_dir, mod_name)
        sub_snap, _sub_page = compiler.compile_with_snapshot(
            target_mod,
            solver=args.solver,
            semantic_plan=sub_plan,
            strict_semantic_plan=bool(args.strict_plan),
            use_cktir_semantics=use_sem,
        )
        compiled_snapshots[mod_name] = sub_snap

    try:
        if rnl_out is not None:
            from .export import export_snapshot_rnl

            for mod_name in sorted(design.modules.keys()):
                _ensure_compiled(mod_name)
            rnl_out.parent.mkdir(parents=True, exist_ok=True)
            rnl_out.write_text(
                export_snapshot_rnl(
                    design,
                    solver=args.solver,
                    config=cfg,
                    compiled_snapshots=compiled_snapshots,
                ),
                encoding="utf-8",
            )

        if eda_out is not None:
            from .export import export_eda_source_v3

            target_eda_name = eda_module_name or design.root.name
            _ensure_compiled(target_eda_name)
            eda_out.parent.mkdir(parents=True, exist_ok=True)
            eda_payload = export_eda_source_v3(
                design,
                module_name=eda_module_name,
                solver=args.solver,
                config=cfg,
                compiled_snapshots=compiled_snapshots,
            )
            eda_out.write_text(json.dumps(eda_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        eda_dir_files: list[str] = []
        if eda_dir is not None:
            from .export import export_eda_source_v3

            eda_dir.mkdir(parents=True, exist_ok=True)
            for mod_name in sorted(all_modules.keys()):
                _ensure_compiled(mod_name)
                cell_payload = export_eda_source_v3(
                    design,
                    module_name=mod_name,
                    solver=args.solver,
                    config=cfg,
                    compiled_snapshots=compiled_snapshots,
                )
                safe_name = mod_name.replace("/", "_").replace("\\", "_")
                out_file = eda_dir / f"{safe_name}.eda.json"
                out_file.write_text(json.dumps(cell_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                eda_dir_files.append(str(out_file))
    except SemanticPlanError as exc:
        if args.json:
            print(json.dumps(exc.to_dict(), ensure_ascii=False))
        else:
            print(f"error: semantic plan failed ({exc.reason}): {exc}", file=sys.stderr)
        return 2

    if export_plan_out is not None:
        export_plan_out.parent.mkdir(parents=True, exist_ok=True)
        plan_payload = export_semantic_plan(module, snapshot, grid_unit=cfg.grid_unit)
        export_plan_out.write_text(json.dumps(plan_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    summary = {
        "module": module.name,
        "score": round(float(page.metrics.layout_score), 2),
        "hard_gates_passed": bool(page.metrics.hard_gates_passed),
        "solver": str(page.solver_used),
        "plan": str(used_plan_path) if used_plan_path is not None else None,
        "exported_plan": str(export_plan_out) if export_plan_out is not None else None,
        "svg": str(svg_out) if svg_out is not None else None,
        "html": str(html_out) if html_out is not None else None,
        "rnl": str(rnl_out) if rnl_out is not None else None,
        "eda_source": str(eda_out) if eda_out is not None else None,
        "eda_source_dir": str(eda_dir) if eda_dir is not None else None,
        "eda_source_files": eda_dir_files if eda_dir is not None else None,
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False))
    else:
        gate_str = "PASS" if summary["hard_gates_passed"] else "FAIL"
        outputs = [
            f"svg={svg_out}" if svg_out else "",
            f"html={html_out}" if html_out else "",
            f"eda_dir={eda_dir}({len(eda_dir_files)})" if eda_dir else "",
        ]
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
    p_render.add_argument("--module", default=None, help="Target module/cell name for single-cell --eda-source export.")
    p_render.add_argument("--pdk", default=None, choices=["auto", "sky130", "gf180mcu", "ihp_sg13g2"], help="PDK profile for SPICE import.")
    p_render.add_argument("--solver", default="flow", choices=["flow", "milp", "fast"], help="Placement/alignment solver mode.")
    p_render.add_argument("--theme", default="classic", choices=list(VALID_THEMES), help="SVG visual theme skin (classic, paper, dark, xschem).")
    p_render.add_argument("--no-header", action="store_true", help="Omit schematic title banner and outer frame border (publication/slide mode).")
    p_render.add_argument("--label-style", default="compact", choices=["compact", "verbose"], help="Device label density style (compact textbook or verbose full PDK text).")
    p_render.add_argument("--candidates", type=int, default=1, choices=[1, 2, 3, 4], help="Number of deterministic layout candidates to evaluate (1=fast single-pass, 2..4=golden-calibrated selection).")
    p_render.add_argument("--recursive", action="store_true", help="Recursively compile referenced subcircuits once per unique module for offline HTML drill-down.")
    p_render.add_argument("--rnl", type=Path, default=None, help="Output RNL 0.4 SPICE+RNL (.rnl.sp) file.")
    p_render.add_argument("--eda-source", type=Path, default=None, help="Output analog-canvas-eda-source-v3 JSON handoff file.")
    p_render.add_argument("--eda-source-dir", type=Path, default=None, help="Batch-export every module in design.modules as <DIR>/<cellName>.eda.json (maxItems: 1 each).")
    p_render.add_argument("--plan", type=Path, default=None, help="Optional semantic-layout-plan-v1..v3 JSON file for hybrid LLM/guided placement.")
    p_render.add_argument("--geom", type=Path, default=None, help="Deterministic *.geom.json sketch lockfile to render directly (mutually exclusive with --plan).")
    p_render.add_argument("--sketch", type=Path, default=None, help="Relational *.sketch.json spec to compile and render via sketch kernel (mutually exclusive with --plan).")
    p_render.add_argument("--save-lock", type=Path, default=None, help="Write compiled SketchGeometryLock JSON when using --sketch.")
    p_render.add_argument("--no-auto-plan", action="store_true", help="Disable automatic sibling <stem>.plan.json sidecar discovery.")
    p_render.add_argument("--use-cktir-semantics", action="store_true", help="Seed a partial semantic-layout-plan-v3 from module.semantics when no explicit --plan is given.")
    p_render.add_argument("--plan-dir", type=Path, default=None, help="Optional directory of <module_name>.plan.json sidecars for --recursive --html builds.")
    p_render.add_argument("--strict-plan", action="store_true", help="Fail with exit code 2 instead of falling back to default P4 if plan validation or hard gates fail.")
    p_render.add_argument("--export-plan", type=Path, default=None, help="Export the compiled schematic baseline as a round-trippable semantic-layout-plan-v3 JSON file.")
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
