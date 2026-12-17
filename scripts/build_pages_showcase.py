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
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from cktir.import_spice import import_spice_file
from cktir.parser import load_design

from cktir_flow import FlowConfig, FlowSchematicCompiler, __version__
from cktir_flow.layer_d import (
    DEFAULT_CALIBRATION_WEIGHTS,
    evaluate_calibration_pairs,
    extract_layout_features,
)

THEMES: tuple[str, ...] = ("classic", "paper", "dark", "xschem")


@dataclass(frozen=True)
class ShowcaseSpec:
    """Curated Held-Out CC0 circuit specification for side-by-side comparison."""

    circuit_id: str
    title: str
    category: str
    blurb: str


CURATED_HELDOUT: tuple[ShowcaseSpec, ...] = (
    ShowcaseSpec(
        "ss2hsg8c7j",
        "High-Slew-Rate Op-Amp",
        "Analog OpAmp",
        "15-transistor analog operational amplifier compiled from coordinate-free SPICE with near-parity to human layout.",
    ),
    ShowcaseSpec(
        "mqqfbj7x4j",
        "Ring Amplifier (RingAmp)",
        "Analog Multi-Stage",
        "29-transistor multi-stage ring amplifier with compact multi-band folding and clean orthogonal routing.",
    ),
    ShowcaseSpec(
        "849btky2jj",
        "26T CMOS Full Adder",
        "CMOS Combinational",
        "26-transistor pure combinational full adder with aligned PMOS-over-NMOS complementary gate columns.",
    ),
    ShowcaseSpec(
        "es22ayzew3",
        "35T Approx Sum Circuit",
        "CMOS Combinational",
        "35-transistor approximate arithmetic cell demonstrating compact multi-band combinational placement.",
    ),
    ShowcaseSpec(
        "xbgk9x4qcy",
        "Limiting Amplifier",
        "Analog Differential",
        "24-transistor limiting amplifier with offset cancellation and multi-stage differential ordering.",
    ),
    ShowcaseSpec(
        "gw67crty84",
        "Rail-to-Rail Input Amp",
        "Analog Rail-to-Rail",
        "29-transistor high-gain rail-to-rail input amplifier with balanced multi-band compaction.",
    ),
    ShowcaseSpec(
        "gx36d3sre9",
        "Clock Edge Generator",
        "Mixed-Signal Clocking",
        "8-transistor non-overlapping clock generator with clean left-to-right signal flow.",
    ),
    ShowcaseSpec(
        "9snpnsxfw5",
        "Class-AB CCII+ Conveyor",
        "Complex Analog (41T)",
        "41-transistor current conveyor included transparently to show complex multi-stage routing headroom.",
    ),
)



CURATED_SEMANTIC_PLANS: dict[str, dict[str, object]] = {
    "ss2hsg8c7j": {
        "schema": "semantic-layout-plan-v1",
        "circuit_role": "PMOS-input differential OTA with symmetric push-pull current-mirror output stages",
        "symmetry_pairs": [
            ["XM9", "XM10"],
            ["XM11", "XM12"],
            ["XM7", "XM8"],
            ["XM2", "XM4"],
            ["XM5", "XM6"],
            ["XM1", "XM3"],
            ["CL", "C2"],
        ],
        "placements": [
            {"ref": "ISS",  "col": 0.5, "tier": 0.0, "flip_x": False},
            {"ref": "XM9",  "col": 0.0, "tier": 1.0, "flip_x": False},
            {"ref": "XM10", "col": 1.0, "tier": 1.0, "flip_x": True},
            {"ref": "XM11", "col": 0.0, "tier": 2.0, "flip_x": False},
            {"ref": "XM12", "col": 1.0, "tier": 2.0, "flip_x": False},
            {"ref": "XM7",  "col": 2.2, "tier": 0.0, "flip_x": True},
            {"ref": "XM5",  "col": 2.2, "tier": 2.0, "flip_x": False},
            {"ref": "XM2",  "col": 3.2, "tier": 0.0, "flip_x": False},
            {"ref": "XM1",  "col": 3.2, "tier": 2.0, "flip_x": False},
            {"ref": "CL",   "col": 4.1, "tier": 2.0, "flip_x": False},
            {"ref": "C2",   "col": 5.0, "tier": 2.0, "flip_x": False},
            {"ref": "XM4",  "col": 5.9, "tier": 0.0, "flip_x": True},
            {"ref": "XM3",  "col": 5.9, "tier": 2.0, "flip_x": True},
            {"ref": "XM8",  "col": 6.9, "tier": 0.0, "flip_x": False},
            {"ref": "XM6",  "col": 6.9, "tier": 2.0, "flip_x": True},
        ],
    },
}


