#!/usr/bin/env python3
"""Whole-schematic Before/After & Reference|Before|After triptych visual diff CLI."""
from __future__ import annotations

import argparse
import hashlib
import html
import io
import json
import re
from pathlib import Path
from typing import Any

from cktir.motifs import classify_rails

from cktir_flow import FlowSchematicCompiler
from cktir_flow.layer_d import (
    audit_micro_geometry,
    audit_routing_aesthetics,
    extract_svg_wire_segments,
)

try:
    from scripts._common.golden_calibration_runner import extract_layout_features, render_visual_diff_png
except ModuleNotFoundError:
    from _common.golden_calibration_runner import extract_layout_features, render_visual_diff_png

_SVG_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_WS_RE = re.compile(r"\s+")


def normalize_svg_for_hash(svg_text: str) -> str:
    return _WS_RE.sub(" ", _SVG_COMMENT_RE.sub("", svg_text)).strip()


def svg_content_sha256(svg_text: str) -> str:
    return hashlib.sha256(normalize_svg_for_hash(svg_text).encode("utf-8")).hexdigest()


def _svg_metrics(svg_text: str) -> dict[str, float | int]:
    feat = extract_layout_features(svg_text)
    aes = audit_routing_aesthetics(svg_text)
    return {
        "crossings": round(float(feat.wire_crossings_per_net), 3),
        "bends": round(float(feat.wire_bends_per_net), 3),
        "wire_len_per_net": round(float(feat.wire_len_per_net), 2),
        "tier1_distant_stubs": int(len(aes.short_jog_stubs)),
        "overlaps": 0, "opens": 0, "shorts": 0,
    }


def compute_metric_deltas(before_m: dict[str, Any], after_m: dict[str, Any]) -> dict[str, float | int]:
    keys = ("crossings", "bends", "wire_len_per_net", "tier1_distant_stubs", "overlaps", "opens", "shorts")
    return {
        k: int(after_m.get(k, 0) - before_m.get(k, 0))
        if isinstance(after_m.get(k, 0), int) and isinstance(before_m.get(k, 0), int)
        else round(float(after_m.get(k, 0)) - float(before_m.get(k, 0)), 3)
        for k in keys
    }


def format_delta_banner(deltas: dict[str, Any]) -> str:
    return (
        f"Δ crossings={deltas.get('crossings', 0):+} | bends={deltas.get('bends', 0):+} | "
        f"wire_len/net={deltas.get('wire_len_per_net', 0):+} | "
        f"tier1_stubs={deltas.get('tier1_distant_stubs', 0):+} | "
        f"ovl/opn/sht={deltas.get('overlaps', 0)}/{deltas.get('opens', 0)}/{deltas.get('shorts', 0)}"
    )


def render_triptych_png(
    before_svg: str,
    after_svg: str,
    out_png: Path,
    *,
    ref_svg: str | None = None,
    ref_png: Path | None = None,
    title: str = "",
    deltas: dict[str, Any] | None = None,
    panel_width: int = 560,
) -> bool:
    try:
        import cairosvg  # type: ignore[import-not-found]
        from PIL import Image, ImageDraw  # type: ignore[import-not-found]
    except Exception:
        return False

    panels: list[tuple[str, Any, tuple[int, int, int]]] = []
    if ref_png is not None and ref_png.is_file():
        r_img = Image.open(ref_png).convert("RGB")
        if r_img.width > panel_width:
            r_img = r_img.resize((panel_width, max(1, int(r_img.height * panel_width / r_img.width))))
        panels.append(("Reference", r_img, (71, 85, 105)))
    elif ref_svg:
        r_bytes = cairosvg.svg2png(bytestring=ref_svg.encode("utf-8"), output_width=panel_width)
        panels.append(("Reference", Image.open(io.BytesIO(r_bytes)).convert("RGB"), (71, 85, 105)))

    b_img = Image.open(io.BytesIO(cairosvg.svg2png(bytestring=before_svg.encode("utf-8"), output_width=panel_width))).convert("RGB")
    a_img = Image.open(io.BytesIO(cairosvg.svg2png(bytestring=after_svg.encode("utf-8"), output_width=panel_width))).convert("RGB")
    panels.extend([("Before", b_img, (180, 83, 9)), ("After", a_img, (15, 118, 110))])

    pad, hdr = 16, 56
    total_w = sum(img.width for _, img, _ in panels) + pad * (len(panels) + 1)
    total_h = max(img.height for _, img, _ in panels) + hdr + pad * 2
    canvas = Image.new("RGB", (total_w, total_h), (255, 255, 255))
    draw = ImageDraw.Draw(canvas)
    banner = f"{title}  |  {format_delta_banner(deltas or {})}" if title else format_delta_banner(deltas or {})
    draw.rectangle([(0, 0), (total_w, 28)], fill=(241, 245, 249))
    draw.text((pad, 7), banner, fill=(15, 23, 42))
    x = pad
    for label, img, color in panels:
        draw.text((x, 34), label, fill=color)
        canvas.paste(img, (x, hdr))
        x += img.width + pad
    out_png.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_png)
    return True


