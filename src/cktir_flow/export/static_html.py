"""Self-contained, 100% offline read-only single-file HTML schematic exporter (v0.9.0 -> v0.12.0)."""
from __future__ import annotations

import html
import json
from collections.abc import Mapping
from typing import Any

from cktir.model import Module
from cktir.schematic import CompiledSchematic


def _collect_topology_index(module: Module) -> tuple[list[str], list[str]]:
    devices = sorted(list(module.devices.keys()) + list(module.instances.keys()))
    nets: set[str] = set(module.ports.keys())
    for dev in module.devices.values():
        nets.update(dev.pins.values())
    for inst in module.instances.values():
        nets.update(inst.pin_bindings.values())
    return devices, sorted(nets)


def _safe_json_script(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")


def _module_entry(name: str, compiled: CompiledSchematic) -> dict[str, Any]:
    metrics = compiled.metrics
    return {
        "module": name,
        "svg": compiled.svg,
        "layout_score": round(float(getattr(metrics, "layout_score", 0.0)), 2),
        "hard_gates_passed": bool(getattr(metrics, "hard_gates_passed", False)),
        "solver": str(getattr(compiled, "solver_used", "") or "flow"),
    }


def build_static_html(
    module: Module,
    page: CompiledSchematic,
    *,
    title: str | None = None,
    source_label: str | None = None,
    submodules: Mapping[str, CompiledSchematic] | None = None,
    theme: str = "classic",
) -> str:
    """Emit a zero-CDN, zero-fetch, read-only interactive single-file HTML schematic viewer."""
    devices, nets = _collect_topology_index(module)
    metrics = page.metrics
    score = float(getattr(metrics, "layout_score", 0.0))
    passed = bool(getattr(metrics, "hard_gates_passed", False))
    solver = str(getattr(page, "solver_used", "") or "flow")
    initial_dark = (theme or "classic").strip().lower() == "dark"

    # Deduplicate embedded submodule SVGs by canonical module name
    modules_map: dict[str, dict[str, Any]] = {module.name: _module_entry(module.name, page)}
    if submodules:
        for sub_name, sub_page in sorted(submodules.items()):
            if sub_name not in modules_map:
                modules_map[sub_name] = _module_entry(sub_name, sub_page)

    raw_title = title or f"{module.name} — CktIR Schematic"
    esc_title = html.escape(raw_title, quote=True)
    esc_module = html.escape(module.name, quote=True)
    esc_solver = html.escape(solver, quote=True)
    source_chip = (
        f'<span class="pill muted">{html.escape(source_label, quote=True)}</span>'
        if source_label
        else ""
    )
    gate_cls = "pass" if passed else "fail"
    gate_text = "Hard Gates: PASS" if passed else "Hard Gates: FAIL"
    meta_json = _safe_json_script(
        {
            "module": module.name,
            "source_label": source_label or "",
            "layout_score": score,
            "hard_gates_passed": passed,
            "solver": solver,
            "theme": theme,
            "devices": devices,
            "nets": nets,
            "submodules": sorted(k for k in modules_map if k != module.name),
        }
    )
    modules_json = _safe_json_script(modules_map)
    canvas_cls = "dark-canvas" if initial_dark else ""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_title}</title>
