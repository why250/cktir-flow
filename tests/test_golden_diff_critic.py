"""Unit tests for PR1–PR3 of the Autonomous Golden-Driven Improvement Loop."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from cktir.model import Device, Module, Port

from cktir_flow import FlowSchematicCompiler
from cktir_flow.layer_a import GridPoint
from cktir_flow.layer_a.primitives import render_device_symbol
from cktir_flow.layer_c import (
    CongestionHotspot,
    extract_congestion_hotspots,
)
from cktir_flow.layer_c.congestion_feedback import detect_congested_columns

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def _make_simple_ckt_json(name: str, r_val: str = "10k") -> dict:
    return {
        "$schema": "cktir/v0.1",
        "module": name,
        "kind": "module",
        "ports": {
            "VDD": "inout power v=1.8",
            "VSS": "inout power v=0",
            "IN": "in signal",
            "OUT": "out signal",
        },
        "devices": {
            "M1": "nmos (OUT IN VSS VSS) w=2u l=180n",
            "R1": f"res (VDD OUT) {r_val}",
        },
    }


def _make_golden_svg() -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 240">'
        '<rect x="40" y="40" width="40" height="40" fill="none" stroke="#000"/>'
        '<rect x="160" y="120" width="40" height="40" fill="none" stroke="#000"/>'
        '<path d="M 80 60 L 160 60 L 160 120" fill="none" stroke="#0f766e"/>'
        '<text x="45" y="35">R1</text><text x="165" y="115">M1</text>'
        "</svg>"
    )


def _write_synthetic_manifest(tmp_path: Path, cal_ids: list[str], heldout_ids: list[str]) -> Path:
    entries = []
    for split, ids in (("calibration", cal_ids), ("heldout", heldout_ids)):
        split_dir = tmp_path / split
        split_dir.mkdir(parents=True, exist_ok=True)
        for idx, cid in enumerate(ids):
            svg_p = split_dir / f"{cid}.svg"
            ckt_p = split_dir / f"{cid}.ckt.json"
            svg_p.write_text(_make_golden_svg(), encoding="utf-8")
            ckt_p.write_text(json.dumps(_make_simple_ckt_json(f"MOD_{idx}", f"{10 + idx}k")), encoding="utf-8")
            entries.append(
                {
                    "id": cid,
                    "split": split,
                    "svg_path": str(svg_p.relative_to(tmp_path)),
                    "netlist_path": str(ckt_p.relative_to(tmp_path)),
                }
            )
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps({"entries": entries}, indent=2), encoding="utf-8")
    return manifest_path


# --- PR1: Real Router Congestion Heatmap & Telemetry ---


def test_extract_congestion_hotspots_from_history_and_gridpoints() -> None:
    history = {GridPoint(4, 2): 9.0, GridPoint(1, 3): 3.0}
    occupancy = {GridPoint(4, 2): 4, GridPoint(1, 3): 2}
    hs = extract_congestion_hotspots(history, occupancy, grid_unit=20, top_k=5)
    assert len(hs) == 2
    assert hs[0].grid_x == 4 and hs[0].grid_y == 2
    assert hs[0].x == 80.0 and hs[0].y == 40.0
    assert hs[0].cost == 9.0 and hs[0].occupancy == 4
    assert hs[0].as_dict()["x"] == 80.0

    # Fallback to occupancy >= 2 when history is empty
    hs_occ = extract_congestion_hotspots({}, {(5, 1): 3, (2, 1): 1}, grid_unit=20)
    assert len(hs_occ) == 1
    assert hs_occ[0].grid_x == 5 and hs_occ[0].cost == 2.0


def test_detect_congested_columns_prefers_real_router_hotspots() -> None:
    devs = {
        f"R{i}": Device(ref=f"R{i}", kind="res", variant="ideal", pins={"P": f"n{i}", "N": f"n{i + 1}"})
        for i in range(6)
    }
    mod = Module(name="CONG_TEST", ports={"n0": Port("n0", "in")}, devices=devs)
    placed = {
        f"R{i}": render_device_symbol(devs[f"R{i}"], float(80 * (i // 2)), float(80 * (i % 2)))
        for i in range(6)
    }
    bad_page = SimpleNamespace(
        svg="<svg/>",
        metrics=SimpleNamespace(wire_device_crossings=2, label_collisions=0, hard_gates_passed=False),
    )
    # Place real hotspot squarely on column 2 (x=160)
    hotspots = (
        CongestionHotspot(x=160.0, y=40.0, grid_x=8, grid_y=2, cost=12.0, occupancy=4),
        CongestionHotspot(x=80.0, y=40.0, grid_x=4, grid_y=2, cost=3.0, occupancy=2),
    )
    cols = detect_congested_columns(mod, placed, bad_page, congestion_hotspots=hotspots)
    assert cols[0] == 2
    assert 1 in cols


def test_compile_with_snapshot_records_congestion_hotspots_tuple() -> None:
    mod = Module(
        name="SNAP_TEST",
        ports={"IN": Port("IN", "in"), "OUT": Port("OUT", "out")},
        devices={
            "M1": Device(ref="M1", kind="nmos", variant="4t", pins={"D": "OUT", "G": "IN", "S": "VSS", "B": "VSS"}),
            "R1": Device(ref="R1", kind="res", variant="ideal", pins={"P": "VDD", "N": "OUT"}),
        },
    )
    snap, _ = FlowSchematicCompiler().compile_with_snapshot(mod, solver="flow")
    assert isinstance(snap.congestion_hotspots, tuple)


# --- PR2: Dual-Modality Critic & Two-Track Triage Router ---


def test_golden_diff_critic_rejects_heldout_split(tmp_path: Path) -> None:
    import golden_diff_critic as critic

    manifest = _write_synthetic_manifest(tmp_path, ["cal_a", "cal_b", "cal_c"], ["held_secret_1"])
    with pytest.raises(ValueError, match="calibration"):
        critic.run_golden_diff_critic(
            manifest,
            tmp_path / "out",
            split="heldout",
            render_png=False,
            transport=lambda _m: '{"clusters": []}',
        )

    with pytest.raises(SystemExit) as excinfo:
        critic.main(["--manifest", str(manifest), "--split", "heldout", "--out", str(tmp_path / "cli_out")])
    assert excinfo.value.code != 0


def test_golden_diff_critic_airgap_grounding_and_triage(tmp_path: Path) -> None:
    import golden_diff_critic as critic
    import triage_golden_clusters as triage

    cal_ids = ["cal_01", "cal_02", "cal_03", "cal_04"]
    held_ids = ["held_secret_99"]
    manifest = _write_synthetic_manifest(tmp_path, cal_ids, held_ids)

    seen_prompts: list[str] = []

    def mock_transport(messages: list[dict]) -> str:
        # Verify coordinate-free rule is present and heldout ID never leaks
        serialized = json.dumps(messages)
        seen_prompts.append(serialized)
        assert "held_secret_99" not in serialized
        assert "NEVER compare raw (x, y)" in messages[0]["content"]
        return json.dumps(
            {
                "clusters": [
                    {
                        "cluster_id": "intercol-bus-serpentine",
                        "defect_category": "routing_channel_congestion",
                        "cal_circuit_ids": ["cal_01", "cal_02", "cal_03", "hallucinated_id"],
                        "invariant_violated": "Parallel inter-column nets tangle instead of ordered channel tracks",
                        "recommended_track": "algorithm",
                        "target_modules": ["src/cktir_flow/layer_c/router.py"],
                    },
                    {
                        "cluster_id": "single-circuit-macro-pref",
                        "defect_category": "placement_compactness",
                        "cal_circuit_ids": ["cal_04"],
                        "invariant_violated": "Single circuit benefits from custom sidecar stage order",
                        "recommended_track": "algorithm",  # Must be demoted because support < 3
                        "target_modules": ["src/cktir_flow/layer_b/p4_placement.py"],
                    },
                ]
            }
        )

    critic_out = tmp_path / "critic_out"
    payload = critic.run_golden_diff_critic(
        manifest,
        critic_out,
        split="calibration",
        top_k=4,
        min_support=3,
        render_png=False,
        transport=mock_transport,
        baseline_commit="abc1234",
    )

    assert len(seen_prompts) == 1
    assert payload["schema_version"] == "golden-diff-cluster-v1"
    assert payload["split"] == "calibration"
    assert payload["sample_size"] == 4
    assert len(payload["clusters"]) == 1
    c0 = payload["clusters"][0]
    assert c0["cluster_id"] == "intercol-bus-serpentine"
    assert c0["support_count"] == 3  # hallucinated_id stripped
    assert c0["cal_circuit_ids"] == ["cal_01", "cal_02", "cal_03"]
    assert "mean_wire_len_delta_px" in c0["quantitative_evidence"]

    # Below-threshold cluster demoted to single_circuit_findings
    assert len(payload["single_circuit_findings"]) == 1
    assert payload["single_circuit_findings"][0]["recommended_track"] == "sidecar_plan"

    # Stage 2: Two-track triage
    triage_out = tmp_path / "triage_out"
    triage_res = triage.triage_golden_clusters(critic_out / "clusters.json", triage_out, min_support=3)
    assert triage_res["summary"]["track_b_algo_tickets"] == 1
    assert triage_res["summary"]["track_a_sidecar_items"] == 1
    ticket_file = triage_out / "tickets" / "ALGO-2026-001.json"
    assert ticket_file.is_file()
    ticket = json.loads(ticket_file.read_text(encoding="utf-8"))
    assert ticket["schema_version"] == "algo-ticket-v1"
    assert ticket["audit_first_rule"]["module"] == "src/cktir_flow/layer_d/semantic_audit.py"
    assert "src/cktir_flow/layer_c/" in ticket["solver_scope"]["allowed_dirs"]
    assert ticket["acceptance_criteria"]["heldout_regression_alert"] is False

    queue = json.loads((triage_out / "sidecar_plan_queue.json").read_text(encoding="utf-8"))
    assert queue["items"][0]["circuit_id"] == "cal_04"
    assert "generate_semantic_plan.py" in queue["items"][0]["command_template"]

    # Triage rejects min_support < 3
    with pytest.raises(ValueError, match="min_support >= 3"):
        triage.triage_golden_clusters(critic_out / "clusters.json", triage_out, min_support=2)


# --- PR3: Blind Held-Out Gatekeeper ---


def test_evaluate_heldout_gate_verdicts() -> None:
    import run_autonomous_gate as gate

    base = {
        "pair_count": 49,
        "pairwise_accuracy": 0.918,
        "inversion_rate": 0.184,
        "mean_gap": 12.0,
        "mean_feature_deltas": {"wire_len_per_net": 400.0},
        "failed_compile": [],
    }

    # PASS via >= 5% wire length reduction with non-regressing accuracy
    head_wire_win = {
        **base,
        "mean_feature_deltas": {"wire_len_per_net": 320.0},
        "inversion_rate": 0.143,
    }
    res_pass = gate.evaluate_heldout_gate(base, head_wire_win, min_wire_improvement_pct=5.0)
    assert res_pass["schema_version"] == "heldout-gate-result-v1"
    assert res_pass["verdict"] == "PASS"
    assert res_pass["metrics"]["wire_len_improvement_pct"] == 20.0

    # FAIL on accuracy regression > 3%
    head_reg = {**head_wire_win, "pairwise_accuracy": 0.85}
    res_reg = gate.evaluate_heldout_gate(base, head_reg)
    assert res_reg["verdict"] == "FAIL"
    assert res_reg["regression_alert"] is True

    # FAIL on flat / no qualifying improvement
    res_flat = gate.evaluate_heldout_gate(base, dict(base), min_wire_improvement_pct=5.0)
    assert res_flat["verdict"] == "FAIL"
    assert res_flat["regression_alert"] is False

    # FAIL when hard gates fail
    res_hard = gate.evaluate_heldout_gate(base, head_wire_win, hard_gates_passed=False)
    assert res_hard["verdict"] == "FAIL"
    assert res_hard["hard_gates_passed"] is False


def test_run_autonomous_gate_aggregate_only_no_id_leakage(tmp_path: Path) -> None:
    import run_autonomous_gate as gate

    secret_ids = ["held_secret_alpha", "held_secret_beta"]
    manifest = _write_synthetic_manifest(tmp_path, ["cal_only_1"], secret_ids)
    base_report = tmp_path / "base_heldout.json"
    base_report.write_text(
        json.dumps(
            {
                "pair_count": 2,
                "pairwise_accuracy": 0.0,
                "inversion_rate": 1.0,
                "mean_gap": -10.0,
                "mean_feature_deltas": {"wire_len_per_net": 9999.0},
                "failed_compile": [],
            }
        ),
        encoding="utf-8",
    )
    verdict_json = tmp_path / "verdict" / "gate.json"
    verdict = gate.run_autonomous_gate(
        manifest,
        base_report,
        tmp_path / "head_heldout",
        verdict_json,
        min_wire_improvement_pct=5.0,
        base_commit="base111",
        head_commit="head222",
    )
    assert verdict["heldout_count"] == 2
    assert verdict["verdict"] == "PASS"
    json_text = verdict_json.read_text(encoding="utf-8")
    md_text = verdict_json.with_suffix(".md").read_text(encoding="utf-8")
    for sid in secret_ids:
        assert sid not in json_text
        assert sid not in md_text


# --- Track F2: Deterministic vs. VLM Four-Axiom Critic Split ---


def test_four_axiom_taxonomy_and_prompt_split() -> None:
    import golden_diff_critic as critic

    expected = {"A1_RAIL_ORDER", "A2_COLUMN_BREAK", "A3_SIGNAL_FLOW", "A4_SYMMETRY_LOSS", "R1_WIRE_CLUTTER"}
    assert set(critic.STRUCTURAL_DEFECT_CODES) == expected
    for code in expected:
        assert critic.validate_defect_category(code) == (True, "")
        assert code in critic.CRITIC_SYSTEM_PROMPT
    assert "routing_aesthetics.py" in critic.CRITIC_SYSTEM_PROMPT
    assert "tier1_distant_stubs" in critic.CRITIC_SYSTEM_PROMPT
    ok, reason = critic.validate_defect_category("micro_exit_bend")
    assert not ok and "invalid_defect_category" in reason


def test_two_circuit_rule_and_taxonomy_rejection(tmp_path: Path) -> None:
    import golden_diff_critic as critic

    manifest = _write_synthetic_manifest(tmp_path, ["cal_1", "cal_2", "cal_3"], ["held_1"])

    def mock_transport(_messages: list[dict]) -> str:
        return json.dumps(
            {
                "clusters": [
                    {
                        "cluster_id": "valid-2-circuit",
                        "defect_category": "A4_SYMMETRY_LOSS",
                        "cal_circuit_ids": ["cal_1", "cal_2"],
                        "invariant_violated": "Differential pair mirror symmetry lost",
                        "generic_invariant_rule": "Mirror differential pair gates symmetrically across vertical axis.",
                        "recommended_track": "algorithm",
                        "target_modules": ["src/cktir_flow/layer_b/p4_placement.py"],
                    },
                    {
                        "cluster_id": "single-circuit-demoted",
                        "defect_category": "A1_RAIL_ORDER",
                        "cal_circuit_ids": ["cal_3"],
                        "invariant_violated": "Single rail inversion",
                        "generic_invariant_rule": "Keep VDD above VSS.",
                        "recommended_track": "algorithm",
                        "target_modules": ["src/cktir_flow/layer_b/p4_placement.py"],
                    },
                    {
                        "cluster_id": "bad-taxonomy-demoted",
                        "defect_category": "UNKNOWN_MICRO_DEFECT",
                        "cal_circuit_ids": ["cal_1", "cal_2"],
                        "invariant_violated": "Micro jog",
                        "generic_invariant_rule": "Avoid short jogs.",
                        "recommended_track": "algorithm",
                        "target_modules": ["src/cktir_flow/layer_c/router.py"],
                    },
                ]
            }
        )

    # Default min_support is now 2 (2-Circuit Rule)
    payload = critic.run_golden_diff_critic(
        manifest, tmp_path / "out", render_png=False, transport=mock_transport
    )
    assert payload["min_support"] == 2
    assert [c["cluster_id"] for c in payload["clusters"]] == ["valid-2-circuit"]
    assert payload["clusters"][0]["defect_category"] == "A4_SYMMETRY_LOSS"
    demoted = {c["cluster_id"]: c for c in payload["single_circuit_findings"]}
    assert demoted["single-circuit-demoted"]["recommended_track"] == "sidecar_plan"
    assert demoted["bad-taxonomy-demoted"]["recommended_track"] == "sidecar_plan"
    assert "taxonomy_rejected_reason" in demoted["bad-taxonomy-demoted"]
