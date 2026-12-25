#!/usr/bin/env python3
"""8-circuit real-world flat analog/RF benchmark & 3-panel triptych evaluator (PR-M2-D)."""
from __future__ import annotations

import argparse
import html
import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from cktir.model import Module
from cktir.parser import parse_design_dict
from cktir.schematic import audit_svg_connectivity

from cktir_flow import FlowSchematicCompiler
from cktir_flow.cli import _load_modules
from cktir_flow.sketch import (
    BranchSpec,
    MarkerSpec,
    MirrorSpec,
    PlaceSpec,
    RailSpec,
    RouteSpec,
    SketchGeometryLock,
    SketchSpec,
    StubSpec,
    render_from_lockfile,
    synthesize_sketch_loop,
)
from cktir_flow.sketch.labels import count_label_collisions
from scripts._common.llm_client import make_multimodal_transport
from scripts.eval_sketch_touchstones import build_touchstone_cases, count_wire_crossings
from scripts.synthesize_sketch import run_live_synthesis
from scripts.visual_diff_check import _svg_metrics, compute_metric_deltas, render_triptych_png

BENCHMARK_NAMES: tuple[str, ...] = (
    "ahuja_ota_24dev",
    "ota_5t",
    "folded_cascode_ota",
    "strongarm_comp",
    "bandgap_startup",
    "sg13g2_lc_vco_noind",
    "sg13g2_loop_filter",
    "sky130_ldo_hv18",
)


