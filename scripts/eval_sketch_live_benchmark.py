#!/usr/bin/env python3
"""Real-world flat analog/RF benchmark & 3-panel triptych evaluator (core8 + analog12plus, v2)."""
from __future__ import annotations

import argparse
import html
import json
import random
import statistics
import time
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from cktir.model import Module
from cktir.parser import parse_design_dict
from cktir.schematic import audit_svg_connectivity

from cktir_flow import FlowSchematicCompiler
from cktir_flow.cli import _load_modules
from cktir_flow.layer_a.bus import fold_module_arrays
from cktir_flow.sketch import (
    BranchSpec,
    MarkerSpec,
    MirrorSpec,
    PlaceSpec,
    RailSpec,
    RouteSpec,
    SketchSpec,
    StubSpec,
    audit_sketch_aesthetics,
    audit_sketch_lock,
    build_auto_sketch_spec,
    compute_sketch_area_utilization,
    render_from_lockfile,
    run_agentic_sketch_synthesis,
    sketch_spec_from_dict,
    synthesize_sketch_loop,
)
from cktir_flow.sketch.guard import find_tier1_signal_stub_abuse
from cktir_flow.sketch.labels import count_label_collisions
from cktir_flow.sketch.virtual_fold import classify_rails
from scripts._common.llm_client import make_multimodal_transport
from scripts._common.razavi_parity_cases import build_razavi_parity_cases
from scripts.eval_sketch_touchstones import build_touchstone_cases, count_wire_crossings
from scripts.visual_diff_check import _svg_metrics, compute_metric_deltas, render_triptych_png

SUMMARY_SCHEMA_V2 = "cktir-flow-sketch-live-benchmark/v2"
SIGNOFF_SEED = 20261226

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

# 9 non-blind 12-53 device real circuits from M17 Section 3.3
ANALOG12PLUS_SPECS: tuple[tuple[str, str, bool], ...] = (
    ("06_fully_diff_ota_cmfb", "analog_ip/06_fully_diff_ota_cmfb.ckt.json", False),
    ("08_bandgap_ref", "analog_ip/08_bandgap_ref.ckt.json", False),
    ("sar_clk_gen", "sar_adc/sar_clk_gen.ckt.json", True),
    ("sar_bit_slice", "sar_adc/sar_bit_slice.ckt.json", True),
    ("CHARGE_PUMP", "sg13g2:CHARGE_PUMP", False),
    ("ahuja_ota_24dev", "builtin:ahuja_ota_24dev", False),
    ("sar_seq_stage", "sar_adc/sar_seq_stage.ckt.json", True),
    ("LC_VCO", "sg13g2:LC_VCO", False),
    ("BANDGAP_REF", "sg13g2:BANDGAP_REF", True),
)


def _compute_tier1_routed_ratio(mod: Module, lock: Any) -> float:
    """Return fraction of Tier-1 (2..4 pin non-rail) signal nets continuously routed in ``lock``."""
    folded = fold_module_arrays(mod)
    pwr, gnd = classify_rails(folded)
    rails = pwr | gnd
    net_counts: dict[str, int] = defaultdict(int)
    for dev in folded.devices.values():
        for net in dev.pins.values():
            if net not in rails:
                net_counts[net] += 1
    for inst in folded.instances.values():
        for net in inst.pin_bindings.values():
            if net not in rails:
                net_counts[net] += 1
    t1_total = sum(1 for c in net_counts.values() if 2 <= c <= 4)
    if t1_total == 0:
        return 1.0
    abused = len(find_tier1_signal_stub_abuse(folded, lock))
    return round(max(0.0, (t1_total - abused) / t1_total), 4)


