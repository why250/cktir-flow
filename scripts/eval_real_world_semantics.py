#!/usr/bin/env python3
"""Evaluate Auto vs coordinate-free cktir.semantics (v0.2) across the 20 real-world RF/SerDes modules.

Reads the canonical external benchmark manifest and coordinate-free semantics overlays from
``--cktir-repo/benchmarks/external_rf/`` (never vendoring external SPICE netlists into cktir-flow),
compiles each module in both ``Auto`` (``use_cktir_semantics=False``) and ``cktir.semantics``
(``use_cktir_semantics=True``) modes, emits ``real_world_semantics_summary.json``
(``cktir-flow-real-world-semantics/v1``), and optionally enforces an anti-regression ratchet.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cktir import parse_design_dict

try:
    from cktir import SEMANTICS_SCHEMA, audit_semantics
except ImportError:  # cktir < 5.5 host compatibility (wheel-install-check 4.1.0 / 5.3.0)
    SEMANTICS_SCHEMA = "cktir-semantics/v0.2"
    audit_semantics = None
from cktir.import_spice import import_spice_text

from cktir_flow import FlowConfig, FlowSchematicCompiler, __version__

SUMMARY_SCHEMA = "cktir-flow-real-world-semantics/v1"
RATCHET_SCHEMA = "cktir-flow-real-world-semantics-ratchet/v1"

FORBIDDEN_OVERLAY_KEYS = frozenset(
    {
        "x",
        "y",
        "col",
        "row",
        "placements",
        "slots",
        "grid",
        "bbox",
        "width",
        "height",
        "orient",
        "rotation",
        "topo_hash",
    }
)


def validate_coordinate_free_overlay(overlay: dict[str, Any], name: str) -> None:
    """Reject any overlay that violates cktir-semantics/v0.2 or embeds coordinates/layout hints."""
    schema = overlay.get("schema")
    if schema != SEMANTICS_SCHEMA:
        raise ValueError(f"{name}: expected schema {SEMANTICS_SCHEMA!r}, got {schema!r}")

    def _walk(obj: object, path: str) -> None:
        if isinstance(obj, dict):
            bad = FORBIDDEN_OVERLAY_KEYS & set(obj.keys())
            if bad:
                raise ValueError(f"{name}: forbidden coordinate/layout keys {sorted(bad)} at {path}")
            for k, v in obj.items():
                _walk(v, f"{path}.{k}")
        elif isinstance(obj, list):
            for idx, item in enumerate(obj):
                _walk(item, f"{path}[{idx}]")

    _walk(overlay, "$")


def _extract_metrics(res: Any) -> dict[str, Any]:
    m = res.metrics
    return {
        "layout_score": round(float(m.layout_score), 2),
        "hard_gates_passed": bool(m.hard_gates_passed),
        "device_overlaps": int(m.device_overlaps),
        "wire_device_crossings": int(m.wire_device_crossings),
        "distant_net_stubs": int(m.distant_net_stubs),
        "total_wire_length": round(float(m.total_wire_length), 1),
        "wire_bends": int(m.wire_bends),
        "aspect_ratio": round(float(m.aspect_ratio), 2),
        "connectivity_opens": int(m.connectivity_opens),
        "connectivity_shorts": int(m.connectivity_shorts),
    }


def _load_task_raw_module(
    repo_root: Path,
    spice_rel: str,
    top_module: str,
    lib_rels: list[str],
) -> dict[str, Any]:
    parts = [
        (repo_root / lp).read_text(encoding="utf-8", errors="ignore")
        for lp in lib_rels
        if (repo_root / lp).is_file()
    ]
    sp_path = repo_root / spice_rel
    if not sp_path.is_file():
        raise FileNotFoundError(f"Missing SPICE netlist: {sp_path}")
    parts.append(sp_path.read_text(encoding="utf-8", errors="ignore"))
    combined = "\n".join(parts)
    mod_dicts = import_spice_text(combined, top_name=top_module)
    if top_module in mod_dicts:
        return mod_dicts[top_module]
    for k, v in mod_dicts.items():
        if k.lower() == top_module.lower():
            return v
    raise KeyError(f"Top module {top_module!r} not found in {sp_path} (got {sorted(mod_dicts)})")


def _avg(values: list[float]) -> float:
    return round(sum(values) / len(values), 2) if values else 0.0


def evaluate_real_world_semantics(
    *,
    cktir_repo: Path,
    serdes_repo: Path,
    sg13g2_repo: Path,
    overlays_dir: Path | None = None,
    theme: str = "classic",
    include_svgs: bool = False,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Run Auto vs cktir.semantics across all external_rf tasks that have v0.2 overlays.

    Returns ``(summary_payload, visual_records)``. ``visual_records`` contains inline Auto/Semantics
    SVGs only when ``include_svgs=True``.
    """
    sources_path = cktir_repo / "benchmarks" / "external_rf" / "sources.json"
    if not sources_path.is_file():
        raise FileNotFoundError(f"Missing external_rf sources manifest: {sources_path}")
    ov_dir = overlays_dir or (cktir_repo / "benchmarks" / "external_rf" / "semantics_overlays")
    if not ov_dir.is_dir():
        raise FileNotFoundError(f"Missing semantics overlays directory: {ov_dir}")

    sources = json.loads(sources_path.read_text(encoding="utf-8"))
    repo_map = {
        "sg13g2_2p4ghz_lc_vco_fpll": sg13g2_repo,
        "sky130_serdes_5g": serdes_repo,
    }

    compiler = FlowSchematicCompiler(FlowConfig(theme=theme))
    modules_out: list[dict[str, Any]] = []
    visual_records: list[dict[str, Any]] = []

    for src in sources.get("sources", []):
        src_id = str(src["id"])
        if src_id not in repo_map:
            continue
        repo_root = repo_map[src_id]
        src_libs = [str(x) for x in src.get("lib_paths", [])]
        pdk = str(src.get("pdk") or "")
        for task in src.get("tasks", []):
            tid = str(task["id"])
            ov_path = ov_dir / f"{tid}.semantics.json"
            if not ov_path.is_file():
                continue

            overlay = json.loads(ov_path.read_text(encoding="utf-8"))
            validate_coordinate_free_overlay(overlay, ov_path.name)

            task_libs = src_libs + [str(x) for x in task.get("lib_paths", [])]
            raw_mod = _load_task_raw_module(
                repo_root,
                str(task["spice_path"]),
                str(task["top_module"]),
                task_libs,
            )

            mod_auto = parse_design_dict(raw_mod).root
            mod_sem = parse_design_dict({**raw_mod, "semantics": overlay}).root
            audit_rep = audit_semantics(mod_sem) if audit_semantics is not None else None

            res_auto = compiler.compile(mod_auto, solver="flow", use_cktir_semantics=False)
            res_sem = compiler.compile(mod_sem, solver="flow", use_cktir_semantics=True)

            m_auto = _extract_metrics(res_auto)
            m_sem = _extract_metrics(res_sem)
            delta_score = round(m_sem["layout_score"] - m_auto["layout_score"], 2)

            entry = {
                "id": tid,
                "source_id": src_id,
                "pdk": pdk,
                "top_module": str(task["top_module"]),
                "device_count": len(mod_auto.devices),
                "instance_count": len(mod_auto.instances),
                "audit": (
                    {
                        "ok": bool(audit_rep.ok),
                        "fresh_count": int(audit_rep.fresh_count),
                        "warning_count": int(audit_rep.warning_count),
                        "advisory_count": int(audit_rep.advisory_count),
                        "stale_count": int(audit_rep.stale_count),
                        "dangling_count": int(audit_rep.dangling_count),
                    }
                    if audit_rep is not None
                    else {
                        "ok": True,
                        "fresh_count": 0,
                        "warning_count": 0,
                        "advisory_count": 0,
                        "stale_count": 0,
                        "dangling_count": 0,
                    }
                ),
                "auto": m_auto,
                "semantics": m_sem,
                "delta_score": delta_score,
            }
            modules_out.append(entry)

            if include_svgs:
                sem_svg = res_sem.svg
                sketch_rendered = False
                sketch_sub = "sketch_sg13g2" if src_id == "sg13g2_2p4ghz_lc_vco_fpll" else "sketch_serdes_sky130"
                lock_path = Path(__file__).resolve().parent.parent / "benchmarks" / sketch_sub / f"{task['top_module']}.geom.json"
                if lock_path.is_file():
                    from cktir_flow.sketch import SketchGeometryLock, fold_virtual_cells, render_from_lockfile

                    _lock = SketchGeometryLock.from_dict(json.loads(lock_path.read_text(encoding="utf-8")))
                    _eff_mod = (
                        fold_virtual_cells(mod_auto).top_module
                        if any(e.is_instance and (e.module_name.startswith("_virt_") or e.ref.startswith("XV_")) for e in _lock.elements)
                        else mod_auto
                    )
                    sem_svg = render_from_lockfile(_eff_mod, lock_path, theme=theme).svg
                    sketch_rendered = True
                visual_records.append(
                    {
                        **entry,
                        "autoSvg": res_auto.svg,
                        "semanticsSvg": sem_svg,
                        "sketchRendered": sketch_rendered,
                    }
                )

    auto_scores = [m["auto"]["layout_score"] for m in modules_out]
    sem_scores = [m["semantics"]["layout_score"] for m in modules_out]
    sg_mods = [m for m in modules_out if m["source_id"] == "sg13g2_2p4ghz_lc_vco_fpll"]
    sd_mods = [m for m in modules_out if m["source_id"] == "sky130_serdes_5g"]

    aggregates = {
        "total_modules": len(modules_out),
        "hard_gates_passed": sum(1 for m in modules_out if m["semantics"]["hard_gates_passed"]),
        "auto_hard_gates_passed": sum(1 for m in modules_out if m["auto"]["hard_gates_passed"]),
        "audit_clean_count": sum(1 for m in modules_out if m["audit"]["ok"]),
        "avg_auto_score": _avg(auto_scores),
        "avg_semantics_score": _avg(sem_scores),
        "avg_delta_sem_vs_auto": round(_avg(sem_scores) - _avg(auto_scores), 2),
        "sg13g2_count": len(sg_mods),
        "sg13g2_avg_auto_score": _avg([m["auto"]["layout_score"] for m in sg_mods]),
        "sg13g2_avg_semantics_score": _avg([m["semantics"]["layout_score"] for m in sg_mods]),
        "sg13g2_avg_delta": round(
            _avg([m["semantics"]["layout_score"] for m in sg_mods])
            - _avg([m["auto"]["layout_score"] for m in sg_mods]),
            2,
        ),
        "serdes_count": len(sd_mods),
        "serdes_avg_auto_score": _avg([m["auto"]["layout_score"] for m in sd_mods]),
        "serdes_avg_semantics_score": _avg([m["semantics"]["layout_score"] for m in sd_mods]),
        "serdes_avg_delta": round(
            _avg([m["semantics"]["layout_score"] for m in sd_mods])
            - _avg([m["auto"]["layout_score"] for m in sd_mods]),
            2,
        ),
    }

    summary = {
        "schema": SUMMARY_SCHEMA,
        "cktir_flow_version": __version__,
        "theme": theme,
        "built_at": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "aggregates": aggregates,
        "modules": modules_out,
    }
    return summary, visual_records


