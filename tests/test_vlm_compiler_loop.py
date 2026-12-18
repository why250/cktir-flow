"""Unit tests for the VLM closed-loop compiler orchestrator and extended blind held-out gate (v0.29 PR-3)."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from run_autonomous_gate import evaluate_heldout_gate  # noqa: E402
from run_vlm_compiler_loop import run_vlm_compiler_loop  # noqa: E402


def _write_mini_sp(base_dir: Path, cid: str) -> tuple[Path, Path]:
    sp = base_dir / f"{cid}.sp"
    sp.write_text(
        f".subckt {cid} VDD VSS vin vout\n"
        "M1 vout vin VSS VSS nfet W=1u L=0.15u\n"
        "R1 VDD vout 10k\n"
        f".ends {cid}\n",
        encoding="utf-8",
    )
    svg = base_dir / f"{cid}.svg"
    svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300">'
        '<line x1="100" y1="80" x2="100" y2="200" stroke="#000"/>'
        "</svg>\n",
        encoding="utf-8",
    )
    return svg, sp


def test_blind_gate_accepts_micro_geometry_reduction_and_rejects_regression() -> None:
    """evaluate_heldout_gate passes on >= 10% aggregate micro-geometry reduction and fails on regression."""
    base = {
        "pair_count": 49,
        "failed_compile": [],
        "pairwise_accuracy": 0.90,
        "mean_gap": 4.0,
        "inversion_rate": 0.10,
        "mean_feature_deltas": {"wire_len_per_net": 100.0},
        "micro_geometry_total_defects": 20,
    }
    head_improved = {**base, "micro_geometry_total_defects": 14}
    verdict_ok = evaluate_heldout_gate(base, head_improved)
    assert verdict_ok["verdict"] == "PASS"
    assert verdict_ok["metrics"]["micro_geometry_reduction_pct"] == 30.0

    head_regressed = {**base, "pairwise_accuracy": 0.95, "micro_geometry_total_defects": 22}
    verdict_fail = evaluate_heldout_gate(base, head_regressed)
    assert verdict_fail["verdict"] == "FAIL"
    assert verdict_fail["regression_alert"] is True


def test_vlm_compiler_loop_runs_cycle_converges_and_supports_dry_run(tmp_path: Path) -> None:
    """Closed-loop orchestrator diagnoses, invokes builder + blind gate, then converges when tickets clear."""
    entries = []
    for cid in ("cal_1", "cal_2", "cal_3"):
        svg_p, sp_p = _write_mini_sp(tmp_path, cid)
        entries.append({"id": cid, "split": "calibration", "svg_path": str(svg_p), "netlist_path": str(sp_p)})
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps({"entries": entries}), encoding="utf-8")

    state = {"fixed": False}

    def _mock_transport(_messages: list[dict[str, Any]]) -> str:
        if state["fixed"]:
            return json.dumps({"clusters": []})
        return json.dumps(
            {
                "clusters": [
                    {
                        "cluster_id": "obstructed-bias-port-corridor",
                        "defect_category": "bias_colinearity",
                        "cal_circuit_ids": ["cal_1", "cal_2", "cal_3"],
                        "invariant_violated": "Obstructed edge ports bend immediately upon exit",
                        "generic_invariant_rule": "Snap obstructed edge ports to the nearest clear horizontal corridor.",
                        "recommended_track": "algorithm",
                        "target_modules": ["src/cktir_flow/layer_b/p6_ports.py"],
                    }
                ]
            }
        )

    def _mock_builder(ticket: dict[str, Any], _cdir: Path) -> bool:
        assert ticket["schema_version"] == "algo-ticket-v1"
        state["fixed"] = True
        return True

    def _mock_gate(_ticket: dict[str, Any], _cdir: Path) -> dict[str, Any]:
        return {"verdict": "PASS", "regression_alert": False}

    # 1. Dry-run stops cleanly after Stage 1-2 diagnosis without touching builder state
    dry_out = tmp_path / "dry_out"
    dry_res = run_vlm_compiler_loop(
        manifest_path,
        dry_out,
        plan_source="none",
        max_cycles=3,
        top_k=3,
        min_support=3,
        render_png=False,
        dry_run=True,
        transport=_mock_transport,
    )
    assert dry_res["stop_reason"] == "dry_run_complete"
    assert len(dry_res["cycles"]) == 1
    assert dry_res["cycles"][0]["status"] == "dry_run_diagnosed"
    assert not state["fixed"]
    assert (dry_out / "loop_summary.json").is_file()
    assert (dry_out / "loop_summary.md").is_file()

    # 2. Full closed loop: Cycle 1 accepts fix & passes blind gate, Cycle 2 converges with 0 tickets
    live_out = tmp_path / "live_out"
    live_res = run_vlm_compiler_loop(
        manifest_path,
        live_out,
        plan_source="none",
        max_cycles=3,
        top_k=3,
        min_support=3,
        render_png=False,
        dry_run=False,
        transport=_mock_transport,
        builder_hook=_mock_builder,
        blind_gate_hook=_mock_gate,
    )
    assert live_res["stop_reason"] == "no_recurring_algorithm_tickets"
    assert [c["status"] for c in live_res["cycles"]] == ["accepted", "converged_no_tickets"]
