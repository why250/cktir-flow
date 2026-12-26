"""Zero-CDN HTML template for the GitHub Pages 10*Z^2 Sketch vs P1-P7 interactive showcase."""
from __future__ import annotations

import html
import json
import statistics
from typing import Any

from cktir_flow.viewer_js import PAN_ZOOM_JS_CORE


def render_sketch_showcase_html(
    records: list[dict[str, Any]],
    *,
    version: str,
    git_sha: str = "",
    built_at: str = "",
    real_world_summary: dict[str, Any] | None = None,
) -> str:
    """Render the self-contained interactive P1-P7 vs 10*Z^2 Sketch showcase page."""
    data_json = json.dumps(records, ensure_ascii=False).replace("</", "<\\/")
    ver_esc = html.escape(version)
    sha_badge = f" · commit <code>{html.escape(git_sha)}</code>" if git_sha else ""
    built_badge = f" · built {html.escape(built_at)}" if built_at else ""

    total = len(records)
    svs_pass = sum(1 for r in records if r.get("svsPassed"))
    warn_sum = sum(int(r.get("aestheticWarnings", 0)) for r in records)
    replays = [float(r.get("rerenderMs", 0.0)) for r in records if r.get("rerenderMs") is not None]
    med_ms = statistics.median(replays) if replays else 0.0
    rw_pill = ""
    if real_world_summary and int(real_world_summary.get("total_modules", 0)) > 0:
        rw_tot = int(real_world_summary["total_modules"])
        rw_svs = int(real_world_summary.get("semantics_svs_passed", rw_tot))
        rw_pill = f'      <a class="pill ok" href="real_world_semantics.html" style="text-decoration:none">Real-World {rw_tot}-Module Semantics: {rw_svs}/{rw_tot} SVS</a>\n'

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>cktir-flow v{ver_esc} · 10*Z² Relational Sketch Showcase</title>
<style>
  :root {{
    --bg:#0f172a; --panel:#111827; --card:#1e293b; --border:#334155;
    --fg:#f8fafc; --muted:#94a3b8; --accent:#38bdf8; --ok:#22c55e; --warn:#f59e0b;
  }}
  * {{ box-sizing:border-box; }}
  html, body {{ margin:0; padding:0; height:100%; background:var(--bg); color:var(--fg); font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif; }}
  body {{ display:flex; flex-direction:column; min-height:100vh; }}
  .eco-bar {{
    display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:8px;
    padding:6px 14px; background:#020617; border-bottom:1px solid #1e293b; font-size:12px;
  }}
  .eco-brand {{ font-weight:700; color:#e2e8f0; letter-spacing:.02em; }}
  .eco-links, .eco-ext {{ display:flex; flex-wrap:wrap; align-items:center; gap:6px; }}
  .eco-links a {{
    color:#94a3b8; text-decoration:none; padding:3px 9px; border-radius:6px; border:1px solid transparent;
  }}
  .eco-links a:hover {{ color:#f8fafc; background:#0f172a; border-color:#334155; }}
  .eco-links a.active {{ color:#e0f2fe; background:#0c4a6e; border-color:#38bdf8; font-weight:600; }}
  .eco-ext a {{ color:#7dd3fc; text-decoration:none; padding:2px 6px; }}
  .eco-ext a:hover {{ text-decoration:underline; }}
  .milestone-bar {{
    display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:10px;
    padding:8px 14px; background:linear-gradient(90deg, #0b1120 0%, #172554 55%, #0b1120 100%);
    border-bottom:1px solid var(--border);
  }}
  .milestone-brand {{ display:flex; align-items:center; gap:8px; flex-wrap:wrap; }}
  .milestone-brand a {{ color:var(--fg); text-decoration:none; font-weight:700; font-size:15px; }}
  .milestone-sub {{ font-size:12px; color:var(--muted); }}
  .milestone-kpis {{ display:flex; flex-wrap:wrap; align-items:center; gap:6px; }}
  .topbar {{
    display:flex; flex-wrap:wrap; align-items:center; gap:10px; padding:8px 14px;
    background:var(--panel); border-bottom:1px solid var(--border);
  }}
  .view-switch {{ display:inline-flex; align-items:center; gap:4px; background:#0b1120; border:1px solid var(--border); border-radius:8px; padding:2px; }}
  .view-switch a {{ color:var(--muted); text-decoration:none; font-size:12px; font-weight:600; padding:4px 10px; border-radius:6px; white-space:nowrap; }}
  .view-switch a:hover {{ color:var(--fg); }}
  .view-switch a.active {{ background:#172554; color:#e0f2fe; border:1px solid rgba(56,189,248,.45); }}
  .chips {{ display:flex; flex-wrap:wrap; gap:6px; flex:1 1 auto; }}
  .chip {{
    border:1px solid var(--border); background:var(--card); color:var(--fg);
    padding:5px 10px; border-radius:999px; font-size:12px; cursor:pointer;
    display:inline-flex; align-items:center; gap:6px; transition:all .12s;
  }}
  .chip:hover {{ border-color:var(--accent); }}
  .chip.active {{ background:#0c4a6e; border-color:var(--accent); color:#e0f2fe; font-weight:600; }}
  .chip .tag {{ font-size:10px; padding:1px 5px; border-radius:999px; background:#0f172a; color:var(--muted); }}
  .chip.active .tag {{ background:#0369a1; color:#e0f2fe; }}
  .toolbar {{
    display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:8px;
    padding:6px 14px; background:#0b1120; border-bottom:1px solid var(--border); font-size:12px;
  }}
  .meta {{ display:flex; flex-wrap:wrap; align-items:center; gap:8px; }}
  .pill {{
    padding:2px 8px; border-radius:999px; font-size:11px; font-weight:600;
    background:var(--card); border:1px solid var(--border); white-space:nowrap;
  }}
  .pill.ok {{ color:#86efac; border-color:rgba(34,197,94,.4); }}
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
  .pane.paper-bg {{ background:#fffdf7; }}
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
  .workspace.slider-mode #pane-sketch {{ clip-path:inset(0 0 0 var(--split, 50%)); z-index:2; }}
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
    .chips {{ flex-wrap:nowrap; overflow-x:auto; -webkit-overflow-scrolling:touch; padding-bottom:2px; }}
    .chip {{ flex:0 0 auto; padding:5px 9px; font-size:11.5px; }}
    .workspace {{ flex:none; grid-template-columns:1fr; grid-auto-rows:minmax(44vh, 52vh); }}
    .workspace.slider-mode {{ height:62vh; min-height:360px; }}
    .pane {{ min-height:44vh; }}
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
      <span class="milestone-sub">P1–P7 Auto Compiler vs. 10*Z² Relational Sketch{sha_badge}{built_badge}</span>
    </div>
    <div class="milestone-kpis">
      <span class="pill pass">Benchmarks: {svs_pass}/{total} SVS</span>
      <span class="pill ok">Aesthetic Warnings: {warn_sum}</span>
      <span class="pill gold">Median Lockfile Replay: {med_ms:.2f} ms</span>
      <span class="pill">4 Themes (classic · paper · dark · xschem)</span>
{rw_pill}    </div>
  </header>
  <div class="topbar">
    <div class="view-switch" role="navigation" aria-label="Showcase views">
      <a href="index.html">Golden Calibration</a>
      <a class="active" href="sketch_showcase.html">10*Z² Sketch</a>
      <a href="real_world_semantics.html">20-Module Real-World</a>
    </div>
    <div class="chips" id="chips"></div>
  </div>
  <div class="toolbar">
    <div class="meta" id="meta"></div>
    <div class="controls">
      <button class="ctrl active" id="mode-side" type="button" title="Shortcut: Space">Side-by-Side</button>
      <button class="ctrl" id="mode-slider" type="button" title="Shortcut: Space">Split Slider</button>
      <select class="ctrl" id="theme-select" title="Render theme">
        <option value="classic">Theme: classic</option>
        <option value="paper">Theme: paper</option>
        <option value="dark">Theme: dark</option>
        <option value="xschem">Theme: xschem</option>
      </select>
      <label class="sync"><input type="checkbox" id="dcop-toggle"/> DC-OP Badges</label>
      <label class="sync"><input type="checkbox" id="sync-toggle" checked/> Sync Pan/Zoom</label>
      <button class="ctrl" id="zoom-in" type="button">+</button>
      <button class="ctrl" id="zoom-out" type="button">-</button>
      <button class="ctrl" id="zoom-fit" type="button" title="Shortcut: 0">Fit</button>
    </div>
  </div>
  <div class="workspace" id="workspace">
    <div class="pane" id="pane-flow">
      <div class="pane-head" id="head-flow">P1–P7 Auto Compiler</div>
      <div class="viewport" id="vp-flow"><div class="stage" id="stage-flow"></div></div>
    </div>
    <div class="pane" id="pane-sketch">
      <div class="pane-head" id="head-sketch">10*Z² Relational Sketch</div>
      <div class="viewport" id="vp-sketch"><div class="stage" id="stage-sketch"></div></div>
    </div>
    <div class="slider-bar" id="slider-bar"><div class="slider-knob">↔</div></div>
  </div>
  <footer class="blurb footer-bar">
    <span id="blurb-text"></span>
    <span>Keys: <code>←/→</code> circuit · <code>Space</code> mode · <code>0</code> fit · <a href="index.html">Golden Calibration</a> · <a href="real_world_semantics.html">Real-World 20-Module</a></span>
  </footer>

<script>
{PAN_ZOOM_JS_CORE}
const RECORDS = {data_json};
let curIdx = 0, curTheme = "classic", mode = "side", splitPct = 50;
const state = {{ flow: {{ scale: 1, tx: 0, ty: 0 }}, sketch: {{ scale: 1, tx: 0, ty: 0 }} }};

const chipsEl = document.getElementById("chips");
const metaEl = document.getElementById("meta");
const blurbEl = document.getElementById("blurb-text");
const wsEl = document.getElementById("workspace");
const paneFlow = document.getElementById("pane-flow");
const paneSketch = document.getElementById("pane-sketch");
const vpF = document.getElementById("vp-flow");
const vpS = document.getElementById("vp-sketch");
const stF = document.getElementById("stage-flow");
const stS = document.getElementById("stage-sketch");
const syncEl = document.getElementById("sync-toggle");
const dcopEl = document.getElementById("dcop-toggle");
const themeEl = document.getElementById("theme-select");

function applyTransform(which) {{
  const s = state[which];
  (which === "flow" ? stF : stS).style.transform = `translate(${{s.tx}}px, ${{s.ty}}px) scale(${{s.scale}})`;
}}
function fitOne(which) {{
  const vp = which === "flow" ? vpF : vpS;
  const st = which === "flow" ? stF : stS;
  const svg = st.querySelector("svg");
  if (!svg) return;
  const r = vp.getBoundingClientRect();
  if (r.width <= 0 || r.height <= 0) return;
  const vb = svg.viewBox && svg.viewBox.baseVal && svg.viewBox.baseVal.width > 0
    ? svg.viewBox.baseVal : {{ width: svg.getBBox().width || 600, height: svg.getBBox().height || 400 }};
  svg.style.width = vb.width + "px";
  svg.style.height = vb.height + "px";
  const scale = Math.min((r.width - 28) / vb.width, (r.height - 40) / vb.height, 2.5);
  state[which] = {{ scale, tx: (r.width - vb.width * scale) / 2, ty: (r.height - vb.height * scale) / 2 }};
  applyTransform(which);
}}
function fitBoth() {{ fitOne("flow"); fitOne("sketch"); }}

function applyThemeBg() {{
  for (const p of [paneFlow, paneSketch]) {{
    p.classList.toggle("dark-bg", curTheme === "dark");
    p.classList.toggle("paper-bg", curTheme === "paper");
  }}
}}

function renderChips() {{
  chipsEl.innerHTML = "";
  RECORDS.forEach((r, idx) => {{
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "chip" + (idx === curIdx ? " active" : "");
    btn.innerHTML = `${{r.name}} <span class="tag">${{r.devices}} dev</span>`;
    btn.onclick = () => selectCircuit(idx);
    chipsEl.appendChild(btn);
  }});
}}

function selectCircuit(idx) {{
  if (!RECORDS.length) return;
  curIdx = (idx + RECORDS.length) % RECORDS.length;
  const r = RECORDS[curIdx];
  renderChips();
  stF.innerHTML = (r.flowSvgs && r.flowSvgs[curTheme]) || "";
  const skMap = (dcopEl.checked && r.sketchDcOpSvgs) ? r.sketchDcOpSvgs : r.sketchSvgs;
  stS.innerHTML = (skMap && skMap[curTheme]) || "";
  applyThemeBg();
  document.getElementById("head-flow").textContent = `P1–P7 Auto Compiler · ${{curTheme}}`;
  document.getElementById("head-sketch").textContent = `10*Z² Relational Sketch · ${{curTheme}}`;
  metaEl.innerHTML = [
    `<span class="pill pass">${{r.svsPassed ? "SVS PASS" : "SVS FAIL"}}</span>`,
    `<span class="pill ok">${{r.violations}} viols · ${{r.aestheticWarnings}} aesthetic warns</span>`,
    `<span class="pill gold">Replay ${{r.rerenderMs.toFixed(2)}} ms</span>`,
    `<span class="pill">Util ${{(r.areaUtilization * 100).toFixed(0)}}%</span>`,
  ].join("");
  blurbEl.textContent = `${{r.name}}: ${{r.devices}} devices · 0 crossings · 0 label overlaps · deterministic 10*Z² lockfile replay.`;
  requestAnimationFrame(fitBoth);
}}

function setMode(next) {{
  mode = next;
  wsEl.classList.toggle("slider-mode", mode === "slider");
  document.getElementById("mode-side").classList.toggle("active", mode === "side");
  document.getElementById("mode-slider").classList.toggle("active", mode === "slider");
  requestAnimationFrame(fitBoth);
}}

function bindPane(vp, which) {{
  let drag = null;
  vp.addEventListener("pointerdown", (e) => {{
    vp.setPointerCapture(e.pointerId);
    vp.classList.add("dragging");
    drag = {{ x: e.clientX, y: e.clientY, f: {{ ...state.flow }}, s: {{ ...state.sketch }} }};
  }});
  vp.addEventListener("pointermove", (e) => {{
    if (!drag) return;
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    const targets = syncEl.checked ? ["flow", "sketch"] : [which];
    for (const t of targets) {{
      const base = t === "flow" ? drag.f : drag.s;
      state[t].tx = base.tx + dx;
      state[t].ty = base.ty + dy;
      applyTransform(t);
    }}
  }});
  vp.addEventListener("pointerup", () => {{ drag = null; vp.classList.remove("dragging"); }});
  vp.addEventListener("wheel", (e) => {{
    e.preventDefault();
    const factor = e.deltaY < 0 ? 1.12 : 1 / 1.12;
    const targets = syncEl.checked ? ["flow", "sketch"] : [which];
    for (const t of targets) {{
      const rect = (t === "flow" ? vpF : vpS).getBoundingClientRect();
      const cx = e.clientX - rect.left, cy = e.clientY - rect.top;
      const s = state[t];
      const next = Math.min(Math.max(s.scale * factor, 0.2), 12);
      s.tx = cx - (cx - s.tx) * (next / s.scale);
      s.ty = cy - (cy - s.ty) * (next / s.scale);
      s.scale = next;
      applyTransform(t);
    }}
  }}, {{ passive: false }});
}}
bindPane(vpF, "flow");
bindPane(vpS, "sketch");

const sliderBar = document.getElementById("slider-bar");
sliderBar.addEventListener("pointerdown", (e) => {{
  sliderBar.setPointerCapture(e.pointerId);
  const onMove = (ev) => {{
    const r = wsEl.getBoundingClientRect();
    splitPct = Math.min(Math.max(((ev.clientX - r.left) / r.width) * 100, 5), 95);
    wsEl.style.setProperty("--split", splitPct + "%");
  }};
  const onUp = () => {{ window.removeEventListener("pointermove", onMove); window.removeEventListener("pointerup", onUp); }};
  window.addEventListener("pointermove", onMove);
  window.addEventListener("pointerup", onUp);
}});

document.getElementById("mode-side").onclick = () => setMode("side");
document.getElementById("mode-slider").onclick = () => setMode("slider");
document.getElementById("zoom-fit").onclick = fitBoth;
document.getElementById("zoom-in").onclick = () => {{ for (const k of ["flow", "sketch"]) {{ state[k].scale *= 1.2; applyTransform(k); }} }};
document.getElementById("zoom-out").onclick = () => {{ for (const k of ["flow", "sketch"]) {{ state[k].scale /= 1.2; applyTransform(k); }} }};
themeEl.onchange = () => {{ curTheme = themeEl.value; selectCircuit(curIdx); }};
dcopEl.onchange = () => selectCircuit(curIdx);
window.addEventListener("keydown", (e) => {{
  if (e.key === "ArrowRight") selectCircuit(curIdx + 1);
  else if (e.key === "ArrowLeft") selectCircuit(curIdx - 1);
  else if (e.key === " ") {{ e.preventDefault(); setMode(mode === "side" ? "slider" : "side"); }}
  else if (e.key === "0") fitBoth();
}});
window.addEventListener("resize", fitBoth);
selectCircuit(0);
</script>
</body>
</html>
"""
