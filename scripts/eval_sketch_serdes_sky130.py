#!/usr/bin/env python3
"""Evaluate all 12 SKY130 SerDes 5G modules against 10*Z^2 SketchGeometryLock (*.geom.json) sidecars.

Loads the external SPICE netlists from ``--serdes-repo`` using the canonical manifest in
``--cktir-repo/benchmarks/external_rf/sources.json`` (never vendoring external SPICE netlists),
replays each lockfile under ``--lock-dir`` through
``audit_sketch_lock(check_port_terminals=True, check_signal_continuity=True)``,
``audit_sketch_aesthetics``, ``render_sketch_svg`` + ``audit_svg_connectivity``, and
``lock_to_geometry_plan`` (applying verified ``fold_virtual_cells`` + ``verify_virtual_fold_svs``
whenever a lockfile targets virtual-folded pure-CMOS sub-cells), and enforces ``--strict``
12/12 zero-violation, zero-warning signoff.
"""
from __future__ import annotations

import argparse
import json
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cktir import Module, parse_design_dict
from cktir.schematic import audit_svg_connectivity

from cktir_flow import __version__
from cktir_flow import sketch as sk
from eval_real_world_semantics import _load_task_raw_module

SUMMARY_SCHEMA = "cktir-flow-sketch-serdes-sky130/v1"


def resolve_module_for_lock(mod: Module, lock: sk.SketchGeometryLock) -> tuple[Module, bool, bool]:
    """Return ``(effective_module, is_virtual_folded, virtual_fold_svs_ok)`` for ``lock``."""
    uses_virtual_fold = any(
        e.is_instance and (e.module_name.startswith("_virt_") or e.ref.startswith("XV_"))
        for e in lock.elements
    )
    if not uses_virtual_fold:
        return mod, False, True
    res = sk.fold_virtual_cells(mod)
    fold_svs_ok = bool(sk.verify_virtual_fold_svs(mod, res))
    return res.top_module, True, fold_svs_ok