def _load_module_from_netlist(netlist_path: Path):
    if netlist_path.suffix.lower() == ".json":
        design = load_design(netlist_path)
        return design.root if (design.root.devices or design.root.instances) else None
    with tempfile.TemporaryDirectory(prefix="cktir_pages_") as tmp:
        written = import_spice_file(netlist_path, Path(tmp))
        for ckt_file in written:
            design = load_design(ckt_file)
            mod = design.root
            if mod.devices or mod.instances:
                return mod
    return None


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
                        str(entry.get("split") or "Held-Out"),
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

        theme_svgs: dict[str, str] = {}
        classic_res = None
        for theme in THEMES:
            comp = FlowSchematicCompiler(FlowConfig(theme=theme))
            res = comp.compile(mod, solver="flow")
            theme_svgs[theme] = res.svg
            if theme == "classic":
                classic_res = res
        assert classic_res is not None

        feat_g = extract_layout_features(golden_svg)
        feat_f = extract_layout_features(classic_res.svg)
        eval_res = evaluate_calibration_pairs(
            [(spec.circuit_id, str(entry.get("split") or "heldout"), feat_g, feat_f)],
            split=str(entry.get("split") or "heldout"),
            weights=DEFAULT_CALIBRATION_WEIGHTS,
        )
        pair = eval_res.entries[0]

        sem_fields: dict[str, object] = {}
        sem_plan = CURATED_SEMANTIC_PLANS.get(spec.circuit_id)
        if sem_plan is not None:
            sem_svgs: dict[str, str] = {}
            sem_classic = None
            for theme in THEMES:
                s_comp = FlowSchematicCompiler(FlowConfig(theme=theme))
                s_res = s_comp.compile(
                    mod,
                    solver="flow",
                    semantic_plan=sem_plan,
                    strict_semantic_plan=True,
                )
                sem_svgs[theme] = s_res.svg
                if theme == "classic":
                    sem_classic = s_res
            if sem_classic is not None:
                feat_s = extract_layout_features(sem_classic.svg)
                eval_s = evaluate_calibration_pairs(
                    [(spec.circuit_id, str(entry.get("split") or "heldout"), feat_g, feat_s)],
                    split=str(entry.get("split") or "heldout"),
                    weights=DEFAULT_CALIBRATION_WEIGHTS,
                )
                sem_fields = {
                    "semanticScore": round(eval_s.entries[0].flow_score, 1),
                    "semanticInternalScore": round(sem_classic.metrics.layout_score, 1),
                    "semanticWireLength": round(sem_classic.metrics.total_wire_length, 0),
                    "semanticWireBends": int(sem_classic.metrics.wire_bends),
                    "semanticAspectRatio": round(sem_classic.metrics.aspect_ratio, 2),
                    "semanticSvgs": sem_svgs,
                }

        records.append(
            {
                "id": spec.circuit_id,
                "title": spec.title,
                "name": str(entry.get("name") or spec.title),
                "category": spec.category,
                "blurb": spec.blurb,
                "split": str(entry.get("split") or "heldout"),
                "license": str(entry.get("license") or "CC0-1.0"),
                "deviceCount": len(mod.devices),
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
                **sem_fields,
            }
        )
    return records


def render_golden_vs_flow_html(records: list[dict[str, object]], *, version: str) -> str:
    """Render a self-contained, zero-CDN side-by-side Golden vs cktir-flow comparison HTML page."""
    data_json = json.dumps(records, ensure_ascii=False).replace("</script>", "<\\/script>")
    ver_esc = html.escape(version)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>Human Golden vs cktir-flow v{ver_esc} — Side-by-Side Comparison</title>
