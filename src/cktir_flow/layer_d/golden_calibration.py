"""Layer D: Pairwise ranking calibration, Bradley-Terry sensitivity fit, and visual-diff audit."""
from __future__ import annotations

import io
import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from .golden_metrics import LayoutFeatureVector

# Calibrated penalty weights over LayoutFeatureVector (pure geometric, zero style bias).
# v0.17.3 true-metric Bradley-Terry calibrated defaults (bounded within ±20% of v0.16.3 priors).
DEFAULT_CALIBRATION_WEIGHTS: dict[str, float] = {
    "util_deficit": 24.0,
    "aspect_excess": 5.0,
    "wire_bends_per_net": 3.4,
    "wire_len_per_net": 0.017,
    "wire_crossings_per_net": 5.2,
    "local_stub_excess": 24.0,
    "text_overlaps": 3.2,
    "text_clipping": 8.0,
    "terminal_departures": 2.2,
    "symmetry_deficit": 5.5,
}


@dataclass(frozen=True)
class CorpusPriors:
    """Empirical quantile priors extracted from a Golden SVG corpus."""

    sample_count: int
    quantiles: dict[str, dict[str, float]]


@dataclass(frozen=True)
class PairwiseAuditEntry:
    """Single Golden (G) vs Flow (F) pairwise ranking comparison."""

    circuit_id: str
    split: str
    golden_score: float
    flow_score: float
    gap: float  # Score(G) - Score(F)
    inverted: bool  # True when Score(F) >= Score(G) - margin
    feature_deltas: dict[str, float]  # feat(F) - feat(G)
    golden_features: dict[str, float]
    flow_features: dict[str, float]


@dataclass(frozen=True)
class CalibrationReport:
    """Aggregated pairwise ranking accuracy, inversion cases, and feature-delta attribution."""

    split: str
    margin: float
    pair_count: int
    pairwise_accuracy: float
    inversion_count: int
    inversion_rate: float
    mean_gap: float
    mean_feature_deltas: dict[str, float]
    weights: dict[str, float]
    top_inversions: tuple[PairwiseAuditEntry, ...]
    entries: tuple[PairwiseAuditEntry, ...]


def _percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 4)
    idx = (len(sorted_vals) - 1) * p
    lo = int(math.floor(idx))
    hi = min(len(sorted_vals) - 1, lo + 1)
    frac = idx - lo
    return round(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac, 4)


def extract_corpus_priors(vectors: Sequence[LayoutFeatureVector]) -> CorpusPriors:
    """Compute p25 / median / p75 geometric quantiles from a Golden SVG corpus."""
    if not vectors:
        return CorpusPriors(sample_count=0, quantiles={})
    keys = list(vectors[0].as_dict().keys())
    quantiles: dict[str, dict[str, float]] = {}
    for k in keys:
        vals = sorted(v.as_dict()[k] for v in vectors)
        quantiles[k] = {
            "p25": _percentile(vals, 0.25),
            "median": _percentile(vals, 0.50),
            "p75": _percentile(vals, 0.75),
        }
    return CorpusPriors(sample_count=len(vectors), quantiles=quantiles)


def _penalty_components(vec: LayoutFeatureVector) -> dict[str, float]:
    """Convert raw LayoutFeatureVector into non-negative defect terms for linear scoring."""
    return {
        "util_deficit": max(0.0, 0.32 - vec.area_utilization) + max(0.0, vec.area_utilization - 0.72) * 0.8,
        "aspect_excess": max(0.0, vec.aspect_ratio - 2.8),
        "wire_bends_per_net": max(0.0, vec.wire_bends_per_net),
        "wire_len_per_net": max(0.0, vec.wire_len_per_net),
        "wire_crossings_per_net": max(0.0, vec.wire_crossings_per_net),
        "local_stub_excess": max(0.0, vec.local_stub_ratio - 0.05),
        "text_overlaps": float(max(0, vec.text_overlaps)),
        "text_clipping": float(max(0, vec.text_clipping)),
        "terminal_departures": float(max(0, vec.terminal_departures)),
        "symmetry_deficit": max(0.0, 1.0 - vec.symmetry_alignment),
    }


