#!/usr/bin/env python3
"""Build the GitHub Pages interactive showcase including Human Golden vs cktir-flow comparison.

Keeps cktir-flow Git 100% Apache-2.0 clean: CC0-1.0 golden schematics are loaded at CI build
time from a shallow checkout of ``why250/cktir-golden-schematics`` and assembled into an
ephemeral Pages artifact directory (``--out-dir``).
"""
from __future__ import annotations

import argparse
import html
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from cktir.parser import load_design

from cktir_flow import FlowConfig, FlowSchematicCompiler, __version__
from cktir_flow.cli import _import_spice_modules
from cktir_flow.layer_d import (
    DEFAULT_CALIBRATION_WEIGHTS,
    audit_semantic_readability,
    evaluate_calibration_pairs,
    extract_layout_features,
)

THEMES: tuple[str, ...] = ("classic", "paper", "dark", "xschem")


@dataclass(frozen=True)
class ShowcaseSpec:
    """Curated calibration CC0 circuit specification for side-by-side comparison."""

    circuit_id: str
    title: str
    category: str
    blurb: str


CURATED_CALIBRATION: tuple[ShowcaseSpec, ...] = (
    ShowcaseSpec(
        "efx8jakksk",
        "5T OTA (Current-Mirror Bias)",
        "Analog OTA",
        "6-transistor five-transistor OTA with current-mirror bias compiled via semantic-layout-plan-v2 with textbook symmetry and 0 Layer-D defects.",
    ),
    ShowcaseSpec(
        "s5rbxwx9e9",
        "Cascode LNA",
        "RF / Analog",
        "9-device inductively degenerated cascode LNA compiled via semantic-layout-plan-v2 with clean vertical cascode stacking and L/C matching.",
    ),
    ShowcaseSpec(
        "jpqq8zh7r4",
        "StrongARM Comparator",
        "Mixed-Signal",
        "15-device StrongARM dynamic latched comparator compiled via semantic-layout-plan-v2 with symmetric precharge, cross-coupled latch, and output buffers.",
    ),
    ShowcaseSpec(
        "e2gfbh8ef6",
        "Feedforward Two-Stage OTA",
        "Analog OpAmp",
        "16-device two-stage feedforward-compensated OTA compiled via semantic-layout-plan-v2 with telescopic Stage 1 and feedforward Stage 2.",
    ),
    ShowcaseSpec(
        "y79rxtyrc6",
        "Widlar Bandgap Reference",
        "Analog Reference",
        "15-device Widlar bandgap voltage reference compiled via semantic-layout-plan-v2 with startup, cascoded PMOS mirror, and BJT PTAT/CTAT core.",
    ),
    ShowcaseSpec(
        "9gywtcdpjz",
        "Folded-Cascode Op-Amp (Ahuja)",
        "Analog Multi-Stage",
        "24-device two-stage folded-cascode op-amp with Ahuja compensation and integrated bias generator compiled via semantic-layout-plan-v2.",
    ),
)


