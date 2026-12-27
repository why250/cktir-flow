#!/usr/bin/env python3
"""External CLI for Layer D golden-corpus pairwise ranking calibration and visual-diff auditing."""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from cktir.import_spice import import_spice_file
from cktir.parser import load_design

from cktir_flow import FlowSchematicCompiler

try:
    from scripts._common.golden_calibration_runner import (
        DEFAULT_CALIBRATION_WEIGHTS,
        evaluate_calibration_pairs,
        extract_corpus_priors,
        extract_layout_features,
        fit_bradley_terry_weights,
        render_visual_diff_png,
        write_calibration_reports,
    )
except ModuleNotFoundError:
    from _common.golden_calibration_runner import (
        DEFAULT_CALIBRATION_WEIGHTS,
        evaluate_calibration_pairs,
        extract_corpus_priors,
        extract_layout_features,
        fit_bradley_terry_weights,
        render_visual_diff_png,
        write_calibration_reports,
    )


def _compile_spice_to_svg(compiler: FlowSchematicCompiler, spice_path: Path) -> str | None:
    if spice_path.suffix.lower() == ".json":
        design = load_design(spice_path)
        mod = design.root
        return compiler.compile(mod, solver="flow").svg if (mod.devices or mod.instances) else None
    with tempfile.TemporaryDirectory(prefix="cktir_cal_") as tmp:
        written = import_spice_file(spice_path, Path(tmp))
        for ckt_file in written:
            design = load_design(ckt_file)
            mod = design.root
            if mod.devices or mod.instances:
                return compiler.compile(mod, solver="flow").svg
    return None


def run_calibration(
    manifest_path: Path,
    out_dir: Path,
    *,
    split: str = "calibration",
    margin: float = 8.0,
    top_k: int = 15,
    render_png: bool = False,
    fit_weights: bool = False,
) -> dict[str, object]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    compiler = FlowSchematicCompiler()
    records = manifest.get("entries", [])

    pairs = []
    svg_cache: dict[str, tuple[str, str]] = {}
    golden_vecs = []
    failed_compile: list[dict[str, str]] = []

    for rec in records:
        rec_split = rec.get("split", "calibration")
        if split != "all" and rec_split != split:
            continue
        cid = str(rec.get("id") or rec["circuit_id"])
        manifest_dir = manifest_path.resolve().parent
        raw_svg = Path(rec.get("svg_path") or rec["golden_svg"])
        raw_sp = Path(rec.get("netlist_path") or rec["spice_path"])
        g_svg_path = raw_svg if raw_svg.is_absolute() or raw_svg.exists() else (manifest_dir / raw_svg)
        sp_path = raw_sp if raw_sp.is_absolute() or raw_sp.exists() else (manifest_dir / raw_sp)
        if not g_svg_path.exists() or not sp_path.exists():
            failed_compile.append({"circuit_id": cid, "error": "missing_svg_or_netlist"})
            continue
        g_svg = g_svg_path.read_text(encoding="utf-8")
        try:
            f_svg = _compile_spice_to_svg(compiler, sp_path)
        except Exception as exc:
            failed_compile.append({"circuit_id": cid, "error": f"{type(exc).__name__}: {exc}"})
            continue
        if not f_svg:
            failed_compile.append({"circuit_id": cid, "error": "empty_compiled_module"})
            continue
        g_vec = extract_layout_features(g_svg)
        f_vec = extract_layout_features(f_svg)
        golden_vecs.append(g_vec)
        pairs.append((cid, rec_split, g_vec, f_vec))
        if render_png:
            svg_cache[cid] = (g_svg, f_svg)

    weights = dict(DEFAULT_CALIBRATION_WEIGHTS)
    if fit_weights and pairs:
        weights = fit_bradley_terry_weights([(g, f) for _, _, g, f in pairs], base_weights=weights)

    report = evaluate_calibration_pairs(pairs, split=split, margin=margin, top_k=top_k, weights=weights)
    priors = extract_corpus_priors(golden_vecs)
    json_path, md_path = write_calibration_reports(report, out_dir)
    # Attach failed_compile list to calibration_report.json for full batch transparency
    rep_data = json.loads(json_path.read_text(encoding="utf-8"))
    rep_data["failed_compile"] = failed_compile
    json_path.write_text(json.dumps(rep_data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    (out_dir / "corpus_priors.json").write_text(
        json.dumps({"sample_count": priors.sample_count, "quantiles": priors.quantiles}, indent=2) + "\n",
        encoding="utf-8",
    )

    rendered = 0
    if render_png:
        for entry in report.top_inversions:
            pair_svgs = svg_cache.get(entry.circuit_id)
            if pair_svgs is None:
                continue
            ok = render_visual_diff_png(
                pair_svgs[0],
                pair_svgs[1],
                out_dir / "visual_diffs" / f"{entry.circuit_id}.png",
                title=entry.circuit_id,
                golden_score=entry.golden_score,
                flow_score=entry.flow_score,
            )
            if ok:
                rendered += 1

    return {
        "split": split,
        "pair_count": report.pair_count,
        "failed_compile_count": len(failed_compile),
        "pairwise_accuracy": report.pairwise_accuracy,
        "inversion_rate": report.inversion_rate,
        "mean_gap": report.mean_gap,
        "json_report": str(json_path),
        "md_report": str(md_path),
        "rendered_pngs": rendered,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Calibrate Layer D scorer against rights-verified golden SVGs.")
    parser.add_argument("--manifest", type=Path, required=True, help="Path to golden_corpus_ingest manifest.json")
    parser.add_argument("--split", choices=("calibration", "heldout", "all"), default="calibration")
    parser.add_argument("--out", type=Path, required=True, help="Output directory for calibration reports")
    parser.add_argument("--margin", type=float, default=8.0, help="Inversion detection margin (default: 8.0)")
    parser.add_argument("--top-k", type=int, default=15, help="Top inversion cases to record/render")
    parser.add_argument("--render-png", action="store_true", help="Render side-by-side PNG diffs (requires cairosvg+Pillow)")
    parser.add_argument("--fit-weights", action="store_true", help="Fit Bradley-Terry sensitivity weights on split")
    args = parser.parse_args(argv)

    summary = run_calibration(
        args.manifest,
        args.out,
        split=args.split,
        margin=args.margin,
        top_k=args.top_k,
        render_png=args.render_png,
        fit_weights=args.fit_weights,
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