def evaluate_sketch_serdes_sky130(
    *,
    cktir_repo: Path,
    serdes_repo: Path,
    lock_dir: Path,
    theme: str = "classic",
    include_svgs: bool = False,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Replay and audit all 12 SKY130 SerDes 5G modules against ``lock_dir/*.geom.json``."""
    sources_path = cktir_repo / "benchmarks" / "external_rf" / "sources.json"
    sources = json.loads(sources_path.read_text(encoding="utf-8"))
    serdes_src = next(s for s in sources["sources"] if s.get("id") == "sky130_serdes_5g")
    src_libs = [str(x) for x in serdes_src.get("lib_paths", [])]

    modules_out: list[dict[str, Any]] = []
    visual_records: list[dict[str, Any]] = []

    for task in serdes_src.get("tasks", []):
        tid = str(task["id"])
        top_mod = str(task["top_module"])
        task_libs = src_libs + [str(x) for x in task.get("lib_paths", [])]
        raw_mod = _load_task_raw_module(serdes_repo, str(task["spice_path"]), top_mod, task_libs)
        raw_ir = parse_design_dict(raw_mod).root

        lock_path = lock_dir / f"{raw_ir.name}.geom.json"
        if not lock_path.is_file():
            raise FileNotFoundError(f"Missing SKY130 SerDes lockfile: {lock_path}")

        raw_lock = json.loads(lock_path.read_text(encoding="utf-8"))
        lock = sk.SketchGeometryLock.from_dict(raw_lock)
        mod, is_folded, fold_svs_ok = resolve_module_for_lock(raw_ir, lock)

        viols = sk.audit_sketch_lock(
            mod,
            lock,
            check_port_terminals=True,
            check_signal_continuity=True,
        )
        warns = sk.audit_sketch_aesthetics(mod, lock)
        t0 = time.perf_counter()
        page = sk.render_sketch_svg(mod, lock, theme=theme)
        replay_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        svs = audit_svg_connectivity(page, mod)
        plan = sk.lock_to_geometry_plan(mod, lock)

        passed = (
            (len(viols) == 0)
            and (len(warns) == 0)
            and bool(svs.passed)
            and bool(fold_svs_ok)
            and (plan.grid_step == 10.0)
        )
        entry = {
            "task_id": tid,
            "top_module": mod.name,
            "lockfile": lock_path.name,
            "devices": len(mod.devices),
            "instances": len(mod.instances),
            "ports": len(mod.ports),
            "virtual_folded": is_folded,
            "virtual_fold_svs": fold_svs_ok,
            "violations": len(viols),
            "aesthetic_warnings": len(warns),
            "svs_passed": bool(svs.passed),
            "geometry_grid_step": float(plan.grid_step),
            "replay_ms": replay_ms,
            "passed": passed,
        }
        modules_out.append(entry)
        if include_svgs:
            visual_records.append({**entry, "svg": page.svg})

    summary = {
        "schema": SUMMARY_SCHEMA,
        "generated_at": datetime.now(UTC).isoformat(),
        "cktir_flow_version": __version__,
        "source_id": "sky130_serdes_5g",
        "source_commit": str(serdes_src.get("commit", "")),
        "total_modules": len(modules_out),
        "passed_modules": sum(1 for m in modules_out if m["passed"]),
        "virtual_folded_modules": sum(1 for m in modules_out if m["virtual_folded"]),
        "total_devices": sum(m["devices"] for m in modules_out),
        "total_instances": sum(m["instances"] for m in modules_out),
        "total_violations": sum(m["violations"] for m in modules_out),
        "total_aesthetic_warnings": sum(m["aesthetic_warnings"] for m in modules_out),
        "max_replay_ms": max((m["replay_ms"] for m in modules_out), default=0.0),
        "modules": modules_out,
    }
    return summary, visual_records


_SUBCKT_DECL_RE = re.compile(r"^\s*\.subckt\s+([A-Za-z0-9_$-]+)\b", re.IGNORECASE | re.MULTILINE)


def _discover_core_spice_sources(serdes_repo: Path, serdes_src: dict[str, Any]) -> dict[str, tuple[str, list[str]]]:
    """Map inner core subcircuit names to ``(spice_path, extra_lib_paths)``."""
    src_libs = [str(x) for x in serdes_src.get("lib_paths", [])]
    out: dict[str, tuple[str, list[str]]] = {}
    manifest_path = serdes_repo / "docs" / "schematics" / "manifest.json"
    if manifest_path.is_file():
        mf = json.loads(manifest_path.read_text(encoding="utf-8"))
        for sh in mf.get("sheets", []):
            mod_name = str(sh.get("module", "")).strip()
            sp_rel = str(sh.get("spice_source", "")).strip()
            if mod_name and sp_rel and (serdes_repo / sp_rel).is_file():
                out[mod_name] = (sp_rel, src_libs)
    for task in serdes_src.get("tasks", []):
        sp_rel = str(task.get("spice_path", ""))
        sp_file = serdes_repo / sp_rel
        if not sp_file.is_file():
            continue
        task_libs = src_libs + [str(x) for x in task.get("lib_paths", [])]
        for m in _SUBCKT_DECL_RE.finditer(sp_file.read_text(encoding="utf-8", errors="ignore")):
            out.setdefault(m.group(1), (sp_rel, task_libs))
    return out


def _render_serdes_showcase_record(
    *,
    name: str,
    suite: str,
    mod_name: str,
    spice_path: str,
    task_libs: list[str],
    serdes_repo: Path,
    lock_path: Path,
    themes: tuple[str, ...],
    compilers: dict[str, Any],
) -> dict[str, Any]:
    from cktir_flow.sketch import compute_sketch_area_utilization

    raw_ir = parse_design_dict(_load_task_raw_module(serdes_repo, spice_path, mod_name, task_libs)).root
    lock = sk.SketchGeometryLock.from_dict(json.loads(lock_path.read_text(encoding="utf-8")))
    mod, _, fold_svs_ok = resolve_module_for_lock(raw_ir, lock)
    viols = sk.audit_sketch_lock(mod, lock, check_port_terminals=True, check_signal_continuity=True)
    warns = sk.audit_sketch_aesthetics(mod, lock)
    t0 = time.perf_counter()
    compiled = sk.render_sketch_svg(mod, lock, theme="classic")
    rerender_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    audit = audit_svg_connectivity(compiled, mod)
    dc_map = {
        pn: (0.95 if "out" in pn.lower() else (0.65 if any(k in pn.lower() for k in ("bias", "ref", "vb", "ib", "ctrl")) else 0.90))
        for pn in mod.ports if pn.upper() not in {"VDD", "VSS", "GND", "AVDD", "AVSS", "DVDD", "DVSS"}
    }
    return {
        "name": name,
        "suite": suite,
        "devices": len(mod.devices) + len(mod.instances),
        "svsPassed": bool(audit.passed and fold_svs_ok and not viols),
        "violations": len(viols),
        "aestheticWarnings": len(warns),
        "rerenderMs": rerender_ms,
        "areaUtilization": round(compute_sketch_area_utilization(lock), 3),
        "flowSvgs": {t: compilers[t].compile(raw_ir, solver="flow").svg for t in themes},
        "sketchSvgs": {t: sk.render_sketch_svg(mod, lock, theme=t).svg for t in themes},
        "sketchDcOpSvgs": {t: sk.render_sketch_svg(mod, lock, dc_op=dc_map, theme=t).svg for t in themes},
    }


def build_serdes_sketch_showcase_records(
    *,
    cktir_repo: Path,
    serdes_repo: Path,
    lock_dir: Path,
    themes: tuple[str, ...],
    compilers: dict[str, Any],
) -> list[dict[str, Any]]:
    """Build multi-theme Sketch showcase records for all 12 top-level + 13 inner SKY130 SerDes textbook core sheets."""
    sources_path = cktir_repo / "benchmarks" / "external_rf" / "sources.json"
    if not (sources_path.is_file() and serdes_repo.is_dir() and lock_dir.is_dir()):
        return []
    sources = json.loads(sources_path.read_text(encoding="utf-8"))
    serdes_src = next((s for s in sources.get("sources", []) if s.get("id") == "sky130_serdes_5g"), None)
    if serdes_src is None:
        return []
    src_libs = [str(x) for x in serdes_src.get("lib_paths", [])]
    records: list[dict[str, Any]] = []
    emitted_modules: set[str] = set()
    for task in serdes_src.get("tasks", []):
        tid, top_mod = str(task["id"]), str(task["top_module"])
        lock_path = lock_dir / f"{top_mod}.geom.json"
        if not lock_path.is_file():
            continue
        emitted_modules.add(top_mod)
        task_libs = src_libs + [str(x) for x in task.get("lib_paths", [])]
        records.append(
            _render_serdes_showcase_record(
                name=tid,
                suite="sky130_serdes_5g",
                mod_name=top_mod,
                spice_path=str(task["spice_path"]),
                task_libs=task_libs,
                serdes_repo=serdes_repo,
                lock_path=lock_path,
                themes=themes,
                compilers=compilers,
            )
        )
    core_map = _discover_core_spice_sources(serdes_repo, serdes_src)
    for lock_path in sorted(lock_dir.glob("*.geom.json")):
        mod_name = lock_path.name.removesuffix(".geom.json")
        if mod_name in emitted_modules or mod_name not in core_map:
            continue
        spice_path, task_libs = core_map[mod_name]
        records.append(
            _render_serdes_showcase_record(
                name=mod_name,
                suite="sky130_serdes_textbook_core",
                mod_name=mod_name,
                spice_path=spice_path,
                task_libs=task_libs,
                serdes_repo=serdes_repo,
                lock_path=lock_path,
                themes=themes,
                compilers=compilers,
            )
        )
    return records


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate 12 SKY130 SerDes 5G 10*Z^2 Sketch lockfiles.")
    parser.add_argument("--cktir-repo", type=Path, required=True, help="Path to why250/cktir checkout")
    parser.add_argument("--serdes-repo", type=Path, required=True, help="Path to why250/serdes_sky130 checkout")
    parser.add_argument(
        "--lock-dir",
        type=Path,
        default=Path("benchmarks/sketch_serdes_sky130"),
        help="Directory containing <top_module>.geom.json lockfiles",
    )
    parser.add_argument("--theme", default="classic", help="SVG theme for replay verification")
    parser.add_argument("--out", type=Path, default=None, help="Optional output JSON summary path")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero unless 12/12 pass with 0 violations/warnings")
    args = parser.parse_args(argv)

    summary, _ = evaluate_sketch_serdes_sky130(
        cktir_repo=args.cktir_repo,
        serdes_repo=args.serdes_repo,
        lock_dir=args.lock_dir,
        theme=args.theme,
    )
    for m in summary["modules"]:
        fold_tag = "Y" if m["virtual_folded"] else "N"
        print(
            f"{m['task_id']:28s} | devs={m['devices']:3d} insts={m['instances']:2d} fold={fold_tag} | "
            f"V={m['violations']} W={m['aesthetic_warnings']} SVS={m['svs_passed']} | "
            f"{m['replay_ms']:5.2f}ms | {'PASS' if m['passed'] else 'FAIL'}"
        )
    print(
        f"\nTOTAL: {summary['passed_modules']}/{summary['total_modules']} passed "
        f"(virtual_folded={summary['virtual_folded_modules']}) | "
        f"{summary['total_devices']} devs + {summary['total_instances']} insts | "
        f"V={summary['total_violations']} W={summary['total_aesthetic_warnings']} | "
        f"max={summary['max_replay_ms']}ms"
    )
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    if args.strict and (
        summary["passed_modules"] != summary["total_modules"]
        or summary["total_modules"] != 12
        or summary["total_violations"] != 0
        or summary["total_aesthetic_warnings"] != 0
    ):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