def _build_ahuja_ota_24dev() -> tuple[Module, SketchSpec]:
    """Full 24-device folded-cascode OTA with bias network and Ahuja compensation."""
    doc = {
        "$schema": "cktir/v0.2",
        "module": "ahuja_ota_24dev",
        "ports": {
            "VDD": "inout power",
            "VSS": "inout power",
            "iref": "in signal",
            "vinn": "in signal",
            "vinp": "in signal",
            "vout": "out signal",
        },
        "devices": {
            "CBB": "cap (vbp VDD) value=2pF",
            "CBN": "cap (vcn VSS) value=2pF",
            "CBP": "cap (vcp VDD) value=5pF",
            "CC": "cap (vout net3) value=3.3pF",
            "RCN": "res (vcn net1) value=10k",
            "RCP": "res (vbp vcp) value=10k",
            "XM1": "nmos (net0 vinn net2 B=VSS) w=10u l=0.5u",
            "XM2": "nmos (net3 vinp net2 B=VSS) w=10u l=0.5u",
            "XM3": "pmos (net0 vbp VDD B=VDD) w=128u l=0.5u",
            "XM3C": "pmos (g1 vcp net0 B=VDD) w=110u l=0.5u",
            "XM4": "pmos (net3 vbp VDD B=VDD) w=128u l=0.5u",
            "XM4C": "pmos (net6 vcp net3 B=VDD) w=110u l=0.5u",
            "XM5": "nmos (net4 g1 VSS B=VSS) w=30u l=0.5u",
            "XM5C": "nmos (g1 vcn net4 B=VSS) w=18u l=0.35u",
            "XM6": "nmos (net5 g1 VSS B=VSS) w=30u l=0.5u",
            "XM6C": "nmos (net6 vcn net5 B=VSS) w=18u l=0.35u",
            "XM8": "nmos (vout net6 VSS B=VSS) w=54u l=0.3u",
            "XM9": "pmos (vout vbp VDD B=VDD) w=384u l=0.5u",
            "XMB1": "nmos (iref iref VSS B=VSS) w=24u l=0.5u",
            "XMBC": "pmos (vbp vbp VDD B=VDD) w=32u l=0.5u",
            "XMBN": "nmos (net1 net1 VSS B=VSS) w=5.2u l=0.35u",
            "XMS1": "nmos (vcp iref VSS B=VSS) w=12u l=0.5u",
            "XMS2": "pmos (vcn vbp VDD B=VDD) w=32u l=0.5u",
            "XMT": "nmos (net2 iref VSS B=VSS) w=14u l=0.5u",
        },
    }
    mod = parse_design_dict(doc).root
    assert mod is not None
    spec = SketchSpec(
        module_name="ahuja_ota_24dev",
        branches=(
            BranchSpec("bias_l", ("XMBC", "RCP", "XMS1"), axis_x=170, top_y=60, gap=40, orients=("MY", "R0", "R0")),
            BranchSpec("bias_r", ("XMS2", "RCN", "XMBN"), axis_x=270, top_y=60, gap=40, orients=("R0", "R0", "MY")),
            BranchSpec("fc_l", ("XM3", "XM3C", "XM5C", "XM5"), axis_x=440, top_y=60, gap=20, orients=("MY", "R0", "R0", "R0")),
            BranchSpec("out_col", ("XM9", "XM8"), axis_x=870, top_y=60, gap=140, orients=("R0", "R0")),
        ),
        mirrors=(
            MirrorSpec("fc_r", "fc_l", symmetry_x=580, ref_map=(("XM3", "XM4"), ("XM3C", "XM4C"), ("XM5C", "XM6C"), ("XM5", "XM6"))),
        ),
        places=(
            PlaceSpec("XMB1", "MY", at=(100, 240)),
            PlaceSpec("CBB", "R270", at=(130, 110)),
            PlaceSpec("CBP", "R270", at=(130, 190)),
            PlaceSpec("CBN", "R0", at=(320, 160)),
            PlaceSpec("XM1", "R0", at=(540, 200)),
            PlaceSpec("XM2", "MY", at=(620, 200)),
            PlaceSpec("XMT", "R0", at=(570, 260)),
            PlaceSpec("CC", "R270", at=(800, 110)),
            PlaceSpec("iref", "R0", at=(50, 220)),
            PlaceSpec("vinn", "R0", at=(500, 200)),
            PlaceSpec("vinp", "MY", at=(660, 200)),
            PlaceSpec("vout", "MY", at=(910, 190)),
        ),
        rails=(
            RailSpec("VDD", "power", y=40, x_span=(80, 890), marker_x=880, taps=(("XMBC", "S"), ("XMS2", "S"), ("XM3", "S"), ("XM4", "S"), ("XM9", "S"))),
        ),
        routes=(
            RouteSpec("iref", "direct", a=("iref", "P"), b=("XMB1", "D")),
            RouteSpec("iref", "diode", diode_ref="XMB1"),
            RouteSpec("iref", "direct", a=("XMB1", "G"), b=("XMS1", "G")),
            RouteSpec("vbp", "diode", diode_ref="XMBC"),
            RouteSpec("vbp", "direct", a=("XMBC", "G"), b=("XMS2", "G")),
            RouteSpec("vbp", "direct", a=("CBB", "P"), b=(170, 110)),
            RouteSpec("VDD", "ortho", a=("CBB", "N"), b=(110, 40)),
            RouteSpec("vcp", "direct", a=("CBP", "P"), b=(170, 190)),
            RouteSpec("vcn", "ortho", a=(270, 120), b=("CBN", "P")),
            RouteSpec("net1", "diode", diode_ref="XMBN"),
            RouteSpec("vbp", "direct", a=("XM3", "G"), b=("XM4", "G")),
            RouteSpec("net0", "ortho", a=(440, 110), b=("XM1", "D"), via=((550, 110),)),
            RouteSpec("net3", "ortho", a=(720, 110), b=("XM2", "D"), via=((610, 110),)),
            RouteSpec("net2", "trunk", axis="h", coord=230, taps=(("XM1", "S"), ("XM2", "S"), ("XMT", "D"))),
            RouteSpec("vinn", "direct", a=("vinn", "P"), b=("XM1", "G")),
            RouteSpec("vinp", "direct", a=("vinp", "P"), b=("XM2", "G")),
            RouteSpec("net3", "direct", a=(720, 110), b=("CC", "N")),
            RouteSpec("vout", "direct", a=("CC", "P"), b=(870, 110)),
            RouteSpec("vout", "direct", a=(870, 190), b=("vout", "P")),
            RouteSpec("net6", "ortho", a=(720, 170), b=("XM8", "G"), via=((810, 170), (810, 260))),
        ),
        stubs=(
            StubSpec("XMT", "G", "iref", "left", 20),
            StubSpec("XMB1", "G", "iref", "down", 10),
            StubSpec("XMBC", "D", "vbp", "left", 10),
            StubSpec("XM3", "G", "vbp", "down", 10),
            StubSpec("XM9", "G", "vbp", "left", 20),
            StubSpec("XMS1", "D", "vcp", "right", 10),
            StubSpec("XM3C", "G", "vcp", "left", 20),
            StubSpec("XM4C", "G", "vcp", "right", 20),
            StubSpec("XMS2", "D", "vcn", "right", 10),
            StubSpec("XM5C", "G", "vcn", "left", 20),
            StubSpec("XM6C", "G", "vcn", "right", 20),
            StubSpec("XM3C", "D", "g1", "right", 10),
            StubSpec("XM5", "G", "g1", "left", 20),
            StubSpec("XM6", "G", "g1", "right", 20),
        ),
        markers=(
            MarkerSpec("CBP", "N", "VDD", "power", "up", 20),
            MarkerSpec("XMB1", "S", "VSS", "ground", "down", 10),
            MarkerSpec("XMS1", "S", "VSS", "ground", "down", 10),
            MarkerSpec("XMBN", "S", "VSS", "ground", "down", 10),
            MarkerSpec("CBN", "N", "VSS", "ground", "down", 10),
            MarkerSpec("XM5", "S", "VSS", "ground", "down", 10),
            MarkerSpec("XMT", "S", "VSS", "ground", "down", 10),
            MarkerSpec("XM6", "S", "VSS", "ground", "down", 10),
            MarkerSpec("XM8", "S", "VSS", "ground", "down", 10),
        ),
    )
    return mod, spec


