#!/usr/bin/env python3
"""Stage 4: Blind Held-Out Gatekeeper (`heldout-gate-result-v1`, CI-isolated).

Evaluates a candidate branch against the unseen `heldout` split of
`why250/cktir-golden-schematics` and compares strictly aggregate metrics against a
base held-out report. Never prints or persists individual held-out circuit IDs,
SVGs, or per-circuit diffs into the verdict JSON or Markdown summary.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from _common import git_sha
from calibrate_scorer import run_calibration

_SCHEMA_VERSION = "heldout-gate-result-v1"


def _detect_head_commit() -> str:
    return git_sha()


def evaluate_heldout_gate(
    base_report: dict[str, Any],
    head_report: dict[str, Any],
    *,
    min_wire_improvement_pct: float = 5.0,
    hard_gates_passed: bool = True,
    base_commit: str = "base",
    head_commit: str = "head",
    max_acc_drop: float = 0.03,
    max_gap_worsen: float = 2.0,
    min_micro_defect_reduction_pct: float = 10.0,
) -> dict[str, Any]:
    """Compute aggregate-only PASS/FAIL verdict (`heldout-gate-result-v1`) from base vs head reports."""
    heldout_count = int(head_report.get("pair_count", 0))
    failed_compile_count = len(head_report.get("failed_compile") or [])

    acc_base = float(base_report.get("pairwise_accuracy", 0.0))
    acc_head = float(head_report.get("pairwise_accuracy", 0.0))
    gap_base = float(base_report.get("mean_gap", 0.0))
    gap_head = float(head_report.get("mean_gap", 0.0))
    inv_base = float(base_report.get("inversion_rate", 0.0))
    inv_head = float(head_report.get("inversion_rate", 0.0))

    base_deltas = base_report.get("mean_feature_deltas") or {}
    head_deltas = head_report.get("mean_feature_deltas") or {}
    wire_base = float(base_deltas.get("wire_len_per_net", 0.0))
    wire_head = float(head_deltas.get("wire_len_per_net", 0.0))

    acc_drop = round(acc_base - acc_head, 4)
    gap_worsen = round(gap_base - gap_head, 2)
    wire_improvement_pct = (
        round(((wire_base - wire_head) / wire_base) * 100.0, 2) if wire_base > 0.0 else 0.0
    )
    micro_base = int(base_report.get("micro_geometry_total_defects", 0))
    micro_head = int(head_report.get("micro_geometry_total_defects", 0))
    micro_reduction_pct = (
        round(((micro_base - micro_head) / micro_base) * 100.0, 2) if micro_base > 0 else 0.0
    )

    regression_reasons: list[str] = []
    if not hard_gates_passed:
        regression_reasons.append("hard_gates_passed is False")
    if heldout_count <= 0:
        regression_reasons.append("heldout pair_count is 0")
    if failed_compile_count > 0:
        regression_reasons.append(f"heldout failed_compile_count={failed_compile_count} > 0")
    if acc_drop > max_acc_drop:
        regression_reasons.append(f"heldout pairwise_accuracy dropped by {acc_drop:.4f} > {max_acc_drop:.4f}")
    if gap_worsen > max_gap_worsen:
        regression_reasons.append(f"heldout mean_gap worsened by {gap_worsen:.2f} > {max_gap_worsen:.2f}")
    if micro_base > 0 and micro_head > micro_base:
        regression_reasons.append(
            f"heldout micro_geometry_total_defects regressed from {micro_base} to {micro_head}"
        )

    regression_alert = bool(regression_reasons)
    acc_improved = acc_head > acc_base
    wire_improved = wire_improvement_pct >= float(min_wire_improvement_pct)
    micro_improved = micro_base > 0 and micro_reduction_pct >= float(min_micro_defect_reduction_pct)

    reasons: list[str] = []
    if regression_alert:
        verdict = "FAIL"
        reasons.extend(regression_reasons)
    elif acc_improved or wire_improved or micro_improved:
        verdict = "PASS"
        if wire_improved:
            reasons.append(
                f"heldout wire_len_delta reduced by {wire_improvement_pct:.1f}% (>= {min_wire_improvement_pct:.1f}%)"
            )
        if acc_improved:
            reasons.append(
                f"heldout pairwise_accuracy improved from {acc_base:.4f} to {acc_head:.4f}"
            )
        if micro_improved:
            reasons.append(
                f"heldout micro_geometry_total_defects reduced by {micro_reduction_pct:.1f}% "
                f"({micro_base} -> {micro_head}, >= {min_micro_defect_reduction_pct:.1f}%)"
            )
    else:
        verdict = "FAIL"
        reasons.append(
            f"no qualifying heldout gain: pairwise_accuracy {acc_base:.4f} -> {acc_head:.4f}, "
            f"wire_len_delta reduction {wire_improvement_pct:.1f}% < {min_wire_improvement_pct:.1f}%"
        )

    return {
        "schema_version": _SCHEMA_VERSION,
        "base_commit": base_commit,
        "head_commit": head_commit,
        "heldout_count": heldout_count,
        "hard_gates_passed": bool(hard_gates_passed and failed_compile_count == 0),
        "regression_alert": regression_alert,
        "metrics": {
            "pairwise_accuracy_base": round(acc_base, 4),
            "pairwise_accuracy_head": round(acc_head, 4),
            "wire_len_delta_px_base": round(wire_base, 2),
            "wire_len_delta_px_head": round(wire_head, 2),
            "wire_len_improvement_pct": wire_improvement_pct,
            "inversion_rate_base": round(inv_base, 4),
            "inversion_rate_head": round(inv_head, 4),
            "mean_gap_base": round(gap_base, 2),
            "mean_gap_head": round(gap_head, 2),
            **(
                {
                    "micro_geometry_total_defects_base": micro_base,
                    "micro_geometry_total_defects_head": micro_head,
                    "micro_geometry_reduction_pct": micro_reduction_pct,
                }
                if (micro_base > 0 or micro_head > 0)
                else {}
            ),
        },
        "verdict": verdict,
        "reasons": reasons,
    }



def evaluate_tier_b_safety_net(tier_b_report: dict[str, Any]) -> dict[str, Any]:
    """Evaluate Tier-B CC0 safety net strictly on hard gates (overlaps/opens/shorts/failed_compile == 0)."""
    overlaps = int(tier_b_report.get("overlaps", 0))
    opens = int(tier_b_report.get("opens", 0))
    shorts = int(tier_b_report.get("shorts", 0))
    failed_compile_count = len(tier_b_report.get("failed_compile") or [])
    hard_flag = bool(tier_b_report.get("hard_gates_passed", True))
    reasons: list[str] = []
    if not hard_flag:
        reasons.append("tier_b hard_gates_passed is False")
    if overlaps > 0:
        reasons.append(f"tier_b overlaps={overlaps} > 0")
    if opens > 0:
        reasons.append(f"tier_b opens={opens} > 0")
    if shorts > 0:
        reasons.append(f"tier_b shorts={shorts} > 0")
    if failed_compile_count > 0:
        reasons.append(f"tier_b failed_compile_count={failed_compile_count} > 0")
    passed = not reasons
    return {
        "tier": "B",
        "role": "cc0_hard_gate_safety_net",
        "heldout_count": int(tier_b_report.get("pair_count", 0)),
        "overlaps": overlaps,
        "opens": opens,
        "shorts": shorts,
        "failed_compile_count": failed_compile_count,
        "hard_gates_passed": passed,
        "verdict": "PASS" if passed else "FAIL",
        "reasons": reasons or ["tier_b hard gates passed (0 overlaps/opens/shorts/failed_compile)"],
    }


def evaluate_dual_tier_gate(
    base_report: dict[str, Any],
    head_report: dict[str, Any],
    *,
    tier_b_head: dict[str, Any] | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Combine Tier-A CMOS PDK aesthetic/structural gate with optional Tier-B CC0 hard-gate safety net."""
    result = evaluate_heldout_gate(base_report, head_report, **kwargs)
    if tier_b_head is not None:
        tb = evaluate_tier_b_safety_net(tier_b_head)
        result["tier_b_safety_net"] = tb
        if tb["verdict"] != "PASS":
            result["verdict"] = "FAIL"
            result["hard_gates_passed"] = False
            result["regression_alert"] = True
            result["reasons"] = list(result.get("reasons", [])) + list(tb["reasons"])
    return result


