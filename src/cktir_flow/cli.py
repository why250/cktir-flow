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

SPICE_SUFFIXES = frozenset({".sp", ".spice", ".cir", ".net", ".cdl"})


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
            sub_snap, sub_page = compiler.compile_with_geometry(
                sub_mod,
                solver=solver,
                use_cktir_semantics=use_cktir_semantics,
            )
            compiled_subs[sub_name] = sub_page
            if snapshots_out is not None:
                snapshots_out[sub_name] = sub_snap
            queue.append(sub_mod)
    return compiled_subs


def _emit_raster_outputs(svg_text: str, args: argparse.Namespace) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if getattr(args, "png", None) is None and getattr(args, "pdf", None) is None:
        return out
    from .sketch.live_synth import rasterize_svg

    for key, fmt in (("png", "png"), ("pdf", "pdf")):
        path = getattr(args, key, None)
        if path is not None:
            ok, backend = rasterize_svg(svg_text, path, fmt=fmt)  # type: ignore[arg-type]
            out[key] = str(path) if ok else None
            out["raster_backend"] = backend
    return out


def _cmd_render_sketch(args: argparse.Namespace, input_path: Path, module: Module, dc_op: dict[str, float] | None) -> int:
    from dataclasses import asdict, replace

    from . import sketch as sk

    geom_path, sketch_path, save_lock = args.geom, args.sketch, args.save_lock
    use_llm = bool(getattr(args, "llm", False))
    if use_llm and geom_path is not None:
        print("error: --llm and --geom are mutually exclusive", file=sys.stderr)
        return 2
    if not use_llm and ((geom_path and sketch_path) or (save_lock is not None and sketch_path is None)):
        print("error: --geom and --sketch are mutually exclusive (--save-lock requires --sketch)", file=sys.stderr)
        return 2
    viols: tuple[Any, ...] = ()
    extra: dict[str, Any] = {}
    folded_subs: dict[str, Module] = {}
    try:
        if use_llm:
            from .sketch.live_synth import make_llm_transport

            transport = make_llm_transport(provider=args.provider, base_url=args.base_url, model=args.model)
            show_vals = args.label_style == "verbose"
            res = sk.run_headless_llm_synthesis(
                module, llm_transport=transport, max_repairs=int(args.max_repairs), vlm_polish=bool(args.vlm_polish),
                max_vlm_rounds=int(getattr(args, "max_vlm_rounds", 2)), auto_fold=bool(getattr(args, "auto_fold", False)),
                dc_op=dc_op, theme=args.theme, show_values=show_vals,
            )
            lock, page, viols, audit = res["lock"], res["compiled"], res["violations"], res["audit"]
            module, folded_subs = res.get("module", module), res.get("sub_modules") or {}
            vt = res.get("vlm_telemetry") or {}
            extra = {
                "attempts": res["attempts"], "vlm_polished": bool(res["vlm_polished"]),
                "vlm_rounds": int(vt.get("rounds", 0)), "vlm_accepted_patches": int(vt.get("accepted_patches", 0)),
                "vlm_errors": list(vt.get("errors", ())), "virtual_cells_folded": dict(res.get("virtual_cells_folded") or {}),
                "svg_audit_passed": bool(audit.passed), "aesthetic_warnings": len(res.get("aesthetic_warnings", ())),
            }
            if args.strict and (viols or not audit.passed):
                print(
                    json.dumps({"module": module.name, "violations": [asdict(v) for v in viols], **extra}, ensure_ascii=False)
                    if args.json
                    else f"error: sketch LLM synthesis failed ({len(viols)} violations, audit={audit.passed})",
                    file=sys.stdout if args.json else sys.stderr,
                )
                return 2
            if save_lock is not None:
                save_lock.parent.mkdir(parents=True, exist_ok=True)
                save_lock.write_text(json.dumps(lock.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            if sketch_path is not None and res["raw_spec"] is not None:
                sketch_path.parent.mkdir(parents=True, exist_ok=True)
                sketch_path.write_text(json.dumps(res["raw_spec"], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        elif geom_path is not None:
            page = sk.render_from_lockfile(module, geom_path, dc_op=dc_op, show_values=(args.label_style == "verbose"), theme=args.theme)
        else:
            spec = sk.sketch_spec_from_dict(json.loads(sketch_path.read_text(encoding="utf-8")))
            lock, c_viols = sk.compile_sketch(module, spec)
            viols = c_viols + sk.audit_sketch_lock(module, lock, check_port_terminals=bool(args.strict))
            if args.strict and viols:
                print(
                    json.dumps({"module": module.name, "violations": [asdict(v) for v in viols]}, ensure_ascii=False)
                    if args.json
                    else f"error: sketch guard failed ({len(viols)} violations)",
                    file=sys.stdout if args.json else sys.stderr,
                )
                return 2
            from .sketch.render_svg import _passive_value_text

            pvals = {e.ref: v for e in lock.elements if (d := module.devices.get(e.ref)) and (v := _passive_value_text(d))}
            lock = replace(lock, labels=sk.solve_cohort_labels(lock, device_values=pvals, port_nets=frozenset(module.ports)))
            if save_lock is not None:
                save_lock.parent.mkdir(parents=True, exist_ok=True)
                save_lock.write_text(json.dumps(lock.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            extra["aesthetic_warnings"] = len(sk.audit_sketch_aesthetics(module, lock))
            page = sk.render_sketch_svg(module, lock, dc_op=dc_op, show_values=(args.label_style == "verbose"), theme=args.theme)
    except Exception as exc:
        print(
            json.dumps({"module": module.name, "error": str(exc)}, ensure_ascii=False)
            if args.json
            else f"error: {exc}",
            file=sys.stdout if args.json else sys.stderr,
        )
        return 2
    has_alt = any(getattr(args, f, None) is not None for f in ("output", "html", "png", "pdf"))
    svg_out = args.output if has_alt else Path(f"{input_path.stem}.svg")
    if svg_out is not None:
        svg_out.parent.mkdir(parents=True, exist_ok=True)
        svg_out.write_text(page.svg, encoding="utf-8")
    if args.html is not None:
        sub_pages = None
        if folded_subs:
            sub_comp = FlowSchematicCompiler(config=FlowConfig(theme=args.theme))
            sub_pages = {sn: sub_comp.compile(sm) for sn, sm in sorted(folded_subs.items())}
        args.html.parent.mkdir(parents=True, exist_ok=True)
        args.html.write_text(build_static_html(module, page, source_label=input_path.name, submodules=sub_pages, theme=args.theme), encoding="utf-8")
    raster = _emit_raster_outputs(page.svg, args)
    summary = {"module": module.name, "mode": "llm" if use_llm else ("geom" if geom_path else "sketch"), "theme": args.theme, "violations": len(viols), "svg": str(svg_out) if svg_out else None, "html": str(args.html) if args.html else None, "lock": str(save_lock or geom_path) if (save_lock or geom_path) else None, **raster, **extra}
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
        eda_module_name: str | None = (
            _resolve_module_name(args.module, all_modules, input_path.name) if args.module else None
        )
    except (LookupError, FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"error: failed to load {input_path}: {exc}", file=sys.stderr)
        return 2

    if any(getattr(args, f, None) is not None for f in ("geom", "sketch", "save_lock")) or getattr(args, "llm", False):
        return _cmd_render_sketch(args, input_path, module, dc_op)
    engine = getattr(args, "engine", "auto")
    use_sem = bool(getattr(args, "use_cktir_semantics", False))
    needs_multi = bool(args.recursive) or any(getattr(args, f, None) is not None for f in ("rnl", "eda_source", "eda_source_dir"))
    if not needs_multi and (engine == "sketch" or (engine == "auto" and not use_sem)):
        from .sketch import discover_sketch_sidecar

        sidecar = discover_sketch_sidecar(input_path)
        if sidecar is not None:
            setattr(args, sidecar[0], sidecar[1])
            return _cmd_render_sketch(args, input_path, module, dc_op)
    cfg = FlowConfig(
        theme=args.theme,
        minimal_frame=bool(args.no_header),
        label_style=args.label_style,
        engine=engine,
        sketch_dir=input_path.parent,
        candidate_search_k=int(getattr(args, "candidates", 1)),
    )
    compiler = FlowSchematicCompiler(config=cfg)
    snapshot, page = compiler.compile_with_geometry(
        module,
        solver=args.solver,
        dc_op=dc_op,
        instance_prefix=args.instance or "",
        use_cktir_semantics=use_sem,
    )
    compiled_snapshots: dict[str, Any] = {module.name: snapshot}
    submodules = (
        _compile_recursive_submodules(
            module,
            all_modules,
            compiler=compiler,
            solver=args.solver,
            use_cktir_semantics=use_sem,
            snapshots_out=compiled_snapshots,
        )
        if args.html is not None and args.recursive
        else None
    )

    svg_out: Path | None = args.output
    html_out: Path | None = args.html
    rnl_out: Path | None = args.rnl
    eda_out: Path | None = args.eda_source
    eda_dir: Path | None = args.eda_source_dir
    if svg_out is None and html_out is None and rnl_out is None and eda_out is None and eda_dir is None and args.png is None and args.pdf is None:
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
    raster = _emit_raster_outputs(page.svg, args)

    def _ensure_compiled(mod_name: str) -> None:
        if mod_name in compiled_snapshots:
            return
        target_mod = all_modules.get(mod_name) or design.modules[mod_name]
        sub_snap, _sub_page = compiler.compile_with_geometry(
            target_mod,
            solver=args.solver,
            use_cktir_semantics=use_sem,
        )
        compiled_snapshots[mod_name] = sub_snap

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

    summary = {
        "module": module.name,
        "score": round(float(page.metrics.layout_score), 2),
        "hard_gates_passed": bool(page.metrics.hard_gates_passed),
        "solver": str(page.solver_used),
        "svg": str(svg_out) if svg_out is not None else None,
        "html": str(html_out) if html_out is not None else None,
        "rnl": str(rnl_out) if rnl_out is not None else None,
        "eda_source": str(eda_out) if eda_out is not None else None,
        "eda_source_dir": str(eda_dir) if eda_dir is not None else None,
        "eda_source_files": eda_dir_files if eda_dir is not None else None,
        **raster,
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


def _cmd_audit(args: argparse.Namespace) -> int:
    import time
    from dataclasses import replace

    from cktir.schematic import audit_svg_connectivity

    from . import sketch as sk
    from .sketch.labels import count_label_collisions
    from .sketch.render_svg import _passive_value_text

    if not args.input.exists() or (args.geom and args.sketch):
        print("error: input missing or --geom/--sketch mutually exclusive", file=sys.stderr)
        return 2
    try:
        _, module, _ = _load_modules(args.input, subckt=args.subckt, pdk=args.pdk)
        kind, src_p = ("geom", args.geom) if args.geom else (("sketch", args.sketch) if args.sketch else (sk.discover_sketch_sidecar(args.input) or ("", None)))
        if src_p is None:
            raise FileNotFoundError(f"No sibling .geom.json or .sketch.json sidecar found for {args.input}")
        raw = json.loads(src_p.read_text(encoding="utf-8"))
        lock, c_viols = (sk.SketchGeometryLock.from_dict(raw), ()) if kind == "geom" else sk.compile_sketch(module, sk.sketch_spec_from_dict(raw))
        if kind != "geom":
            pvals = {e.ref: v for e in lock.elements if (d := module.devices.get(e.ref)) and (v := _passive_value_text(d))}
            lock = replace(lock, labels=sk.solve_cohort_labels(lock, device_values=pvals, port_nets=frozenset(module.ports)))
        viols, warns = c_viols + sk.audit_sketch_lock(module, lock, check_port_terminals=True, check_signal_continuity=bool(getattr(args, 'strict_continuity', False))), sk.audit_sketch_aesthetics(module, lock)
        t0 = time.perf_counter()
        page = sk.render_sketch_svg(module, lock)
        reload_ms, rep = round((time.perf_counter() - t0) * 1000.0, 2), audit_svg_connectivity(page, module)
        ll_ov, lw_hit = count_label_collisions(lock, lock.labels, port_nets=frozenset(module.ports))
        passed = not viols and bool(rep.passed) and (not args.fail_on_warnings or not warns)
        payload = {"module": module.name, "mode": kind, "source": str(src_p), "passed": passed, "violations": len(viols), "aesthetic_warnings": len(warns), "svg_audit_passed": bool(rep.passed), "label_collisions": [ll_ov, lw_hit], "area_utilization": round(sk.compute_sketch_area_utilization(lock), 3), "reload_ms": reload_ms}
    except Exception as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False) if args.json else f"error: {exc}", file=sys.stdout if args.json else sys.stderr)
        return 2
    print(json.dumps(payload, ensure_ascii=False) if args.json else f"{module.name} audit={'PASS' if passed else 'FAIL'} mode={kind} viols={len(viols)} warns={len(warns)} svg={rep.passed} reload={reload_ms}ms")
    return 0 if passed else 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="cktir-flow", description="Standalone SPICE/CktIR deterministic schematic compiler.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_render = sub.add_parser("render", help="Compile a SPICE (.sp/.spice/.cir/.net/.cdl) or CktIR file to SVG and/or offline HTML.")
    p_render.add_argument("input", type=Path, help="Input .ckt.json/.ckt.jsonc/.ckt.yaml or SPICE netlist file.")
    p_render.add_argument("-o", "--output", type=Path, default=None, help="Output SVG path (defaults to <stem>.svg if --html is omitted).")
    p_render.add_argument("--html", type=Path, default=None, help="Output self-contained offline HTML viewer path.")
    p_render.add_argument("--png", type=Path, default=None, help="Optional rasterized PNG output path.")
    p_render.add_argument("--pdf", type=Path, default=None, help="Optional vector PDF output path.")
    p_render.add_argument("--subckt", default=None, help="Target subcircuit/module name (defaults to top/root module).")
    p_render.add_argument("--module", default=None, help="Target module/cell name for single-cell --eda-source export.")
    p_render.add_argument("--pdk", default=None, choices=["auto", "sky130", "gf180mcu", "ihp_sg13g2"], help="PDK profile for SPICE import.")
    p_render.add_argument("--solver", default="flow", choices=["flow", "sketch", "default", "grid"], help="Deterministic schematic solver alias.")
    p_render.add_argument("--engine", default="auto", choices=["auto", "sketch"], help="Layout engine dispatch: auto (sidecar-first) or sketch.")
    p_render.add_argument("--theme", default="classic", choices=list(VALID_THEMES), help="SVG visual theme skin (classic, paper, dark, xschem).")
    p_render.add_argument("--no-header", action="store_true", help="Omit schematic title banner and outer frame border (publication/slide mode).")
    p_render.add_argument("--label-style", default="compact", choices=["compact", "verbose"], help="Device label density style (compact textbook or verbose full PDK text).")
    p_render.add_argument("--candidates", type=int, default=1, choices=[1, 2, 3, 4], help="Number of deterministic layout candidates to evaluate (1=fast single-pass, 2..4=golden-calibrated selection).")
    p_render.add_argument("--recursive", action="store_true", help="Recursively compile referenced subcircuits once per unique module for offline HTML drill-down.")
    p_render.add_argument("--rnl", type=Path, default=None, help="Output RNL 0.4 SPICE+RNL (.rnl.sp) file.")
    p_render.add_argument("--eda-source", type=Path, default=None, help="Output analog-canvas-eda-source-v3 JSON handoff file.")
    p_render.add_argument("--eda-source-dir", type=Path, default=None, help="Batch-export every module in design.modules as <DIR>/<cellName>.eda.json (maxItems: 1 each).")
    p_render.add_argument("--geom", type=Path, default=None, help="Deterministic *.geom.json sketch lockfile to render directly.")
    p_render.add_argument("--sketch", type=Path, default=None, help="Relational *.sketch.json spec to compile and render via sketch kernel (or save path with --llm).")
    p_render.add_argument("--save-lock", type=Path, default=None, help="Write compiled SketchGeometryLock JSON when using --sketch or --llm.")
    p_render.add_argument("--llm", action="store_true", help="Synthesize a relational sketch via packaged live LLM/VLM loop.")
    p_render.add_argument("--vlm-polish", action="store_true", help="Run bounded multi-round structural VLM critique & label polish after --llm synthesis.")
    p_render.add_argument("--max-vlm-rounds", type=int, default=2, help="Max structural VLM polish rounds for --llm --vlm-polish (default: 2).")
    p_render.add_argument("--auto-fold", action="store_true", help="Fold non-analog CMOS inv/tgate/nand2/nor2 cells into SVS-verified virtual instances before --llm synthesis.")
    p_render.add_argument("--provider", default="auto", choices=["auto", "gemini", "openai"], help="LLM provider for --llm synthesis.")
    p_render.add_argument("--model", default=None, help="LLM model override for --llm synthesis.")
    p_render.add_argument("--base-url", default=None, help="LLM API base URL override for --llm synthesis.")
    p_render.add_argument("--max-repairs", type=int, default=3, help="Max bounded repair turns for --llm synthesis.")
    p_render.add_argument("--use-cktir-semantics", action="store_true", help="Seed zero-coordinate SemanticHints from module.semantics.")
    p_render.add_argument("--dc-op", type=Path, default=None, help="Optional .dc_op.json operating-point sidecar file.")
    p_render.add_argument("--instance", default="", help="Optional hierarchical instance prefix for DC-OP overlay filtering.")
    p_render.add_argument("--strict", action="store_true", help="Exit with code 1 if any schematic hard gate fails.")
    p_render.add_argument("--json", action="store_true", help="Emit machine-readable single-line JSON summary.")
    p_render.set_defaults(func=_cmd_render)
    p_audit = sub.add_parser("audit", help="Audit a circuit + sketch/lockfile against SVS, lattice, aesthetics, and SVG connectivity gates.")
    p_audit.add_argument("input", type=Path, help="Input .ckt.json/.ckt.jsonc/.ckt.yaml or SPICE netlist file.")
    p_audit.add_argument("--geom", type=Path, default=None, help="Explicit *.geom.json lockfile to audit.")
    p_audit.add_argument("--sketch", type=Path, default=None, help="Explicit *.sketch.json spec to compile and audit.")
    p_audit.add_argument("--subckt", default=None, help="Target subcircuit/module name.")
    p_audit.add_argument("--pdk", default=None, choices=["auto", "sky130", "gf180mcu", "ihp_sg13g2"], help="PDK profile for SPICE import.")
    p_audit.add_argument("--strict-continuity", action="store_true", help="Fail if any 2-4 pin Tier-1 signal net is split across stub-only islands.")
    p_audit.add_argument("--fail-on-warnings", action="store_true", help="Exit 2 if any aesthetic warning is reported.")
    p_audit.add_argument("--json", action="store_true", help="Emit machine-readable single-line JSON audit summary.")
    p_audit.set_defaults(func=_cmd_audit)
    p_mcp = sub.add_parser("mcp", help="Run zero-dependency JSON-RPC 2.0 Stdio MCP server for sketch synthesis.")
    p_mcp.set_defaults(func=lambda _args: __import__("cktir_flow.sketch.mcp_server", fromlist=["serve_stdio"]).serve_stdio())
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