def _build_sg13g2_lc_vco_noind(sg13g2_repo: Path | None = None) -> tuple[Module, SketchSpec]:
    """Clean-room inductorless complementary cross-coupled VCO core (or optional repo load)."""
    if sg13g2_repo is not None:
        for cand in sorted(sg13g2_repo.rglob("*vco*noind*.sp")):
            try:
                _, loaded, _ = _load_modules(cand, subckt=None, pdk="ihp_sg13g2")
                if loaded is not None:
                    return loaded, SketchSpec(module_name=loaded.name)
            except Exception:
                pass
    doc = {
        "$schema": "cktir/v0.2",
        "module": "sg13g2_lc_vco_noind",
        "ports": {"VDD": "inout power", "VSS": "inout power", "vop": "out signal", "von": "out signal", "vb": "in signal"},
        "devices": {
            "MP1": "pmos (vop von VDD B=VDD) w=8u l=130n",
            "MP2": "pmos (von vop VDD B=VDD) w=8u l=130n",
            "M1": "nmos (vop von tail B=VSS) w=4u l=130n",
            "M2": "nmos (von vop tail B=VSS) w=4u l=130n",
            "C1": "cap (vop von) value=500fF",
            "MT": "nmos (tail vb VSS B=VSS) w=6u l=260n",
        },
    }
    mod = parse_design_dict(doc).root
    assert mod is not None
    spec = SketchSpec(
        module_name="sg13g2_lc_vco_noind",
        branches=(BranchSpec("left", ("MP1", "M1"), axis_x=100, top_y=60, gap=20, orients=("R0", "R0")),),
        mirrors=(MirrorSpec("right", "left", symmetry_x=170, ref_map=(("MP1", "MP2"), ("M1", "M2"))),),
        places=(PlaceSpec("C1", "R90", at=(170, 100)), PlaceSpec("MT", "R0", at=(160, 200))),
        rails=(RailSpec("VDD", "power", y=20, x_span=(70, 270), marker_x=170, taps=(("MP1", "S"), ("MP2", "S"))),),
        routes=(
            RouteSpec("vop", "direct", a=("MP1", "D"), b=("M1", "D")),
            RouteSpec("von", "direct", a=("MP2", "D"), b=("M2", "D")),
            RouteSpec("vop", "direct", a=("MP1", "D"), b=("C1", "P")),
            RouteSpec("von", "direct", a=("C1", "N"), b=("MP2", "D")),
            RouteSpec("tail", "trunk", axis="h", coord=170, taps=(("M1", "S"), ("M2", "S"), ("MT", "D"))),
        ),
        stubs=(
            StubSpec("MP1", "G", "von", "left", 20),
            StubSpec("M1", "G", "von", "left", 20),
            StubSpec("MP2", "G", "vop", "right", 20),
            StubSpec("M2", "G", "vop", "right", 20),
            StubSpec("M1", "D", "vop", "right", 20),
            StubSpec("M2", "D", "von", "left", 20),
            StubSpec("MT", "G", "vb", "left", 20),
        ),
        markers=(MarkerSpec("MT", "S", "VSS", "ground", "down", 10),),
    )
    return mod, spec


def build_benchmark_cases(sg13g2_repo: Path | None = None) -> list[tuple[str, Module, SketchSpec]]:
    """Build the 8 non-blind flat analog/RF benchmark cases."""
    ts_map = {name: (mod, spec) for name, mod, spec in build_touchstone_cases()}
    cases: list[tuple[str, Module, SketchSpec]] = []
    for name in BENCHMARK_NAMES:
        if name == "ahuja_ota_24dev":
            mod, spec = _build_ahuja_ota_24dev()
        elif name == "sg13g2_lc_vco_noind":
            mod, spec = _build_sg13g2_lc_vco_noind(sg13g2_repo)
        else:
            mod, spec = ts_map[name]
        cases.append((name, mod, spec))
    return cases


