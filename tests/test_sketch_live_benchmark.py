"""Tests for Milestone M2 Track PR-M2-D (8-circuit benchmark & 3-panel triptych gallery)."""
from __future__ import annotations

import inspect
import json
from pathlib import Path

import pytest
from scripts.eval_sketch_live_benchmark import BENCHMARK_NAMES, main, run_benchmark


def _has_single_ground_svg_audit() -> bool:
    from cktir.schematic import _audit

    return hasattr(_audit, "_vis_label") and "sole_gnd" in inspect.getsource(
        _audit.audit_svg_connectivity
    )


_REQUIRES_SINGLE_GROUND_AUDIT = pytest.mark.skipif(
    not _has_single_ground_svg_audit(),
    reason="Requires cktir PR #157 (<tspan>, theme-neutral & unmarked single-ground SVG audit)",
)

@_REQUIRES_SINGLE_GROUND_AUDIT
def test_fixture_benchmark_passes_all_8_circuits_and_emits_gallery(tmp_path: Path) -> None:
    summary = run_benchmark(mode="fixture", out_dir=tmp_path)
    assert summary["mode"] == "fixture"
    assert summary["total_count"] == 8
    assert summary["passed_count"] == 8
    assert summary["first_pass_rate"] == 1.0
    assert summary["post_repair_pass_rate"] == 1.0
    assert tuple(r["name"] for r in summary["rows"]) == BENCHMARK_NAMES

    ahuja = next(r for r in summary["rows"] if r["name"] == "ahuja_ota_24dev")
    assert ahuja["devices"] == 24
    assert ahuja["violations"] == 0
    assert ahuja["svg_audit_passed"] is True

    for r in summary["rows"]:
        assert r["violations"] == 0, r
        assert r["aesthetic_warnings"] == 0, r
        assert r["svg_audit_passed"] is True, r
        assert r["label_label_overlaps"] == 0, r
        if r["devices"] <= 8:
            assert r["lockfile_rerender_ms"] < 20.0, r
        else:
            assert r["lockfile_rerender_ms"] <= 30.0, r
        assert (tmp_path / f"{r['name']}.geom.json").is_file()

    for r in summary["rows"]:
        # Continuous cross-coupled latch (strongarm_comp) requires 2 orthogonal crossings; all others stay 0.
        expected_max_xing = 2 if r["name"] == "strongarm_comp" else 0
        assert r["crossings"] <= expected_max_xing, r
    assert summary["total_crossings"] <= 2
    assert summary["total_label_label_overlaps"] == 0
    assert summary["total_label_wire_hits"] == 0
    assert (tmp_path / "benchmark_summary.json").is_file()
    assert (tmp_path / "triptych_gallery.html").is_file()
    gallery_html = (tmp_path / "triptych_gallery.html").read_text(encoding="utf-8")
    assert "ahuja_ota_24dev" in gallery_html
    assert "Legacy Auto" in gallery_html and "Sketch (textbook-v1)" in gallery_html


@_REQUIRES_SINGLE_GROUND_AUDIT
def test_benchmark_cli_fixture_exit_zero(tmp_path: Path) -> None:
    rc = main(["--mode", "fixture", "--out-dir", str(tmp_path)])
    assert rc == 0
    data = json.loads((tmp_path / "benchmark_summary.json").read_text(encoding="utf-8"))
    assert data["passed_count"] == 8


@_REQUIRES_SINGLE_GROUND_AUDIT
def test_m7_ahuja_dual_rail_parity_port_circles_and_ohm_escaping() -> None:
    """PR-M7-3: ahuja_ota_24dev uses dual-rail VDD/VSS, <=1 port circle per port, &#937; escaping, and min_gap=2 clearance."""
    from scripts.eval_sketch_live_benchmark import _build_ahuja_ota_24dev

    from cktir_flow.sketch import audit_sketch_aesthetics, audit_sketch_lock, compile_sketch, render_sketch_svg
    from cktir_flow.sketch.labels import count_label_collisions, solve_cohort_labels
    from cktir_flow.sketch.priors import extract_synthesis_priors

    mod, spec = _build_ahuja_ota_24dev()
    priors = extract_synthesis_priors(mod)
    assert priors["layout_hints"]["rail_frame"] == "dual_rail"

    lock, viols = compile_sketch(mod, spec)
    assert viols == ()
    assert audit_sketch_lock(mod, lock, check_port_terminals=True, check_signal_continuity=True) == ()
    assert audit_sketch_aesthetics(mod, lock) == ()
    rail_nets = {r.net for r in lock.rails}
    assert {"VDD", "VSS"} <= rail_nets

    labels = solve_cohort_labels(lock, port_nets=frozenset(mod.ports))
    ll2, lw2 = count_label_collisions(lock, labels, port_nets=frozenset(mod.ports), min_gap=2)
    assert ll2 == 0 and lw2 == 0

    svg = render_sketch_svg(mod, lock).svg
    assert "&#937;" in svg and "Ω" not in svg
    # Explicit port elements cover all 4 external signal ports; stub port-terminal circles are fully deduplicated
    assert svg.count('class="port-terminal"') == 0


