"""PR-1 to PR-4 unit & acceptance tests for v0.16.x Golden-Corpus Calibration & Rendering."""
from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest
from cktir import load_design
from cktir.model import Device, Module, Port

from cktir_flow import FlowConfig, FlowSchematicCompiler
from cktir_flow.layer_d import (
    DEFAULT_CALIBRATION_WEIGHTS,
    LayoutFeatureVector,
    audit_wire_wire_crossings,
    evaluate_calibration_pairs,
    extract_corpus_priors,
    extract_layout_features,
    fit_bradley_terry_weights,
    score_feature_vector,
    write_calibration_reports,
)


def _load_script(rel_path: str):
    path = Path(__file__).resolve().parent.parent / rel_path
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _make_svg(
    *,
    boxes: list[tuple[float, float, float, float]],
    wire_paths: list[tuple[str, str]],
    texts: list[tuple[float, float, str]] | None = None,
    stubs: int = 0,
    viewbox: str = "0 0 600 400",
) -> str:
    lines = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{viewbox}">']
    for i, (x1, y1, x2, y2) in enumerate(boxes):
        lines.append(
            f'  <g class="symbol" data-ref="M{i + 1}"><rect x="{x1}" y="{y1}" width="{x2 - x1}" height="{y2 - y1}"/></g>'
        )
    lines.append('  <g class="wires">')
    for net, d in wire_paths:
        lines.append(f'    <path d="{d}" data-net="{net}" fill="none" stroke="#0369a1"/>')
    for s in range(stubs):
        lines.append(f'    <rect class="stub-pill" x="{10 + s * 40}" y="10" width="28" height="14" fill="#ecfeff"/>')
    lines.append("  </g>")
    for tx, ty, txt in (texts or []):
        lines.append(f'  <text x="{tx}" y="{ty}" font-size="10">{txt}</text>')
    lines.append("</svg>")
    return "\n".join(lines)


def test_pr1_rights_filtered_ingest_skips_legacy_and_splits_deterministically(tmp_path: Path) -> None:
    ingest = _load_script("scripts/golden_corpus_ingest.py")
    corpus = tmp_path / "corpus"

    # 1. Legacy entries without rights receipt (MUST be skipped 100%)
    for idx in range(3):
        d = corpus / f"legacy_{idx}"
        d.mkdir(parents=True)
        (d / f"legacy_{idx}.sp").write_text(".subckt leg in out\nR1 in out 1k\n.ends\n", encoding="utf-8")
        (d / f"legacy_{idx}.svg").write_text(_make_svg(boxes=[(10, 10, 50, 50)], wire_paths=[]), encoding="utf-8")
        (d / f"legacy_{idx}.json").write_text(json.dumps({"id": f"legacy_{idx}"}), encoding="utf-8")

    # 2. CC0-1.0 verified entries (MUST be accepted and deterministically split 70/30)
    for idx in range(10):
        d = corpus / f"cc0_ckt_{idx:02d}"
        d.mkdir(parents=True)
        (d / f"cc0_ckt_{idx:02d}.sp").write_text(f".subckt c{idx} in out\nR1 in out 1k\n.ends\n", encoding="utf-8")
        (d / f"cc0_ckt_{idx:02d}.svg").write_text(_make_svg(boxes=[(10, 10, 60, 60)], wire_paths=[]), encoding="utf-8")
        (d / f"cc0_ckt_{idx:02d}.json").write_text(
            json.dumps({"id": f"cc0_ckt_{idx:02d}", "rights": {"license": "CC0-1.0"}}),
            encoding="utf-8",
        )

    # 3. CC BY-SA 4.0 entry (MUST be skipped under CC0-1.0 allowlist)
    sa_dir = corpus / "cc_by_sa_entry"
    sa_dir.mkdir(parents=True)
    (sa_dir / "cc_by_sa_entry.sp").write_text(".subckt sa in out\nR1 in out 1k\n.ends\n", encoding="utf-8")
    (sa_dir / "cc_by_sa_entry.svg").write_text(_make_svg(boxes=[(10, 10, 60, 60)], wire_paths=[]), encoding="utf-8")
    (sa_dir / "cc_by_sa_entry.json").write_text(
        json.dumps({"id": "cc_by_sa_entry", "rights": {"license": "CC-BY-SA-4.0"}}),
        encoding="utf-8",
    )

    m_a = ingest.ingest_golden_corpus(corpus, tmp_path / "out_a" / "manifest.json")
    m_b = ingest.ingest_golden_corpus(corpus, tmp_path / "out_b" / "manifest.json")

    assert m_a["summary"]["accepted"] == 10
    assert m_a["summary"]["skipped_reasons"]["missing_rights_receipt"] == 3
    assert m_a["summary"]["skipped_reasons"]["disallowed_license:CC-BY-SA-4.0"] == 1
    assert m_a["summary"]["calibration"] + m_a["summary"]["heldout"] == 10
    assert m_a["summary"]["calibration"] >= 5 and m_a["summary"]["heldout"] >= 1
    assert [e["split"] for e in m_a["entries"]] == [e["split"] for e in m_b["entries"]]