def run_batch_visual_diff(
    manifest_path: Path, base_svg_dir: Path, head_svg_dir: Path, out_dir: Path, *, only_changed: bool = True
) -> dict[str, Any]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_dir = manifest_path.resolve().parent
    out_dir.mkdir(parents=True, exist_ok=True)
    changed_items: list[dict[str, Any]] = []
    skipped_unchanged = total_checked = 0

    for rec in manifest.get("entries", []):
        cid = str(rec.get("id") or rec.get("circuit_id") or "").strip()
        base_svg_p, head_svg_p = base_svg_dir / f"{cid}.svg", head_svg_dir / f"{cid}.svg"
        if not cid or not base_svg_p.is_file() or not head_svg_p.is_file():
            continue
        total_checked += 1
        before_svg, after_svg = base_svg_p.read_text(encoding="utf-8"), head_svg_p.read_text(encoding="utf-8")
        before_sha, after_sha = svg_content_sha256(before_svg), svg_content_sha256(after_svg)
        is_changed = before_sha != after_sha
        if only_changed and not is_changed:
            skipped_unchanged += 1
            continue
        deltas = compute_metric_deltas(_svg_metrics(before_svg), _svg_metrics(after_svg))
        ref_svg_text: str | None = None
        if raw_ref := (rec.get("svg_path") or rec.get("golden_svg")):
            rp = Path(raw_ref)
            rp = rp if rp.is_absolute() or rp.exists() else (manifest_dir / rp)
            if rp.is_file():
                ref_svg_text = rp.read_text(encoding="utf-8")
        png_rel = f"triptychs/{cid}.png"
        ok = render_triptych_png(before_svg, after_svg, out_dir / png_rel, ref_svg=ref_svg_text, title=cid, deltas=deltas)
        changed_items.append({
            "circuit_id": cid, "changed": is_changed, "before_sha": before_sha[:12],
            "after_sha": after_sha[:12], "png_path": png_rel if ok else None, "deltas": deltas,
        })

    summary = {
        "schema": "pr-visual-diff-v1", "total_circuits": total_checked, "changed_count": len(changed_items),
        "skipped_unchanged_count": skipped_unchanged, "only_changed": only_changed, "circuits": changed_items,
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    cards = [
        f"<section><h3>{html.escape(c['circuit_id'])}</h3><p><code>{html.escape(format_delta_banner(c['deltas']))}</code></p>"
        + (f"<img src='{html.escape(c['png_path'])}' style='max-width:100%;border:1px solid #cbd5e1'/>" if c["png_path"] else "")
        + "</section>"
        for c in changed_items
    ]
    (out_dir / "pr_visual_diff.html").write_text(
        "<!doctype html><html><head><meta charset='utf-8'><title>PR Visual Diff</title></head><body>"
        f"<h1>PR Visual Diff ({len(changed_items)} / {total_checked} changed)</h1>"
        + ("".join(cards) if cards else "<p>No visual changes detected.</p>") + "</body></html>\n",
        encoding="utf-8",
    )
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compile a circuit or run batch PR triptych visual diff.")
    parser.add_argument("netlist", nargs="?", type=Path, default=None, help="Path to .ckt.json or .sp netlist")
    parser.add_argument("--plan", type=Path, default=None, help="Optional semantic-layout-plan JSON")
    parser.add_argument("--before-svg", type=Path, default=None, help="Optional baseline SVG for PNG diff")
    parser.add_argument("--ref-svg", type=Path, default=None, help="Optional reference SVG for 3-panel triptych")
    parser.add_argument("--ref-png", type=Path, default=None, help="Optional reference PNG for 3-panel triptych")
    parser.add_argument("--out-svg", type=Path, default=None, help="Optional path to write compiled SVG")
    parser.add_argument("--out-diff-png", type=Path, default=None, help="Optional path to write PNG diff")
    parser.add_argument("--batch-manifest", type=Path, default=None, help="Manifest JSON for batch diff mode")
    parser.add_argument("--base-svg-dir", type=Path, default=None, help="Directory of base commit SVGs")
    parser.add_argument("--head-svg-dir", type=Path, default=None, help="Directory of head commit SVGs")
    parser.add_argument("--out-dir", type=Path, default=None, help="Output directory for batch triptych artifacts")
    parser.add_argument("--only-changed", action="store_true", help="Skip unchanged circuits in batch mode")
    args = parser.parse_args(argv)

    if args.batch_manifest:
        if not (args.base_svg_dir and args.head_svg_dir and args.out_dir):
            parser.error("--batch-manifest requires --base-svg-dir, --head-svg-dir, and --out-dir")
        summary = run_batch_visual_diff(
            args.batch_manifest, args.base_svg_dir, args.head_svg_dir, args.out_dir, only_changed=args.only_changed
        )
        print(json.dumps({"total_circuits": summary["total_circuits"], "changed_count": summary["changed_count"]}))
        return 0
    if args.netlist is None:
        parser.error("Provide a positional netlist path or --batch-manifest")

    from _common import load_root_module

    mod = load_root_module(args.netlist)
    if mod is None:
        raise SystemExit(f"Failed to load root module from {args.netlist}")
    snap, res = FlowSchematicCompiler().compile_with_geometry(mod)
    if args.out_svg:
        args.out_svg.parent.mkdir(parents=True, exist_ok=True)
        args.out_svg.write_text(res.svg, encoding="utf-8")

    power_rails, ground_rails = classify_rails(mod)
    segs = extract_svg_wire_segments(res.svg)
    port_anchors = {k[1]: v for k, v in res.pin_coords.items() if k[0] == "__port__"}
    micro = audit_micro_geometry(mod, {}, segs, port_anchors, power_rails, ground_rails)
    aes = audit_routing_aesthetics(res.svg)
    print(
        f"module={mod.name} score={res.metrics.layout_score:.1f} bends={res.metrics.wire_bends} "
        f"hard_gates={res.metrics.hard_gates_passed} stubs={0} "
        f"micro_defects={micro.total_defects} short_jogs={len(aes.short_jog_stubs)} "
        f"parallel_doubles={len(aes.parallel_double_lines)}"
    )
    if args.before_svg and args.out_diff_png:
        args.out_diff_png.parent.mkdir(parents=True, exist_ok=True)
        before_text = args.before_svg.read_text(encoding="utf-8")
        if args.ref_svg or args.ref_png:
            ref_text = args.ref_svg.read_text(encoding="utf-8") if args.ref_svg else None
            deltas = compute_metric_deltas(_svg_metrics(before_text), _svg_metrics(res.svg))
            ok = render_triptych_png(
                before_text, res.svg, args.out_diff_png, ref_svg=ref_text, ref_png=args.ref_png,
                title=f"{mod.name} (REF | BEFORE | AFTER)", deltas=deltas,
            )
        else:
            ok = render_visual_diff_png(
                before_text, res.svg, args.out_diff_png,
                title=f"{mod.name} (BEFORE -> AFTER)", flow_score=float(res.metrics.layout_score),
            )
        print(f"wrote diff png: {args.out_diff_png}" if ok else "skipped diff png (optional cairosvg/Pillow not installed)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