def render_aggregate_verdict_markdown(result: dict[str, Any]) -> str:
    """Render strictly aggregate-only Markdown summary (zero held-out circuit IDs)."""
    m = result["metrics"]
    lines = [
        f"# Blind Held-Out Gatekeeper Verdict: **{result['verdict']}**",
        "",
        f"- **Schema**: `{result['schema_version']}`",
        f"- **Base → Head**: `{result['base_commit']}` → `{result['head_commit']}`",
        f"- **Held-Out Sample Size**: `{result['heldout_count']}` (aggregate-only; individual IDs withheld)",
        f"- **Hard Gates Passed**: `{result['hard_gates_passed']}` | **Regression Alert**: `{result['regression_alert']}`",
        "",
        "| Aggregate Held-Out Metric | Base | Head | Delta |",
        "| :--- | ---: | ---: | ---: |",
        f"| Pairwise Accuracy | {m['pairwise_accuracy_base']:.1%} | {m['pairwise_accuracy_head']:.1%} | {(m['pairwise_accuracy_head'] - m['pairwise_accuracy_base']):+.1%} |",
        f"| `wire_len_per_net` Δ (px) | {m['wire_len_delta_px_base']:+.2f} | {m['wire_len_delta_px_head']:+.2f} | {-m['wire_len_improvement_pct']:+.1f}% |",
        f"| Inversion Rate | {m['inversion_rate_base']:.1%} | {m['inversion_rate_head']:.1%} | {(m['inversion_rate_head'] - m['inversion_rate_base']):+.1%} |",
        f"| Mean Gap (`G - F`) | {m['mean_gap_base']:+.2f} | {m['mean_gap_head']:+.2f} | {(m['mean_gap_head'] - m['mean_gap_base']):+.2f} |",
        "",
        *(
            [
                "## Tier-B CC0 Safety Net (Hard-Gate Only)",
                "",
                f"- **Verdict**: **{result['tier_b_safety_net']['verdict']}** "
                f"(`sample_size={result['tier_b_safety_net']['heldout_count']}`, "
                f"`overlaps={result['tier_b_safety_net']['overlaps']}`, "
                f"`opens={result['tier_b_safety_net']['opens']}`, "
                f"`shorts={result['tier_b_safety_net']['shorts']}`, "
                f"`failed_compile={result['tier_b_safety_net']['failed_compile_count']}`)",
                "",
            ]
            if result.get("tier_b_safety_net")
            else []
        ),
        "## Decision Reasons",
        "",
        *(f"- {r}" for r in result.get("reasons", [])),
        "",
    ]
    return "\n".join(lines)