def test_pr1_extract_layout_features_style_agnostic_symmetry() -> None:
    clean_svg = _make_svg(
        boxes=[(40, 40, 120, 120), (160, 40, 240, 120), (40, 160, 120, 240), (160, 160, 240, 240)],
        wire_paths=[("N1", "M 120 80 L 160 80"), ("N2", "M 120 200 L 160 200")],
        texts=[(50, 30, "M1"), (170, 30, "M2")],
    )
    cluttered_svg = _make_svg(
        boxes=[(40, 40, 100, 100), (500, 300, 560, 360)],
        wire_paths=[
            ("N1", "M 100 70 L 300 70 L 300 330 L 500 330"),
            ("N2", "M 80 200 L 420 200"),
            ("N3", "M 200 20 L 200 350"),
        ],
        texts=[(50, 30, "OVERLAP"), (52, 30, "OVERLAP")],
    )
    f_clean = extract_layout_features(clean_svg)
    f_clut = extract_layout_features(cluttered_svg)

    assert f_clean.area_utilization > f_clut.area_utilization
    assert f_clean.wire_crossings_per_net < f_clut.wire_crossings_per_net
    assert f_clean.text_overlaps == 0 and f_clut.text_overlaps >= 1
    assert score_feature_vector(f_clean) > score_feature_vector(f_clut)


def test_pr2_and_pr4_bradley_terry_calibration_and_heldout_generalization(tmp_path: Path) -> None:
    # Build deterministic synthetic 70% calibration / 30% heldout pairs where Golden beats Flow
    cal_pairs: list[tuple[str, str, LayoutFeatureVector, LayoutFeatureVector]] = []
    held_pairs: list[tuple[str, str, LayoutFeatureVector, LayoutFeatureVector]] = []
    for i in range(20):
        g = LayoutFeatureVector(
            area_utilization=0.38 + (i % 4) * 0.03,
            aspect_ratio=1.6 + (i % 3) * 0.25,
            wire_bends_per_net=1.1 + (i % 3) * 0.2,
            wire_len_per_net=140.0 + i * 3.0,
            wire_crossings_per_net=0.15 + (i % 2) * 0.1,
            local_stub_ratio=0.10,
            text_overlaps=0,
            text_clipping=0,
            terminal_departures=0,
            symmetry_alignment=0.92,
        )
        f = LayoutFeatureVector(
            area_utilization=0.19 + (i % 4) * 0.02,
            aspect_ratio=3.1 + (i % 3) * 0.3,
            wire_bends_per_net=2.4 + (i % 3) * 0.25,
            wire_len_per_net=280.0 + i * 5.0,
            wire_crossings_per_net=1.45 + (i % 3) * 0.25,
            local_stub_ratio=0.05,
            text_overlaps=1 if i % 3 == 0 else 0,
            text_clipping=0,
            terminal_departures=1 if i % 4 == 0 else 0,
            symmetry_alignment=0.65,
        )
        if i < 14:
            cal_pairs.append((f"cal_{i:02d}", "calibration", g, f))
        else:
            held_pairs.append((f"held_{i:02d}", "heldout", g, f))

    # Poor uncalibrated baseline weights (blind to crossings & density)
    weak_weights = {**DEFAULT_CALIBRATION_WEIGHTS, "util_deficit": 2.0, "wire_crossings_per_net": 0.2, "wire_bends_per_net": 0.3, "wire_len_per_net": 0.001}
    base_held = evaluate_calibration_pairs(held_pairs, split="heldout", margin=8.0, weights=weak_weights)

    fitted = fit_bradley_terry_weights([(g, f) for _, _, g, f in cal_pairs], base_weights=DEFAULT_CALIBRATION_WEIGHTS)
    cal_held = evaluate_calibration_pairs(held_pairs, split="heldout", margin=8.0, weights=fitted)

    assert cal_held.pairwise_accuracy >= 0.85
    assert cal_held.inversion_rate <= base_held.inversion_rate * 0.5
    priors = extract_corpus_priors([g for _, _, g, _ in cal_pairs])
    assert priors.sample_count == 14
    assert 0.35 <= priors.quantiles["area_utilization"]["median"] <= 0.50

    jpath, mpath = write_calibration_reports(cal_held, tmp_path)
    assert jpath.exists() and mpath.exists()
    assert "Golden Corpus Calibration Report" in mpath.read_text(encoding="utf-8")