def _compute_aspect_ratio(lock: Any) -> float:
    vb = getattr(lock, "viewbox", (0, 0, 0, 0))
    if vb[2] > vb[0] and vb[3] > vb[1]:
        w, h = float(vb[2] - vb[0]), float(vb[3] - vb[1])
    elif lock.elements:
        min_x = min(e.keepout[0] for e in lock.elements)
        min_y = min(e.keepout[1] for e in lock.elements)
        max_x = max(e.keepout[2] for e in lock.elements)
        max_y = max(e.keepout[3] for e in lock.elements)
        w = max(1.0, float(max_x - min_x + 48))
        h = max(1.0, float(max_y - min_y + 48))
    else:
        return 1.0
    return round(max(w / h, h / w), 3)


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
            BranchSpec("fc_l", ("XM3", "XM3C", "XM5C", "XM5"), axis_x=440, top_y=60, gap=20, orients=("MY", "R0", "R0", "MY")),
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
            PlaceSpec("XM1", "R0", at=(530, 170)),
            PlaceSpec("XM2", "MY", at=(630, 170)),
            PlaceSpec("XMT", "R0", at=(570, 220)),
            PlaceSpec("CC", "R270", at=(800, 110)),
            PlaceSpec("iref", "R0", at=(50, 220)),
            PlaceSpec("vinn", "R0", at=(490, 170)),
            PlaceSpec("vinp", "MY", at=(670, 170)),
            PlaceSpec("vout", "MY", at=(910, 190)),
        ),
        rails=(
            RailSpec("VDD", "power", y=40, x_span=(80, 890), marker_x=880, taps=(("XMBC", "S"), ("XMS2", "S"), ("XM3", "S"), ("XM4", "S"), ("XM9", "S"))),
            RailSpec(
                "VSS",
                "ground",
                y=290,
                x_span=(80, 890),
                marker_x=880,
                taps=(("XMB1", "S"), ("XMS1", "S"), ("XMBN", "S"), ("CBN", "N"), ("XM5", "S"), ("XM6", "S"), ("XM8", "S")),
            ),
        ),
        markers=(MarkerSpec("XMT", "S", "VSS", "ground", "down", 10),),
        routes=(
            RouteSpec("iref", "direct", a=("iref", "P"), b=("XMB1", "D")),
            RouteSpec("iref", "diode", diode_ref="XMB1"),
            RouteSpec("iref", "direct", a=("XMB1", "G"), b=("XMS1", "G")),
            RouteSpec("vbp", "diode", diode_ref="XMBC"),
            RouteSpec("vbp", "direct", a=("XMBC", "G"), b=("XMS2", "G")),
            RouteSpec("vbp", "direct", a=("CBB", "P"), b=(170, 110)),
            RouteSpec("VDD", "ortho", a=("CBB", "N"), b=(110, 40)),
            RouteSpec("VDD", "ortho", a=("CBP", "N"), b=(80, 40), via=((80, 190),)),
            RouteSpec("vcp", "direct", a=("CBP", "P"), b=(170, 190)),
            RouteSpec("vcn", "ortho", a=(270, 120), b=("CBN", "P")),
            RouteSpec("net1", "diode", diode_ref="XMBN"),
            RouteSpec("vbp", "direct", a=("XM3", "G"), b=("XM4", "G")),
            RouteSpec("net0", "ortho", a=(440, 110), b=("XM1", "D"), via=((540, 110),)),
            RouteSpec("net3", "ortho", a=(720, 110), b=("XM2", "D"), via=((620, 110),)),
            RouteSpec("net2", "trunk", axis="h", coord=200, taps=(("XM1", "S"), ("XM2", "S"), ("XMT", "D"))),
            RouteSpec("vinn", "direct", a=("vinn", "P"), b=("XM1", "G")),
            RouteSpec("vinp", "direct", a=("vinp", "P"), b=("XM2", "G")),
            RouteSpec("net3", "direct", a=(720, 110), b=("CC", "N")),
            RouteSpec("vout", "direct", a=("CC", "P"), b=(870, 110)),
            RouteSpec("vout", "direct", a=(870, 190), b=("vout", "P")),
            RouteSpec("net6", "ortho", a=(720, 170), b=("XM8", "G"), via=((810, 170), (810, 260))),
            RouteSpec("g1", "ortho", a=("XM3C", "D"), b=("XM5", "G"), via=((470, 160),)),
            RouteSpec("g1", "direct", a=("XM5", "G"), b=("XM6", "G")),
        ),
        stubs=(
            StubSpec("XMT", "G", "iref", "left", 20, show_port_circle=False),
            StubSpec("XMB1", "G", "iref", "down", 20, show_port_circle=False),
            StubSpec("XMBC", "D", "vbp", "right", 20),
            StubSpec("XM3", "G", "vbp", "down", 20),
            StubSpec("XM9", "G", "vbp", "left", 20),
            StubSpec("XMS1", "D", "vcp", "right", 20),
            StubSpec("XM3C", "G", "vcp", "left", 20),
            StubSpec("XM4C", "G", "vcp", "right", 20),
            StubSpec("XMS2", "D", "vcn", "right", 20),
            StubSpec("XM5C", "G", "vcn", "left", 20),
            StubSpec("XM6C", "G", "vcn", "right", 20),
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
            StubSpec("MP1", "G", "von", "left", 20, show_port_circle=False),
            StubSpec("M1", "G", "von", "left", 20, show_port_circle=False),
            StubSpec("MP2", "G", "vop", "right", 20, show_port_circle=False),
            StubSpec("M2", "G", "vop", "right", 20, show_port_circle=False),
            StubSpec("M1", "D", "vop", "right", 20),
            StubSpec("M2", "D", "von", "left", 20),
            StubSpec("MT", "G", "vb", "left", 20),
        ),
        markers=(MarkerSpec("MT", "S", "VSS", "ground", "down", 10),),
    )
    return mod, spec