def _area_utilization(lock: SketchGeometryLock) -> float:
    vx, vy, vw, vh = lock.viewbox
    if vw <= 0 or vh <= 0:
        xs = [c for e in lock.elements for c in (e.keepout[0], e.keepout[2])]
        ys = [c for e in lock.elements for c in (e.keepout[1], e.keepout[3])]
        if not xs or not ys:
            return 0.0
        vw = max(1, max(xs) - min(xs) + 48)
        vh = max(1, max(ys) - min(ys) + 48)
    dev_area = sum(max(0, e.keepout[2] - e.keepout[0]) * max(0, e.keepout[3] - e.keepout[1]) for e in lock.elements)
    return round(dev_area / max(1.0, float(vw * vh)), 4)


def _write_gallery_html(out_path: Path, summary: dict[str, Any], rows: list[dict[str, Any]], svgs: dict[str, tuple[str, str, str]]) -> None:
    cards: list[str] = []
    for r in rows:
        name = r["name"]
        auto_svg, sem_svg, sk_svg = svgs[name]
        cards.append(
            f"<section class='card'><h2>{html.escape(name)} "
            f"<span class='meta'>({r['devices']} dev | audit={'PASS' if r['svg_audit_passed'] else 'FAIL'} "
            f"| viols={r['violations']} | lock={r['lockfile_rerender_ms']:.2f}ms | util={r['area_utilization']:.2f})</span></h2>"
            f"<div class='grid'>"
            f"<div><h3>Legacy Auto</h3><div class='pane'>{auto_svg}</div></div>"
            f"<div><h3>Legacy Semantics/Plan</h3><div class='pane'>{sem_svg}</div></div>"
            f"<div><h3>Sketch (textbook-v1)</h3><div class='pane'>{sk_svg}</div></div>"
            f"</div></section>"
        )
    doc = (
        "<!doctype html><html><head><meta charset='utf-8'><title>Sketch M2 3-Panel Triptych Gallery</title>"
        "<style>body{font-family:system-ui,sans-serif;margin:24px;background:#f8fafc;color:#0f172a}"
        ".card{background:#fff;border:1px solid #cbd5e1;border-radius:10px;padding:16px;margin-bottom:20px}"
        ".meta{font-size:13px;font-weight:500;color:#475569}.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}"
        ".pane{border:1px solid #e2e8f0;border-radius:6px;padding:8px;overflow:auto;background:#fff}"
        ".pane svg{max-width:100%;height:auto;display:block}</style></head><body>"
        f"<h1>Milestone M2 Benchmark Gallery ({html.escape(summary['mode'])} mode — {summary['passed_count']}/{summary['total_count']} PASS)</h1>"
        + "".join(cards)
        + "</body></html>"
    )
    out_path.write_text(doc, encoding="utf-8")


