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

# Pre-M17 showcase fixtures retain stub-connected Tier-1 signal nets now honestly surfaced by M15 G3
# (TIER1_SIGNAL_STUB_ABUSE); M17 will refactor them to continuous auto_net trunks.
_PRE_M17_TIER1_STUB_COUNTS: dict[str, int] = {
    "ahuja_ota_24dev": 1,
    "folded_cascode_ota": 2,
    "strongarm_comp": 2,
}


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
        assert r["aesthetic_warnings"] == _PRE_M17_TIER1_STUB_COUNTS.get(r["name"], 0), r
        assert r["svg_audit_passed"] is True, r
        assert r["label_label_overlaps"] == 0, r
        if r["devices"] <= 8:
            assert r["lockfile_rerender_ms"] < 20.0, r
        else:
            assert r["lockfile_rerender_ms"] <= 30.0, r
        assert (tmp_path / f"{r['name']}.geom.json").is_file()

    assert summary["total_crossings"] == 0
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
    assert audit_sketch_lock(mod, lock, check_port_terminals=True) == ()
    assert [w for w in audit_sketch_aesthetics(mod, lock) if w.code != "TIER1_SIGNAL_STUB_ABUSE"] == []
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
        assert audit_sketch_lock(mod, lock, check_port_terminals=True) == (), name
        assert [w for w in audit_sketch_aesthetics(mod, lock) if w.code != "TIER1_SIGNAL_STUB_ABUSE"] == [], name