def build_benchmark_cases(sg13g2_repo: Path | None = None) -> list[tuple[str, Module, SketchSpec]]:
    """Build the 8 non-blind flat analog/RF benchmark cases (``core8``)."""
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


def build_analog12plus_cases(
    *,
    cktir_repo: Path | None = None,
    sg13g2_repo: Path | None = None,
) -> list[tuple[str, Module, SketchSpec, bool]]:
    """Build the 9 non-blind 12-53 device ``analog12plus`` suite ``[(name, mod, fixture_spec, rec_auto_fold)]``."""
    repo_root = Path(__file__).resolve().parent.parent
    sg_lock_dir = repo_root / "benchmarks" / "sketch_sg13g2"
    cases: list[tuple[str, Module, SketchSpec, bool]] = []

    sg_tasks: dict[str, dict[str, Any]] = {}
    sg_src_libs: list[str] = []
    if cktir_repo is not None and sg13g2_repo is not None:
        sources_p = cktir_repo / "benchmarks" / "external_rf" / "sources.json"
        if sources_p.is_file():
            sources = json.loads(sources_p.read_text(encoding="utf-8"))
            sg_src = next((s for s in sources.get("sources", []) if s.get("id") == "sg13g2_2p4ghz_lc_vco_fpll"), None)
            if sg_src is not None:
                sg_src_libs = [str(x) for x in sg_src.get("lib_paths", [])]
                for t in sg_src.get("tasks", []):
                    sg_tasks[str(t["top_module"])] = t

    for name, src_ref, rec_fold in ANALOG12PLUS_SPECS:
        if src_ref == "builtin:ahuja_ota_24dev":
            mod, spec = _build_ahuja_ota_24dev()
            cases.append((name, mod, spec, rec_fold))
            continue
        if src_ref.startswith("sg13g2:"):
            top_mod = src_ref.split(":", 1)[1]
            if sg13g2_repo is None or top_mod not in sg_tasks:
                continue
            from scripts.eval_real_world_semantics import _load_task_raw_module

            task = sg_tasks[top_mod]
            libs = sg_src_libs + [str(x) for x in task.get("lib_paths", [])]
            raw = _load_task_raw_module(sg13g2_repo, str(task["spice_path"]), top_mod, libs)
            mod = parse_design_dict(raw).root
            assert mod is not None
            spec_p = sg_lock_dir / f"{top_mod}.sketch.json"
            spec = (
                sketch_spec_from_dict(json.loads(spec_p.read_text(encoding="utf-8")))
                if spec_p.is_file()
                else build_auto_sketch_spec(mod)
            )
            cases.append((name, mod, spec, rec_fold))
            continue
        if cktir_repo is not None:
            ckt_p = cktir_repo / "benchmarks" / src_ref
            if ckt_p.is_file():
                mod = parse_design_dict(json.loads(ckt_p.read_text(encoding="utf-8"))).root
                assert mod is not None
                cases.append((name, mod, build_auto_sketch_spec(mod), rec_fold))
    return cases


def _select_visual_signoff_pairs(rows: list[dict[str, Any]], *, seed: int = SIGNOFF_SEED) -> dict[str, Any]:
    """Select largest improvement, worst regression/smallest gain, and 1 seeded random non-blind circuit."""
    if not rows:
        return {}
    by_gain = sorted(rows, key=lambda r: (float(r.get("area_utilization", 0.0)), -int(r.get("violations", 0)), r["name"]))
    best = by_gain[-1]
    worst = by_gain[0]
    rng = random.Random(seed)
    picked = rng.choice(rows)
    return {
        "largest_improvement": {"name": best["name"], "metric": f"area_utilization={best['area_utilization']}", "seed": seed},
        "worst_regression_or_smallest_gain": {"name": worst["name"], "metric": f"area_utilization={worst['area_utilization']}", "seed": seed},
        "seeded_random_non_blind": {"name": picked["name"], "metric": f"area_utilization={picked['area_utilization']}", "seed": seed},
    }