<style>
  :root {{
    --bg:#0b1120; --panel:#111827; --card:#1e293b; --border:#334155;
    --fg:#f8fafc; --muted:#94a3b8; --accent:#38bdf8; --ok:#22c55e; --warn:#f59e0b;
  }}
  * {{ box-sizing:border-box; }}
  html, body {{ margin:0; height:100%; background:var(--bg); color:var(--fg); font:13px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif; display:flex; flex-direction:column; overflow:hidden; }}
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
  .workspace.three-mode {{ grid-template-columns:1fr 1fr 1fr; }}
  #pane-semantic {{ display:none; }}
  .workspace.three-mode #pane-semantic {{ display:flex; }}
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
</style>
</head>
<body>
  <div class="topbar">
    <div class="chips" id="chips"></div>
  </div>
  <div class="toolbar">
    <div class="meta" id="meta"></div>
    <div class="controls">
      <button class="ctrl active" id="mode-side" type="button">Side-by-Side</button>
      <button class="ctrl" id="mode-slider" type="button">Split Slider</button>
      <button class="ctrl" id="mode-three" type="button" style="display:none">3-Way (Semantic Plan)</button>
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
    <span>Golden source: <a id="source-link" href="https://github.com/why250/cktir-golden-schematics" target="_blank" rel="noopener">why250/cktir-golden-schematics (CC0-1.0)</a> · Compiler: <code>cktir-flow v{ver_esc}</code></span>
  </div>
  <div class="workspace" id="workspace">
    <div class="pane" id="pane-golden">
      <div class="pane-head" id="head-golden">Human Golden Schematic (CC0-1.0)</div>
      <div class="viewport" id="vp-golden"><div class="stage" id="stage-golden"></div></div>
    </div>
    <div class="pane" id="pane-flow">
      <div class="pane-head" id="head-flow">cktir-flow v{ver_esc} (Zero-Coordinate SPICE → SVG)</div>
      <div class="viewport" id="vp-flow"><div class="stage" id="stage-flow"></div></div>
    </div>
    <div class="pane" id="pane-semantic">
      <div class="pane-head" id="head-semantic">Semantic Plan (semantic-layout-plan-v1)</div>
      <div class="viewport" id="vp-semantic"><div class="stage" id="stage-semantic"></div></div>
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
  golden:   {{ scale: 1, tx: 0, ty: 0 }},
  flow:     {{ scale: 1, tx: 0, ty: 0 }},
  semantic: {{ scale: 1, tx: 0, ty: 0 }},
}};

const chipsEl = document.getElementById("chips");
const metaEl = document.getElementById("meta");
const blurbEl = document.getElementById("blurb-text");
const srcLinkEl = document.getElementById("source-link");
const wsEl = document.getElementById("workspace");
const paneFlow = document.getElementById("pane-flow");
const paneSem = document.getElementById("pane-semantic");
const modeThreeBtn = document.getElementById("mode-three");
const vpG = document.getElementById("vp-golden");
const vpF = document.getElementById("vp-flow");
const stG = document.getElementById("stage-golden");
const stF = document.getElementById("stage-flow");
const vpS = document.getElementById("vp-semantic");
const stS = document.getElementById("stage-semantic");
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
  return mode === "three" ? ["golden", "flow", "semantic"] : ["golden", "flow"];
}}

function applyTransform(which) {{
  const s = state[which];
  const el = which === "golden" ? stG : (which === "semantic" ? stS : stF);
  el.style.transform = `translate(${{s.tx}}px, ${{s.ty}}px) scale(${{s.scale}})`;
}}

function fitOne(which) {{
  const vp = which === "golden" ? vpG : (which === "semantic" ? vpS : vpF);
  const st = which === "golden" ? stG : (which === "semantic" ? stS : stF);
  const svg = st.querySelector("svg");
  if (!svg) return;
  const dims = parseSvgDims(svg);
  svg.setAttribute("width", dims.w);
  svg.setAttribute("height", dims.h);
  const pad = 28;
  const vw = Math.max(100, vp.clientWidth - pad * 2);
  const vh = Math.max(100, vp.clientHeight - pad * 2);
  const scale = Math.min(vw / dims.w, vh / dims.h, 2.2);
  state[which] = {{
    scale,
    tx: (vp.clientWidth - dims.w * scale) / 2,
    ty: (vp.clientHeight - dims.h * scale) / 2,
  }};
  applyTransform(which);
}}

function fitBoth() {{ activeKeys().forEach(fitOne); }}

function renderChips() {{
  chipsEl.innerHTML = "";
  RECORDS.forEach((r, idx) => {{
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "chip" + (idx === curIdx ? " active" : "");
    btn.innerHTML = `<span class="cat">${{r.category}}</span><strong>${{r.title}}</strong><span class="sc">${{r.deviceCount}}T</span>`;
    btn.onclick = () => selectCircuit(idx);
    chipsEl.appendChild(btn);
  }});
}}

function renderFlowTheme() {{
  const r = RECORDS[curIdx];
  if (!r) return;
  stF.innerHTML = r.flowSvgs[curTheme] || r.flowSvgs.classic;
  paneFlow.classList.toggle("dark-bg", curTheme === "dark");
  document.getElementById("head-flow").textContent = `Baseline Flow v{ver_esc} (${{curTheme}} · Score ${{r.flowScore}})`;
  fitOne("flow");
  if (r.semanticSvgs) {{
    stS.innerHTML = r.semanticSvgs[curTheme] || r.semanticSvgs.classic;
    paneSem.classList.toggle("dark-bg", curTheme === "dark");
    document.getElementById("head-semantic").textContent = `Semantic Plan (${{curTheme}} · Int ${{r.semanticInternalScore}} · Wire ${{r.semanticWireLength}} px)`;
    if (mode === "three") fitOne("semantic");
  }}
}}