def run_benchmark(
    *,
    mode: str = "fixture",
    out_dir: Path,
    sg13g2_repo: Path | None = None,
    llm_transport: Callable[[list[dict[str, Any]]], str] | None = None,
    max_repairs: int = 3,
) -> dict[str, Any]:
    """Run the 8-circuit 3-panel triptych benchmark and write JSON/PNG/HTML artifacts."""
    out_dir.mkdir(parents=True, exist_ok=True)
    compiler = FlowSchematicCompiler()
    cases = build_benchmark_cases(sg13g2_repo)

    rows: list[dict[str, Any]] = []
    svgs: dict[str, tuple[str, str, str]] = {}

    for name, mod, fixture_spec in cases:
        auto_svg = compiler.compile(mod).svg
        sem_svg = compiler.compile(mod, use_cktir_semantics=True).svg

        if mode == "fixture":
            lock, compiled, viols = synthesize_sketch_loop(
                mod, lambda _p, _s=fixture_spec: _s, max_repairs=0, check_port_terminals=True,
            )
            attempts = 1
            audit = audit_svg_connectivity(compiled, mod)
        else:
            if llm_transport is None:
                raise RuntimeError("Live mode requires an LLM transport.")
            res = run_live_synthesis(mod, llm_transport=llm_transport, max_repairs=max_repairs)
            lock, compiled, viols, attempts, audit = (
                res["lock"], res["compiled"], res["violations"], res["attempts"], res["audit"]
            )

        lock_path = out_dir / f"{name}.geom.json"
        lock_path.write_text(json.dumps(lock.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        rerender_ms = 0.0
        if not viols:
            _ = render_from_lockfile(mod, lock_path)  # warm-up
            samples_ms: list[float] = []
            for _ in range(5):
                t0 = time.perf_counter()
                _ = render_from_lockfile(mod, lock_path)
                samples_ms.append((time.perf_counter() - t0) * 1000.0)
            rerender_ms = round(min(samples_ms), 2)

        triptych_png = out_dir / f"{name}_triptych.png"
        deltas = compute_metric_deltas(_svg_metrics(sem_svg), _svg_metrics(compiled.svg))
        png_ok = render_triptych_png(
            sem_svg,
            compiled.svg,
            triptych_png,
            ref_svg=auto_svg,
            title=f"{name} ({len(mod.devices)} dev)",
            deltas=deltas,
        )
        ll_ov, lw_hits = count_label_collisions(lock, lock.labels, port_nets=frozenset(mod.ports))
        crossings = count_wire_crossings(lock)
        passed = (len(viols) == 0) and bool(audit.passed)
        rows.append(
            {
                "name": name,
                "devices": len(mod.devices),
                "attempts": attempts,
                "repair_turns": max(0, attempts - 1),
                "first_pass": passed and attempts == 1,
                "passed": passed,
                "violations": len(viols),
                "svg_audit_passed": bool(audit.passed),
                "crossings": crossings,
                "label_label_overlaps": ll_ov,
                "label_wire_hits": lw_hits,
                "area_utilization": _area_utilization(lock),
                "lockfile_rerender_ms": rerender_ms,
                "triptych_png": str(triptych_png) if png_ok else None,
            }
        )
        svgs[name] = (auto_svg, sem_svg, compiled.svg)

    total = len(rows)
    first_pass_cnt = sum(1 for r in rows if r["first_pass"])
    passed_cnt = sum(1 for r in rows if r["passed"])
    summary: dict[str, Any] = {
        "mode": mode,
        "total_count": total,
        "passed_count": passed_cnt,
        "first_pass_rate": round(first_pass_cnt / max(1, total), 4),
        "post_repair_pass_rate": round(passed_cnt / max(1, total), 4),
        "max_lockfile_rerender_ms": max((r["lockfile_rerender_ms"] for r in rows), default=0.0),
        "total_crossings": sum(r["crossings"] for r in rows),
        "total_label_label_overlaps": sum(r["label_label_overlaps"] for r in rows),
        "total_label_wire_hits": sum(r["label_wire_hits"] for r in rows),
        "rows": rows,
    }
    (out_dir / "benchmark_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    _write_gallery_html(out_dir / "triptych_gallery.html", summary, rows, svgs)
    return summary


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="8-circuit Sketch M2 benchmark & 3-panel triptych evaluator.")
    p.add_argument("--mode", default="fixture", choices=["fixture", "live"], help="Evaluation mode (default: fixture).")
    p.add_argument("--out-dir", type=Path, required=True, help="Output directory for triptychs, JSON summary, and HTML gallery.")
    p.add_argument("--provider", default="auto", choices=["auto", "gemini", "openai"], help="LLM provider for live mode.")
    p.add_argument("--model", default=None, help="LLM model name override for live mode.")
    p.add_argument("--base-url", default=None, help="API base URL override for live mode.")
    p.add_argument("--max-repairs", type=int, default=3, help="Max bounded repair turns in live mode.")
    p.add_argument("--sg13g2-repo", type=Path, default=None, help="Optional local SG13G2 repo path for sg13g2_lc_vco_noind.")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    transport = (
        make_multimodal_transport(provider=args.provider, base_url=args.base_url, model=args.model)
        if args.mode == "live"
        else None
    )
    summary = run_benchmark(
        mode=args.mode,
        out_dir=args.out_dir,
        sg13g2_repo=args.sg13g2_repo,
        llm_transport=transport,
        max_repairs=args.max_repairs,
    )
    print(
        f"M2 benchmark ({summary['mode']}): {summary['passed_count']}/{summary['total_count']} PASS "
        f"| first_pass={summary['first_pass_rate']*100:.1f}% | max_lock_ms={summary['max_lockfile_rerender_ms']:.2f}ms"
    )
    return 0 if summary["passed_count"] == summary["total_count"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