<style>
  :root {{ --bg:#0f172a; --bar:#1e293b; --fg:#f8fafc; --muted:#94a3b8; --border:#334155; --accent:#38bdf8; --ok:#22c55e; --bad:#ef4444; }}
  * {{ box-sizing:border-box; }}
  html, body {{ margin:0; height:100%; background:var(--bg); color:var(--fg); font:13px/1.4 -apple-system,BlinkMacSystemFont,Segoe UI,Roboto,sans-serif; overflow:hidden; }}
  header {{ display:flex; flex-wrap:wrap; align-items:center; gap:8px; padding:8px 12px; background:var(--bar); border-bottom:1px solid var(--border); }}
  .title {{ font-weight:700; font-size:14px; letter-spacing:.01em; }}
  .pill {{ padding:2px 8px; border-radius:999px; font-size:12px; background:#0b1220; border:1px solid var(--border); }}
  .pill.muted {{ color:var(--muted); max-width:260px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }}
  .pill.pass {{ color:var(--ok); border-color:rgba(34,197,94,.45); }}
  .pill.fail {{ color:var(--bad); border-color:rgba(239,68,68,.45); }}
  .pill.net-active {{ color:#fbbf24; border-color:rgba(251,191,36,.6); display:none; }}
  .spacer {{ flex:1 1 auto; }}
  .controls {{ display:flex; align-items:center; gap:6px; flex-wrap:wrap; }}
  input[type=search] {{ width:190px; padding:4px 8px; border-radius:6px; border:1px solid var(--border); background:#0b1220; color:var(--fg); font-size:12px; }}
  button {{ padding:4px 9px; border-radius:6px; border:1px solid var(--border); background:#0b1220; color:var(--fg); cursor:pointer; font-size:12px; }}
  button:hover {{ border-color:var(--accent); }}
  #match-count {{ color:var(--muted); font-size:12px; min-width:48px; text-align:right; }}
  #breadcrumbs {{ display:none; align-items:center; gap:6px; padding:5px 12px; background:#111827; border-bottom:1px solid var(--border); font-size:12px; }}
  #breadcrumbs.visible {{ display:flex; }}
  .crumb {{ color:var(--accent); cursor:pointer; background:none; border:none; padding:2px 4px; font-size:12px; }}
  .crumb.current {{ color:var(--fg); cursor:default; font-weight:700; }}
  .crumb-sep {{ color:var(--muted); }}
  main {{ position:relative; width:100%; height:calc(100% - 46px); overflow:hidden; background:#ffffff; cursor:grab; touch-action:none; }}
  main.has-crumbs {{ height:calc(100% - 76px); }}
  main.dark-canvas {{ background:#0b1120; }}
  main.dark-canvas svg .schematic-bg {{ fill:#0b1120 !important; stroke:#1e293b !important; }}
  main.dark-canvas svg .device line, main.dark-canvas svg .device polyline, main.dark-canvas svg .device path {{ stroke:#e2e8f0 !important; }}
  main.dark-canvas svg .device text.device-ref, main.dark-canvas svg .schematic-header-title {{ fill:#f8fafc !important; }}
  main.dark-canvas svg .wires path {{ stroke:#93c5fd; }}
  main.dragging {{ cursor:grabbing; }}
  #stage {{ position:absolute; top:0; left:0; transform-origin:0 0; will-change:transform; }}
  #stage svg {{ display:block; }}
  #stage svg .wires path[data-net] {{ cursor:pointer; }}
  #stage svg .instance.drillable {{ cursor:pointer; }}
  #stage svg .instance.drillable:hover rect {{ stroke-width:2.6; filter:drop-shadow(0 0 3px #38bdf8); }}
  .cktir-dim {{ opacity:.22; }}
  .cktir-hl {{ opacity:1 !important; filter:drop-shadow(0 0 3px #f59e0b); }}
  .cktir-net-hl {{ opacity:1 !important; stroke:#f59e0b !important; stroke-width:3.0 !important; filter:drop-shadow(0 0 3px #f59e0b); }}
  text.cktir-hl {{ fill:#b45309 !important; font-weight:700; }}
</style>
</head>
<body>
<header>
  <span class="title" id="hdr-title">{esc_module}</span>
  {source_chip}
  <span class="pill" id="score-pill" data-metric="layout_score">Score: {score:.1f}</span>
  <span class="pill {gate_cls}" id="gate-pill" data-metric="hard_gates_passed">{gate_text}</span>
  <span class="pill muted">{len(devices)} devs · {len(nets)} nets · {esc_solver}</span>
  <span class="pill net-active" id="net-pill"></span>
  <span class="spacer"></span>
  <div class="controls">
    <input id="filter-input" type="search" placeholder="Filter device or net..." aria-label="Filter device or net">
    <span id="match-count"></span>
    <button id="theme-toggle" type="button" title="Toggle light/dark canvas">Theme</button>
    <button id="download-svg" type="button" title="Download active SVG">SVG</button>
    <button id="zoom-out" type="button" title="Zoom out">-</button>
    <button id="zoom-in" type="button" title="Zoom in">+</button>
    <button id="reset-view" type="button">Reset</button>
  </div>
</header>
<nav id="breadcrumbs" aria-label="Hierarchy breadcrumbs"></nav>
<main id="viewport" class="{canvas_cls}">
  <div id="stage">{page.svg}</div>
</main>
<script id="cktir-meta" type="application/json">{meta_json}</script>
<script id="cktir-modules" type="application/json">{modules_json}</script>
<script>
(() => {{
  const vp = document.getElementById("viewport");
  const stage = document.getElementById("stage");
  const filterInput = document.getElementById("filter-input");
  const matchCount = document.getElementById("match-count");
  const crumbsEl = document.getElementById("breadcrumbs");
  const hdrTitle = document.getElementById("hdr-title");
  const scorePill = document.getElementById("score-pill");
  const gatePill = document.getElementById("gate-pill");
  const netPill = document.getElementById("net-pill");
  const meta = JSON.parse(document.getElementById("cktir-meta").textContent || "{{}}");
  const modules = JSON.parse(document.getElementById("cktir-modules").textContent || "{{}}");
  const navStack = [{{ label: meta.module, moduleName: meta.module }}];
  let scale = 1, tx = 0, ty = 0, dragging = false, moved = false, sx = 0, sy = 0, activeNet = null;

  function activeSvg() {{ return stage.querySelector("svg"); }}
  function apply() {{ stage.style.transform = `translate(${{tx}}px, ${{ty}}px) scale(${{scale}})`; }}

  function fit() {{
    const svg = activeSvg();
    if (!svg) return;
    const vb = svg.viewBox && svg.viewBox.baseVal;
    const sw = (vb && vb.width) || svg.getBoundingClientRect().width || 800;
    const sh = (vb && vb.height) || svg.getBoundingClientRect().height || 600;
    const pad = 24;
    const w = Math.max(100, vp.clientWidth - pad * 2);
    const h = Math.max(100, vp.clientHeight - pad * 2);
    scale = Math.min(w / sw, h / sh, 2.0);
    tx = (vp.clientWidth - sw * scale) / 2;
    ty = (vp.clientHeight - sh * scale) / 2;
    apply();
  }}

  function zoomAt(factor, cx, cy) {{
    const next = Math.min(8, Math.max(0.15, scale * factor));
    const ratio = next / scale;
    tx = cx - (cx - tx) * ratio;
    ty = cy - (cy - ty) * ratio;
    scale = next;
    apply();
  }}

  function clearNetHighlight() {{
    activeNet = null;
    netPill.style.display = "none";
    netPill.textContent = "";
    const svg = activeSvg();
    if (!svg) return;
    svg.querySelectorAll(".cktir-net-hl, .cktir-dim").forEach((el) => el.classList.remove("cktir-net-hl", "cktir-dim"));
  }}

  function highlightNet(netName) {{
    const svg = activeSvg();
    if (!svg || !netName) return;
    if (activeNet === netName) {{ clearNetHighlight(); return; }}
    clearNetHighlight();
    activeNet = netName;
    netPill.textContent = `Net: ${{netName}}`;
    netPill.style.display = "inline-block";
    const allWireEls = svg.querySelectorAll("[data-net]");
    allWireEls.forEach((el) => {{
      if (el.getAttribute("data-net") === netName) {{ el.classList.add("cktir-net-hl"); }}
      else {{ el.classList.add("cktir-dim"); }}
    }});
  }}

  function renderCrumbs() {{
    if (navStack.length <= 1) {{
      crumbsEl.classList.remove("visible");
      vp.classList.remove("has-crumbs");
      crumbsEl.innerHTML = "";
      return;
    }}
    crumbsEl.classList.add("visible");
    vp.classList.add("has-crumbs");
    crumbsEl.innerHTML = "";
    navStack.forEach((entry, idx) => {{
      if (idx > 0) {{
        const sep = document.createElement("span");
        sep.className = "crumb-sep";
        sep.textContent = ">";
        crumbsEl.appendChild(sep);
      }}
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "crumb" + (idx === navStack.length - 1 ? " current" : "");
      btn.textContent = entry.label;
      if (idx < navStack.length - 1) {{
        btn.addEventListener("click", () => {{
          navStack.splice(idx + 1);
          showCurrentModule();
        }});
      }}
      crumbsEl.appendChild(btn);
    }});
  }}

  function bindSvgInteractions() {{
    const svg = activeSvg();
    if (!svg) return;
    svg.querySelectorAll("g.instance").forEach((g) => {{
      const modText = g.querySelector("text.subckt-module");
      const modName = modText ? (modText.textContent || "").trim() : "";
      if (modName && modules[modName]) {{
        g.classList.add("drillable");
        g.addEventListener("click", (e) => {{
          if (moved) return;
          e.stopPropagation();
          const ref = g.getAttribute("data-ref") || modName;
          navStack.push({{ label: `${{ref}} (${{modName}})`, moduleName: modName }});
          showCurrentModule();
        }});
      }}
    }});
    svg.querySelectorAll("[data-net]").forEach((el) => {{
      el.addEventListener("click", (e) => {{
        if (moved) return;
        e.stopPropagation();
        highlightNet(el.getAttribute("data-net"));
      }});
    }});
  }}

  function showCurrentModule() {{
    const cur = navStack[navStack.length - 1];
    const mod = modules[cur.moduleName];
    if (!mod) return;
    clearNetHighlight();
    stage.innerHTML = mod.svg;
    hdrTitle.textContent = cur.moduleName;
    scorePill.textContent = `Score: ${{Number(mod.layout_score || 0).toFixed(1)}}`;
    gatePill.textContent = mod.hard_gates_passed ? "Hard Gates: PASS" : "Hard Gates: FAIL";
    gatePill.className = "pill " + (mod.hard_gates_passed ? "pass" : "fail");
    renderCrumbs();
    bindSvgInteractions();
    fit();
  }}

  vp.addEventListener("wheel", (e) => {{
    e.preventDefault();
    const r = vp.getBoundingClientRect();
    zoomAt(e.deltaY < 0 ? 1.15 : 1 / 1.15, e.clientX - r.left, e.clientY - r.top);
  }}, {{ passive: false }});

  vp.addEventListener("pointerdown", (e) => {{
    dragging = true; moved = false; sx = e.clientX - tx; sy = e.clientY - ty;
    vp.classList.add("dragging"); vp.setPointerCapture(e.pointerId);
  }});
  vp.addEventListener("pointermove", (e) => {{
    if (!dragging) return;
    const nx = e.clientX - sx, ny = e.clientY - sy;
    if (Math.hypot(nx - tx, ny - ty) > 3) moved = true;
    tx = nx; ty = ny; apply();
  }});
  const stopDrag = () => {{ dragging = false; vp.classList.remove("dragging"); }};
  vp.addEventListener("pointerup", stopDrag);
  vp.addEventListener("pointercancel", stopDrag);
  vp.addEventListener("click", () => {{ if (!moved && activeNet) clearNetHighlight(); }});

  document.getElementById("zoom-in").addEventListener("click", () => zoomAt(1.25, vp.clientWidth / 2, vp.clientHeight / 2));
  document.getElementById("zoom-out").addEventListener("click", () => zoomAt(0.8, vp.clientWidth / 2, vp.clientHeight / 2));
  document.getElementById("reset-view").addEventListener("click", fit);
  document.getElementById("theme-toggle").addEventListener("click", () => vp.classList.toggle("dark-canvas"));
  document.getElementById("download-svg").addEventListener("click", () => {{
    const svg = activeSvg();
    if (!svg) return;
    const cur = navStack[navStack.length - 1];
    const blob = new Blob([svg.outerHTML], {{ type: "image/svg+xml;charset=utf-8" }});
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${{cur.moduleName || "schematic"}}.svg`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }});

  filterInput.addEventListener("input", () => {{
    const svg = activeSvg();
    if (!svg) return;
    const q = filterInput.value.trim().toLowerCase();
    svg.querySelectorAll("g, text, path").forEach((el) => el.classList.remove("cktir-hl", "cktir-dim"));
    if (!q) {{ matchCount.textContent = ""; return; }}
    let hits = 0;
    svg.querySelectorAll("g").forEach((g) => {{
      const txt = ((g.getAttribute("data-ref") || "") + " " + (g.getAttribute("data-net") || "") + " " + (g.textContent || "")).toLowerCase();
      if (txt.includes(q)) {{ g.classList.add("cktir-hl"); hits += 1; }}
      else {{ g.classList.add("cktir-dim"); }}
    }});
    svg.querySelectorAll("[data-net]").forEach((el) => {{
      if ((el.getAttribute("data-net") || "").toLowerCase().includes(q)) {{ el.classList.add("cktir-hl"); hits += 1; }}
    }});
    matchCount.textContent = `${{hits}} match${{hits === 1 ? "" : "es"}}`;
  }});

  window.addEventListener("resize", fit);
  bindSvgInteractions();
  fit();
}})();
</script>
</body>
</html>
"""
