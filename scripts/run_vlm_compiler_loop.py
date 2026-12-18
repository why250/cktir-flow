#!/usr/bin/env python3
"""End-to-end VLM-Critic → General Compiler Fix → Re-Audit & Blind Gate orchestrator (v0.29 PR-3).

Strictly enforces:
  1. Calibration-only diagnosis (Stage 1 `golden_diff_critic.py` + Stage 2 `triage_golden_clusters.py`).
  2. Anti-patch general-invariant validation (`generic_invariant_rule`).
  3. Monotonic post-fix calibration micro-geometry & visual re-audit delta verification.
  4. Optional Stage 4 blind held-out gate (`run_autonomous_gate.py`, aggregate-only).
"""
from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from golden_diff_critic import CriticTransport, _normalize_circuit_ids, run_golden_diff_critic  # noqa: E402
from triage_golden_clusters import triage_golden_clusters  # noqa: E402

BuilderHook = Callable[[dict[str, Any], Path], bool]
BlindGateHook = Callable[[dict[str, Any], Path], dict[str, Any]]
_LOOP_SCHEMA_VERSION = "vlm-compiler-loop-v1"


def _render_loop_summary_md(summary: dict[str, Any]) -> str:
    lines = [
        f"# VLM Closed-Loop Compiler Summary (`{summary['schema_version']}`)",
        "",
        f"- **Plan Source**: `{summary['plan_source']}` | **Dry Run**: `{summary['dry_run']}`",
        f"- **Cycles Executed**: `{len(summary['cycles'])}` / `{summary['max_cycles']}`",
        f"- **Stop Reason**: `{summary['stop_reason']}`",
        "",
        "| Cycle | Top Ticket | Pre Micro Defects | Post Micro Defects | Delta | Blind Gate | Status |",
        "| ---: | :--- | ---: | ---: | ---: | :--- | :--- |",
    ]
    for cyc in summary["cycles"]:
        tid = cyc.get("top_ticket_id") or "-"
        pre_d = cyc.get("pre_micro_defects", 0)
        post_d = cyc.get("post_micro_defects")
        post_str = "-" if post_d is None else str(post_d)
        delta_str = "-" if post_d is None else f"{post_d - pre_d:+d}"
        gate_v = (cyc.get("blind_gate") or {}).get("verdict", "-")
        lines.append(
            f"| {cyc['cycle']} | `{tid}` | {pre_d} | {post_str} | {delta_str} | `{gate_v}` | `{cyc['status']}` |"
        )
    lines.append("")
    return "\n".join(lines)


