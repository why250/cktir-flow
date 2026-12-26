"""HTML/CSS/JS template for the Real-World 20-Module Auto vs cktir.semantics Pages dashboard."""
from __future__ import annotations

import html
import json
from typing import Any

from cktir_flow.viewer_js import PAN_ZOOM_JS_CORE


def render_real_world_semantics_html(
    summary: dict[str, Any],
    visual_records: list[dict[str, Any]],
    *,
    version: str,
    git_sha: str = "",
    built_at: str = "",
) -> str:
    """Render a self-contained, zero-CDN side-by-side Auto vs cktir.semantics dashboard."""
    data_json = json.dumps(visual_records, ensure_ascii=False).replace("</script>", "<\\/script>")
    ver_esc = html.escape(version)
    sha_badge = f" · <code>{html.escape(git_sha)}</code>" if git_sha else ""
    built_badge = f" · Built {html.escape(built_at)}" if built_at else ""
    agg = summary["aggregates"]
    tot = int(agg["total_modules"])
    hg = int(agg["hard_gates_passed"])
    aud = int(agg["audit_clean_count"])
    avg_a = float(agg["avg_auto_score"])
    avg_s = float(agg["avg_semantics_score"])
    avg_d = float(agg["avg_delta_sem_vs_auto"])
    sd_d = float(agg["serdes_avg_delta"])
    sg_d = float(agg["sg13g2_avg_delta"])
    delta_cls = "pass" if avg_d >= 0 else "warn"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>cktir-flow v{ver_esc} — Real-World {tot}-Module Auto vs cktir.semantics Dashboard</title>
