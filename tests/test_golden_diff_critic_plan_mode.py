"""Unit tests for plan-aware dual-modality Golden-Diff Critic and anti-patch rule validation (v0.29 PR-2)."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from golden_diff_critic import (  # noqa: E402
    run_golden_diff_critic,
    validate_generic_invariant_rule,
)


def _write_mini_circuit(base_dir: Path, cid: str) -> tuple[Path, Path]:
    ckt_path = base_dir / f"{cid}.sp"
    ckt_path.write_text(
        f".subckt {cid} VDD VSS vin vout\n"
        "M1 vout vin VSS VSS nfet W=1u L=0.15u\n"
        "R1 VDD vout 10k\n"
        f".ends {cid}\n",
        encoding="utf-8",
    )
    svg_path = base_dir / f"{cid}.svg"
    svg_path.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300">'
        '<line x1="100" y1="80" x2="100" y2="200" stroke="#000"/>'
        "</svg>\n",
        encoding="utf-8",
    )
    return svg_path, ckt_path


def test_validate_generic_invariant_rule_blocks_concrete_refs_and_pixels() -> None:
    """Anti-patch validator rejects concrete device refs and pixel coordinates while allowing general rules."""
    ok, reason = validate_generic_invariant_rule(
        "Snap obstructed edge ports to the nearest obstacle-clear horizontal corridor inside the rail envelope."
    )
    assert ok and reason == ""

    ok_ref, reason_ref = validate_generic_invariant_rule("Shift XM1 right to align with XM3 drain.")
    assert not ok_ref and "XM1" in reason_ref

    ok_res, reason_res = validate_generic_invariant_rule("Move R1 under net4.")
    assert not ok_res and "R1" in reason_res

    ok_px, reason_px = validate_generic_invariant_rule("Offset port by 16px or place at (82, 192).")
    assert not ok_px and ("px" in reason_px or "raw_pixel_coord" in reason_px)


def test_plan_aware_critic_embeds_micro_geometry_and_demotes_patch_clusters(tmp_path: Path) -> None:
    """Critic loads per-circuit plans from plan_dir, attaches micro_geometry, and demotes patch-like clusters."""
    entries = []
    plan_dir = tmp_path / "plans"
    plan_dir.mkdir()
    for cid in ("cal_a", "cal_b"):
        svg_p, ckt_p = _write_mini_circuit(tmp_path, cid)
        entries.append({"id": cid, "split": "calibration", "svg_path": str(svg_p), "netlist_path": str(ckt_p)})
        (plan_dir / f"{cid}.plan.json").write_text(
            json.dumps(
                {
                    "schema": "semantic-layout-plan-v2",
                    "port_sides": {"left": ["vin"], "right": ["vout"]},
                    "placements": [
                        {"ref": "R1", "col": 0.0, "tier": 0.0},
                        {"ref": "M1", "col": 0.0, "tier": 1.0},
                    ],
                }
            ),
            encoding="utf-8",
        )

    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps({"entries": entries}), encoding="utf-8")

    seen_payload_text: list[str] = []

    def _mock_transport(messages: list[dict[str, Any]]) -> str:
        for part in messages[1]["content"]:
            if part.get("type") == "text":
                seen_payload_text.append(part["text"])
        return json.dumps(
            {
                "clusters": [
                    {
                        "cluster_id": "clean-generic-rule",
                        "defect_category": "micro_geometry_stack",
                        "cal_circuit_ids": ["cal_a", "cal_b"],
                        "invariant_violated": "Stacked channel pins offset horizontally",
                        "generic_invariant_rule": "Align vertically stacked channel and series passive pins onto the anchor channel x-axis.",
                        "recommended_track": "algorithm",
                        "target_modules": ["src/cktir_flow/layer_b/p4_orient.py"],
                    },
                    {
                        "cluster_id": "bad-patch-rule",
                        "defect_category": "micro_geometry_stack",
                        "cal_circuit_ids": ["cal_a", "cal_b"],
                        "invariant_violated": "XM1 offset from R1",
                        "generic_invariant_rule": "Shift XM1 by 16px to match R1.",
                        "recommended_track": "algorithm",
                        "target_modules": ["src/cktir_flow/layer_b/p4_orient.py"],
                    },
                ]
            }
        )

    out_dir = tmp_path / "out"
    res = run_golden_diff_critic(
        manifest_path,
        out_dir,
        top_k=2,
        min_support=2,
        render_png=False,
        transport=_mock_transport,
        plan_source="dir",
        plan_dir=plan_dir,
        include_micro_geometry=True,
    )
    assert res["plan_source"] == "dir"
    assert "micro_geometry_summary" in res
    assert res["micro_geometry_summary"]["total_defects"] == 0
    assert any('"micro_geometry"' in t for t in seen_payload_text)

    # Clean generic rule stays in algorithm track; patch-like rule referencing XM1 is demoted
    assert [c["cluster_id"] for c in res["clusters"]] == ["clean-generic-rule"]
    demoted = [c for c in res["single_circuit_findings"] if c["cluster_id"] == "bad-patch-rule"]
    assert len(demoted) == 1
    assert demoted[0]["recommended_track"] == "sidecar_plan"
    assert "anti_patch_rejected_reason" in demoted[0]


def test_critic_circuit_ids_pins_calibration_and_blocks_heldout(tmp_path: Path) -> None:
    """--circuit-ids pins specified calibration circuits first and enforces the held-out blind air-gap."""
    import pytest

    from run_vlm_compiler_loop import run_vlm_compiler_loop

    entries = []
    for cid, split in (("cal_a", "calibration"), ("cal_b", "calibration"), ("hold_x", "heldout")):
        svg_p, ckt_p = _write_mini_circuit(tmp_path, cid)
        entries.append({"id": cid, "split": split, "svg_path": str(svg_p), "netlist_path": str(ckt_p)})

    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps({"entries": entries}), encoding="utf-8")

    def _empty_transport(_messages: list[dict[str, Any]]) -> str:
        return json.dumps({"clusters": []})

    # Pinning cal_b with top_k=1 puts cal_b first in inspected_circuit_ids
    res = run_golden_diff_critic(
        manifest_path,
        tmp_path / "out_pin",
        top_k=1,
        min_support=2,
        render_png=False,
        transport=_empty_transport,
        circuit_ids=["cal_b"],
    )
    assert res["pinned_circuit_ids"] == ["cal_b"]
    assert res["inspected_circuit_ids"] == ["cal_b"]

    # Held-out circuit ID must be strictly rejected
    with pytest.raises(ValueError, match="blind held-out air-gap"):
        run_golden_diff_critic(
            manifest_path,
            tmp_path / "out_heldout",
            top_k=1,
            min_support=2,
            render_png=False,
            transport=_empty_transport,
            circuit_ids=["hold_x"],
        )

    # Unknown circuit ID must be rejected
    with pytest.raises(ValueError, match="not found in manifest"):
        run_golden_diff_critic(
            manifest_path,
            tmp_path / "out_missing",
            top_k=1,
            min_support=2,
            render_png=False,
            transport=_empty_transport,
            circuit_ids=["does_not_exist"],
        )

    # Loop orchestrator forwards pinned circuit_ids into summary
    loop_res = run_vlm_compiler_loop(
        manifest_path,
        tmp_path / "out_loop",
        plan_source="none",
        max_cycles=1,
        top_k=1,
        min_support=3,
        render_png=False,
        dry_run=True,
        transport=_empty_transport,
        circuit_ids=["cal_b"],
    )
    assert loop_res["pinned_circuit_ids"] == ["cal_b"]
