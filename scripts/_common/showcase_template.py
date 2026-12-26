"""HTML/CSS/JS template for the GitHub Pages Milestone Golden vs cktir-flow showcase."""
from __future__ import annotations

import html
import json

from cktir_flow.viewer_js import PAN_ZOOM_JS_CORE


def render_golden_vs_flow_html(
    records: list[dict[str, object]],
    *,
    version: str,
    git_sha: str = "",
    built_at: str = "",
    heldout_summary: dict[str, object] | None = None,
    real_world_summary: dict[str, object] | None = None,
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
            '<span class="pill pass" title="Aggregate-only blind evaluation; no held-out circuits are shown">'
            f"Blind Held-Out Aggregate: {h_pass}/{h_tot} SVS · {h_ov}/{h_tot} 0-Overlap · Mean {h_mean:.1f}</span>"
        )
    rw_pill = ""
    if real_world_summary:
        rw_tot = int(real_world_summary.get("total_modules", 0))
        rw_hg = int(real_world_summary.get("hard_gates_passed", 0))
        rw_auto = float(real_world_summary.get("avg_auto_score", 0.0))
        rw_sem = float(real_world_summary.get("avg_semantics_score", 0.0))
        rw_delta = float(real_world_summary.get("avg_delta_sem_vs_auto", 0.0))
        rw_pill = (
            '<a class="pill pass" href="real_world_semantics.html" '
            'style="text-decoration:none;" '
            'title="Open interactive 20-module real-world Auto vs cktir.semantics comparison">'
            f"Real-World {rw_tot}-Module Semantics: {rw_hg}/{rw_tot} SVS · "
            f"Auto {rw_auto:.1f} → Sem {rw_sem:.1f} ({rw_delta:+.2f}) ↗</a>"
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
  .eco-bar {{
    display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:8px;
    padding:4px 14px; background:#060a14; border-bottom:1px solid var(--border); font-size:11.5px;
  }}
  .eco-brand {{ font-weight:700; color:#e2e8f0; }}
  .eco-links {{ display:flex; flex-wrap:wrap; align-items:center; gap:4px; }}
  .eco-links a {{ padding:2px 8px; border-radius:6px; color:var(--muted); text-decoration:none; font-weight:500; }}
  .eco-links a:hover {{ color:var(--fg); background:var(--card); }}
  .eco-links a.active {{ color:#06101f; background:var(--accent); font-weight:700; }}
  .eco-ext {{ display:flex; align-items:center; gap:10px; }}
  .eco-ext a {{ color:var(--muted); text-decoration:none; }}
  .eco-ext a:hover {{ color:var(--accent); }}
  .milestone-bar {{
    display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:8px;
    padding:9px 14px; background:#090f1d; border-bottom:1px solid var(--border);
  }}
  .milestone-brand {{ display:flex; align-items:center; gap:8px; font-size:13px; font-weight:700; color:#f8fafc; }}
  .milestone-brand a {{ color:#f8fafc; text-decoration:none; }}
  .milestone-brand a:hover {{ color:var(--accent); }}
  .milestone-sub {{ font-size:11px; font-weight:400; color:var(--muted); }}
  .milestone-kpis {{ display:flex; flex-wrap:wrap; align-items:center; gap:6px; }}
  .view-switch {{ display:inline-flex; background:#0b1120; border:1px solid var(--border); border-radius:7px; padding:2px; gap:2px; flex-shrink:0; }}
  .view-switch a {{ padding:3px 9px; border-radius:5px; font-size:11.5px; font-weight:600; color:var(--muted); text-decoration:none; white-space:nowrap; }}
  .view-switch a:hover {{ color:var(--fg); background:var(--card); }}
  .view-switch a.active {{ background:#0284c7; color:#f8fafc; }}
  .metrics-pop {{ position:relative; display:inline-block; }}
  .metrics-pop summary {{ list-style:none; cursor:pointer; padding:2px 8px; border-radius:999px; font-size:11px; background:var(--card); border:1px solid var(--border); color:var(--accent); white-space:nowrap; }}
  .metrics-pop summary::-webkit-details-marker {{ display:none; }}
  .metrics-pop[open] .metrics-menu {{
    position:absolute; top:calc(100% + 4px); left:0; z-index:20; background:#0f172a; border:1px solid var(--border);
    border-radius:8px; padding:8px 10px; min-width:220px; box-shadow:0 8px 24px rgba(0,0,0,.45);
    display:flex; flex-direction:column; gap:4px; font-size:11.5px; color:#e2e8f0;
  }}
  .blurb.footer-bar {{ border-bottom:none; border-top:1px solid var(--border); padding:4px 14px; font-size:11px; }}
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
    max-width:calc(100% - 20px); overflow:hidden; text-overflow:ellipsis; white-space:nowrap;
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
  <nav class="eco-bar" aria-label="CktIR Ecosystem">
    <span class="eco-brand">CktIR Ecosystem</span>
    <div class="eco-links">
      <a href="https://why250.github.io/cktir/">Portal &amp; IR</a>
      <a class="active" href="https://why250.github.io/cktir-flow/">Schematic Compiler (flow)</a>
      <a href="https://why250.github.io/cktir-eda/">EDA Bridges (eda)</a>
    </div>
    <div class="eco-ext">
      <a href="https://github.com/why250/cktir/blob/main/docs/papers/gauge-invariant-analog-schematic-textualization.md" target="_blank" rel="noopener">Charter Paper &#8599;</a>
      <a href="https://github.com/why250/cktir-flow" target="_blank" rel="noopener">GitHub &#8599;</a>
    </div>
  </nav>
  <header class="milestone-bar">
    <div class="milestone-brand">
      <a href="https://github.com/why250/cktir-flow" target="_blank" rel="noopener">cktir-flow</a>
      <span class="pill pass">Milestone v{ver_esc}</span>
      <span class="milestone-sub">Human Golden vs. Compiled Schematics{sha_badge}{built_badge}</span>
    </div>
    <div class="milestone-kpis">
      <span class="pill">Calibration: {cal_pass}/{cal_total} SVS · Mean {cal_mean:.1f}</span>
      {held_pill}
      {rw_pill}
    </div>
  </header>
  <div class="topbar">
    <div class="view-switch" role="navigation" aria-label="Showcase views">
      <a class="active" href="index.html">Golden Calibration</a>
      <a href="sketch_showcase.html">10*Z² Sketch</a>
      <a href="real_world_semantics.html">20-Module Real-World</a>
    </div>
    <div class="chips" id="chips"></div>
  </div>
  <div class="toolbar">
    <div class="meta" id="meta"></div>
    <div class="controls">
      <button class="ctrl active" id="mode-side" type="button" title="Shortcut: Space">Side-by-Side</button>
      <button class="ctrl" id="mode-slider" type="button" title="Shortcut: Space">Split Slider</button>
      <select class="ctrl" id="theme-select" title="cktir-flow render theme">
        <option value="classic">Theme: classic</option>
        <option value="paper">Theme: paper</option>
        <option value="dark">Theme: dark</option>
        <option value="xschem">Theme: xschem</option>
      </select>
      <label class="sync"><input type="checkbox" id="sync-toggle" checked/> Sync Pan/Zoom</label>
      <button class="ctrl" id="zoom-in" type="button">+</button>
      <button class="ctrl" id="zoom-out" type="button">-</button>
      <button class="ctrl" id="zoom-fit" type="button" title="Shortcut: 0">Fit</button>
    </div>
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
  <footer class="blurb footer-bar">
    <span id="blurb-text"></span>
    <span>Keys: <code>←/→</code> circuit · <code>Space</code> mode · <code>0</code> fit · Golden: <a id="source-link" href="https://github.com/why250/cktir-golden-schematics" target="_blank" rel="noopener">why250/cktir-golden-schematics (CC0-1.0)</a> · <a href="golden_vs_flow.html">Permalink</a></span>
  </footer>

<script>
{PAN_ZOOM_JS_CORE}
const RECORDS = {data_json};
let curIdx = 0, curTheme = "classic", mode = "side", splitPct = 50;
const state = {{ golden: {{ scale: 1, tx: 0, ty: 0 }}, flow: {{ scale: 1, tx: 0, ty: 0 }} }};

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
  return {{ w: parseFloat(svgEl.getAttribute("width")) || 800, h: parseFloat(svgEl.getAttribute("height")) || 600 }};
}}

function activeKeys() {{ return ["golden", "flow"]; }}
function applyTransform(which) {{
  const s = state[which];
  (which === "golden" ? stG : stF).style.transform = `translate(${{s.tx}}px, ${{s.ty}}px) scale(${{s.scale}})`;
}}
function targetObj(k) {{ return {{ state: state[k], apply: () => applyTransform(k) }}; }}
function getTargetsFor(which) {{ return (syncEl.checked ? activeKeys() : [which]).map(targetObj); }}

function fitOne(which) {{
  const vp = which === "golden" ? vpG : vpF;
  const st = which === "golden" ? stG : stF;
  const svg = st.querySelector("svg");
  if (!svg) return;
  const dims = parseSvgDims(svg);
  svg.setAttribute("width", dims.w);
  svg.setAttribute("height", dims.h);
  const isNarrow = vp.clientWidth < 500;
  const padX = isNarrow ? 12 : 28, padTop = isNarrow ? 30 : 28, padBot = isNarrow ? 12 : 28;
  const vw = Math.max(100, vp.clientWidth - padX * 2);
  const vh = Math.max(100, vp.clientHeight - padTop - padBot);
  const scale = Math.min(vw / dims.w, vh / dims.h, 2.2);
  state[which] = {{ scale, tx: (vp.clientWidth - dims.w * scale) / 2, ty: padTop + (vp.clientHeight - padTop - padBot - dims.h * scale) / 2 }};
  applyTransform(which);
}}
function fitBoth() {{ activeKeys().forEach(fitOne); }}

function flowHeaderText(r) {{
  const tag = r.placementStrategy === "sketch_10z2"
    ? "cktir-flow (10·Z² Sketch)"
    : r.placementStrategy === "semantic_plan_v3"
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
  const stratLabel = r.placementStrategy === "sketch_10z2"
    ? "10·Z² Relational Sketch · SVS Verified"
    : r.placementStrategy === "semantic_plan_v3"
    ? "Semantic Plan v3 · Layer D Pass"
    : (r.placementStrategy === "semantic_plan_v2"
      ? "Semantic Plan v2 · Layer D Pass"
      : (r.placementStrategy === "semantic_plan_v1" ? "Semantic Plan · Strict Verified" : ""));
  const stratPill = stratLabel ? `<span class="pill pass">${{stratLabel}}</span>` : "";
  metaEl.innerHTML = `
    <span class="pill pass">${{r.hardGatesPassed ? "HARD GATES PASS" : "AUDIT CHECK"}}</span>
    ${{stratPill}}
    <span class="pill gold">Golden ${{r.goldenScore}}</span>
    <span class="pill">Flow ${{r.flowScore}} (Int ${{r.flowInternalScore}})</span>
    <details class="metrics-pop"><summary>Metrics ▾</summary><div class="metrics-menu">
      <span>Devices: <strong>${{r.deviceCount}}</strong></span>
      <span>Wire length: <strong>${{r.wireLength}} px</strong></span>
      <span>Bends: <strong>${{r.wireBends}}</strong> · AR: <strong>${{r.aspectRatio}}</strong></span>
    </div></details>
  `;
  requestAnimationFrame(fitBoth);
}}

cktirCreatePanZoom(vpG, {{ getTargets: () => getTargetsFor("golden"), wheelStep: 1.14, minScale: 0.15, maxScale: 8.0 }});
cktirCreatePanZoom(vpF, {{ getTargets: () => getTargetsFor("flow"), wheelStep: 1.14, minScale: 0.15, maxScale: 8.0 }});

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

window.addEventListener("keydown", (e) => {{
  if (e.target && /INPUT|SELECT|TEXTAREA/.test(e.target.tagName)) return;
  if (e.key === "ArrowRight" && RECORDS.length) {{ selectCircuit((curIdx + 1) % RECORDS.length); }}
  else if (e.key === "ArrowLeft" && RECORDS.length) {{ selectCircuit((curIdx - 1 + RECORDS.length) % RECORDS.length); }}
  else if (e.key === " ") {{ e.preventDefault(); setMode(mode === "side" ? "slider" : "side"); }}
  else if (e.key === "0") {{ fitBoth(); }}
}});
window.addEventListener("resize", () => requestAnimationFrame(fitBoth));
if (RECORDS.length > 0) selectCircuit(0);
</script>
</body>
</html>
"""
