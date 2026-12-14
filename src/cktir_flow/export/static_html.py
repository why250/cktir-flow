"""Self-contained, 100% offline single-file HTML schematic exporter (v0.9.0)."""
from __future__ import annotations

import html
import json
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


def build_static_html(
    module: Module,
    page: CompiledSchematic,
    *,
    title: str | None = None,
    source_label: str | None = None,
) -> str:
    """Emit a zero-CDN, zero-fetch interactive single-file HTML schematic viewer."""
    devices, nets = _collect_topology_index(module)
    metrics = page.metrics
    score = float(getattr(metrics, "layout_score", 0.0))
    passed = bool(getattr(metrics, "hard_gates_passed", False))
    solver = str(getattr(page, "solver_used", "") or "flow")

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
            "devices": devices,
            "nets": nets,
        }
    )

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
  .spacer {{ flex:1 1 auto; }}
  .controls {{ display:flex; align-items:center; gap:6px; }}
  input[type=search] {{ width:210px; padding:4px 8px; border-radius:6px; border:1px solid var(--border); background:#0b1220; color:var(--fg); font-size:12px; }}
  button {{ padding:4px 9px; border-radius:6px; border:1px solid var(--border); background:#0b1220; color:var(--fg); cursor:pointer; font-size:12px; }}
  button:hover {{ border-color:var(--accent); }}
  #match-count {{ color:var(--muted); font-size:12px; min-width:56px; text-align:right; }}
  main {{ position:relative; width:100%; height:calc(100% - 46px); overflow:hidden; background:#ffffff; cursor:grab; touch-action:none; }}
  main.dragging {{ cursor:grabbing; }}
  #stage {{ position:absolute; top:0; left:0; transform-origin:0 0; will-change:transform; }}
  #stage svg {{ display:block; }}
  .cktir-dim {{ opacity:.22; }}
  .cktir-hl {{ opacity:1 !important; filter:drop-shadow(0 0 3px #f59e0b); }}
  text.cktir-hl {{ fill:#b45309 !important; font-weight:700; }}
</style>
</head>
<body>
<header>
  <span class="title">{esc_module}</span>
  {source_chip}
  <span class="pill" data-metric="layout_score">Score: {score:.1f}</span>
  <span class="pill {gate_cls}" data-metric="hard_gates_passed">{gate_text}</span>
  <span class="pill muted">{len(devices)} devs · {len(nets)} nets · {esc_solver}</span>
  <span class="spacer"></span>
  <div class="controls">
    <input id="filter-input" type="search" placeholder="Filter device or net..." aria-label="Filter device or net">
    <span id="match-count"></span>
    <button id="zoom-out" type="button" title="Zoom out">-</button>
    <button id="zoom-in" type="button" title="Zoom in">+</button>
    <button id="reset-view" type="button">Reset</button>
  </div>
</header>
<main id="viewport">
  <div id="stage">{page.svg}</div>
</main>
<script id="cktir-meta" type="application/json">{meta_json}</script>
<script>
(() => {{
  const vp = document.getElementById("viewport");
  const stage = document.getElementById("stage");
  const svg = stage.querySelector("svg");
  const filterInput = document.getElementById("filter-input");
  const matchCount = document.getElementById("match-count");
  let scale = 1, tx = 0, ty = 0, dragging = false, sx = 0, sy = 0;

  function apply() {{
    stage.style.transform = `translate(${{tx}}px, ${{ty}}px) scale(${{scale}})`;
  }}

  function fit() {{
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

  vp.addEventListener("wheel", (e) => {{
    e.preventDefault();
    const r = vp.getBoundingClientRect();
    zoomAt(e.deltaY < 0 ? 1.15 : 1 / 1.15, e.clientX - r.left, e.clientY - r.top);
  }}, {{ passive: false }});

  vp.addEventListener("pointerdown", (e) => {{
    dragging = true; sx = e.clientX - tx; sy = e.clientY - ty;
    vp.classList.add("dragging"); vp.setPointerCapture(e.pointerId);
  }});
  vp.addEventListener("pointermove", (e) => {{
    if (!dragging) return;
    tx = e.clientX - sx; ty = e.clientY - sy; apply();
  }});
  const stopDrag = () => {{ dragging = false; vp.classList.remove("dragging"); }};
  vp.addEventListener("pointerup", stopDrag);
  vp.addEventListener("pointercancel", stopDrag);

  document.getElementById("zoom-in").addEventListener("click", () => zoomAt(1.25, vp.clientWidth / 2, vp.clientHeight / 2));
  document.getElementById("zoom-out").addEventListener("click", () => zoomAt(0.8, vp.clientWidth / 2, vp.clientHeight / 2));
  document.getElementById("reset-view").addEventListener("click", fit);

  filterInput.addEventListener("input", () => {{
    if (!svg) return;
    const q = filterInput.value.trim().toLowerCase();
    const nodes = svg.querySelectorAll("g, text");
    nodes.forEach((el) => {{ el.classList.remove("cktir-hl", "cktir-dim"); }});
    if (!q) {{ matchCount.textContent = ""; return; }}
    let hits = 0;
    svg.querySelectorAll("g").forEach((g) => {{
      const txt = ((g.getAttribute("data-ref") || "") + " " + (g.getAttribute("data-net") || "") + " " + (g.textContent || "")).toLowerCase();
      if (txt.includes(q)) {{ g.classList.add("cktir-hl"); hits += 1; }}
      else {{ g.classList.add("cktir-dim"); }}
    }});
    svg.querySelectorAll("text").forEach((t) => {{
      if ((t.textContent || "").toLowerCase().includes(q)) {{ t.classList.add("cktir-hl"); }}
    }});
    matchCount.textContent = `${{hits}} match${{hits === 1 ? "" : "es"}}`;
  }});

  window.addEventListener("resize", fit);
  fit();
}})();
</script>
</body>
</html>
"""