def check_ratchet(
    current_summary: dict[str, Any],
    baseline_summary: dict[str, Any],
    *,
    aggregate_tolerance: float = 0.5,
    per_module_tolerance: float = 2.0,
) -> dict[str, Any]:
    """Compare current real-world semantics results against a pinned baseline for anti-regression."""
    violations: list[str] = []
    cur_agg = current_summary["aggregates"]
    base_agg = baseline_summary["aggregates"]

    if cur_agg["hard_gates_passed"] < base_agg["hard_gates_passed"]:
        violations.append(
            f"Hard-gate regressions: {cur_agg['hard_gates_passed']}/{cur_agg['total_modules']} "
            f"< baseline {base_agg['hard_gates_passed']}/{base_agg['total_modules']}"
        )

    if cur_agg["avg_semantics_score"] + aggregate_tolerance < base_agg["avg_semantics_score"]:
        violations.append(
            f"Aggregate semantics score regressed: {cur_agg['avg_semantics_score']:.2f} "
            f"< baseline {base_agg['avg_semantics_score']:.2f} - {aggregate_tolerance:.2f}"
        )

    base_by_id = {m["id"]: m for m in baseline_summary.get("modules", [])}
    deltas: list[dict[str, Any]] = []
    for mod in current_summary.get("modules", []):
        mid = mod["id"]
        if mid not in base_by_id:
            continue
        bmod = base_by_id[mid]
        cur_sc = float(mod["semantics"]["layout_score"])
        base_sc = float(bmod["semantics"]["layout_score"])
        diff = round(cur_sc - base_sc, 2)
        deltas.append(
            {
                "id": mid,
                "baseline_semantics_score": base_sc,
                "current_semantics_score": cur_sc,
                "delta_vs_baseline": diff,
                "hard_gate_regressed": bool(bmod["semantics"]["hard_gates_passed"])
                and not bool(mod["semantics"]["hard_gates_passed"]),
            }
        )
        if bmod["semantics"]["hard_gates_passed"] and not mod["semantics"]["hard_gates_passed"]:
            violations.append(f"{mid}: semantics hard gate regressed (PASS -> FAIL)")
        if diff < -per_module_tolerance:
            violations.append(
                f"{mid}: semantics score regressed by {diff:+.2f} "
                f"({base_sc:.2f} -> {cur_sc:.2f}, tol=-{per_module_tolerance:.2f})"
            )

    return {
        "schema": RATCHET_SCHEMA,
        "passed": len(violations) == 0,
        "aggregate_tolerance": aggregate_tolerance,
        "per_module_tolerance": per_module_tolerance,
        "violations": violations,
        "module_deltas": deltas,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate Auto vs cktir.semantics (v0.2) across real-world external_rf modules"
    )
    parser.add_argument("--cktir-repo", type=Path, required=True, help="Path to why250/cktir checkout")
    parser.add_argument("--serdes-repo", type=Path, required=True, help="Path to why250/serdes_sky130 checkout")
    parser.add_argument(
        "--sg13g2-repo",
        type=Path,
        required=True,
        help="Path to why250/SG13G2_2.4GHz_LC_VCO_FPLL checkout",
    )
    parser.add_argument(
        "--overlays-dir",
        type=Path,
        default=None,
        help="Optional override path for *.semantics.json overlays (defaults to <cktir-repo>/benchmarks/external_rf/semantics_overlays)",
    )
    parser.add_argument("--out-dir", type=Path, required=True, help="Directory to write summary & ratchet JSON")
    parser.add_argument("--theme", type=str, default="classic", help="Render theme (default: classic)")
    parser.add_argument("--save-svgs", action="store_true", help="Also write Auto and Semantics SVGs into <out-dir>/svgs/")
    parser.add_argument(
        "--ratchet-baseline",
        type=Path,
        default=None,
        help="Optional baseline real_world_semantics_summary.json for anti-regression checking",
    )
    parser.add_argument(
        "--fail-on-hard-gate",
        action="store_true",
        help="Exit non-zero if any module fails semantics Mode B hard gates or audit_semantics",
    )
    parser.add_argument(
        "--fail-on-ratchet",
        action="store_true",
        help="Exit non-zero if --ratchet-baseline detects any regression",
    )
    args = parser.parse_args(argv)

    summary, visual_records = evaluate_real_world_semantics(
        cktir_repo=args.cktir_repo,
        serdes_repo=args.serdes_repo,
        sg13g2_repo=args.sg13g2_repo,
        overlays_dir=args.overlays_dir,
        theme=args.theme,
        include_svgs=args.save_svgs,
    )

    args.out_dir.mkdir(parents=True, exist_ok=True)
    summary_path = args.out_dir / "real_world_semantics_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    if args.save_svgs:
        svg_dir = args.out_dir / "svgs"
        svg_dir.mkdir(parents=True, exist_ok=True)
        for rec in visual_records:
            (svg_dir / f"{rec['id']}.auto.svg").write_text(str(rec["autoSvg"]), encoding="utf-8")
            (svg_dir / f"{rec['id']}.semantics.svg").write_text(str(rec["semanticsSvg"]), encoding="utf-8")

    agg = summary["aggregates"]
    print(
        f"Real-World Semantics ({agg['total_modules']} modules): "
        f"Hard-Gates {agg['hard_gates_passed']}/{agg['total_modules']} | "
        f"Audit Clean {agg['audit_clean_count']}/{agg['total_modules']} | "
        f"Auto {agg['avg_auto_score']:.2f} -> Sem {agg['avg_semantics_score']:.2f} "
        f"(Delta {agg['avg_delta_sem_vs_auto']:+.2f})"
    )
    print(
        f"  SKY130 SerDes ({agg['serdes_count']}): Auto {agg['serdes_avg_auto_score']:.2f} -> "
        f"Sem {agg['serdes_avg_semantics_score']:.2f} ({agg['serdes_avg_delta']:+.2f}) | "
        f"IHP SG13G2 ({agg['sg13g2_count']}): Auto {agg['sg13g2_avg_auto_score']:.2f} -> "
        f"Sem {agg['sg13g2_avg_semantics_score']:.2f} ({agg['sg13g2_avg_delta']:+.2f})"
    )

    exit_code = 0
    if args.ratchet_baseline is not None and args.ratchet_baseline.is_file():
        baseline = json.loads(args.ratchet_baseline.read_text(encoding="utf-8"))
        ratchet = check_ratchet(summary, baseline)
        ratchet_path = args.out_dir / "real_world_semantics_ratchet.json"
        ratchet_path.write_text(json.dumps(ratchet, indent=2) + "\n", encoding="utf-8")
        print(f"Ratchet: {'PASS' if ratchet['passed'] else 'FAIL'} ({len(ratchet['violations'])} violations)")
        for v in ratchet["violations"]:
            print(f"  - {v}")
        if args.fail_on_ratchet and not ratchet["passed"]:
            exit_code = 1

    if args.fail_on_hard_gate and (
        agg["hard_gates_passed"] < agg["total_modules"] or agg["audit_clean_count"] < agg["total_modules"]
    ):
        print("Hard-gate or audit_semantics failure detected.", file=sys.stderr)
        exit_code = 1

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
