"""Tests for Milestone M18 Wave 1E — clean-room Razavi parity suite & M17-vs-M18 delta harness."""
from __future__ import annotations

import json
from pathlib import Path

from scripts._common.razavi_parity_cases import RAZAVI_PARITY_NAMES, build_razavi_parity_cases
from scripts.eval_sketch_live_benchmark import build_parser, compute_m17_m18_delta, run_benchmark


def test_razavi_parity_suite_has_8_clean_room_circuits() -> None:
    cases = build_razavi_parity_cases()
    assert len(cases) == 8
    assert tuple(name for name, _mod, _spec, _fold in cases) == RAZAVI_PARITY_NAMES
    for name, mod, spec, rec_fold in cases:
        assert mod.name == name
        assert len(mod.devices) >= 4
        assert spec.module_name == name
        assert rec_fold is False


def test_m18_cli_flags_and_delta_report(tmp_path: Path) -> None:
    parser = build_parser()
    args = parser.parse_args(
        [
            "--mode", "fixture",
            "--suite", "razavi_parity",
            "--no-seed-skeleton",
            "--out-dir", str(tmp_path),
        ]
    )
    assert args.suite == "razavi_parity"
    assert args.no_seed_skeleton is True

    # Fixture run on razavi_parity + delta calculation against synthetic M17 baseline
    baseline = {
        "first_pass_rate": 0.1111,
        "post_repair_pass_rate": 0.8889,
        "tier1_routed_ratio": 1.0,
        "median_area_utilization": 0.1021,
        "max_aspect_ratio": 5.321,
        "total_crossings": 131,
        "max_lockfile_rerender_ms": 22.7,
        "rows": [{"name": "razavi_02_5t_ota", "area_utilization": 0.10, "aspect_ratio": 3.5, "crossings": 8}],
    }
    base_path = tmp_path / "m17_base.json"
    base_path.write_text(json.dumps(baseline), encoding="utf-8")

    summary = run_benchmark(
        mode="fixture",
        suite="razavi_parity",
        out_dir=tmp_path,
        use_seed_skeleton=False,
        baseline_summary=base_path,
    )
    assert summary["suite"] == "razavi_parity"
    assert summary["total_count"] == 8
    assert summary["use_seed_skeleton"] is False
    assert "m17_vs_m18_delta" in summary
    assert "razavi_02_5t_ota" in summary["m17_vs_m18_delta"]["per_circuit"]
    for row in summary["rows"]:
        assert "vlm_skipped_reason" in row
        assert row["vlm_skipped_reason"] == "disabled"

    delta = compute_m17_m18_delta(baseline, summary)
    assert "first_pass_rate" in delta["aggregate"]
    assert "total_crossings" in delta["aggregate"]
