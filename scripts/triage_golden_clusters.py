#!/usr/bin/env python3
"""Stage 2: Two-Track Triage Router (`algo-ticket-v1` + Track A sidecar `.plan.json` queue).

Consumes Stage 1 `golden-diff-cluster-v1` output and strictly separates:
  - Track A (single-circuit or below-threshold macro intent, `support_count < min_support`
    or `recommended_track == "sidecar_plan"`): queued for `scripts/generate_semantic_plan.py`
    with zero compiler source changes.
  - Track B (cross-circuit recurring defects, `support_count >= min_support` and
    `recommended_track == "algorithm"`): emitted as structured `algo-ticket-v1` JSON tickets
    with audit-first Layer D metrics and constrained Layer C/D solver scope.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

_TICKET_SCHEMA_VERSION = "algo-ticket-v1"
_DEFAULT_ALLOWED_DIRS = ["src/cktir_flow/layer_c/", "src/cktir_flow/layer_d/"]
_DEFAULT_FORBIDDEN_PATTERNS = ["hardcoded circuit IDs", "exact device-count branches"]

_CATEGORY_TO_ALGORITHM: dict[str, tuple[str, str]] = {
    "routing_channel_congestion": ("left_edge_channel_track_allocation", "intercolumn_bus_excess_bends"),
    "wire_crossing_excess": ("trunk_branch_steiner_and_ripup", "signal_wire_crossing_excess"),
    "symmetry_axis_drift": ("wl_symmetry_and_affine_milp", "symmetry_axis_alignment_deficit"),
    "bias_colinearity": ("common_gate_bias_row_alignment", "common_gate_bias_colinearity_violations"),
    "bridge_chord_span": ("bridge_chord_span_minimization", "bridge_chord_span_violations"),
    "dc_flow_inversion": ("dc_stratification_and_rail_clamp", "dc_flow_monotonicity_inversions"),
    "placement_compactness": ("joint_2d_milp_compaction", "area_utilization_deficit"),
}


def _slug_metric(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return slug or "structural_defect_metric"


def triage_golden_clusters(
    clusters_path: Path,
    out_dir: Path,
    *,
    min_support: int = 3,
    ticket_prefix: str = "ALGO-2026",
    min_cal_wire_reduction_pct: float = 5.0,
) -> dict[str, Any]:
    """Route Stage 1 clusters into Track A (sidecar `.plan.json`) and Track B (`algo-ticket-v1`)."""
    if min_support < 3:
        raise ValueError(
            f"Track B algorithm tickets require min_support >= 3 to prevent single-circuit overfitting (got {min_support})."
        )

    data = json.loads(clusters_path.read_text(encoding="utf-8"))
    if data.get("split") != "calibration":
        raise ValueError(
            f"triage_golden_clusters strictly requires split == 'calibration', got {data.get('split')!r}."
        )

    all_entries: list[dict[str, Any]] = []
    if isinstance(data.get("clusters"), list):
        all_entries.extend(data["clusters"])
    if isinstance(data.get("single_circuit_findings"), list):
        all_entries.extend(data["single_circuit_findings"])

    tickets: list[dict[str, Any]] = []
    sidecar_queue: list[dict[str, Any]] = []
    seen_sidecar: set[tuple[str, str]] = set()

    out_dir.mkdir(parents=True, exist_ok=True)
    tickets_dir = out_dir / "tickets"
    tickets_dir.mkdir(parents=True, exist_ok=True)

    for entry in all_entries:
        if not isinstance(entry, dict):
            continue
        cluster_id = str(entry.get("cluster_id") or "unnamed-cluster")
        category = str(entry.get("defect_category") or "routing_channel_congestion")
        cids = sorted({str(c) for c in (entry.get("cal_circuit_ids") or []) if str(c).strip()})
        support = len(cids)
        rec_track = str(entry.get("recommended_track") or "sidecar_plan")
        invariant = str(entry.get("invariant_violated") or "Structural invariant violation")

        if support >= min_support and rec_track == "algorithm":
            ticket_num = len(tickets) + 1
            ticket_id = f"{ticket_prefix}-{ticket_num:03d}"
            algo_family, default_metric = _CATEGORY_TO_ALGORITHM.get(
                category,
                (f"general_{_slug_metric(category)}_solver", f"{_slug_metric(cluster_id)}_excess"),
            )
            ticket = {
                "schema_version": _TICKET_SCHEMA_VERSION,
                "ticket_id": ticket_id,
                "source_cluster_id": cluster_id,
                "defect_category": category,
                "support_count": support,
                "cal_circuit_ids": cids,
                "audit_first_rule": {
                    "module": "src/cktir_flow/layer_d/semantic_audit.py",
                    "metric_name": default_metric,
                    "description": invariant,
                },
                "solver_scope": {
                    "allowed_dirs": list(_DEFAULT_ALLOWED_DIRS),
                    "forbidden_patterns": list(_DEFAULT_FORBIDDEN_PATTERNS),
                    "algorithm_family": algo_family,
                    "target_modules": list(entry.get("target_modules") or []),
                },
                "quantitative_evidence": entry.get("quantitative_evidence", {}),
                "acceptance_criteria": {
                    "internal_hard_gates": "39/39",
                    "cal_mean_wire_len_delta_reduction_pct": float(min_cal_wire_reduction_pct),
                    "heldout_regression_alert": False,
                },
            }
            tickets.append(ticket)
            (tickets_dir / f"{ticket_id}.json").write_text(
                json.dumps(ticket, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        else:
            for cid in cids:
                key = (cid, cluster_id)
                if key in seen_sidecar:
                    continue
                seen_sidecar.add(key)
                sidecar_queue.append(
                    {
                        "circuit_id": cid,
                        "source_cluster_id": cluster_id,
                        "defect_category": category,
                        "support_count": support,
                        "reason": (
                            f"Routed to Track A sidecar .plan.json (support={support} < {min_support} "
                            f"or track={rec_track!r}); zero compiler source changes."
                        ),
                        "invariant_violated": invariant,
                        "command_template": (
                            f"python scripts/generate_semantic_plan.py <path-to-{cid}.sp> "
                            f"-o {cid}.plan.json --render-svg {cid}.svg"
                        ),
                    }
                )

    summary = {
        "schema_version": "golden-triage-summary-v1",
        "source_clusters_file": str(clusters_path),
        "min_support": int(min_support),
        "track_b_algo_tickets": len(tickets),
        "track_a_sidecar_items": len(sidecar_queue),
        "ticket_ids": [t["ticket_id"] for t in tickets],
    }

    (out_dir / "sidecar_plan_queue.json").write_text(
        json.dumps({"items": sidecar_queue}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (out_dir / "triage_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    md_lines = [
        "# Golden Cluster Two-Track Triage Summary",
        "",
        f"- **Track B (`algo-ticket-v1`, `support >= {min_support}`)**: **{len(tickets)}** tickets",
        f"- **Track A (Sidecar `.plan.json`, zero compiler edits)**: **{len(sidecar_queue)}** items",
        "",
    ]
    if tickets:
        md_lines.extend(
            [
                "## Track B Algorithm Tickets",
                "",
                "| Ticket | Cluster | Support | Algorithm Family | Audit-First Metric |",
                "| :--- | :--- | ---: | :--- | :--- |",
            ]
        )
        for t in tickets:
            md_lines.append(
                f"| `{t['ticket_id']}` | `{t['source_cluster_id']}` | {t['support_count']} | "
                f"`{t['solver_scope']['algorithm_family']}` | `{t['audit_first_rule']['metric_name']}` |"
            )
        md_lines.append("")
    if sidecar_queue:
        md_lines.extend(
            [
                "## Track A Sidecar `.plan.json` Queue",
                "",
                "| Circuit ID | Source Cluster | Support | Action |",
                "| :--- | :--- | ---: | :--- |",
            ]
        )
        for item in sidecar_queue:
            md_lines.append(
                f"| `{item['circuit_id']}` | `{item['source_cluster_id']}` | {item['support_count']} | "
                "`scripts/generate_semantic_plan.py` |"
            )
        md_lines.append("")

    (out_dir / "triage_summary.md").write_text("\n".join(md_lines), encoding="utf-8")
    return {"summary": summary, "tickets": tickets, "sidecar_queue": sidecar_queue}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Stage 2 Two-Track Triage Router: separate single-circuit sidecar plans from >=3 recurring algo tickets."
    )
    ap.add_argument("--clusters", type=Path, required=True, help="Path to Stage 1 clusters.json")
    ap.add_argument("--out", type=Path, required=True, help="Output directory for tickets/ and sidecar_plan_queue.json")
    ap.add_argument(
        "--min-support",
        type=int,
        default=3,
        help="Minimum calibration circuit support required for Track B algorithm tickets (must be >= 3)",
    )
    ap.add_argument("--ticket-prefix", default="ALGO-2026", help="Ticket ID prefix (default: ALGO-2026)")
    args = ap.parse_args(argv)

    res = triage_golden_clusters(
        args.clusters,
        args.out,
        min_support=args.min_support,
        ticket_prefix=args.ticket_prefix,
    )
    print(json.dumps(res["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