def score_feature_vector(
    vec: LayoutFeatureVector,
    *,
    weights: Mapping[str, float] | None = None,
) -> float:
    """Compute unified style-agnostic layout score in [0.0, 100.0] for Golden or Flow SVGs."""
    w = weights or DEFAULT_CALIBRATION_WEIGHTS
    comps = _penalty_components(vec)
    penalty = sum(comps[k] * float(w.get(k, 0.0)) for k in comps)
    return round(max(0.0, min(100.0, 100.0 - penalty)), 2)


def fit_bradley_terry_weights(
    pairs: Sequence[tuple[LayoutFeatureVector, LayoutFeatureVector]],
    *,
    base_weights: Mapping[str, float] | None = None,
    lr: float = 0.25,
    epochs: int = 160,
    l2: float = 0.08,
    max_rel_delta: float | None = 0.30,
) -> dict[str, float]:
    """Pure-stdlib Bradley-Terry / logistic sensitivity fit so Score(G) > Score(F) on calibration pairs."""
    keys = list(DEFAULT_CALIBRATION_WEIGHTS.keys())
    init = dict(base_weights or DEFAULT_CALIBRATION_WEIGHTS)
    if not pairs:
        return init

    # Normalize each feature difference scale for numerically stable gradient ascent
    scales: dict[str, float] = {}
    diffs: list[dict[str, float]] = []
    for g_vec, f_vec in pairs:
        gc = _penalty_components(g_vec)
        fc = _penalty_components(f_vec)
        diffs.append({k: fc[k] - gc[k] for k in keys})
    for k in keys:
        rms = math.sqrt(sum(d[k] * d[k] for d in diffs) / len(diffs))
        scales[k] = max(rms, 1e-3)

    # Optimize bounded non-negative multipliers around base weights
    mult = {k: 1.0 for k in keys}
    for _ in range(epochs):
        grad = {k: 0.0 for k in keys}
        for d in diffs:
            # Score(G) - Score(F) = sum_k w_k * (fc_k - gc_k)
            margin_val = sum((init[k] * mult[k]) * d[k] for k in keys)
            # Sigmoid of scaled margin (target: margin_val > 0)
            z = max(-30.0, min(30.0, margin_val * 0.25))
            prob = 1.0 / (1.0 + math.exp(-z))
            err = 1.0 - prob
            for k in keys:
                grad[k] += err * (d[k] / scales[k])
        inv_n = 1.0 / len(diffs)
        for k in keys:
            step = lr * (grad[k] * inv_n - l2 * (mult[k] - 1.0))
            lo_m = max(0.25, 1.0 - max_rel_delta) if max_rel_delta is not None else 0.25
            hi_m = min(3.0, 1.0 + max_rel_delta) if max_rel_delta is not None else 3.0
            mult[k] = max(lo_m, min(hi_m, mult[k] + step))

    return {k: round(init[k] * mult[k], 4) for k in keys}


def evaluate_calibration_pairs(
    pairs: Sequence[tuple[str, str, LayoutFeatureVector, LayoutFeatureVector]],
    *,
    split: str = "calibration",
    margin: float = 8.0,
    top_k: int = 15,
    weights: Mapping[str, float] | None = None,
) -> CalibrationReport:
    """Evaluate (circuit_id, split, golden_vec, flow_vec) pairs for ranking accuracy and inversions."""
    w = dict(weights or DEFAULT_CALIBRATION_WEIGHTS)
    entries: list[PairwiseAuditEntry] = []
    delta_sums: dict[str, float] = {}

    for cid, sp, g_vec, f_vec in pairs:
        g_sc = score_feature_vector(g_vec, weights=w)
        f_sc = score_feature_vector(f_vec, weights=w)
        gap = round(g_sc - f_sc, 2)
        gd = g_vec.as_dict()
        fd = f_vec.as_dict()
        deltas = {k: round(fd[k] - gd[k], 4) for k in gd}
        for k, val in deltas.items():
            delta_sums[k] = delta_sums.get(k, 0.0) + val
        entries.append(
            PairwiseAuditEntry(
                circuit_id=cid,
                split=sp,
                golden_score=g_sc,
                flow_score=f_sc,
                gap=gap,
                inverted=(f_sc >= g_sc - margin),
                feature_deltas=deltas,
                golden_features=gd,
                flow_features=fd,
            )
        )

    n = len(entries)
    if n == 0:
        return CalibrationReport(
            split=split, margin=margin, pair_count=0, pairwise_accuracy=0.0,
            inversion_count=0, inversion_rate=0.0, mean_gap=0.0,
            mean_feature_deltas={}, weights=w, top_inversions=(), entries=(),
        )

    correct = sum(1 for e in entries if e.golden_score > e.flow_score)
    inversions = [e for e in entries if e.inverted]
    inversions.sort(key=lambda e: (e.gap, e.circuit_id))
    mean_deltas = {k: round(v / n, 4) for k, v in sorted(delta_sums.items())}
    mean_gap = round(sum(e.gap for e in entries) / n, 2)

    return CalibrationReport(
        split=split,
        margin=margin,
        pair_count=n,
        pairwise_accuracy=round(correct / n, 4),
        inversion_count=len(inversions),
        inversion_rate=round(len(inversions) / n, 4),
        mean_gap=mean_gap,
        mean_feature_deltas=mean_deltas,
        weights=w,
        top_inversions=tuple(inversions[: max(1, top_k)]),
        entries=tuple(entries),
    )