def _write_gallery_html(out_path: Path, summary: dict[str, Any], rows: list[dict[str, Any]], svgs: dict[str, tuple[str, str, str]]) -> None:
    cards: list[str] = []
    for r in rows:
        name = r["name"]
        auto_svg, sem_svg, sk_svg = svgs[name]
        cards.append(
            f"<section class='card'><h2>{html.escape(name)} "
            f"<span class='meta'>({r['devices']} dev | audit={'PASS' if r['svg_audit_passed'] else 'FAIL'} "
            f"| viols={r['violations']} | t1={r['tier1_routed_ratio']*100:.0f}% "
            f"| lock={r['lockfile_rerender_ms']:.2f}ms | util={r['area_utilization']:.2f})</span></h2>"
            f"<div class='grid'>"
            f"<div><h3>Legacy Auto</h3><div class='pane'>{auto_svg}</div></div>"
            f"<div><h3>Legacy Semantics/Plan</h3><div class='pane'>{sem_svg}</div></div>"
            f"<div><h3>Sketch (textbook-v1)</h3><div class='pane'>{sk_svg}</div></div>"
            f"</div></section>"
        )
    doc = (
        "<!doctype html><html><head><meta charset='utf-8'><title>Sketch Benchmark 3-Panel Triptych Gallery</title>"
        "<style>body{font-family:system-ui,sans-serif;margin:24px;background:#f8fafc;color:#0f172a}"
        ".card{background:#fff;border:1px solid #cbd5e1;border-radius:10px;padding:16px;margin-bottom:20px}"
        ".meta{font-size:13px;font-weight:500;color:#475569}.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}"
        ".pane{border:1px solid #e2e8f0;border-radius:6px;padding:8px;overflow:auto;background:#fff}"
        ".pane svg{max-width:100%;height:auto;display:block}</style></head><body>"
        f"<h1>Sketch Benchmark Gallery ({html.escape(summary['suite'])} / {html.escape(summary['mode'])} — {summary['passed_count']}/{summary['total_count']} PASS)</h1>"
        + "".join(cards)
        + "</body></html>"
    )
    out_path.write_text(doc, encoding="utf-8")