def run_autonomous_gate(
    manifest_path: Path,
    base_report_path: Path,
    head_out_dir: Path,
    verdict_json_path: Path,
    *,
    tier_b_manifest_path: Path | None = None,
    min_wire_improvement_pct: float = 5.0,
    hard_gates_passed: bool = True,
    base_commit: str = "base",
    head_commit: str | None = None,
) -> dict[str, Any]:
    """Run held-out evaluation on candidate branch and emit aggregate-only verdict JSON + Markdown."""
    base_report = json.loads(base_report_path.read_text(encoding="utf-8"))
    run_calibration(manifest_path, head_out_dir, split="heldout", fit_weights=False, render_png=False)
    head_report = json.loads((head_out_dir / "calibration_report.json").read_text(encoding="utf-8"))

    tier_b_head: dict[str, Any] | None = None
    if tier_b_manifest_path is not None:
        tb_out = head_out_dir / "tier_b_safety_net"
        run_calibration(tier_b_manifest_path, tb_out, split="heldout", fit_weights=False, render_png=False)
        tier_b_head = json.loads((tb_out / "calibration_report.json").read_text(encoding="utf-8"))

    verdict = evaluate_dual_tier_gate(
        base_report,
        head_report,
        tier_b_head=tier_b_head,
        min_wire_improvement_pct=min_wire_improvement_pct,
        hard_gates_passed=hard_gates_passed,
        base_commit=base_commit,
        head_commit=head_commit or _detect_head_commit(),
    )

    verdict_json_path.parent.mkdir(parents=True, exist_ok=True)
    verdict_json_path.write_text(json.dumps(verdict, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    md_path = verdict_json_path.with_suffix(".md")
    md_path.write_text(render_aggregate_verdict_markdown(verdict), encoding="utf-8")
    return verdict


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Stage 4 Blind Held-Out Gatekeeper (outputs aggregate-only heldout-gate-result-v1)."
    )
    ap.add_argument("--manifest", type=Path, default=None, help="Legacy path to golden-corpus/manifest.json")
    ap.add_argument("--tier-a-manifest", type=Path, default=None, help="Tier-A CMOS PDK manifest.json")
    ap.add_argument("--tier-b-manifest", type=Path, default=None, help="Tier-B CC0 safety-net manifest.json")
    ap.add_argument("--base-report", type=Path, required=True, help="Path to base heldout calibration_report.json")
    ap.add_argument("--head-out", type=Path, required=True, help="Directory for candidate heldout evaluation")
    ap.add_argument(
        "--min-wire-improvement-pct",
        type=float,
        default=5.0,
        help="Minimum heldout wire_len_per_net delta reduction (%%) required to PASS (default: 5.0)",
    )
    ap.add_argument("--verdict-json", type=Path, required=True, help="Output path for heldout-gate-result-v1 JSON")
    ap.add_argument("--base-commit", default="base", help="Base commit SHA label")
    ap.add_argument("--head-commit", default=None, help="Head commit SHA label (auto-detected if omitted)")
    ap.add_argument(
        "--hard-gates-failed",
        action="store_true",
        help="Mark internal hard gates as failed (forces FAIL verdict)",
    )
    args = ap.parse_args(argv)

    primary_manifest = args.tier_a_manifest or args.manifest
    if primary_manifest is None:
        ap.error("Provide --tier-a-manifest or --manifest")

    verdict = run_autonomous_gate(
        primary_manifest,
        args.base_report,
        args.head_out,
        args.verdict_json,
        tier_b_manifest_path=args.tier_b_manifest,
        min_wire_improvement_pct=args.min_wire_improvement_pct,
        hard_gates_passed=not args.hard_gates_failed,
        base_commit=args.base_commit,
        head_commit=args.head_commit,
    )
    print(json.dumps(verdict, indent=2))
    return 0 if verdict["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