def test_pr3_clean_mos_labels_no_question_marks_or_redundant_m1() -> None:
    mod = Module(
        name="mos_clean_labels",
        kind="subckt",
        ports={"IN": Port("IN", "in"), "OUT": Port("OUT", "out"), "VDD": Port("VDD", "inout"), "VSS": Port("VSS", "inout")},
        devices={
            "M1": Device(ref="M1", kind="nmos", variant="lv", pins={"D": "OUT", "G": "IN", "S": "VSS", "B": "VSS"}, params={"m": "1"}),
            "M2": Device(ref="M2", kind="pmos", variant="lv", pins={"D": "OUT", "G": "IN", "S": "VDD", "B": "VDD"}, params={}),
        },
    )
    res = FlowSchematicCompiler(FlowConfig(engine="p1p7")).compile(mod, solver="flow")
    assert "?/?" not in res.svg
    assert "m=1" not in res.svg


def test_pr3_signal_stub_opt_out_and_opamp_cascode_showcase(cktir_benchmarks_dir: Path | None) -> None:
    # Verify FlowConfig validation and 0.0 opt-out
    with pytest.raises(ValueError):
        FlowConfig(signal_stub_span_threshold=-10.0)
    assert FlowConfig(signal_stub_span_threshold=0.0).signal_stub_span_threshold == 0.0

    if cktir_benchmarks_dir is None:
        pytest.skip("cktir benchmarks directory not available")
    opamp_path = cktir_benchmarks_dir / "external_pdk/testbenches/opamp_cascode.ckt.json"
    if not opamp_path.exists():
        pytest.skip("opamp_cascode benchmark not found")

    mod = load_design(opamp_path).root
    res = FlowSchematicCompiler(FlowConfig(engine="p1p7")).compile(mod, solver="flow")
    assert res.metrics.hard_gates_passed
    assert res.metrics.layout_score >= 84.0
    assert audit_wire_wire_crossings(res.svg) <= 12
    assert "?/?" not in res.svg

    # Verify folded dummy labels preserve (×M) multiplicity suffixes
    refs = re.findall(r'class="device-ref"[^>]*>([^<]+)<', res.svg)
    dummy_refs = [r for r in refs if "d1" in r]
    assert dummy_refs and all("(×" in r for r in dummy_refs), f"Expected (×M) on compact folded dummies: {dummy_refs}"

    # Verify opt-out restores 0 promoted bias stubs cleanly
    res_optout = FlowSchematicCompiler(FlowConfig(signal_stub_span_threshold=0.0, engine="p1p7")).compile(mod, solver="flow")
    assert res_optout.metrics.hard_gates_passed
    assert res_optout.metrics.distant_net_stubs == 0