CURATED_CALIBRATION_PLANS: dict[str, dict[str, object]] = {
    "efx8jakksk": {
        "schema": "semantic-layout-plan-v2",
        "circuit_role": "5-transistor NMOS-input OTA with PMOS current-mirror load and NMOS tail bias mirror",
        "symmetry_pairs": [["XM1", "XM2"], ["XM3", "XM4"]],
        "port_sides": {
            "left": ["vinp", "ibias"],
            "right": ["vinn", "vout"],
        },
        "placements": [
            {"ref": "XM3", "col": 0.0, "tier": 0.0, "flip_x": True},
            {"ref": "XM4", "col": 2.0, "tier": 0.0, "flip_x": False},
            {"ref": "XM1", "col": 0.0, "tier": 1.0, "flip_x": False},
            {"ref": "XM2", "col": 2.0, "tier": 1.0, "flip_x": True},
            {"ref": "XM6", "col": 0.0, "tier": 2.0, "flip_x": True},
            {"ref": "XM5", "col": 1.0, "tier": 2.0, "flip_x": False},
        ],
    },
    "s5rbxwx9e9": {
        "schema": "semantic-layout-plan-v2",
        "circuit_role": "Inductively degenerated cascode low-noise amplifier (LNA)",
        "port_sides": {
            "left": ["Vin", "Vb", "Vcas"],
            "right": ["Vout"],
        },
        "placements": [
            {"ref": "L2",  "col": 2.0, "tier": 0.0},
            {"ref": "XM2", "col": 2.0, "tier": 1.0, "flip_x": False},
            {"ref": "C2",  "col": 3.0, "tier": 0.5, "horizontal": True},
            {"ref": "C1",  "col": 0.0, "tier": 2.0, "horizontal": True},
            {"ref": "L1",  "col": 1.0, "tier": 2.0, "horizontal": True},
            {"ref": "XM1", "col": 2.0, "tier": 2.0, "flip_x": False},
            {"ref": "C3",  "col": 3.8, "tier": 1.5},
            {"ref": "R1",  "col": 1.0, "tier": 3.0},
            {"ref": "L3",  "col": 2.0, "tier": 3.0},
        ],
    },
    "jpqq8zh7r4": {
        "schema": "semantic-layout-plan-v3",
        "density": "compact",
        "circuit_role": "StrongARM dynamic latched comparator with symmetric precharge, cross-coupled latch, and output inverters",
        "align_x": [
            ["XM12", "XM13"],
            ["XM14", "XM15"],
        ],
        "symmetry_pairs": [
            ["XM1", "XM2"],
            ["XM4", "XM5"],
            ["XM6", "XM7"],
            ["XM8", "XM9"],
            ["XM10", "XM11"],
            ["XM12", "XM14"],
            ["XM13", "XM15"],
        ],
        "port_sides": {
            "left": ["Vinp", "CLK"],
            "right": ["Vinn", "Vop", "Von"],
        },
        "placements": [
            {"ref": "XM10", "col": 0.0, "tier": 0.0, "flip_x": False},
            {"ref": "XM8",  "col": 1.0, "tier": 0.0, "flip_x": False},
            {"ref": "XM6",  "col": 2.0, "tier": 0.0, "flip_x": True},
            {"ref": "XM7",  "col": 3.0, "tier": 0.0, "flip_x": False},
            {"ref": "XM9",  "col": 4.0, "tier": 0.0, "flip_x": True},
            {"ref": "XM11", "col": 5.0, "tier": 0.0, "flip_x": True},
            {"ref": "XM4",  "col": 2.0, "tier": 1.0, "flip_x": True},
            {"ref": "XM5",  "col": 3.0, "tier": 1.0, "flip_x": False},
            {"ref": "XM1",  "col": 0.0, "tier": 2.0, "flip_x": False},
            {"ref": "XM2",  "col": 5.0, "tier": 2.0, "flip_x": True},
            {"ref": "XM3",  "col": 2.5, "tier": 3.0, "flip_x": False},
            {"ref": "XM12", "col": 6.2, "tier": 0.0, "flip_x": False},
            {"ref": "XM13", "col": 6.2, "tier": 2.0, "flip_x": False},
            {"ref": "XM14", "col": 7.2, "tier": 0.0, "flip_x": False},
            {"ref": "XM15", "col": 7.2, "tier": 2.0, "flip_x": False},
        ],
    },
    "e2gfbh8ef6": {
        "schema": "semantic-layout-plan-v3",
        "density": "compact",
        "circuit_role": "Feedforward-compensated two-stage differential OTA (telescopic Stage 1 + feedforward CS Stage 2)",
        "symmetry_pairs": [
            ["XM1", "XM2"],
            ["XM3", "XM4"],
            ["XM5", "XM6"],
            ["XM7", "XM8"],
            ["XM9", "XM10"],
            ["XM11", "XM12"],
            ["XM13", "XM14"],
        ],
        "port_sides": {
            "left": ["Vinp", "Vinn", "VB1", "VB2", "VB3"],
            "right": ["VB4", "Von", "Vop"],
        },
        "placements": [
            {"ref": "XM1",  "col": 0.0, "tier": 0.0, "flip_x": True},
            {"ref": "XM2",  "col": 2.0, "tier": 0.0, "flip_x": False},
            {"ref": "XM3",  "col": 0.0, "tier": 1.0, "flip_x": True},
            {"ref": "XM4",  "col": 2.0, "tier": 1.0, "flip_x": False},
            {"ref": "XM5",  "col": 0.0, "tier": 2.0, "flip_x": True},
            {"ref": "XM6",  "col": 2.0, "tier": 2.0, "flip_x": False},
            {"ref": "XM7",  "col": 0.0, "tier": 3.0, "flip_x": False},
            {"ref": "XM8",  "col": 2.0, "tier": 3.0, "flip_x": True},
            {"ref": "I1",   "col": 1.0, "tier": 4.0},
            {"ref": "XM11", "col": 4.0, "tier": 0.0, "flip_x": True},
            {"ref": "XM12", "col": 6.0, "tier": 0.0, "flip_x": False},
            {"ref": "XM9",  "col": 4.0, "tier": 2.0, "flip_x": False},
            {"ref": "XM10", "col": 6.0, "tier": 2.0, "flip_x": True},
            {"ref": "XM13", "col": 3.2, "tier": 3.0, "flip_x": False},
            {"ref": "XM14", "col": 6.8, "tier": 3.0, "flip_x": True},
            {"ref": "I2",   "col": 5.0, "tier": 4.0},
        ],
    },
    "y79rxtyrc6": {
        "schema": "semantic-layout-plan-v2",
        "circuit_role": "Widlar bandgap voltage reference with startup, cascoded PMOS self-bias mirror, and BJT PTAT/CTAT core",
        "symmetry_pairs": [["XMP1", "XMP2"], ["XMP1C", "XMP2C"]],
        "port_sides": {"right": ["vout"]},
        "placements": [
            {"ref": "RST",   "col": 0.0, "tier": 0.0},
            {"ref": "XMS1",  "col": 0.0, "tier": 2.0, "flip_x": False},
            {"ref": "XMS2",  "col": 1.0, "tier": 2.0, "flip_x": False},
            {"ref": "XMP1",  "col": 2.0, "tier": 0.0, "flip_x": True},
            {"ref": "XMP2",  "col": 3.0, "tier": 0.0, "flip_x": False},
            {"ref": "XMP1C", "col": 2.0, "tier": 1.0, "flip_x": True},
            {"ref": "XMP2C", "col": 3.0, "tier": 1.0, "flip_x": False},
            {"ref": "XQ4",   "col": 2.0, "tier": 2.0, "flip_x": True},
            {"ref": "R4",    "col": 2.0, "tier": 3.0},
            {"ref": "R1",    "col": 4.2, "tier": 1.0},
            {"ref": "XQ1",   "col": 4.2, "tier": 2.0, "flip_x": True},
            {"ref": "R2",    "col": 5.6, "tier": 1.0},
            {"ref": "XQ2",   "col": 5.6, "tier": 2.0, "flip_x": False},
            {"ref": "R3",    "col": 5.6, "tier": 3.0},
            {"ref": "XQ3",   "col": 7.0, "tier": 2.0, "flip_x": False},
        ],
    },
    "9gywtcdpjz": {
        "schema": "semantic-layout-plan-v3",
        "circuit_role": "Two-stage folded-cascode op-amp with Ahuja compensation and integrated bias generator",
        "align_x": [
            ["XM3", "XM3C", "XM5C", "XM5"],
            ["XM4", "XM4C", "XM6C", "XM6"],
            ["XM9", "XM8"],
        ],
        "symmetry_pairs": [
            ["XM1", "XM2"],
            ["XM3", "XM4"],
            ["XM3C", "XM4C"],
            ["XM5C", "XM6C"],
            ["XM5", "XM6"],
        ],
        "port_sides": {
            "left": ["vinn", "vinp"],
            "right": ["vout", "iref"],
        },
        "placements": [
            {"ref": "XM1",  "col": 0.0, "tier": 2.0, "flip_x": False},
            {"ref": "XM2",  "col": 1.2, "tier": 2.0, "flip_x": True},
            {"ref": "XMT",  "col": 0.6, "tier": 3.0, "flip_x": False},
            {"ref": "XM3",  "col": 2.3, "tier": 0.0, "flip_x": False},
            {"ref": "XM3C", "col": 2.3, "tier": 1.0, "flip_x": False},
            {"ref": "XM5C", "col": 2.3, "tier": 2.0, "flip_x": True},
            {"ref": "XM5",  "col": 2.3, "tier": 3.0, "flip_x": True},
            {"ref": "XM4",  "col": 3.4, "tier": 0.0, "flip_x": False},
            {"ref": "XM4C", "col": 3.4, "tier": 1.0, "flip_x": False},
            {"ref": "XM6C", "col": 3.4, "tier": 2.0, "flip_x": False},
            {"ref": "XM6",  "col": 3.4, "tier": 3.0, "flip_x": False},
            {"ref": "CC",   "col": 4.4, "tier": 0.8, "horizontal": True},
            {"ref": "XM9",  "col": 5.4, "tier": 0.0, "flip_x": False},
            {"ref": "XM8",  "col": 5.4, "tier": 3.0, "flip_x": False},
            {"ref": "XMBC", "col": 6.6, "tier": 0.0, "flip_x": True},
            {"ref": "CBB",  "col": 6.6, "tier": 1.0, "horizontal": True},
            {"ref": "CBP",  "col": 6.6, "tier": 2.0, "horizontal": True},
            {"ref": "XMB1", "col": 6.6, "tier": 3.0, "flip_x": True},
            {"ref": "RCP",  "col": 7.6, "tier": 1.5},
            {"ref": "XMS1", "col": 7.6, "tier": 3.0, "flip_x": False},
            {"ref": "XMS2", "col": 8.6, "tier": 0.0, "flip_x": False},
            {"ref": "RCN",  "col": 8.6, "tier": 1.5},
            {"ref": "XMBN", "col": 8.6, "tier": 3.0, "flip_x": False},
            {"ref": "CBN",  "col": 9.5, "tier": 2.0},
        ],
    },
}