def run_vlm_compiler_loop(
    manifest_path: Path,
    out_dir: Path,
    *,
    plan_source: str = "curated",
    plan_dir: Path | None = None,
    max_cycles: int = 3,
    top_k: int = 6,
    min_support: int = 3,
    render_png: bool = True,
    dry_run: bool = False,
    transport: CriticTransport | None = None,
    builder_hook: BuilderHook | None = None,
    blind_gate_hook: BlindGateHook | None = None,
    provider: str = "auto",
    model: str | None = None,
    base_url: str | None = None,
    circuit_ids: list[str] | tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """Run bounded calibration-only Critic -> Triage -> Builder -> Re-Audit -> Blind Gate cycles."""
    if max_cycles < 1:
        raise ValueError(f"max_cycles must be >= 1, got {max_cycles}")
    if min_support < 3:
        raise ValueError(f"min_support must be >= 3 for algorithm-track tickets, got {min_support}")

    pinned_ids = _normalize_circuit_ids(circuit_ids)
    out_dir.mkdir(parents=True, exist_ok=True)
    cycles: list[dict[str, Any]] = []
    stop_reason = "max_cycles_reached"

    for cycle_idx in range(1, max_cycles + 1):
        cdir = out_dir / f"cycle_{cycle_idx:02d}"
        pre_critic_dir = cdir / "stage1_critic_pre"
        triage_dir = cdir / "stage2_triage"

        # Stage 1: Calibration-only dual-modality critic
        critic_pre = run_golden_diff_critic(
            manifest_path,
            pre_critic_dir,
            split="calibration",
            top_k=top_k,
            min_support=min_support,
            render_png=render_png,
            transport=transport,
            provider=provider,
            model=model,
            base_url=base_url,
            plan_source=plan_source,
            plan_dir=plan_dir,
            include_micro_geometry=True,
            circuit_ids=pinned_ids,
        )
        pre_defects = int((critic_pre.get("micro_geometry_summary") or {}).get("total_defects", 0))

        # Stage 2: Two-track triage (Track B algorithm tickets only)
        triage = triage_golden_clusters(
            pre_critic_dir / "clusters.json",
            triage_dir,
            min_support=min_support,
        )
        tickets = triage.get("tickets") or []
        if not tickets:
            cycles.append(
                {
                    "cycle": cycle_idx,
                    "top_ticket_id": None,
                    "pre_micro_defects": pre_defects,
                    "post_micro_defects": None,
                    "blind_gate": None,
                    "status": "converged_no_tickets",
                }
            )
            stop_reason = "no_recurring_algorithm_tickets"
            break

        top_ticket = tickets[0]
        tid = str(top_ticket.get("ticket_id", "ALGO-001"))

        if dry_run or builder_hook is None:
            cycles.append(
                {
                    "cycle": cycle_idx,
                    "top_ticket_id": tid,
                    "top_ticket": top_ticket,
                    "pre_micro_defects": pre_defects,
                    "post_micro_defects": None,
                    "blind_gate": None,
                    "status": "dry_run_diagnosed",
                }
            )
            stop_reason = "dry_run_complete" if dry_run else "awaiting_builder_hook"
            break

        # Stage 3a: Apply general compiler fix via builder hook
        applied = bool(builder_hook(top_ticket, cdir))
        if not applied:
            cycles.append(
                {
                    "cycle": cycle_idx,
                    "top_ticket_id": tid,
                    "pre_micro_defects": pre_defects,
                    "post_micro_defects": pre_defects,
                    "blind_gate": None,
                    "status": "builder_declined",
                }
            )
            stop_reason = "builder_declined"
            break

        # Stage 3b: Post-fix calibration re-audit
        post_critic_dir = cdir / "stage3_reaudit_post"
        critic_post = run_golden_diff_critic(
            manifest_path,
            post_critic_dir,
            split="calibration",
            top_k=top_k,
            min_support=min_support,
            render_png=render_png,
            transport=transport,
            provider=provider,
            model=model,
            base_url=base_url,
            plan_source=plan_source,
            plan_dir=plan_dir,
            include_micro_geometry=True,
            circuit_ids=pinned_ids,
        )
        post_defects = int((critic_post.get("micro_geometry_summary") or {}).get("total_defects", 0))
        if post_defects > pre_defects:
            cycles.append(
                {
                    "cycle": cycle_idx,
                    "top_ticket_id": tid,
                    "pre_micro_defects": pre_defects,
                    "post_micro_defects": post_defects,
                    "blind_gate": None,
                    "status": "rejected_micro_geometry_regression",
                }
            )
            stop_reason = "micro_geometry_regression"
            break

        # Stage 4: Optional blind held-out gate (strictly aggregate-only)
        gate_verdict: dict[str, Any] | None = None
        if blind_gate_hook is not None:
            gate_verdict = blind_gate_hook(top_ticket, cdir)
            if gate_verdict.get("verdict") != "PASS":
                cycles.append(
                    {
                        "cycle": cycle_idx,
                        "top_ticket_id": tid,
                        "pre_micro_defects": pre_defects,
                        "post_micro_defects": post_defects,
                        "blind_gate": gate_verdict,
                        "status": "rejected_blind_gate",
                    }
                )
                stop_reason = "blind_gate_failed"
                break

        cycles.append(
            {
                "cycle": cycle_idx,
                "top_ticket_id": tid,
                "pre_micro_defects": pre_defects,
                "post_micro_defects": post_defects,
                "blind_gate": gate_verdict,
                "status": "accepted",
            }
        )

    summary: dict[str, Any] = {
        "schema_version": _LOOP_SCHEMA_VERSION,
        "plan_source": plan_source,
        "dry_run": dry_run,
        "max_cycles": max_cycles,
        "min_support": min_support,
        "pinned_circuit_ids": pinned_ids,
        "stop_reason": stop_reason,
        "cycles": cycles,
    }
    (out_dir / "loop_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (out_dir / "loop_summary.md").write_text(_render_loop_summary_md(summary), encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Orchestrate Stage 1-4 VLM Closed-Loop Compiler Improvement (calibration diagnosis + blind gate)."
    )
    ap.add_argument("--manifest", type=Path, required=True, help="Path to golden-corpus/manifest.json")
    ap.add_argument("--out-dir", type=Path, required=True, help="Directory for per-cycle artifacts and summary")
    ap.add_argument(
        "--plan-source",
        choices=("none", "curated", "dir"),
        default="curated",
        help="Semantic layout plan source for calibration compilation (default: curated)",
    )
    ap.add_argument("--plan-dir", type=Path, default=None, help="Directory of <circuit_id>.plan.json files")
    ap.add_argument("--max-cycles", type=int, default=3, help="Maximum closed-loop iterations (default: 3)")
    ap.add_argument("--top-k", type=int, default=6, help="Top-K worst calibration diffs per cycle (default: 6)")
    ap.add_argument("--min-support", type=int, default=3, help="Minimum distinct cal circuits per ticket (default: 3)")
    ap.add_argument("--no-render-png", action="store_true", help="Skip side-by-side PNG rendering")
    ap.add_argument("--dry-run", action="store_true", help="Run Stage 1-2 diagnosis only without invoking builder")
    ap.add_argument("--provider", choices=("auto", "gemini", "openai"), default="auto")
    ap.add_argument("--model", default=None)
    ap.add_argument("--base-url", default=None)
    ap.add_argument(
        "--circuit-ids",
        action="append",
        default=None,
        help=(
            "Optional calibration circuit ID(s) to pin to the front of Stage 1 review "
            "(comma-separated or repeatable; strictly rejects non-calibration/held-out IDs)"
        ),
    )
    args = ap.parse_args(argv)

    summary = run_vlm_compiler_loop(
        args.manifest,
        args.out_dir,
        plan_source=args.plan_source,
        plan_dir=args.plan_dir,
        max_cycles=args.max_cycles,
        top_k=args.top_k,
        min_support=args.min_support,
        render_png=not args.no_render_png,
        dry_run=args.dry_run,
        provider=args.provider,
        model=args.model,
        base_url=args.base_url,
        circuit_ids=_normalize_circuit_ids(args.circuit_ids),
    )
    print(json.dumps({"stop_reason": summary["stop_reason"], "cycles": len(summary["cycles"])}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
