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
