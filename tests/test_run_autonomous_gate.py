"""Unit tests for Dual-Tier Held-Out Gatekeeper (Tier-A CMOS PDK + Tier-B CC0 Safety Net)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

import run_autonomous_gate as gate  # noqa: E402


def _base_report() -> dict:
    return {
        "pair_count": 10, "pairwise_accuracy": 0.90, "inversion_rate": 0.10, "mean_gap": 10.0,
        "mean_feature_deltas": {"wire_len_per_net": 300.0}, "micro_geometry_total_defects": 8, "failed_compile": [],
    }


def test_tier_b_safety_net_checks_hard_gates_only() -> None:
    cc0_drop = {
        "pair_count": 49, "pairwise_accuracy": 0.40, "inversion_rate": 0.60, "mean_gap": -25.0,
        "mean_feature_deltas": {"wire_len_per_net": 900.0}, "overlaps": 0, "opens": 0, "shorts": 0, "failed_compile": [],
    }
    tb = gate.evaluate_tier_b_safety_net(cc0_drop)
    assert tb["verdict"] == "PASS" and tb["hard_gates_passed"] is True
    for key in ("overlaps", "opens", "shorts"):
        res = gate.evaluate_tier_b_safety_net({**cc0_drop, key: 1})
        assert res["verdict"] == "FAIL" and key in " ".join(res["reasons"])
    res_c = gate.evaluate_tier_b_safety_net({**cc0_drop, "failed_compile": [{"circuit_id": "secret_cc0_1", "error": "x"}]})
    assert res_c["verdict"] == "FAIL" and "secret_cc0_1" not in json.dumps(res_c)


def test_dual_tier_gate_and_cli_no_id_leakage(tmp_path: Path) -> None:
    base = _base_report()
    head_a = {**base, "mean_feature_deltas": {"wire_len_per_net": 260.0}, "micro_geometry_total_defects": 6}
    tb_pass = {"pair_count": 49, "pairwise_accuracy": 0.35, "overlaps": 0, "opens": 0, "shorts": 0, "failed_compile": []}
    v_pass = gate.evaluate_dual_tier_gate(base, head_a, tier_b_head=tb_pass)
    assert v_pass["verdict"] == "PASS" and "Tier-B CC0 Safety Net" in gate.render_aggregate_verdict_markdown(v_pass)
    assert gate.evaluate_dual_tier_gate(base, head_a, tier_b_head={**tb_pass, "shorts": 1})["verdict"] == "FAIL"

    def _mk(name: str, ids: list[str]) -> Path:
        entries, d = [], tmp_path / name
        d.mkdir()
        for idx, cid in enumerate(ids):
            svg_p, ckt_p = d / f"{cid}.svg", d / f"{cid}.ckt.json"
            svg_p.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 120"><path d="M 10 10 L 90 10" stroke="#000"/></svg>', encoding="utf-8")
            ckt_p.write_text(json.dumps({
                "$schema": "cktir/v0.1", "module": f"M_{idx}", "kind": "module",
                "ports": {"VDD": "inout power v=1.8", "VSS": "inout power v=0", "IN": "in signal", "OUT": "out signal"},
                "devices": {"M1": "nmos (OUT IN VSS VSS) w=2u l=180n", "R1": "res (VDD OUT) 10k"},
            }), encoding="utf-8")
            entries.append({"id": cid, "split": "heldout", "svg_path": str(svg_p), "netlist_path": str(ckt_p)})
        mp = tmp_path / f"{name}.json"
        mp.write_text(json.dumps({"entries": entries}), encoding="utf-8")
        return mp

    tier_a_m, tier_b_m, base_rep, verdict_json = _mk("ta", ["secret_pdk_1", "secret_pdk_2"]), _mk("tb", ["secret_cc0_1"]), tmp_path / "base.json", tmp_path / "verdict.json"
    base_rep.write_text(json.dumps({
        "pair_count": 2, "pairwise_accuracy": 0.0, "inversion_rate": 1.0,
        "mean_gap": -10.0, "mean_feature_deltas": {"wire_len_per_net": 9999.0}, "failed_compile": [],
    }), encoding="utf-8")
    assert gate.main([
        "--tier-a-manifest", str(tier_a_m), "--tier-b-manifest", str(tier_b_m),
        "--base-report", str(base_rep), "--head-out", str(tmp_path / "head_out"), "--verdict-json", str(verdict_json),
    ]) == 0
    jtxt, mtxt = verdict_json.read_text(encoding="utf-8"), verdict_json.with_suffix(".md").read_text(encoding="utf-8")
    for secret in ("secret_pdk_1", "secret_pdk_2", "secret_cc0_1"):
        assert secret not in jtxt and secret not in mtxt