def test_m9_all_12_touchstones_zero_aesthetic_warnings() -> None:
    """PR-M9-2: All 12/12 touchstones compile with 0 guard violations and 0 aesthetic warnings."""
    from dataclasses import replace

    from scripts.eval_sketch_touchstones import build_touchstone_cases

    from cktir_flow.sketch import audit_sketch_aesthetics, audit_sketch_lock, compile_sketch, solve_cohort_labels

    for name, mod, spec in build_touchstone_cases():
        lock, cv = compile_sketch(mod, spec)
        assert cv == (), name
        lock = replace(lock, labels=solve_cohort_labels(lock, port_nets=frozenset(mod.ports)))
        assert audit_sketch_lock(mod, lock, check_port_terminals=True, check_signal_continuity=True) == (), name
        assert audit_sketch_aesthetics(mod, lock) == (), name


def test_m17_v2_benchmark_parser_and_schema_contract(tmp_path: Path) -> None:
    """M17 G4: verify v2 CLI flags, live_benchmark_summary.json, and agentic live-mode wiring."""
    import dataclasses

    from scripts.eval_sketch_live_benchmark import (
        ANALOG12PLUS_SPECS,
        SUMMARY_SCHEMA_V2,
        build_analog12plus_cases,
        build_parser,
    )

    parser = build_parser()
    args = parser.parse_args(
        [
            "--mode",
            "live",
            "--suite",
            "analog12plus",
            "--auto-fold",
            "--max-vlm-rounds",
            "2",
            "--strict-continuity",
            "--out-dir",
            str(tmp_path),
        ]
    )
    assert args.suite == "analog12plus"
    assert args.auto_fold is True
    assert args.max_vlm_rounds == 2
    assert args.strict_continuity is True
    assert len(ANALOG12PLUS_SPECS) == 9

    # Offline analog12plus always includes builtin ahuja_ota_24dev (24 devices)
    builtin_cases = build_analog12plus_cases()
    assert len(builtin_cases) == 1
    name, _mod, spec, rec_fold = builtin_cases[0]
    assert name == "ahuja_ota_24dev" and rec_fold is False

    # Exercise --mode live wired through M16 run_agentic_sketch_synthesis with deterministic mock transport
    spec_json = json.dumps(dataclasses.asdict(spec))

    def _mock_llm(_msgs: list[dict[str, object]]) -> str:
        return spec_json

    def _mock_vlm(_msgs: list[dict[str, object]]) -> str:
        return json.dumps({"done": True, "rationale": "Clean textbook layout"})

    summary = run_benchmark(
        mode="live",
        suite="analog12plus",
        out_dir=tmp_path,
        llm_transport=_mock_llm,
        vlm_transport=_mock_vlm,
        max_repairs=1,
        auto_fold=False,
        max_vlm_rounds=1,
        strict_continuity=True,
        provider="mock",
        model="mock-v1",
    )
    assert summary["schema"] == SUMMARY_SCHEMA_V2
    assert summary["suite"] == "analog12plus"
    assert summary["strict_continuity"] is True
    assert summary["total_count"] == 1
    assert summary["tier1_routed_ratio"] == 1.0
    assert (tmp_path / "live_benchmark_summary.json").is_file()
    assert set(summary["visual_signoff_pairs"].keys()) == {
        "largest_improvement",
        "worst_regression_or_smallest_gain",
        "seeded_random_non_blind",
    }
    row = summary["rows"][0]
    assert row["name"] == "ahuja_ota_24dev"
    assert row["violations"] == 0
    assert row["aesthetic_warnings"] == 0
    assert row["tier1_routed_ratio"] == 1.0
    assert row["vlm_rounds"] in (0, 1)
    assert row["vlm_errors"] == []


def test_agent_loop_dict_to_violation_handles_flat_and_nested_coords() -> None:
    """Regression: _dict_to_violation accepts both flat (x, y) tuples and nested [(x, y)] coords."""
    from cktir_flow.sketch.agent_loop import _dict_to_violation

    v_flat = _dict_to_violation({"code": "SHORT", "message": "hit", "refs": ["M1"], "coords": (100, 200)})
    assert v_flat.coords == (100, 200)
    v_nested = _dict_to_violation({"code": "SHORT", "message": "hit", "coords": [[10, 20], [30, 40]]})
    assert v_nested.coords == (10, 20, 30, 40)