function selectCircuit(idx) {{
  curIdx = idx;
  const r = RECORDS[idx];
  if (!r) return;
  renderChips();
  stG.innerHTML = r.goldenSvg;
  const hasSem = Boolean(r.semanticSvgs);
  modeThreeBtn.style.display = hasSem ? "" : "none";
  if (!hasSem && mode === "three") {{
    mode = "side";
    wsEl.classList.remove("three-mode");
    document.getElementById("mode-side").classList.add("active");
    modeThreeBtn.classList.remove("active");
  }}
  stF.innerHTML = r.flowSvgs[curTheme] || r.flowSvgs.classic;
  paneFlow.classList.toggle("dark-bg", curTheme === "dark");
  document.getElementById("head-golden").textContent = `Human Golden (${{r.license}} · Score ${{r.goldenScore}})`;
  document.getElementById("head-flow").textContent = `Baseline Flow v{ver_esc} (${{curTheme}} · Score ${{r.flowScore}})`;
  if (hasSem) {{
    stS.innerHTML = r.semanticSvgs[curTheme] || r.semanticSvgs.classic;
    paneSem.classList.toggle("dark-bg", curTheme === "dark");
    document.getElementById("head-semantic").textContent = `Semantic Plan (${{curTheme}} · Int ${{r.semanticInternalScore}} · Wire ${{r.semanticWireLength}} px)`;
  }} else {{
    stS.innerHTML = "";
  }}
  blurbEl.textContent = r.blurb;
  srcLinkEl.href = r.sourceUrl;
  const semPill = hasSem
    ? `<span class="pill pass">Semantic Plan: Int ${{r.semanticInternalScore}} · Wire ${{r.semanticWireLength}} px · AR ${{r.semanticAspectRatio}}</span>`
    : "";
  metaEl.innerHTML = `
    <span class="pill pass">${{r.hardGatesPassed ? "HARD GATES PASS · 0 overlaps" : "AUDIT CHECK"}}</span>
    <span class="pill gold">Golden: ${{r.goldenScore}}</span>
    <span class="pill">Flow Cal: ${{r.flowScore}} (Internal: ${{r.flowInternalScore}})</span>
    ${{semPill}}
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
attachPanZoom(vpS, "semantic");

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
  wsEl.classList.toggle("three-mode", mode === "three");
  document.getElementById("mode-side").classList.toggle("active", mode === "side");
  document.getElementById("mode-slider").classList.toggle("active", mode === "slider");
  modeThreeBtn.classList.toggle("active", mode === "three");
  requestAnimationFrame(fitBoth);
}}
document.getElementById("mode-side").onclick = () => setMode("side");
document.getElementById("mode-slider").onclick = () => setMode("slider");
modeThreeBtn.onclick = () => setMode("three");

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
) -> Path:
    """Build the complete Pages artifact directory with live golden_vs_flow.html and demo schematics."""
    out_dir.mkdir(parents=True, exist_ok=True)
    if copy_demo_dir is not None and copy_demo_dir.is_dir():
        for item in copy_demo_dir.iterdir():
            dest = out_dir / item.name
            if item.is_file():
                shutil.copy2(item, dest)

    live_scores: dict[str, float] = {}
    if benchmarks_dir is not None and benchmarks_dir.is_dir():
        live_scores = _rebuild_demo_benchmarks(benchmarks_dir, out_dir)

    index_path = out_dir / "index.html"
    if index_path.exists():
        txt = index_path.read_text(encoding="utf-8").replace("__CKTIR_FLOW_VERSION__", f"v{__version__}")
        for badge_id, sc in live_scores.items():
            txt = re.sub(
                rf'(<span class="badge" id="{re.escape(badge_id)}">)[^<]*(</span>)',
                rf'\g<1>{sc:.1f} · PASS\g<2>',
                txt,
            )
        index_path.write_text(txt, encoding="utf-8")

    records = _build_circuit_records(manifest_path, CURATED_HELDOUT)
    if not records:
        raise RuntimeError(f"No golden circuits could be compiled from manifest: {manifest_path}")

    out_html = out_dir / "golden_vs_flow.html"
    out_html.write_text(render_golden_vs_flow_html(records, version=__version__), encoding="utf-8")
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
