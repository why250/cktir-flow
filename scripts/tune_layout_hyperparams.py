#!/usr/bin/env python3
"""Offline deterministic coordinate-descent hyperparameter auto-tuner on the 70% calibration split."""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from calibrate_scorer import _compile_spice_to_svg  # noqa: E402

from cktir_flow import FlowConfig, FlowSchematicCompiler  # noqa: E402
from cktir_flow.layer_d import (  # noqa: E402
    DEFAULT_CALIBRATION_WEIGHTS,
    evaluate_calibration_pairs,
    extract_layout_features,
)

SEARCH_GRID: dict[str, tuple[float, ...]] = {
    "crossing_penalty_weight": (8.0, 12.0, 16.0, 22.0),
    "signal_stub_span_threshold": (420.0, 520.0, 640.0, 760.0),
    "local_rail_span_threshold": (360.0, 420.0, 520.0),
}


def compute_tuner_objective(report_dict: dict) -> float:
    """Compute scalar objective minimized on the 70% calibration split."""
    deltas = report_dict["mean_feature_deltas"]
    inv = float(report_dict["inversion_rate"])
    return round(
        float(deltas.get("wire_len_per_net", 0.0)) / 100.0
        + 1.5 * float(deltas.get("wire_bends_per_net", 0.0))
        + 2.5 * float(deltas.get("wire_crossings_per_net", 0.0))
        + 10.0 * max(0.0, inv - 0.20),
        4,
    )


def _evaluate_split(
    manifest_path: Path,
    split: str,
    cfg: FlowConfig,
    *,
    max_circuits: int = 0,
    golden_cache: dict[str, object] | None = None,
) -> dict:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    root = manifest_path.resolve().parent
    entries = [e for e in manifest.get("entries", []) if e.get("split") == split]
    if max_circuits > 0:
        entries = entries[:max_circuits]

    compiler = FlowSchematicCompiler(config=cfg)
    pairs = []
    cache = golden_cache if golden_cache is not None else {}
    for entry in entries:
        cid = str(entry["id"])
        svg_p = Path(entry["svg_path"])
        net_p = Path(entry["netlist_path"])
        if not svg_p.is_absolute():
            svg_p = root / svg_p
        if not net_p.is_absolute():
            net_p = root / net_p
        if cid not in cache:
            cache[cid] = extract_layout_features(svg_p.read_text(encoding="utf-8"))
        try:
            f_svg = _compile_spice_to_svg(compiler, net_p)
        except Exception:
            continue
        if not f_svg:
            continue
        pairs.append((cid, split, cache[cid], extract_layout_features(f_svg)))

    report = evaluate_calibration_pairs(pairs, split=split, weights=DEFAULT_CALIBRATION_WEIGHTS, margin=8.0)
    return {
        "pair_count": report.pair_count,
        "pairwise_accuracy": report.pairwise_accuracy,
        "inversion_rate": report.inversion_rate,
        "mean_gap": report.mean_gap,
        "mean_feature_deltas": report.mean_feature_deltas,
    }


def tune_hyperparameters(
    manifest_path: Path,
    out_path: Path,
    *,
    max_circuits: int = 0,
    verify_heldout: bool = True,
) -> dict:
    """Run deterministic coordinate descent strictly on the 70% calibration split."""
    golden_cache: dict[str, object] = {}
    best_cfg = FlowConfig()
    base_cal = _evaluate_split(manifest_path, "calibration", best_cfg, max_circuits=max_circuits, golden_cache=golden_cache)
    best_obj = compute_tuner_objective(base_cal)
    baseline_obj = best_obj

    trials: list[dict] = [{
        "param": "baseline",
        "value": None,
        "objective": baseline_obj,
        "calibration": base_cal,
    }]

    for param, grid_vals in SEARCH_GRID.items():
        cur_val = float(getattr(best_cfg, param))
        for val in grid_vals:
            if abs(val - cur_val) < 1e-9:
                continue
            cand_cfg = replace(best_cfg, **{param: val})
            cal_res = _evaluate_split(manifest_path, "calibration", cand_cfg, max_circuits=max_circuits, golden_cache=golden_cache)
            obj = compute_tuner_objective(cal_res)
            accepted = obj < best_obj - 1e-4
            trials.append({
                "param": param,
                "value": val,
                "objective": obj,
                "accepted": accepted,
                "calibration": cal_res,
            })
            if accepted:
                best_cfg = cand_cfg
                best_obj = obj
                cur_val = val

    heldout_check: dict | None = None
    if verify_heldout:
        base_ho = _evaluate_split(manifest_path, "heldout", FlowConfig(), max_circuits=max_circuits, golden_cache=golden_cache)
        tuned_ho = _evaluate_split(manifest_path, "heldout", best_cfg, max_circuits=max_circuits, golden_cache=golden_cache)
        heldout_check = {
            "baseline": base_ho,
            "tuned": tuned_ho,
            "inversion_ok": float(tuned_ho["inversion_rate"]) <= 0.20,
        }

    payload = {
        "manifest": str(manifest_path),
        "baseline_objective": baseline_obj,
        "best_objective": best_obj,
        "best_params": {k: float(getattr(best_cfg, k)) for k in SEARCH_GRID},
        "heldout_check": heldout_check,
        "trials": trials,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Offline coordinate-descent hyperparameter tuner on 70% calibration split.")
    ap.add_argument("--manifest", required=True, help="Path to golden manifest.json")
    ap.add_argument("--out", required=True, help="Output JSON path (e.g. /tmp/tuned_config.json)")
    ap.add_argument("--max-circuits", type=int, default=0, help="Optional cap per split for fast smoke runs")
    ap.add_argument("--skip-heldout", action="store_true", help="Skip final held-out verification check")
    args = ap.parse_args(argv)
    res = tune_hyperparameters(
        Path(args.manifest),
        Path(args.out),
        max_circuits=args.max_circuits,
        verify_heldout=not args.skip_heldout,
    )
    print(json.dumps({"baseline_objective": res["baseline_objective"], "best_objective": res["best_objective"], "best_params": res["best_params"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