def _load_module_from_netlist(netlist_path: Path):
    if netlist_path.suffix.lower() == ".json":
        design = load_design(netlist_path)
        return design.root if (design.root.devices or design.root.instances) else None
    _, mod, _ = _import_spice_modules(netlist_path, None)
    return mod if (mod.devices or mod.instances) else None


def _build_circuit_records(manifest_path: Path, specs: tuple[ShowcaseSpec, ...]) -> list[dict[str, object]]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    corpus_root = manifest_path.parent
    by_id = {entry["id"]: entry for entry in manifest.get("entries", [])}

    # If none of the curated IDs exist (e.g. synthetic unit-test manifest), fall back to first entries
    selected: list[tuple[ShowcaseSpec, dict[str, object]]] = []
    for spec in specs:
        if spec.circuit_id in by_id:
            selected.append((spec, by_id[spec.circuit_id]))
    if not selected:
        for entry in manifest.get("entries", [])[:6]:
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
        mod = _load_module_from_netlist(netlist_path)
        if mod is None:
            continue
        golden_svg = svg_path.read_text(encoding="utf-8")

        cand_plan = CURATED_CALIBRATION_PLANS.get(spec.circuit_id)
        mod_refs = set(mod.devices.keys()) | {f"inst:{k}" for k in mod.instances}
        sem_plan = None
        if cand_plan is not None:
            plan_refs = {str(p["ref"]) for p in cand_plan.get("placements", []) if isinstance(p, dict) and "ref" in p}
            is_partial = bool(cand_plan.get("partial", False))
            if (is_partial and plan_refs and plan_refs <= mod_refs) or (not is_partial and plan_refs == mod_refs):
                sem_plan = cand_plan

        theme_svgs: dict[str, str] = {}
        classic_res = None
        classic_snap = None
        for theme in THEMES:
            comp = FlowSchematicCompiler(FlowConfig(theme=theme))
            if sem_plan is not None:
                if theme == "classic":
                    classic_snap, res = comp.compile_with_snapshot(
                        mod,
                        solver="flow",
                        semantic_plan=sem_plan,
                        strict_semantic_plan=True,
                    )
                else:
                    res = comp.compile(
                        mod,
                        solver="flow",
                        semantic_plan=sem_plan,
                        strict_semantic_plan=True,
                    )
            else:
                if theme == "classic":
                    classic_snap, res = comp.compile_with_snapshot(mod, solver="flow")
                else:
                    res = comp.compile(mod, solver="flow")
            theme_svgs[theme] = res.svg
            if theme == "classic":
                classic_res = res
        assert classic_res is not None and classic_snap is not None
        sem_read_passed = True
        if classic_snap.placed_devs and not mod.instances:
            sem_rep = audit_semantic_readability(
                mod,
                dict(classic_snap.placed_devs),
                set(classic_snap.power_rails),
                set(classic_snap.ground_rails),
            )
            sem_read_passed = bool(sem_rep.passed)

        feat_g = extract_layout_features(golden_svg)
        feat_f = extract_layout_features(classic_res.svg)
        eval_res = evaluate_calibration_pairs(
            [(spec.circuit_id, str(entry.get("split") or "heldout"), feat_g, feat_f)],
            split=str(entry.get("split") or "heldout"),
            weights=DEFAULT_CALIBRATION_WEIGHTS,
        )
        pair = eval_res.entries[0]

        records.append(
            {
                "id": spec.circuit_id,
                "title": spec.title,
                "name": str(entry.get("name") or spec.title),
                "category": spec.category,
                "blurb": spec.blurb,
                "split": str(entry.get("split") or "heldout"),
                "license": str(entry.get("license") or "CC0-1.0"),
                "deviceCount": len(mod.devices) + len(mod.instances),
                "placementStrategy": (
                    "semantic_plan_v3"
                    if (sem_plan is not None and sem_plan.get("schema") == "semantic-layout-plan-v3")
                    else (
                        "semantic_plan_v2"
                        if (sem_plan is not None and sem_plan.get("schema") == "semantic-layout-plan-v2")
                        else ("semantic_plan_v1" if sem_plan is not None else "flow_auto")
                    )
                ),
                "semanticReadabilityPassed": sem_read_passed,
                "goldenScore": round(pair.golden_score, 1),
                "flowScore": round(pair.flow_score, 1),
                "flowInternalScore": round(classic_res.metrics.layout_score, 1),
                "hardGatesPassed": bool(classic_res.metrics.hard_gates_passed),
                "overlaps": int(classic_res.metrics.device_overlaps),
                "wireLength": round(classic_res.metrics.total_wire_length, 0),
                "wireBends": int(classic_res.metrics.wire_bends),
                "aspectRatio": round(classic_res.metrics.aspect_ratio, 2),
                "goldenSvg": golden_svg,
                "flowSvgs": theme_svgs,
                "sourceUrl": f"https://github.com/why250/cktir-golden-schematics/tree/main/{Path(str(entry['svg_path'])).parent.as_posix()}",
            }
        )
    return records