def compute_m17_m18_delta(baseline: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    """Compute quantitative M17-vs-M18 delta metrics for aggregate and matched circuits."""
    keys = (
        "first_pass_rate",
        "post_repair_pass_rate",
        "tier1_routed_ratio",
        "median_area_utilization",
        "max_aspect_ratio",
        "total_crossings",
        "max_lockfile_rerender_ms",
    )
    agg: dict[str, dict[str, float]] = {}
    for k in keys:
        if k in baseline and k in current:
            b, c = float(baseline[k]), float(current[k])
            agg[k] = {"m17": round(b, 4), "m18": round(c, 4), "delta": round(c - b, 4)}
    b_rows = {r["name"]: r for r in baseline.get("rows", []) if "name" in r}
    per_circuit: dict[str, dict[str, float]] = {}
    for r in current.get("rows", []):
        name = r.get("name")
        if name in b_rows:
            br = b_rows[name]
            per_circuit[name] = {
                "util_delta": round(float(r.get("area_utilization", 0.0)) - float(br.get("area_utilization", 0.0)), 4),
                "aspect_delta": round(float(r.get("aspect_ratio", 0.0)) - float(br.get("aspect_ratio", 0.0)), 3),
                "crossings_delta": int(r.get("crossings", 0)) - int(br.get("crossings", 0)),
            }
    return {"aggregate": agg, "per_circuit": per_circuit}

def run_benchmark(
    *,
    mode: str = "fixture",
    suite: str = "core8",
    out_dir: Path,
    cktir_repo: Path | None = None,
    sg13g2_repo: Path | None = None,
    llm_transport: Callable[[list[dict[str, Any]]], str] | None = None,
    vlm_transport: Callable[[list[dict[str, Any]]], str] | None = None,
    max_repairs: int = 3,
    auto_fold: bool = False,
    max_vlm_rounds: int = 0,
    strict_continuity: bool = True,
    provider: str = "fixture",
    model: str = "fixture",
    temperature: float = 0.0,
    workers: int = 1,
    use_seed_skeleton: bool = True,
    baseline_summary: Path | None = None,
) -> dict[str, Any]:
    """Run the 3-panel triptych benchmark (``core8``, ``analog12plus``, or ``all``) and emit v2 artifacts."""
    out_dir.mkdir(parents=True, exist_ok=True)
    compiler = FlowSchematicCompiler()

    case_tuples: list[tuple[str, Module, SketchSpec, bool]] = []
    if suite in ("core8", "all"):
        case_tuples.extend((n, m, s, False) for n, m, s in build_benchmark_cases(sg13g2_repo))
    if suite in ("analog12plus", "all"):
        seen = {n for n, _, _, _ in case_tuples}
        for item in build_analog12plus_cases(cktir_repo=cktir_repo, sg13g2_repo=sg13g2_repo):
            if item[0] not in seen:
                case_tuples.append(item)
    if suite in ("razavi_parity", "all"):
        seen = {n for n, _, _, _ in case_tuples}
        for item in build_razavi_parity_cases():
            if item[0] not in seen:
                case_tuples.append(item)

    def _run_one(item: tuple[str, Module, SketchSpec, bool]) -> tuple[dict[str, Any], tuple[str, str, str]]:
        name, mod, fixture_spec, rec_fold = item
        t_start = time.perf_counter()
        auto_svg = compiler.compile(mod).svg
        sem_svg = compiler.compile(mod, use_cktir_semantics=True).svg
        folded_summary: dict[str, int] = {}
        vlm_rounds = 0
        vlm_accepted = 0
        vlm_errors: list[str] = []
        vlm_skipped_reason = "disabled" if mode == "fixture" else "" 
        active_mod = mod

        if mode == "fixture":
            lock, compiled, viols = synthesize_sketch_loop(
                mod,
                lambda _p, _s=fixture_spec: _s,
                max_repairs=0,
                check_port_terminals=True,
            )
            if strict_continuity and not viols:
                viols = audit_sketch_lock(
                    mod, lock, check_port_terminals=True, check_signal_continuity=True
                )
            attempts = 1
            audit = audit_svg_connectivity(compiled, mod)
        else:
            if llm_transport is None:
                raise RuntimeError("Live mode requires an LLM transport.")
            use_fold = bool(auto_fold and rec_fold) if suite == "analog12plus" else bool(auto_fold)
            res = run_agentic_sketch_synthesis(
                mod,
                llm_transport=llm_transport,
                vlm_transport=vlm_transport,
                max_repairs=max_repairs,
                vlm_polish=(max_vlm_rounds > 0),
                max_vlm_rounds=max_vlm_rounds,
                auto_fold=use_fold,
                check_signal_continuity=strict_continuity,
            )
            lock = res["lock"]
            compiled = res["compiled"]
            viols = res["violations"]
            attempts = int(res["attempts"])
            audit = res["audit"]
            active_mod = res.get("module", mod)
            folded_summary = {k: int(v) for k, v in dict(res.get("folded_summary", {})).items() if int(v) > 0}
            vlm_tel = dict(res.get("vlm_telemetry", {}))
            vlm_rounds = int(vlm_tel.get("rounds", 0))
            vlm_accepted = int(vlm_tel.get("accepted_patches", 0))
            vlm_errors = [str(e) for e in vlm_tel.get("errors", [])]
            vlm_skipped_reason = str(vlm_tel.get("skipped_reason", ""))
            if vlm_rounds == 0 and not vlm_skipped_reason:
                if max_vlm_rounds <= 0 or vlm_transport is None:
                    vlm_skipped_reason = "disabled"
                elif viols:
                    vlm_skipped_reason = "initial_violations"
                elif not audit.passed:
                    vlm_skipped_reason = "svg_audit_failed"
                else:
                    vlm_skipped_reason = "done_by_vlm" 

        lock_path = out_dir / f"{name}.geom.json"
        lock_path.write_text(json.dumps(lock.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        rerender_ms = 0.0
        if not viols:
            _ = render_from_lockfile(active_mod, lock_path)  # warm-up
            samples_ms: list[float] = []
            for _ in range(5):
                t0 = time.perf_counter()
                _ = render_from_lockfile(active_mod, lock_path)
                samples_ms.append((time.perf_counter() - t0) * 1000.0)
            rerender_ms = round(min(samples_ms), 2)

        triptych_png = out_dir / f"{name}_triptych.png"
        deltas = compute_metric_deltas(_svg_metrics(sem_svg), _svg_metrics(compiled.svg))
        png_ok = render_triptych_png(
            sem_svg,
            compiled.svg,
            triptych_png,
            ref_svg=auto_svg,
            title=f"{name} ({len(mod.devices) + len(mod.instances)} dev)",
            deltas=deltas,
        )
        ll_ov, lw_hits = count_label_collisions(lock, lock.labels, port_nets=frozenset(active_mod.ports))
        crossings = count_wire_crossings(lock)
        warns = audit_sketch_aesthetics(active_mod, lock)
        t1_ratio = _compute_tier1_routed_ratio(active_mod, lock)
        area_util = compute_sketch_area_utilization(lock)
        aspect_ratio = _compute_aspect_ratio(lock)
        passed = (len(viols) == 0) and bool(audit.passed)
        row = {
            "name": name,
            "devices": len(mod.devices) + len(mod.instances),
            "attempts": attempts,
            "repair_turns": max(0, attempts - 1),
            "first_pass": passed and attempts == 1,
            "passed": passed,
            "violations": len(viols),
            "aesthetic_warnings": len(warns),
            "svg_audit_passed": bool(audit.passed),
            "tier1_routed_ratio": t1_ratio,
            "crossings": crossings,
            "label_label_overlaps": ll_ov,
            "label_wire_hits": lw_hits,
            "area_utilization": area_util,
            "aspect_ratio": aspect_ratio,
            "lockfile_rerender_ms": rerender_ms,
            "virtual_cells_folded": folded_summary,
            "vlm_rounds": vlm_rounds,
            "vlm_accepted_patches": vlm_accepted,
            "vlm_errors": vlm_errors,
            "vlm_skipped_reason": vlm_skipped_reason,
            "elapsed_s": round(time.perf_counter() - t_start, 2),
            "triptych_png": str(triptych_png) if png_ok else None,
        }
        print(
            f"  [{name:24s}] dev={row['devices']:2d} att={attempts} V={row['violations']} W={row['aesthetic_warnings']} "
            f"SVS={row['svg_audit_passed']} t1={t1_ratio:.2f} vlm={vlm_rounds}/{vlm_accepted} {row['elapsed_s']:.1f}s",
            flush=True,
        )
        return row, (auto_svg, sem_svg, compiled.svg)

    if workers > 1 and len(case_tuples) > 1:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            results = list(ex.map(_run_one, case_tuples))
    else:
        results = [_run_one(item) for item in case_tuples]
    rows = [r for r, _ in results]
    svgs = {r["name"]: s for r, s in results}

    total = len(rows)
    first_pass_cnt = sum(1 for r in rows if r["first_pass"])
    passed_cnt = sum(1 for r in rows if r["passed"])
    agg_t1 = round(sum(r["tier1_routed_ratio"] for r in rows) / max(1, total), 4)
    med_util = round(statistics.median(r["area_utilization"] for r in rows), 4) if rows else 0.0
    max_ar = max((r["aspect_ratio"] for r in rows), default=0.0)

    summary: dict[str, Any] = {
        "schema": SUMMARY_SCHEMA_V2,
        "mode": mode,
        "suite": suite,
        "provider": provider,
        "model": model,
        "temperature": float(temperature),
        "auto_fold": bool(auto_fold),
        "max_repairs": int(max_repairs),
        "max_vlm_rounds": int(max_vlm_rounds),
        "strict_continuity": bool(strict_continuity),
        "use_seed_skeleton": bool(use_seed_skeleton),
        "total_count": total,
        "passed_count": passed_cnt,
        "first_pass_rate": round(first_pass_cnt / max(1, total), 4),
        "post_repair_pass_rate": round(passed_cnt / max(1, total), 4),
        "tier1_routed_ratio": agg_t1,
        "median_area_utilization": med_util,
        "max_aspect_ratio": max_ar,
        "max_lockfile_rerender_ms": max((r["lockfile_rerender_ms"] for r in rows), default=0.0),
        "total_crossings": sum(r["crossings"] for r in rows),
        "total_label_label_overlaps": sum(r["label_label_overlaps"] for r in rows),
        "total_label_wire_hits": sum(r["label_wire_hits"] for r in rows),
        "rows": rows,
        "visual_signoff_pairs": _select_visual_signoff_pairs(rows),
    }
    if baseline_summary is not None and baseline_summary.is_file():
        base_data = json.loads(baseline_summary.read_text(encoding="utf-8"))
        summary["m17_vs_m18_delta"] = compute_m17_m18_delta(base_data, summary)
    payload_text = json.dumps(summary, indent=2, ensure_ascii=False) + "\n"
    (out_dir / "benchmark_summary.json").write_text(payload_text, encoding="utf-8")
    (out_dir / "live_benchmark_summary.json").write_text(payload_text, encoding="utf-8")
    _write_gallery_html(out_dir / "triptych_gallery.html", summary, rows, svgs)
    return summary


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Sketch benchmark & 3-panel triptych evaluator (core8 / analog12plus).")
    p.add_argument("--mode", default="fixture", choices=["fixture", "live"], help="Evaluation mode (default: fixture).")
    p.add_argument("--suite", default="core8", choices=["core8", "analog12plus", "razavi_parity", "all"], help="Benchmark suite (default: core8).")
    p.add_argument("--out-dir", type=Path, required=True, help="Output directory for triptychs, JSON summary, and HTML gallery.")
    p.add_argument("--provider", default="auto", choices=["auto", "gemini", "openai"], help="LLM provider for live mode.")
    p.add_argument("--model", default=None, help="LLM model name override for live mode.")
    p.add_argument("--base-url", default=None, help="API base URL override for live mode.")
    p.add_argument("--temperature", type=float, default=0.0, help="Sampling temperature for live mode (default: 0.0).")
    p.add_argument("--thinking-level", default=None, help="Optional Gemini thinkingLevel (e.g. LOW, MEDIUM, HIGH).")
    p.add_argument("--workers", type=int, default=1, help="Parallel circuit workers for live mode (default: 1).")
    p.add_argument("--max-repairs", type=int, default=3, help="Max bounded repair turns in live mode.")
    p.add_argument("--auto-fold", action="store_true", help="Enable M16 Phase-0 virtual cell folding in live mode.")
    p.add_argument("--max-vlm-rounds", type=int, default=2, help="Max structural VLM polish rounds in live mode (default: 2).")
    p.add_argument(
        "--strict-continuity",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Enforce check_signal_continuity=True (default: True).",
    )
    p.add_argument("--cktir-repo", type=Path, default=None, help="Optional local why250/cktir checkout for analog12plus.")
    p.add_argument("--sg13g2-repo", type=Path, default=None, help="Optional local SG13G2 repo path.")
    p.add_argument("--no-seed-skeleton", action="store_true", help="Disable Turn-0 auto_sketch seed skeleton (A/B ablation).")
    p.add_argument("--baseline-summary", type=Path, default=None, help="Optional M17 baseline JSON for delta computation.")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    transport = (
        make_multimodal_transport(provider=args.provider, base_url=args.base_url, model=args.model, temperature=args.temperature, thinking_level=args.thinking_level, timeout_s=180.0)
        if args.mode == "live"
        else None
    )
    summary = run_benchmark(
        mode=args.mode,
        suite=args.suite,
        out_dir=args.out_dir,
        cktir_repo=args.cktir_repo,
        sg13g2_repo=args.sg13g2_repo,
        llm_transport=transport,
        max_repairs=args.max_repairs,
        auto_fold=args.auto_fold,
        max_vlm_rounds=args.max_vlm_rounds if args.mode == "live" else 0,
        strict_continuity=args.strict_continuity,
        provider=args.provider if args.mode == "live" else "fixture",
        model=args.model or ("auto" if args.mode == "live" else "fixture"),
        temperature=args.temperature,
        workers=max(1, args.workers),
    )
    print(
        f"Sketch benchmark ({summary['suite']}/{summary['mode']}): {summary['passed_count']}/{summary['total_count']} PASS "
        f"| first_pass={summary['first_pass_rate']*100:.1f}% | t1_routed={summary['tier1_routed_ratio']*100:.1f}% "
        f"| max_lock_ms={summary['max_lockfile_rerender_ms']:.2f}ms"
    )
    return 0 if summary["passed_count"] == summary["total_count"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
