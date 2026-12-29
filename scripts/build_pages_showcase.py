#!/usr/bin/env python3
"""Build the GitHub Pages interactive showcase including Human Golden vs cktir-flow comparison.

Keeps cktir-flow Git 100% Apache-2.0 clean: CC0-1.0 golden schematics are loaded at CI build
time from a shallow checkout of ``why250/cktir-golden-schematics`` and assembled into an
ephemeral Pages artifact directory (``--out-dir``).
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from _common import git_sha, load_manifest_entries, load_root_module
from _common.golden_calibration_runner import (
    DEFAULT_CALIBRATION_WEIGHTS,
    evaluate_calibration_pairs,
    extract_layout_features,
)
from _common.golden_sketch_specs import compile_golden_sketch_themes
from _common.real_world_template import render_real_world_semantics_html
from _common.showcase_data import (
    CURATED_CALIBRATION,
    CURATED_CALIBRATION_PLANS,
    DEMO_BENCHMARKS,
    THEMES,
    ShowcaseSpec,
)
from _common.showcase_template import render_golden_vs_flow_html
from _common.sketch_showcase_template import render_sketch_showcase_html
from cktir_flow import FlowConfig, FlowSchematicCompiler, __version__
from eval_real_world_semantics import evaluate_real_world_semantics

__all__ = [
    "CURATED_CALIBRATION",
    "CURATED_CALIBRATION_PLANS",
    "DEMO_BENCHMARKS",
    "THEMES",
    "ShowcaseSpec",
    "build_showcase",
    "main",
    "render_golden_vs_flow_html",
]


def _build_circuit_records(manifest_path: Path, specs: tuple[ShowcaseSpec, ...]) -> list[dict[str, object]]:
    corpus_root, entries = load_manifest_entries(manifest_path)
    by_id = {entry["id"]: entry for entry in entries}

    # If none of the curated IDs exist (e.g. synthetic unit-test manifest), fall back to first entries
    selected: list[tuple[ShowcaseSpec, dict[str, object]]] = [
        (spec, by_id[spec.circuit_id]) for spec in specs if spec.circuit_id in by_id
    ]
    if not selected:
        for entry in entries[:6]:
            cid = str(entry["id"])
            selected.append(
                (
                    ShowcaseSpec(
                        cid,
                        str(entry.get("name") or cid),
                        str(entry.get("split") or "calibration"),
                        "Compiled deterministically from coordinate-free SPICE netlist.",
                    ),
                    entry,
                )
            )

    records: list[dict[str, object]] = []
    for spec, entry in selected:
        svg_path = corpus_root / str(entry["svg_path"])
        netlist_path = corpus_root / str(entry["netlist_path"])
        if not svg_path.exists() or not netlist_path.exists():
            continue
        mod = load_root_module(netlist_path)
        if mod is None:
            continue
        golden_svg = svg_path.read_text(encoding="utf-8")

        theme_svgs: dict[str, str] = {}
        classic_res = None
        classic_snap = None
        for theme in THEMES:
            comp = FlowSchematicCompiler(FlowConfig(theme=theme))
            kwargs: dict[str, object] = {"solver": "flow"}
            if theme == "classic":
                classic_snap, res = comp.compile_with_geometry(mod, **kwargs)  # type: ignore[arg-type]
                classic_res = res
            else:
                res = comp.compile(mod, **kwargs)  # type: ignore[arg-type]
            theme_svgs[theme] = res.svg
        assert classic_res is not None and classic_snap is not None

        sem_read_passed = bool(classic_res.metrics.hard_gates_passed)

        feat_g = extract_layout_features(golden_svg)
        feat_f = extract_layout_features(classic_res.svg)
        split = str(entry.get("split") or "heldout")
        eval_res = evaluate_calibration_pairs(
            [(spec.circuit_id, split, feat_g, feat_f)],
            split=split,
            weights=DEFAULT_CALIBRATION_WEIGHTS,
        )
        pair = eval_res.entries[0]

        strategy = "flow_auto"
        sketch_out = compile_golden_sketch_themes(spec.circuit_id, mod, THEMES)
        if sketch_out is not None:
            theme_svgs, _ = sketch_out
            strategy = "sketch_10z2"

        records.append(
            {
                "id": spec.circuit_id,
                "title": spec.title,
                "name": str(entry.get("name") or spec.title),
                "category": spec.category,
                "blurb": spec.blurb,
                "split": split,
                "license": str(entry.get("license") or "CC0-1.0"),
                "deviceCount": len(mod.devices) + len(mod.instances),
                "placementStrategy": strategy,
                "semanticReadabilityPassed": sem_read_passed,
                "goldenScore": round(pair.golden_score, 1),
                "flowScore": round(pair.flow_score, 1),
                "flowInternalScore": round(classic_res.metrics.layout_score, 1),
                "hardGatesPassed": bool(classic_res.metrics.hard_gates_passed),
                "overlaps": int(classic_res.metrics.device_overlaps),
                "wireLength": round(classic_res.metrics.total_wire_length, 0),
                "wireBends": int(classic_res.metrics.wire_bends),
                "aspectRatio": round(classic_res.metrics.aspect_ratio, 2),
                "tier2MicroTies": 0,
                "tier3StubNets": 0,
                "foldedArrays": 0,
                "goldenSvg": golden_svg,
                "flowSvgs": theme_svgs,
                "sourceUrl": f"https://github.com/why250/cktir-golden-schematics/tree/main/{Path(str(entry['svg_path'])).parent.as_posix()}",
            }
        )
    return records


def _compute_heldout_aggregate(manifest_path: Path) -> dict[str, object] | None:
    """Compute aggregate-only blind held-out KPIs without ever exposing individual circuit IDs or SVGs."""
    corpus_root, held_entries = load_manifest_entries(manifest_path, split="heldout")
    if not held_entries:
        return None
    comp = FlowSchematicCompiler(FlowConfig(theme="classic"))
    total = 0
    passed = 0
    zero_ov = 0
    scores: list[float] = []
    for entry in held_entries:
        netlist_path = corpus_root / str(entry.get("netlist_path") or "")
        if not netlist_path.is_file():
            continue
        try:
            mod = load_root_module(netlist_path)
            if mod is None:
                continue
            res = comp.compile(mod, solver="flow")
            total += 1
            if bool(res.metrics.hard_gates_passed):
                passed += 1
            if int(res.metrics.device_overlaps) == 0:
                zero_ov += 1
            scores.append(float(res.metrics.layout_score))
        except Exception:
            total += 1
    if total == 0:
        return None
    mean_score = round(sum(scores) / len(scores), 1) if scores else 0.0
    return {
        "total": total,
        "hardGatesPassed": passed,
        "zeroOverlaps": zero_ov,
        "meanScore": mean_score,
    }


T2_SHOWCASE_CIRCUITS: tuple[tuple[str, str, str], ...] = (
    ("sar_adc_12bit", "SAR_ADC_12bit (Folded Arrays + Tier-3 Synergy)", "sar_adc/sar_adc_top.ckt.json"),
    ("opamp_cascode", "Cascode OpAmp (Tier-2 Micro-Tie Hooks)", "external_pdk/testbenches/opamp_cascode.ckt.json"),
)


def _build_t2_showcase_summary(benchmarks_dir: Path, out_dir: Path) -> list[dict[str, object]]:
    """Render T2 folded-array & Tier-2/Tier-3 synergy showcase SVGs and summary JSON."""
    comp = FlowSchematicCompiler(FlowConfig(theme="classic"))
    items: list[dict[str, object]] = []
    for cid, title, rel_ckt in T2_SHOWCASE_CIRCUITS:
        src_path = benchmarks_dir / rel_ckt
        if not src_path.is_file():
            continue
        mod = load_root_module(src_path)
        if mod is None:
            continue
        snap, res = comp.compile_with_geometry(mod, solver="flow")
        svg_name = f"t2_{cid}.svg"
        (out_dir / svg_name).write_text(res.svg, encoding="utf-8")
        m = res.metrics
        items.append(
            {
                "id": cid,
                "title": title,
                "source": rel_ckt,
                "svg": svg_name,
                "score": round(float(m.layout_score), 1),
                "hardGatesPassed": bool(m.hard_gates_passed),
                "overlaps": int(m.device_overlaps),
                "opens": int(m.connectivity_opens),
                "shorts": int(m.connectivity_shorts),
                "wireLength": round(float(m.total_wire_length), 1),
                "wireBends": int(m.wire_bends),
                "foldedArrays": 0,
                "tier2MicroTies": 0,
                "tier3StubNets": 0,
            }
        )
    if items:
        (out_dir / "t2_showcase_summary.json").write_text(
            json.dumps({"circuits": items}, indent=2) + "\n",
            encoding="utf-8",
        )
    return items


def _rebuild_demo_benchmarks(benchmarks_dir: Path, out_dir: Path) -> dict[str, float]:
    """Re-render interactive benchmark HTML pages with the current cktir-flow compiler."""
    scores: dict[str, float] = {}
    for html_name, rel_ckt, recursive, badge_id in DEMO_BENCHMARKS:
        src_path = benchmarks_dir / rel_ckt
        if not src_path.is_file():
            continue
        dest_html = out_dir / html_name
        cmd = [
            sys.executable,
            "-m",
            "cktir_flow.cli",
            "render",
            str(src_path),
            "--html",
            str(dest_html),
            "--strict",
            "--json",
        ]
        if recursive:
            cmd.append("--recursive")
        proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
        payload = json.loads(proc.stdout.strip().splitlines()[-1])
        scores[badge_id] = float(payload["score"])
    return scores


def _build_sketch_showcase_records(sg13g2_repo: Path | None = None, *, cktir_repo: Path | None = None, serdes_repo: Path | None = None) -> list[dict[str, object]]:
    """Compile the 8 M8/M9 benchmark circuits across all 4 themes for sketch_showcase.html."""
    import tempfile
    import time

    from cktir.schematic import audit_svg_connectivity

    from cktir_flow.sketch import (
        audit_sketch_aesthetics,
        audit_sketch_lock,
        compute_sketch_area_utilization,
        render_from_lockfile,
        render_sketch_svg,
        synthesize_sketch_loop,
    )
    from eval_sketch_live_benchmark import build_benchmark_cases

    records: list[dict[str, object]] = []
    compilers = {t: FlowSchematicCompiler(FlowConfig(theme=t)) for t in THEMES}
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        for name, mod, spec in build_benchmark_cases(sg13g2_repo):
            lock, compiled, viols = synthesize_sketch_loop(mod, lambda _p, _s=spec: _s, max_repairs=0, check_port_terminals=True)
            if not viols:
                viols = audit_sketch_lock(mod, lock, check_port_terminals=True, check_signal_continuity=True)
            warns = audit_sketch_aesthetics(mod, lock)
            audit = audit_svg_connectivity(compiled, mod)
            lock_path = td_path / f"{name}.geom.json"
            lock_path.write_text(json.dumps(lock.to_dict()), encoding="utf-8")
            _ = render_from_lockfile(mod, lock_path)
            t0 = time.perf_counter()
            _ = render_from_lockfile(mod, lock_path)
            rerender_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            records.append(
                {
                    "name": name,
                    "devices": len(mod.devices),
                    "svsPassed": bool(audit.passed and not viols),
                    "violations": len(viols),
                    "aestheticWarnings": len(warns),
                    "rerenderMs": rerender_ms,
                    "areaUtilization": round(compute_sketch_area_utilization(lock), 3),
                    "flowSvgs": {t: compilers[t].compile(mod).svg for t in THEMES},
                    "sketchSvgs": {t: render_sketch_svg(mod, lock, theme=t).svg for t in THEMES},
                    "sketchDcOpSvgs": {
                        t: render_sketch_svg(
                            mod, lock, dc_op={
                                pn: (0.95 if "out" in pn.lower() else (0.65 if any(k in pn.lower() for k in ("bias", "ref", "vb", "ib", "ctrl")) else 0.90))
                                for pn in mod.ports if pn.upper() not in {"VDD", "VSS", "GND", "AVDD", "AVSS", "DVDD", "DVSS"}
                            }, theme=t,
                        ).svg
                        for t in THEMES
                    },
                }
            )
    if sg13g2_repo is not None:
        from eval_sketch_sg13g2 import build_sg13g2_sketch_showcase_records

        sg_dir = Path(__file__).resolve().parent.parent / "benchmarks" / "sketch_sg13g2"
        seen = {str(r.get("name", "")) for r in records}
        records.extend(build_sg13g2_sketch_showcase_records(sg13g2_repo=sg13g2_repo, lock_dir=sg_dir, themes=THEMES, compilers=compilers, existing_names=seen))
    if cktir_repo is not None and serdes_repo is not None:
        from eval_sketch_serdes_sky130 import build_serdes_sketch_showcase_records

        serdes_dir = Path(__file__).resolve().parent.parent / "benchmarks" / "sketch_serdes_sky130"
        records.extend(build_serdes_sketch_showcase_records(cktir_repo=cktir_repo, serdes_repo=serdes_repo, lock_dir=serdes_dir, themes=THEMES, compilers=compilers))
    return records


def build_showcase(
    manifest_path: Path,
    out_dir: Path,
    *,
    copy_demo_dir: Path | None = None,
    benchmarks_dir: Path | None = None,
    include_heldout_aggregate: bool = True,
    cktir_repo: Path | None = None,
    serdes_repo: Path | None = None,
    sg13g2_repo: Path | None = None,
    overlays_dir: Path | None = None,
) -> Path:
    """Build the Milestone Golden-vs-Flow comparison site directly at index.html (and golden_vs_flow.html)."""
    out_dir.mkdir(parents=True, exist_ok=True)

    t2_bench_dir = benchmarks_dir or (cktir_repo / "benchmarks" if cktir_repo is not None else None)
    if t2_bench_dir is not None and t2_bench_dir.is_dir():
        _build_t2_showcase_summary(t2_bench_dir, out_dir)

    if copy_demo_dir is not None and copy_demo_dir.is_dir():
        archive_dir = out_dir / "archive"
        archive_dir.mkdir(parents=True, exist_ok=True)
        for item in copy_demo_dir.iterdir():
            if item.is_file():
                shutil.copy2(item, archive_dir / item.name)
        if benchmarks_dir is not None and benchmarks_dir.is_dir():
            _rebuild_demo_benchmarks(benchmarks_dir, archive_dir)

    records = _build_circuit_records(manifest_path, CURATED_CALIBRATION)
    if not records:
        raise RuntimeError(f"No golden circuits could be compiled from manifest: {manifest_path}")

    heldout_summary = _compute_heldout_aggregate(manifest_path) if include_heldout_aggregate else None
    sha_val = git_sha(default="", use_env=True)
    built_val = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")

    real_world_agg: dict[str, object] | None = None
    if cktir_repo is not None and serdes_repo is not None and sg13g2_repo is not None:
        resolved_ov_dir = overlays_dir or (cktir_repo / "benchmarks" / "external_rf" / "semantics_overlays")
        sources_json = cktir_repo / "benchmarks" / "external_rf" / "sources.json"
        if sources_json.is_file() and resolved_ov_dir.is_dir() and any(resolved_ov_dir.glob("*.semantics.json")):
            rw_summary, rw_visuals = evaluate_real_world_semantics(
                cktir_repo=cktir_repo,
                serdes_repo=serdes_repo,
                sg13g2_repo=sg13g2_repo,
                overlays_dir=resolved_ov_dir,
                include_svgs=True,
            )
            if rw_summary["aggregates"]["total_modules"] > 0:
                real_world_agg = rw_summary["aggregates"]
                (out_dir / "real_world_semantics_summary.json").write_text(
                    json.dumps(rw_summary, indent=2) + "\n",
                    encoding="utf-8",
                )
                rw_html = render_real_world_semantics_html(
                    rw_summary,
                    rw_visuals,
                    version=__version__,
                    git_sha=sha_val,
                    built_at=built_val,
                )
                (out_dir / "real_world_semantics.html").write_text(rw_html, encoding="utf-8")

    rendered = render_golden_vs_flow_html(
        records,
        version=__version__,
        git_sha=sha_val,
        built_at=built_val,
        heldout_summary=heldout_summary,
        real_world_summary=real_world_agg,
    )

    sketch_records = _build_sketch_showcase_records(sg13g2_repo, cktir_repo=cktir_repo, serdes_repo=serdes_repo)
    sketch_html = render_sketch_showcase_html(sketch_records, version=__version__, git_sha=sha_val, built_at=built_val)
    (out_dir / "sketch_showcase.html").write_text(sketch_html, encoding="utf-8")
    (out_dir / "index.html").write_text(rendered, encoding="utf-8")
    out_html = out_dir / "golden_vs_flow.html"
    out_html.write_text(rendered, encoding="utf-8")
    return out_html


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build GitHub Pages Golden vs cktir-flow showcase")
    parser.add_argument("--manifest", type=Path, required=True, help="Path to golden corpus manifest.json")
    parser.add_argument("--out-dir", type=Path, required=True, help="Output directory for Pages artifact")
    parser.add_argument("--copy-demo-dir", type=Path, default=None, help="Optional demo/ directory to copy first")
    parser.add_argument(
        "--benchmarks-dir",
        type=Path,
        default=None,
        help="Optional cktir benchmarks/ directory to re-render demo schematics live",
    )
    parser.add_argument("--cktir-repo", type=Path, default=None, help="Optional why250/cktir checkout for real-world semantics dashboard")
    parser.add_argument("--serdes-repo", type=Path, default=None, help="Optional why250/serdes_sky130 checkout")
    parser.add_argument("--sg13g2-repo", type=Path, default=None, help="Optional why250/SG13G2_2.4GHz_LC_VCO_FPLL checkout")
    parser.add_argument("--overlays-dir", type=Path, default=None, help="Optional override directory for *.semantics.json overlays")
    args = parser.parse_args(argv)

    out_html = build_showcase(
        args.manifest,
        args.out_dir,
        copy_demo_dir=args.copy_demo_dir,
        benchmarks_dir=args.benchmarks_dir,
        cktir_repo=args.cktir_repo,
        serdes_repo=args.serdes_repo,
        sg13g2_repo=args.sg13g2_repo,
        overlays_dir=args.overlays_dir,
    )
    print(f"Built {out_html} ({out_html.stat().st_size:,} bytes) using cktir-flow v{__version__}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