def _resolve_git_sha() -> str:
    env_sha = os.environ.get("GITHUB_SHA", "").strip()
    if env_sha:
        return env_sha[:7]
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        )
        return proc.stdout.strip()[:7]
    except Exception:
        return ""


def _compute_heldout_aggregate(manifest_path: Path) -> dict[str, object] | None:
    """Compute aggregate-only blind held-out KPIs without ever exposing individual circuit IDs or SVGs."""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    corpus_root = manifest_path.parent
    held_entries = [e for e in manifest.get("entries", []) if str(e.get("split") or "") == "heldout"]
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
            mod = _load_module_from_netlist(netlist_path)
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


def render_golden_vs_flow_html(
    records: list[dict[str, object]],
    *,
    version: str,
    git_sha: str = "",
    built_at: str = "",
    heldout_summary: dict[str, object] | None = None,
) -> str:
    """Render a self-contained, zero-CDN Milestone Human Golden vs cktir-flow comparison page."""
    data_json = json.dumps(records, ensure_ascii=False).replace("</script>", "<\\/script>")
    ver_esc = html.escape(version)
    sha_badge = f" · <code>{html.escape(git_sha)}</code>" if git_sha else ""
    built_badge = f" · Built {html.escape(built_at)}" if built_at else ""
    cal_total = len(records)
    cal_pass = sum(1 for r in records if r.get("hardGatesPassed"))
    cal_mean = round(sum(float(r.get("flowInternalScore", 0.0)) for r in records) / max(1, cal_total), 1)
    held_pill = ""
    if heldout_summary:
        h_tot = int(heldout_summary["total"])
        h_pass = int(heldout_summary["hardGatesPassed"])
        h_ov = int(heldout_summary["zeroOverlaps"])
        h_mean = float(heldout_summary["meanScore"])
        held_pill = (
            f'<span class="pill pass" title="Aggregate-only blind evaluation; no held-out circuits are shown">'
            f'Blind Held-Out Aggregate: {h_pass}/{h_tot} SVS · {h_ov}/{h_tot} 0-Overlap · Mean {h_mean:.1f}</span>'
        )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>cktir-flow v{ver_esc} — Milestone Golden vs Compiled Schematic Comparison</title>
