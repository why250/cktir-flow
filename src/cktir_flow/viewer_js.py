"""Shared zero-dependency pan/zoom and net-highlight JS helpers for HTML viewers."""
from __future__ import annotations

PAN_ZOOM_JS_CORE = """\
function cktirCreatePanZoom(viewport, opts) {
  const cfg = opts || {};
  const minScale = cfg.minScale ?? 0.15;
  const maxScale = cfg.maxScale ?? 8.0;
  const wheelStep = cfg.wheelStep ?? 1.15;
  const moveThreshold = cfg.moveThreshold ?? 3;
  const getTargets = cfg.getTargets || (() => [{ state: cfg.state, apply: cfg.apply }]);
  let dragging = false, moved = false, sx = 0, sy = 0;

  function zoomAt(factor, cx, cy, targets) {
    (targets || getTargets()).forEach((t) => {
      const s = t.state;
      const next = Math.min(maxScale, Math.max(minScale, s.scale * factor));
      const ratio = next / s.scale;
      s.tx = cx - (cx - s.tx) * ratio;
      s.ty = cy - (cy - s.ty) * ratio;
      s.scale = next;
      t.apply();
    });
  }

  function fitSvg(svg, state, apply, pad, maxFitScale) {
    if (!svg) return;
    const vb = svg.viewBox && svg.viewBox.baseVal;
    const sw = (vb && vb.width) || svg.getBoundingClientRect().width || 800;
    const sh = (vb && vb.height) || svg.getBoundingClientRect().height || 600;
    const p = pad ?? 24;
    const w = Math.max(100, viewport.clientWidth - p * 2);
    const h = Math.max(100, viewport.clientHeight - p * 2);
    state.scale = Math.min(w / sw, h / sh, maxFitScale ?? 2.0);
    state.tx = (viewport.clientWidth - sw * state.scale) / 2;
    state.ty = (viewport.clientHeight - sh * state.scale) / 2;
    apply();
  }

  if (viewport) {
    viewport.addEventListener("wheel", (e) => {
      e.preventDefault();
      const r = viewport.getBoundingClientRect();
      const factor = e.deltaY < 0 ? wheelStep : 1 / wheelStep;
      zoomAt(factor, e.clientX - r.left, e.clientY - r.top);
    }, { passive: false });

    viewport.addEventListener("pointerdown", (e) => {
      dragging = true;
      moved = false;
      sx = e.clientX;
      sy = e.clientY;
      viewport.classList.add("dragging");
      viewport.setPointerCapture(e.pointerId);
    });

    viewport.addEventListener("pointermove", (e) => {
      if (!dragging) return;
      const dx = e.clientX - sx, dy = e.clientY - sy;
      if (Math.hypot(dx, dy) > moveThreshold) moved = true;
      sx = e.clientX;
      sy = e.clientY;
      getTargets().forEach((t) => {
        t.state.tx += dx;
        t.state.ty += dy;
        t.apply();
      });
    });

    const stopDrag = () => { dragging = false; viewport.classList.remove("dragging"); };
    viewport.addEventListener("pointerup", stopDrag);
    viewport.addEventListener("pointercancel", stopDrag);
  }

  return {
    zoomAt,
    fitSvg,
    wasDragged: () => moved,
  };
}"""

NET_HIGHLIGHT_JS_CORE = """\
function cktirCreateNetHighlighter(getRoot, opts) {
  const cfg = opts || {};
  const hlClass = cfg.hlClass || "cktir-net-hl";
  const dimClass = cfg.dimClass || "cktir-dim";
  const wasDragged = cfg.wasDragged || (() => false);
  const onSelect = cfg.onSelect || (() => {});
  const onClear = cfg.onClear || (() => {});
  let activeNet = null;

  function clearNetHighlight() {
    activeNet = null;
    onClear();
    const root = getRoot();
    if (!root) return;
    root.querySelectorAll(`.${hlClass}, .${dimClass}`).forEach((el) => el.classList.remove(hlClass, dimClass));
  }

  function highlightNet(netName) {
    const root = getRoot();
    if (!root || !netName) return;
    if (activeNet === netName) { clearNetHighlight(); return; }
    clearNetHighlight();
    activeNet = netName;
    onSelect(netName);
    root.querySelectorAll("[data-net]").forEach((el) => {
      if (el.getAttribute("data-net") === netName) el.classList.add(hlClass);
      else el.classList.add(dimClass);
    });
  }

  function bindNetClicks() {
    const root = getRoot();
    if (!root) return;
    root.querySelectorAll("[data-net]").forEach((el) => {
      el.addEventListener("click", (e) => {
        if (wasDragged()) return;
        e.stopPropagation();
        highlightNet(el.getAttribute("data-net"));
      });
    });
  }

  return { highlightNet, clearNetHighlight, bindNetClicks, getActiveNet: () => activeNet };
}"""
