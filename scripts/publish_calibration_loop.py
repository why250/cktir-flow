#!/usr/bin/env python3
"""Continuous Golden Calibration Loop publisher (trend ledger, dashboard & alert triggers)."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from calibrate_scorer import run_calibration  # noqa: E402

from cktir_flow import __version__ as CKTIR_FLOW_VERSION  # noqa: E402


def _detect_corpus_sha(manifest_path: Path) -> str:
    try:
        out = subprocess.check_output(
            ["git", "-C", str(manifest_path.resolve().parent), "rev-parse", "--short", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        return out or "unknown"
    except Exception:
        return "unknown"


def _load_history(history_path: Path) -> list[dict]:
    if not history_path.exists():
        return []
    rows: list[dict] = []
    for line in history_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return rows


def evaluate_triggers(current: dict, prev: dict | None) -> dict:
    """Compute actionable loop alert flags from current vs previous ledger record."""
    delta_circuits = (
        int(current["accepted_circuits"]) - int(prev.get("accepted_circuits", current["accepted_circuits"]))
        if prev is not None
        else 0
    )
    corpus_growth = delta_circuits >= 10
    inversion_alert = float(current["heldout_inv"]) > 0.20

    acc_drop = (float(prev["heldout_acc"]) - float(current["heldout_acc"])) if prev is not None else 0.0
    gap_worsen = (float(prev["heldout_gap"]) - float(current["heldout_gap"])) if prev is not None else 0.0
    regression_alert = (acc_drop > 0.03) or (gap_worsen > 2.0)

    reasons: list[str] = []
    if corpus_growth:
        reasons.append(f"corpus_growth: +{delta_circuits} accepted circuits since previous run")
    if inversion_alert:
        reasons.append(f"inversion_alert: heldout inversion_rate={current['heldout_inv']:.1%} > 20.0%")
    if regression_alert:
        reasons.append(
            f"regression_alert: heldout acc_drop={acc_drop:+.1%}, gap_worsen={gap_worsen:+.2f}"
        )

    return {
        "timestamp": current["timestamp"],
        "cktir_flow_version": current["cktir_flow_version"],
        "corpus_sha": current["corpus_sha"],
        "corpus_growth": corpus_growth,
        "inversion_alert": inversion_alert,
        "regression_alert": regression_alert,
        "any_alert": bool(reasons),
        "delta_accepted_circuits": delta_circuits,
        "heldout_acc_drop": round(acc_drop, 4),
        "heldout_gap_worsen": round(gap_worsen, 2),
        "reasons": reasons,
    }


def _render_dashboard(current: dict, prev: dict | None, triggers: dict, heldout_json: dict) -> str:
    def _delta(key: str, pct: bool = False) -> str:
        if prev is None or key not in prev:
            return "—"
        d = float(current[key]) - float(prev[key])
        return f"{d:+.1%}" if pct else f"{d:+.2f}"

    status_badge = "ALERT" if triggers["any_alert"] else "HEALTHY"
    lines = [
        f"# cktir-flow Golden Calibration Dashboard (`{status_badge}`)",
        "",
        f"- **Timestamp (UTC)**: `{current['timestamp']}`",
        f"- **cktir-flow**: `v{current['cktir_flow_version']}` | **Corpus SHA**: `{current['corpus_sha']}` | **Accepted CC0 Circuits**: `{current['accepted_circuits']}` (`cal={current['cal_n']}`, `heldout={current['heldout_n']}`)",
        "",
        "## Split Summary",
        "",
        "| Split | Pairs | Pairwise Accuracy | Inversion Rate | Mean Gap (`G - F`) |",
        "| :--- | ---: | ---: | ---: | ---: |",
        f"| **Calibration (70%)** | {current['cal_n']} | {current['cal_acc']:.1%} ({_delta('cal_acc', True)}) | {current['cal_inv']:.1%} ({_delta('cal_inv', True)}) | {current['cal_gap']:+.2f} ({_delta('cal_gap')}) |",
        f"| **Held-Out (30%)** | {current['heldout_n']} | **{current['heldout_acc']:.1%}** ({_delta('heldout_acc', True)}) | **{current['heldout_inv']:.1%}** ({_delta('heldout_inv', True)}) | **{current['heldout_gap']:+.2f}** ({_delta('heldout_gap')}) |",
        "",
        "## Trigger Status",
        "",
        f"- `corpus_growth`: `{triggers['corpus_growth']}` (delta `{triggers['delta_accepted_circuits']:+d}`)",
        f"- `inversion_alert`: `{triggers['inversion_alert']}` (threshold `> 20%`)",
        f"- `regression_alert`: `{triggers['regression_alert']}` (acc drop `{triggers['heldout_acc_drop']:+.1%}`, gap worsen `{triggers['heldout_gap_worsen']:+.2f}`)",
        "",
        "## Held-Out Mean Feature Deltas (`feat(F) - feat(G)`)",
        "",
        "| Feature | Mean Delta |",
        "| :--- | ---: |",
    ]
    for feat, val in sorted(current["heldout_deltas"].items()):
        lines.append(f"| `{feat}` | {val:+.4f} |")

    top_inv = heldout_json.get("top_inversions", [])[:5]
    if top_inv:
        lines.extend(["", "## Top Held-Out Inversion Cases", "", "| Circuit | Golden | Flow | Gap |", "| :--- | ---: | ---: | ---: |"])
        for c in top_inv:
            lines.append(f"| `{c['circuit_id']}` | {c['golden_score']:.1f} | {c['flow_score']:.1f} | {c['gap']:+.2f} |")
    entries = heldout_json.get("entries", [])
    if entries:
        offenders = sorted(entries, key=lambda e: float(e.get("feature_deltas", {}).get("wire_len_per_net", 0.0)), reverse=True)[:5]
        lines.extend(["", "## Top Held-Out Wire-Length Offenders", "", "| Circuit | `wire_len_per_net` Δ | `wire_bends_per_net` Δ | `wire_crossings_per_net` Δ |", "| :--- | ---: | ---: | ---: |"])
        for e in offenders:
            fd = e.get("feature_deltas", {})
            lines.append(
                f"| `{e['circuit_id']}` | {float(fd.get('wire_len_per_net', 0.0)):+.1f} | "
                f"{float(fd.get('wire_bends_per_net', 0.0)):+.2f} | {float(fd.get('wire_crossings_per_net', 0.0)):+.2f} |"
            )
    lines.append("")
    return "\n".join(lines)


def publish_calibration_loop(
    manifest_path: Path,
    history_path: Path,
    out_dir: Path,
    *,
    render_top_k: int = 5,
    margin: float = 8.0,
    corpus_sha: str | None = None,
) -> dict:
    """Run calibration + heldout splits, append JSONL ledger, and emit dashboard + trigger_status."""
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    accepted = int(manifest.get("summary", {}).get("accepted", len(manifest.get("entries", []))))
    sha = corpus_sha or _detect_corpus_sha(manifest_path)

    cal_dir = out_dir / "calibration"
    held_dir = out_dir / "heldout"
    cal_sum = run_calibration(manifest_path, cal_dir, split="calibration", margin=margin, fit_weights=True, render_png=False)
    held_sum = run_calibration(manifest_path, held_dir, split="heldout", margin=margin, fit_weights=False, top_k=max(5, render_top_k), render_png=(render_top_k > 0))

    cal_json = json.loads((cal_dir / "calibration_report.json").read_text(encoding="utf-8"))
    held_json = json.loads((held_dir / "calibration_report.json").read_text(encoding="utf-8"))

    prev_rows = _load_history(history_path)
    prev = prev_rows[-1] if prev_rows else None

    record = {
        "timestamp": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "cktir_flow_version": CKTIR_FLOW_VERSION,
        "corpus_sha": sha,
        "accepted_circuits": accepted,
        "cal_n": int(cal_sum["pair_count"]),
        "heldout_n": int(held_sum["pair_count"]),
        "cal_acc": round(float(cal_sum["pairwise_accuracy"]), 4),
        "cal_inv": round(float(cal_sum["inversion_rate"]), 4),
        "cal_gap": round(float(cal_sum["mean_gap"]), 2),
        "heldout_acc": round(float(held_sum["pairwise_accuracy"]), 4),
        "heldout_inv": round(float(held_sum["inversion_rate"]), 4),
        "heldout_gap": round(float(held_sum["mean_gap"]), 2),
        "heldout_deltas": held_json.get("mean_feature_deltas", {}),
        "bt_weights": cal_json.get("weights", {}),
    }

    history_path.parent.mkdir(parents=True, exist_ok=True)
    with history_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, sort_keys=True) + "\n")

    triggers = evaluate_triggers(record, prev)
    (out_dir / "trigger_status.json").write_text(json.dumps(triggers, indent=2), encoding="utf-8")
    (out_dir / "dashboard.md").write_text(_render_dashboard(record, prev, triggers, held_json), encoding="utf-8")
    return {"record": record, "triggers": triggers, "rendered_pngs": int(held_sum.get("rendered_pngs", 0))}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run continuous Golden Calibration Loop and emit ledger + dashboard.")
    ap.add_argument("--manifest", required=True, help="Path to golden manifest.json")
    ap.add_argument("--history", required=True, help="Path to append-only metrics_history.jsonl")
    ap.add_argument("--out", required=True, help="Output directory for dashboard.md, trigger_status.json, and split reports")
    ap.add_argument("--render-top-k", type=int, default=5, help="Render Top-K heldout inversion PNG diffs (0 to skip)")
    ap.add_argument("--margin", type=float, default=8.0, help="Inversion margin")
    ap.add_argument("--corpus-sha", default=None, help="Optional corpus commit SHA override")
    args = ap.parse_args(argv)
    result = publish_calibration_loop(
        Path(args.manifest),
        Path(args.history),
        Path(args.out),
        render_top_k=args.render_top_k,
        margin=args.margin,
        corpus_sha=args.corpus_sha,
    )
    print(json.dumps(result["triggers"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