def render_visual_diff_png(
    golden_svg: str,
    flow_svg: str,
    out_png: Path,
    *,
    title: str = "",
    golden_score: float = 0.0,
    flow_score: float = 0.0,
) -> bool:
    """Render side-by-side Golden vs Flow PNG when optional cairosvg + Pillow are installed."""
    try:
        import cairosvg  # type: ignore[import-not-found]
        from PIL import Image, ImageDraw  # type: ignore[import-not-found]
    except Exception:
        return False

    g_bytes = cairosvg.svg2png(bytestring=golden_svg.encode("utf-8"), output_width=640)
    f_bytes = cairosvg.svg2png(bytestring=flow_svg.encode("utf-8"), output_width=640)
    g_img = Image.open(io.BytesIO(g_bytes)).convert("RGB")
    f_img = Image.open(io.BytesIO(f_bytes)).convert("RGB")

    pad, hdr = 16, 36
    w = g_img.width + f_img.width + pad * 3
    h = max(g_img.height, f_img.height) + hdr + pad * 2
    canvas = Image.new("RGB", (w, h), (255, 255, 255))
    draw = ImageDraw.Draw(canvas)
    draw.text((pad, 10), f"{title} | Golden: {golden_score:.1f}", fill=(15, 23, 42))
    draw.text((g_img.width + pad * 2, 10), f"Flow: {flow_score:.1f}", fill=(15, 118, 110))
    canvas.paste(g_img, (pad, hdr))
    canvas.paste(f_img, (g_img.width + pad * 2, hdr))
    out_png.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_png)
    return True


def write_calibration_reports(report: CalibrationReport, out_dir: Path) -> tuple[Path, Path]:
    """Write calibration_report.json and human-readable calibration_report.md to out_dir."""
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "calibration_report.json"
    md_path = out_dir / "calibration_report.md"

    json_path.write_text(json.dumps(asdict(report), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    lines = [
        f"# Golden Corpus Calibration Report (`{report.split}`)",
        "",
        f"- **Pairs evaluated**: {report.pair_count}",
        f"- **Pairwise Ranking Accuracy** (`Score(G) > Score(F)`): **{report.pairwise_accuracy * 100:.1f}%**",
        f"- **Inversion Rate** (`Score(F) >= Score(G) - {report.margin:.1f}`): **{report.inversion_rate * 100:.1f}%** ({report.inversion_count}/{report.pair_count})",
        f"- **Mean Gap** (`Score(G) - Score(F)`): **{report.mean_gap:+.2f}**",
        "",
        "## Mean Feature Deltas (`feat(F) - feat(G)`)",
        "",
        "| Feature | Mean Delta |",
        "| :--- | ---: |",
        *(f"| `{k}` | {v:+.4f} |" for k, v in sorted(report.mean_feature_deltas.items())),
        "",
        "## Top Inversion Cases",
        "",
        "| Circuit | Golden | Flow | Gap |",
        "| :--- | ---: | ---: | ---: |",
        *(f"| `{e.circuit_id}` | {e.golden_score:.1f} | {e.flow_score:.1f} | {e.gap:+.2f} |" for e in report.top_inversions),
        "",
    ]
    md_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, md_path