<style>
  :root {{
    --bg:#0b1120; --panel:#111827; --card:#1e293b; --border:#334155;
    --fg:#f8fafc; --muted:#94a3b8; --accent:#38bdf8; --ok:#22c55e; --warn:#f59e0b; --bad:#ef4444;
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
  .topbar {{
    display:flex; flex-wrap:wrap; align-items:center; gap:8px; padding:8px 14px;
    background:var(--panel); border-bottom:1px solid var(--border); max-height:110px; overflow-y:auto;
  }}
  .chips {{ display:flex; flex-wrap:wrap; gap:6px; flex:1 1 auto; }}
  .chip {{
    background:var(--card); color:var(--fg); border:1px solid var(--border); border-radius:8px;
    padding:4px 9px; cursor:pointer; font-size:11.5px; display:flex; align-items:center; gap:5px;
    transition:border-color .15s, background .15s;
  }}
  .chip:hover {{ border-color:#60a5fa; }}
  .chip.active {{ border-color:var(--accent); background:#172554; }}
  .chip .cat {{ font-size:9.5px; color:var(--muted); text-transform:uppercase; }}
  .chip .dpos {{ font-size:11px; font-weight:700; color:#86efac; }}
  .chip .dneg {{ font-size:11px; font-weight:700; color:#fca5a5; }}
  .chip .dflat {{ font-size:11px; font-weight:700; color:#cbd5e1; }}
  .toolbar {{
    display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:10px;
    padding:8px 14px; background:#0f172a; border-bottom:1px solid var(--border);
  }}
  .meta {{ display:flex; flex-wrap:wrap; align-items:center; gap:7px; }}
  .pill {{
    padding:2px 8px; border-radius:999px; font-size:11px; background:var(--card);
    border:1px solid var(--border); color:#e2e8f0; white-space:nowrap; text-decoration:none;
  }}
  .pill.pass {{ color:#86efac; border-color:rgba(34,197,94,.45); background:#14532d; }}
  .pill.warn {{ color:#fde68a; border-color:rgba(245,158,11,.45); background:#451a03; }}
  .pill.bad {{ color:#fca5a5; border-color:rgba(239,68,68,.45); background:#450a0a; }}
  .controls {{ display:flex; flex-wrap:wrap; align-items:center; gap:6px; }}
  button.ctrl, select.ctrl {{
    background:var(--card); color:var(--fg); border:1px solid var(--border); border-radius:6px;
    padding:4px 9px; font-size:12px; cursor:pointer;
  }}
  button.ctrl.active {{ border-color:var(--accent); background:#172554; color:#e0f2fe; }}
  label.sync {{ display:inline-flex; align-items:center; gap:4px; font-size:12px; color:var(--muted); cursor:pointer; }}
  .workspace {{ flex:1 1 auto; position:relative; display:grid; grid-template-columns:1fr 1fr; gap:2px; background:var(--border); min-height:0; }}
  .workspace.slider-mode {{ display:block; }}
  .pane {{ position:relative; background:#ffffff; overflow:hidden; display:flex; flex-direction:column; min-height:0; }}
  .pane-head {{
    position:absolute; top:8px; left:10px; z-index:5; pointer-events:none;
    background:rgba(15,23,42,.88); color:#f8fafc; padding:3px 9px; border-radius:6px;
    font-size:11px; font-weight:600; border:1px solid rgba(148,163,184,.35);
    max-width:calc(100% - 20px); overflow:hidden; text-overflow:ellipsis; white-space:nowrap;
  }}
  .viewport {{ position:relative; width:100%; height:100%; overflow:hidden; cursor:grab; touch-action:none; }}
  .viewport.dragging {{ cursor:grabbing; }}
  .stage {{ position:absolute; top:0; left:0; transform-origin:0 0; will-change:transform; }}
  .stage svg {{ display:block; }}
  .workspace.slider-mode .pane {{ position:absolute; inset:0; }}
  .workspace.slider-mode #pane-sem {{ clip-path:inset(0 0 0 var(--split, 50%)); z-index:2; }}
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
    html, body {{ height:auto; min-height:100%; overflow-y:auto; }}
    .milestone-sub {{ display:none; }}
    .workspace {{ flex:none; grid-template-columns:1fr; grid-auto-rows:minmax(44vh, 52vh); }}
    .workspace.slider-mode {{ height:62vh; min-height:360px; }}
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
      <a href="index.html">cktir-flow</a>
      <span class="pill pass">Real-World {tot}-Module Semantics</span>
      <span class="milestone-sub">Zero-Hint Auto vs Coordinate-Free cktir.semantics (v0.2){sha_badge}{built_badge}</span>
    </div>
    <div class="milestone-kpis">
      <span class="pill pass">Hard Gates: {hg}/{tot}</span>
      <span class="pill pass">Audit Clean: {aud}/{tot}</span>
      <span class="pill {delta_cls}">Avg: {avg_a:.1f} → {avg_s:.1f} ({avg_d:+.2f})</span>
      <span class="pill">SerDes Δ {sd_d:+.2f} · SG13G2 Δ {sg_d:+.2f}</span>
      <a class="pill" href="real_world_semantics_summary.json" style="color:#38bdf8;">Summary JSON</a>
      <a class="pill" href="https://why250.github.io/cktir-eda/#gallery" target="_blank" rel="noopener" style="color:#38bdf8;">Xschem Projects (cktir-eda) &#8599;</a>
      <a class="pill" href="index.html" style="color:#38bdf8;">← Golden vs Flow</a>
    </div>
  </header>
  <div class="topbar">
    <div class="view-switch" role="navigation" aria-label="Showcase views">
      <a href="index.html">Golden Calibration</a>
      <a class="active" href="real_world_semantics.html">20-Module Real-World</a>
    </div>
    <div class="chips" id="chips"></div>
  </div>
  <div class="toolbar">
    <div class="meta" id="meta"></div>
    <div class="controls">
      <select class="ctrl" id="family-filter" title="Filter benchmark family">
        <option value="all">Family: All ({tot})</option>
        <option value="sky130_serdes_5g">SKY130 SerDes 5G ({int(agg['serdes_count'])})</option>
        <option value="sg13g2_2p4ghz_lc_vco_fpll">IHP SG13G2 FPLL ({int(agg['sg13g2_count'])})</option>
      </select>
      <button class="ctrl active" id="mode-side" type="button">Side-by-Side</button>
      <button class="ctrl" id="mode-slider" type="button">Split Slider</button>
      <label class="sync"><input type="checkbox" id="sync-toggle" checked/> Sync Pan/Zoom</label>
      <button class="ctrl" id="zoom-in" type="button">+</button>
      <button class="ctrl" id="zoom-out" type="button">-</button>
      <button class="ctrl" id="zoom-fit" type="button">Fit</button>
    </div>
  </div>
  <div class="workspace" id="workspace">
    <div class="pane" id="pane-auto">
      <div class="pane-head" id="head-auto">Zero-Hint Auto</div>
      <div class="viewport" id="vp-auto"><div class="stage" id="stage-auto"></div></div>
    </div>
    <div class="pane" id="pane-sem">
      <div class="pane-head" id="head-sem">cktir.semantics (v0.2)</div>
      <div class="viewport" id="vp-sem"><div class="stage" id="stage-sem"></div></div>
    </div>
    <div class="slider-bar" id="slider-bar"><div class="slider-knob">↔</div></div>
  </div>

<script>
{PAN_ZOOM_JS_CORE}
const ALL_RECORDS = {data_json};
let filtered = ALL_RECORDS.slice();
let curIdx = 0, mode = "side", splitPct = 50;
const state = {{ auto: {{ scale: 1, tx: 0, ty: 0 }}, sem: {{ scale: 1, tx: 0, ty: 0 }} }};

const chipsEl = document.getElementById("chips");
const metaEl = document.getElementById("meta");
const wsEl = document.getElementById("workspace");
const vpA = document.getElementById("vp-auto");
const vpS = document.getElementById("vp-sem");
const stA = document.getElementById("stage-auto");
const stS = document.getElementById("stage-sem");
const syncEl = document.getElementById("sync-toggle");
const famEl = document.getElementById("family-filter");

function parseSvgDims(svgEl) {{
  if (!svgEl) return {{ w: 800, h: 600 }};
  const vb = svgEl.getAttribute("viewBox");
  if (vb) {{
    const p = vb.trim().split(/[\\s,]+/).map(Number);
    if (p.length === 4 && p[2] > 0 && p[3] > 0) return {{ w: p[2], h: p[3] }};
  }}
  return {{ w: parseFloat(svgEl.getAttribute("width")) || 800, h: parseFloat(svgEl.getAttribute("height")) || 600 }};
}}

function activeKeys() {{ return ["auto", "sem"]; }}
function applyTransform(which) {{
  const s = state[which];
  (which === "auto" ? stA : stS).style.transform = `translate(${{s.tx}}px, ${{s.ty}}px) scale(${{s.scale}})`;
}}
function targetObj(k) {{ return {{ state: state[k], apply: () => applyTransform(k) }}; }}
function getTargetsFor(which) {{ return (syncEl.checked ? activeKeys() : [which]).map(targetObj); }}

function fitOne(which) {{
  const vp = which === "auto" ? vpA : vpS;
  const st = which === "auto" ? stA : stS;
  const svg = st.querySelector("svg");
  if (!svg) return;
  const dims = parseSvgDims(svg);
  svg.setAttribute("width", dims.w);
  svg.setAttribute("height", dims.h);
  const pad = 28;
  const vw = Math.max(100, vp.clientWidth - pad * 2);
  const vh = Math.max(100, vp.clientHeight - pad * 2);
  const scale = Math.min(vw / dims.w, vh / dims.h, 2.2);
  state[which] = {{ scale, tx: (vp.clientWidth - dims.w * scale) / 2, ty: pad + (vp.clientHeight - pad * 2 - dims.h * scale) / 2 }};
  applyTransform(which);
}}
function fitBoth() {{ activeKeys().forEach(fitOne); }}

function renderChips() {{
  chipsEl.innerHTML = "";
  filtered.forEach((r, idx) => {{
    const b = document.createElement("button");
    b.type = "button";
    b.className = "chip" + (idx === curIdx ? " active" : "");
    const d = r.delta_score;
    const dCls = d > 0.05 ? "dpos" : (d < -0.05 ? "dneg" : "dflat");
    const dStr = (d >= 0 ? "+" : "") + d.toFixed(1);
    const pdkTag = r.pdk === "ihp_sg13g2" ? "SG13G2" : "SKY130";
    b.innerHTML = `<span class="cat">${{pdkTag}}</span><span>${{r.id.replace(/^sky130_serdes_/, "").replace(/^sg13g2_/, "")}}</span><span class="${{dCls}}">${{dStr}}</span>`;
    b.onclick = () => selectModule(idx);
    chipsEl.appendChild(b);
  }});
}}

function selectModule(idx) {{
  if (!filtered.length) return;
  curIdx = Math.max(0, Math.min(idx, filtered.length - 1));
  const r = filtered[curIdx];
  renderChips();
  stA.innerHTML = r.autoSvg || "";
  stS.innerHTML = r.semanticsSvg || "";
  document.getElementById("head-auto").textContent =
    `Auto · Score ${{r.auto.layout_score.toFixed(1)}} · Xings ${{r.auto.wire_device_crossings}} · Stubs ${{r.auto.distant_net_stubs}} · Wire ${{r.auto.total_wire_length}} px`;
  document.getElementById("head-sem").textContent = r.sketchRendered
    ? `10·Z² Relational Sketch (SVS Verified) · Sem Score ${{r.semantics.layout_score.toFixed(1)}}`
    : `cktir.semantics (v0.2) · Score ${{r.semantics.layout_score.toFixed(1)}} · Xings ${{r.semantics.wire_device_crossings}} · Stubs ${{r.semantics.distant_net_stubs}} · Wire ${{r.semantics.total_wire_length}} px`;
  const d = r.delta_score;
  const dCls = d >= 0 ? "pass" : "bad";
  const hgCls = r.semantics.hard_gates_passed ? "pass" : "bad";
  const auCls = r.audit.ok ? "pass" : "warn";
  metaEl.innerHTML =
    `<span class="pill"><strong>${{r.id}}</strong> (${{r.top_module}})</span>` +
    `<span class="pill">${{r.device_count}} devs · ${{r.instance_count}} insts</span>` +
    `<span class="pill ${{hgCls}}">Hard Gate: ${{r.semantics.hard_gates_passed ? "PASS" : "FAIL"}}</span>` +
    `<span class="pill ${{auCls}}">Audit: ${{r.audit.ok ? "CLEAN" : "WARN"}} (${{r.audit.fresh_count}} fresh)</span>` +
    `<span class="pill ${{dCls}}">Δ Score: ${{d >= 0 ? "+" : ""}}${{d.toFixed(2)}}</span>`;
  requestAnimationFrame(fitBoth);
}}

famEl.onchange = () => {{
  const v = famEl.value;
  filtered = v === "all" ? ALL_RECORDS.slice() : ALL_RECORDS.filter(r => r.source_id === v);
  selectModule(0);
}};

document.getElementById("mode-side").onclick = () => {{
  mode = "side";
  wsEl.classList.remove("slider-mode");
  document.getElementById("mode-side").classList.add("active");
  document.getElementById("mode-slider").classList.remove("active");
  requestAnimationFrame(fitBoth);
}};
document.getElementById("mode-slider").onclick = () => {{
  mode = "slider";
  wsEl.classList.add("slider-mode");
  document.getElementById("mode-slider").classList.add("active");
  document.getElementById("mode-side").classList.remove("active");
  requestAnimationFrame(fitBoth);
}};
document.getElementById("zoom-in").onclick = () => zoomAtCenter(vpS, 1.25, activeKeys().map(targetObj));
document.getElementById("zoom-out").onclick = () => zoomAtCenter(vpS, 0.8, activeKeys().map(targetObj));
document.getElementById("zoom-fit").onclick = fitBoth;

bindViewportPanZoom(vpA, () => getTargetsFor("auto"));
bindViewportPanZoom(vpS, () => getTargetsFor("sem"));

const sliderBar = document.getElementById("slider-bar");
let sliding = false;
sliderBar.addEventListener("pointerdown", e => {{ sliding = true; sliderBar.setPointerCapture(e.pointerId); }});
sliderBar.addEventListener("pointermove", e => {{
  if (!sliding) return;
  const rect = wsEl.getBoundingClientRect();
  splitPct = Math.max(5, Math.min(95, ((e.clientX - rect.left) / rect.width) * 100));
  wsEl.style.setProperty("--split", splitPct.toFixed(2) + "%");
}});
sliderBar.addEventListener("pointerup", () => {{ sliding = false; }});

window.addEventListener("keydown", e => {{
  if (e.target && /INPUT|SELECT|TEXTAREA/.test(e.target.tagName)) return;
  if (e.key === "ArrowRight" && filtered.length) {{ selectModule((curIdx + 1) % filtered.length); }}
  else if (e.key === "ArrowLeft" && filtered.length) {{ selectModule((curIdx - 1 + filtered.length) % filtered.length); }}
  else if (e.key === " ") {{ e.preventDefault(); setMode(mode === "side" ? "slider" : "side"); }}
  else if (e.key === "0") {{ fitBoth(); }}
}});
window.addEventListener("resize", fitBoth);
selectModule(0);
</script>
</body>
</html>
"""