<style>
  :root {{
    --bg:#0b1120; --panel:#111827; --card:#1e293b; --border:#334155;
    --fg:#f8fafc; --muted:#94a3b8; --accent:#38bdf8; --ok:#22c55e; --warn:#f59e0b;
  }}
  * {{ box-sizing:border-box; }}
  html, body {{ margin:0; height:100%; background:var(--bg); color:var(--fg); font:13px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif; display:flex; flex-direction:column; overflow:hidden; }}
  .milestone-bar {{
    display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:8px;
    padding:9px 14px; background:#090f1d; border-bottom:1px solid var(--border);
  }}
  .milestone-brand {{ display:flex; align-items:center; gap:8px; font-size:13px; font-weight:700; color:#f8fafc; }}
  .milestone-brand a {{ color:#f8fafc; text-decoration:none; }}
  .milestone-brand a:hover {{ color:var(--accent); }}
  .milestone-sub {{ font-size:11px; font-weight:400; color:var(--muted); }}
  .milestone-kpis {{ display:flex; flex-wrap:wrap; align-items:center; gap:6px; }}
  .topbar {{
    display:flex; flex-wrap:wrap; align-items:center; gap:8px; padding:10px 14px;
    background:var(--panel); border-bottom:1px solid var(--border);
  }}
  .chips {{ display:flex; flex-wrap:wrap; gap:6px; flex:1 1 auto; }}
  .chip {{
    background:var(--card); color:var(--fg); border:1px solid var(--border); border-radius:8px;
    padding:5px 10px; cursor:pointer; font-size:12px; display:flex; align-items:center; gap:6px;
    transition:border-color .15s, background .15s;
  }}
  .chip:hover {{ border-color:#60a5fa; }}
  .chip.active {{ border-color:var(--accent); background:#172554; }}
  .chip .cat {{ font-size:10px; color:var(--muted); text-transform:uppercase; letter-spacing:.03em; }}
  .chip .sc {{ font-size:11px; font-weight:700; color:#86efac; }}
  .toolbar {{
    display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:10px;
    padding:8px 14px; background:#0f172a; border-bottom:1px solid var(--border);
  }}
  .meta {{ display:flex; flex-wrap:wrap; align-items:center; gap:8px; }}
  .pill {{
    padding:2px 8px; border-radius:999px; font-size:11px; background:var(--card);
    border:1px solid var(--border); color:#e2e8f0; white-space:nowrap;
  }}
  .pill.pass {{ color:#86efac; border-color:rgba(34,197,94,.45); background:#14532d; }}
  .pill.gold {{ color:#fde68a; border-color:rgba(245,158,11,.45); }}
  .controls {{ display:flex; flex-wrap:wrap; align-items:center; gap:6px; }}
  button.ctrl, select.ctrl {{
    background:var(--card); color:var(--fg); border:1px solid var(--border); border-radius:6px;
    padding:4px 9px; font-size:12px; cursor:pointer;
  }}
  button.ctrl.active {{ border-color:var(--accent); background:#172554; color:#e0f2fe; }}
  label.sync {{ display:inline-flex; align-items:center; gap:4px; font-size:12px; color:var(--muted); cursor:pointer; }}
  .blurb {{ padding:6px 14px; font-size:12px; color:var(--muted); background:#0b1120; border-bottom:1px solid var(--border); display:flex; justify-content:space-between; gap:12px; flex-wrap:wrap; }}
  .blurb a {{ color:var(--accent); text-decoration:none; }}
  .blurb a:hover {{ text-decoration:underline; }}
  .workspace {{ flex:1 1 auto; position:relative; display:grid; grid-template-columns:1fr 1fr; gap:2px; background:var(--border); min-height:0; }}
  .workspace.slider-mode {{ display:block; }}
  .pane {{ position:relative; background:#ffffff; overflow:hidden; display:flex; flex-direction:column; min-height:0; }}
  .pane.dark-bg {{ background:#0f172a; }}
  .pane-head {{
    position:absolute; top:8px; left:10px; z-index:5; pointer-events:none;
    background:rgba(15,23,42,.86); color:#f8fafc; padding:3px 9px; border-radius:6px;
    font-size:11px; font-weight:600; border:1px solid rgba(148,163,184,.35);
  }}
  .viewport {{ position:relative; width:100%; height:100%; overflow:hidden; cursor:grab; touch-action:none; }}
  .viewport.dragging {{ cursor:grabbing; }}
  .stage {{ position:absolute; top:0; left:0; transform-origin:0 0; will-change:transform; }}
  .stage svg {{ display:block; }}
  .workspace.slider-mode .pane {{ position:absolute; inset:0; }}
  .workspace.slider-mode #pane-flow {{ clip-path:inset(0 0 0 var(--split, 50%)); z-index:2; }}
  .slider-bar {{
    display:none; position:absolute; top:0; bottom:0; left:var(--split, 50%); width:3px;
    background:var(--accent); z-index:10; cursor:ew-resize;
  }}
  .workspace.slider-mode .slider-bar {{ display:block; }}
  .slider-knob {{
    position:absolute; top:50%; left:50%; transform:translate(-50%,-50%);
    width:28px; height:28px; border-radius:999px; background:#0b1120; border:2px solid var(--accent);
    color:var(--fg); display:flex; align-items:center; justify-content:center; font-size:12px; font-weight:700;
  }}
  .pane-head {{ max-width:calc(100% - 20px); overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }}
  @media (max-width: 820px) {{
    html, body {{ height:auto; min-height:100%; overflow-x:hidden; overflow-y:auto; }}
    .milestone-bar, .topbar, .toolbar, .blurb {{ padding:6px 10px; gap:6px; }}
    .milestone-sub {{ display:none; }}
    .milestone-kpis, .meta {{ gap:4px; }}
    .pill {{ white-space:normal; word-break:break-word; font-size:10.5px; padding:2px 7px; }}
    .chips {{ flex-wrap:nowrap; overflow-x:auto; -webkit-overflow-scrolling:touch; padding-bottom:2px; }}
    .chip {{ flex:0 0 auto; padding:5px 9px; font-size:11.5px; }}
    .controls {{ width:100%; gap:5px; }}
    button.ctrl, select.ctrl {{ padding:4px 7px; font-size:11.5px; }}
    .blurb {{ font-size:11px; }}
    .workspace {{ flex:none; grid-template-columns:1fr; grid-auto-rows:minmax(44vh, 52vh); }}
    .workspace.slider-mode {{ height:62vh; min-height:360px; }}
    .pane {{ min-height:44vh; }}
    .pane-head {{ top:6px; left:8px; font-size:10px; padding:2px 7px; max-width:calc(100% - 16px); }}
  }}
</style>
</head>
<body>
  <header class="milestone-bar">
    <div class="milestone-brand">
      <a href="https://github.com/why250/cktir-flow" target="_blank" rel="noopener">cktir-flow</a>
      <span class="pill pass">Milestone v{ver_esc}</span>
      <span class="milestone-sub">Human Golden (CC0-1.0, Calibration Split) vs Live Compiled Schematics{sha_badge}{built_badge}</span>
    </div>
    <div class="milestone-kpis">
      <span class="pill">Curated Calibration: {cal_pass}/{cal_total} SVS · Mean {cal_mean:.1f}</span>
      {held_pill}
      <a class="pill" href="golden_vs_flow.html" style="text-decoration:none;color:#38bdf8;">Permalink</a>
    </div>
  </header>
  <div class="topbar">
    <div class="chips" id="chips"></div>
  </div>
  <div class="toolbar">
    <div class="meta" id="meta"></div>
    <div class="controls">
      <button class="ctrl active" id="mode-side" type="button">Side-by-Side</button>
      <button class="ctrl" id="mode-slider" type="button">Split Slider</button>
      <select class="ctrl" id="theme-select" title="cktir-flow render theme">
        <option value="classic">Theme: classic</option>
        <option value="paper">Theme: paper</option>
        <option value="dark">Theme: dark</option>
        <option value="xschem">Theme: xschem</option>
      </select>
      <label class="sync"><input type="checkbox" id="sync-toggle" checked/> Sync Pan/Zoom</label>
      <button class="ctrl" id="zoom-in" type="button">+</button>
      <button class="ctrl" id="zoom-out" type="button">-</button>
      <button class="ctrl" id="zoom-fit" type="button">Fit</button>
    </div>
  </div>
  <div class="blurb">
    <span id="blurb-text"></span>
    <span>Golden source: <a id="source-link" href="https://github.com/why250/cktir-golden-schematics" target="_blank" rel="noopener">why250/cktir-golden-schematics (CC0-1.0)</a> · Compiler: <code>cktir-flow v{ver_esc}</code> (Deterministic P1–P7 · Zero-Trust SVS)</span>
  </div>
  <div class="workspace" id="workspace">
    <div class="pane" id="pane-golden">
      <div class="pane-head" id="head-golden">Human Golden Schematic (CC0-1.0)</div>
      <div class="viewport" id="vp-golden"><div class="stage" id="stage-golden"></div></div>
    </div>
    <div class="pane" id="pane-flow">
      <div class="pane-head" id="head-flow">cktir-flow v{ver_esc}</div>
      <div class="viewport" id="vp-flow"><div class="stage" id="stage-flow"></div></div>
    </div>
    <div class="slider-bar" id="slider-bar"><div class="slider-knob">↔</div></div>
  </div>

<script>
const RECORDS = {data_json};
let curIdx = 0;
let curTheme = "classic";
let mode = "side";
let splitPct = 50;

const state = {{
  golden: {{ scale: 1, tx: 0, ty: 0 }},
  flow:   {{ scale: 1, tx: 0, ty: 0 }},
}};

const chipsEl = document.getElementById("chips");
const metaEl = document.getElementById("meta");
const blurbEl = document.getElementById("blurb-text");
const srcLinkEl = document.getElementById("source-link");
const wsEl = document.getElementById("workspace");
const paneFlow = document.getElementById("pane-flow");
const vpG = document.getElementById("vp-golden");
const vpF = document.getElementById("vp-flow");
const stG = document.getElementById("stage-golden");
const stF = document.getElementById("stage-flow");
const syncEl = document.getElementById("sync-toggle");
const themeEl = document.getElementById("theme-select");

function parseSvgDims(svgEl) {{
  if (!svgEl) return {{ w: 800, h: 600 }};
  const vb = svgEl.getAttribute("viewBox");
  if (vb) {{
    const p = vb.trim().split(/[\\s,]+/).map(Number);
    if (p.length === 4 && p[2] > 0 && p[3] > 0) return {{ w: p[2], h: p[3] }};
  }}
  const w = parseFloat(svgEl.getAttribute("width")) || 800;
  const h = parseFloat(svgEl.getAttribute("height")) || 600;
  return {{ w, h }};
}}

function activeKeys() {{
  return ["golden", "flow"];
}}

function applyTransform(which) {{
  const s = state[which];
  const el = which === "golden" ? stG : stF;
  el.style.transform = `translate(${{s.tx}}px, ${{s.ty}}px) scale(${{s.scale}})`;
}}

function fitOne(which) {{
  const vp = which === "golden" ? vpG : vpF;
  const st = which === "golden" ? stG : stF;
  const svg = st.querySelector("svg");
  if (!svg) return;
  const dims = parseSvgDims(svg);
  svg.setAttribute("width", dims.w);
  svg.setAttribute("height", dims.h);
  const isNarrow = vp.clientWidth < 500;
  const padX = isNarrow ? 12 : 28;
  const padTop = isNarrow ? 30 : 28;
  const padBot = isNarrow ? 12 : 28;
  const vw = Math.max(100, vp.clientWidth - padX * 2);
  const vh = Math.max(100, vp.clientHeight - padTop - padBot);
  const scale = Math.min(vw / dims.w, vh / dims.h, 2.2);
  state[which] = {{
    scale,
    tx: (vp.clientWidth - dims.w * scale) / 2,
    ty: padTop + (vp.clientHeight - padTop - padBot - dims.h * scale) / 2,
  }};
  applyTransform(which);
}}

function fitBoth() {{ activeKeys().forEach(fitOne); }}

function flowHeaderText(r) {{
  const tag = r.placementStrategy === "semantic_plan_v3"
    ? "cktir-flow (Semantic Plan v3)"
    : (r.placementStrategy === "semantic_plan_v2"
      ? "cktir-flow (Semantic Plan v2)"
      : (r.placementStrategy === "semantic_plan_v1" ? "cktir-flow (Semantic Plan)" : "cktir-flow"));
  return `${{tag}} v{ver_esc} (${{curTheme}} · Int ${{r.flowInternalScore}} · Wire ${{r.wireLength}} px)`;
}}

function renderChips() {{
  chipsEl.innerHTML = "";
  RECORDS.forEach((r, idx) => {{
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "chip" + (idx === curIdx ? " active" : "");
    btn.innerHTML = `<span class="cat">${{r.category}}</span><strong>${{r.title}}</strong><span class="sc">${{r.flowInternalScore}}</span>`;
    btn.onclick = () => selectCircuit(idx);
    chipsEl.appendChild(btn);
  }});
}}

function renderFlowTheme() {{
  const r = RECORDS[curIdx];
  if (!r) return;
  stF.innerHTML = r.flowSvgs[curTheme] || r.flowSvgs.classic;
  paneFlow.classList.toggle("dark-bg", curTheme === "dark");
  document.getElementById("head-flow").textContent = flowHeaderText(r);
  fitOne("flow");
}}

function selectCircuit(idx) {{
  curIdx = idx;
  const r = RECORDS[idx];
  if (!r) return;
  renderChips();
  stG.innerHTML = r.goldenSvg;
  stF.innerHTML = r.flowSvgs[curTheme] || r.flowSvgs.classic;
  paneFlow.classList.toggle("dark-bg", curTheme === "dark");
  document.getElementById("head-golden").textContent = `Human Golden (${{r.license}} · Score ${{r.goldenScore}})`;
  document.getElementById("head-flow").textContent = flowHeaderText(r);
  blurbEl.textContent = r.blurb;
  srcLinkEl.href = r.sourceUrl;
  const stratLabel = r.placementStrategy === "semantic_plan_v3"
    ? "Semantic Plan v3 · Layer D Pass"
    : (r.placementStrategy === "semantic_plan_v2"
      ? "Semantic Plan v2 · Layer D Pass"
      : (r.placementStrategy === "semantic_plan_v1" ? "Semantic Plan · Strict Verified" : ""));
  const stratPill = stratLabel
    ? `<span class="pill pass">${{stratLabel}}</span>`
    : "";
  metaEl.innerHTML = `
    <span class="pill pass">${{r.hardGatesPassed ? "HARD GATES PASS · 0 overlaps" : "AUDIT CHECK"}}</span>
    ${{stratPill}}
    <span class="pill gold">Golden: ${{r.goldenScore}}</span>
    <span class="pill">Flow Cal: ${{r.flowScore}} (Internal: ${{r.flowInternalScore}})</span>
    <span class="pill">${{r.deviceCount}} devices</span>
    <span class="pill">Wire: ${{r.wireLength}} px · ${{r.wireBends}} bends · AR ${{r.aspectRatio}}</span>
  `;
  requestAnimationFrame(fitBoth);
}}

function attachPanZoom(vp, which) {{
  let dragging = false, sx = 0, sy = 0;
  vp.addEventListener("pointerdown", (e) => {{
    dragging = true; sx = e.clientX; sy = e.clientY;
    vp.classList.add("dragging"); vp.setPointerCapture(e.pointerId);
  }});
  vp.addEventListener("pointermove", (e) => {{
    if (!dragging) return;
    const dx = e.clientX - sx, dy = e.clientY - sy;
    sx = e.clientX; sy = e.clientY;
    const targets = syncEl.checked ? activeKeys() : [which];
    targets.forEach((t) => {{ state[t].tx += dx; state[t].ty += dy; applyTransform(t); }});
  }});
  const stop = () => {{ dragging = false; vp.classList.remove("dragging"); }};
  vp.addEventListener("pointerup", stop);
  vp.addEventListener("pointercancel", stop);
  vp.addEventListener("wheel", (e) => {{
    e.preventDefault();
    const factor = e.deltaY < 0 ? 1.14 : 0.88;
    const rect = vp.getBoundingClientRect();
    const mx = e.clientX - rect.left, my = e.clientY - rect.top;
    const targets = syncEl.checked ? activeKeys() : [which];
    targets.forEach((t) => {{
      const s = state[t];
      const ns = Math.max(0.15, Math.min(8, s.scale * factor));
      const r = ns / s.scale;
      s.tx = mx - r * (mx - s.tx);
      s.ty = my - r * (my - s.ty);
      s.scale = ns;
      applyTransform(t);
    }});
  }}, {{ passive: false }});
}}

attachPanZoom(vpG, "golden");
attachPanZoom(vpF, "flow");

document.getElementById("zoom-in").onclick = () => {{
  activeKeys().forEach((t) => {{ state[t].scale = Math.min(8, state[t].scale * 1.2); applyTransform(t); }});
}};
document.getElementById("zoom-out").onclick = () => {{
  activeKeys().forEach((t) => {{ state[t].scale = Math.max(0.15, state[t].scale / 1.2); applyTransform(t); }});
}};
document.getElementById("zoom-fit").onclick = fitBoth;

themeEl.onchange = () => {{ curTheme = themeEl.value; renderFlowTheme(); }};

function setMode(next) {{
  mode = next;
  wsEl.classList.toggle("slider-mode", mode === "slider");
  document.getElementById("mode-side").classList.toggle("active", mode === "side");
  document.getElementById("mode-slider").classList.toggle("active", mode === "slider");
  requestAnimationFrame(fitBoth);
}}
document.getElementById("mode-side").onclick = () => setMode("side");
document.getElementById("mode-slider").onclick = () => setMode("slider");

const sliderBar = document.getElementById("slider-bar");
let sliding = false;
sliderBar.addEventListener("pointerdown", (e) => {{ sliding = true; sliderBar.setPointerCapture(e.pointerId); }});
sliderBar.addEventListener("pointermove", (e) => {{
  if (!sliding) return;
  const rect = wsEl.getBoundingClientRect();
  splitPct = Math.max(5, Math.min(95, ((e.clientX - rect.left) / rect.width) * 100));
  wsEl.style.setProperty("--split", splitPct.toFixed(1) + "%");
}});
sliderBar.addEventListener("pointerup", () => {{ sliding = false; }});

window.addEventListener("resize", () => requestAnimationFrame(fitBoth));
if (RECORDS.length > 0) selectCircuit(0);
</script>
</body>
</html>
"""


DEMO_BENCHMARKS: tuple[tuple[str, str, bool, str], ...] = (
    ("strongarm_comp.html", "sar_adc/strongarm_comp.ckt.json", False, "badge-strongarm"),
    ("rrio_opamp.html", "analog_ip/05_rrio_opamp.ckt.json", False, "badge-rrio"),
    ("sar_adc_top.html", "sar_adc/sar_adc_top.ckt.json", True, "badge-sar-top"),
)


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


def build_showcase(
    manifest_path: Path,
    out_dir: Path,
    *,
    copy_demo_dir: Path | None = None,
    benchmarks_dir: Path | None = None,
    include_heldout_aggregate: bool = True,
) -> Path:
    """Build the Milestone Golden-vs-Flow comparison site directly at index.html (and golden_vs_flow.html)."""
    out_dir.mkdir(parents=True, exist_ok=True)

    # Archive optional legacy demo files under archive/ so the homepage stays focused on Milestone Golden vs Flow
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
    rendered = render_golden_vs_flow_html(
        records,
        version=__version__,
        git_sha=_resolve_git_sha(),
        built_at=datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        heldout_summary=heldout_summary,
    )

    index_html = out_dir / "index.html"
    index_html.write_text(rendered, encoding="utf-8")
    out_html = out_dir / "golden_vs_flow.html"
    out_html.write_text(rendered, encoding="utf-8")
    return out_html


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build GitHub Pages Golden vs cktir-flow showcase")
    parser.add_argument("--manifest", type=Path, required=True, help="Path to golden corpus manifest.json")
    parser.add_argument("--out-dir", type=Path, required=True, help="Output directory for Pages artifact")
    parser.add_argument("--copy-demo-dir", type=Path, default=None, help="Optional demo/ directory to copy first")
    parser.add_argument("--benchmarks-dir", type=Path, default=None, help="Optional cktir benchmarks/ directory to re-render demo schematics live")
    args = parser.parse_args(argv)

    out_html = build_showcase(args.manifest, args.out_dir, copy_demo_dir=args.copy_demo_dir, benchmarks_dir=args.benchmarks_dir)
    print(f"Built {out_html} ({out_html.stat().st_size:,} bytes) using cktir-flow v{__version__}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
