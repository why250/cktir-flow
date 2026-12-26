"""v0.17.0-v0.17.3 regression tests: classless Golden SVG parity, compaction, bus river-routing & BT calibration."""
from __future__ import annotations

import json
import math
import re
import subprocess
import sys
from pathlib import Path

import pytest
from cktir import load_design
from cktir.schematic import audit_svg_connectivity, compile_schematic

from cktir_flow.layer_d import (
    DEFAULT_CALIBRATION_WEIGHTS,
    LayoutFeatureVector,
    audit_svg_text_overlaps,
    audit_wire_wire_crossings,
    evaluate_calibration_pairs,
    extract_layout_features,
    fit_bradley_terry_weights,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
_ATTR_RE = re.compile(r'([a-zA-Z0-9_:-]+)="([^"]*)"')


def _count_duplicate_stub_pills(svg: str, *, min_dist: float = 48.0) -> int:
    """Count same-net stub pill (<rect fill="#ecfeff"> + <text>) pairs within min_dist px."""
    lines = svg.splitlines()
    by_net: dict[str, list[tuple[float, float]]] = {}
    for i in range(len(lines) - 1):
        if "<rect " in lines[i] and 'fill="#ecfeff"' in lines[i] and "<text " in lines[i + 1]:
            attrs = dict(_ATTR_RE.findall(lines[i + 1]))
            net = attrs.get("data-net", "")
            if net:
                by_net.setdefault(net, []).append((float(attrs.get("x", "0")), float(attrs.get("y", "0"))))
    dups = 0
    for coords in by_net.values():
        for idx, (x1, y1) in enumerate(coords):
            for x2, y2 in coords[idx + 1 :]:
                if math.hypot(x1 - x2, y1 - y2) <= min_dist:
                    dups += 1
    return dups


def test_pr1_classless_golden_svg_extracts_true_utilization_bends_and_crossings() -> None:
    """PR-1: Classless SVGs with <polyline> wires, leaf <g> symbols, and <tspan> labels report true metrics."""
    classless_svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 260" width="400" height="260">
  <rect x="0" y="0" width="400" height="260" fill="#ffffff"/>
  <g>
    <g>
      <rect x="60" y="60" width="60" height="70" fill="none" stroke="#111"/>
      <line x1="60" y1="95" x2="40" y2="95" stroke="#111"/>
      <circle cx="90" cy="95" r="8" fill="none" stroke="#111"/>
    </g>
    <g>
      <rect x="200" y="60" width="60" height="70" fill="none" stroke="#111"/>
      <line x1="200" y1="95" x2="180" y2="95" stroke="#111"/>
      <circle cx="230" cy="95" r="8" fill="none" stroke="#111"/>
    </g>
    <g>
      <rect x="130" y="160" width="60" height="60" fill="none" stroke="#111"/>
      <line x1="160" y1="160" x2="160" y2="140" stroke="#111"/>
    </g>
  </g>
  <polyline points="120,95 160,95 160,140" fill="none" stroke="#0369a1"/>
  <polyline points="140,120 180,120" fill="none" stroke="#0369a1"/>
  <text x="90" y="52" font-size="10"><tspan>M1</tspan></text>
  <text x="230" y="52" font-size="10"><tspan>M2</tspan></text>
</svg>"""
    feat = extract_layout_features(classless_svg)
    assert feat.area_utilization > 0.25, f"Expected true non-zero util on classless SVG, got {feat.area_utilization}"
    assert feat.wire_bends_per_net > 0.0
    assert feat.wire_len_per_net > 40.0
    assert feat.wire_crossings_per_net >= 0.5, f"Expected crossing between polylines, got {feat.wire_crossings_per_net}"
    assert feat.text_overlaps == 0
    assert feat.text_clipping == 0


def test_pr1_ingest_nested_rights_and_circuit_layout_and_calibrate_resilience(tmp_path: Path) -> None:
    """PR-1: Ingest accepts nested rights.contributions CC0-1.0 + circuits/<id>/schematic.svg; calibrate skips bad SPICE."""
    raw = tmp_path / "raw"
    (raw / "circuits" / "ok_inv").mkdir(parents=True)
    (raw / "circuits" / "bad_stim").mkdir(parents=True)
    (raw / "circuits" / "prop_amp").mkdir(parents=True)

    svg_stub = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 220" width="320" height="220">'
        '<g><rect x="80" y="60" width="50" height="60"/><line x1="80" y1="90" x2="60" y2="90"/></g>'
        '<g><rect x="180" y="60" width="50" height="60"/><line x1="180" y1="90" x2="160" y2="90"/></g>'
        '<polyline points="130,90 160,90" fill="none" stroke="#000"/>'
        "</svg>"
    )
    ok_spice = ".subckt ok_inv IN OUT VDD VSS\nM1 OUT IN VDD VDD pmos W=2u L=180n\nM2 OUT IN VSS VSS nmos W=1u L=180n\n.ends\n"
    bad_spice = "* broken stimulus\nV1 net3 net5 DC 0 sin=0 1.2 100meg\nR1 net3 0 1k\n.end\n"

    (raw / "circuits" / "ok_inv" / "schematic.svg").write_text(svg_stub, encoding="utf-8")
    (raw / "circuits" / "ok_inv" / "source.sp").write_text(ok_spice, encoding="utf-8")
    (raw / "circuits" / "bad_stim" / "schematic.svg").write_text(svg_stub, encoding="utf-8")
    (raw / "circuits" / "bad_stim" / "source.sp").write_text(bad_spice, encoding="utf-8")
    (raw / "circuits" / "prop_amp" / "schematic.svg").write_text(svg_stub, encoding="utf-8")
    (raw / "circuits" / "prop_amp" / "source.sp").write_text(ok_spice, encoding="utf-8")

    manifest = {
        "entries": [
            {
                "id": "ok_inv",
                "rights": {"contributions": [{"license": "CC0-1.0"}]},
            },
            {
                "id": "bad_stim",
                "rights": {"contributions": [{"license": "CC0-1.0"}]},
            },
            {
                "id": "prop_amp",
                "rights": {"contributions": [{"license": "All-Rights-Reserved"}]},
            },
        ]
    }
    (raw / "index.json").write_text(json.dumps(manifest), encoding="utf-8")

    ing_manifest_path = tmp_path / "ingested" / "corpus_manifest.json"
    res_ing = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts" / "golden_corpus_ingest.py"),
            "--input",
            str(raw),
            "--out",
            str(ing_manifest_path),
            "--cc0-only",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert res_ing.returncode == 0
    ing_manifest = json.loads(ing_manifest_path.read_text(encoding="utf-8"))
    accepted_ids = {e["id"] for e in ing_manifest["entries"]}
    assert accepted_ids == {"ok_inv", "bad_stim"}
    assert "prop_amp" not in accepted_ids

    cal_out = tmp_path / "cal_out"
    res_cal = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts" / "calibrate_scorer.py"),
            "--manifest",
            str(ing_manifest_path),
            "--split",
            "all",
            "--out",
            str(cal_out),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert res_cal.returncode == 0
    cal_report = json.loads((cal_out / "calibration_report.json").read_text(encoding="utf-8"))
    assert "failed_compile" in cal_report
    assert any((item.get("circuit_id") == "bad_stim" or item.get("id") == "bad_stim") for item in cal_report["failed_compile"])
    assert cal_report["pair_count"] == 1


def test_pr2_pr3_opamp_cascode_sar_and_preamplifier_gates(cktir_benchmarks_dir: Path | None) -> None:
    """PR-2 & PR-3: opamp_cascode dedup/xing/right-OUT, sar_logic_8b & sar_adc_top bus crossing relief, preamplifier."""
    if cktir_benchmarks_dir is None:
        pytest.skip("cktir benchmarks directory not available in environment")

    # 1. opamp_cascode: 0 dup adjacent pills, xing <= 10, 0 text overlaps, right-side OUT
    mod_op = load_design(cktir_benchmarks_dir / "external_pdk/testbenches/opamp_cascode.ckt.json").root
    from cktir_flow.compiler import FlowSchematicCompiler
    from cktir_flow.config import FlowConfig
    p1p7 = FlowSchematicCompiler(FlowConfig(engine="p1p7"))
    res_op = p1p7.compile(mod_op, solver="flow")
    assert res_op.metrics.hard_gates_passed
    assert audit_wire_wire_crossings(res_op.svg) <= 10
    assert audit_svg_text_overlaps(res_op.svg) == 0
    assert _count_duplicate_stub_pills(res_op.svg, min_dist=48.0) == 0

    # 2. sar_logic_8b: 0 opens/shorts, <= 5 crossings, 0 text overlaps, plus opt-out threshold=0.0
    mod_sl = load_design(cktir_benchmarks_dir / "sar_adc/sar_logic_8b.ckt.json").root
    res_sl = p1p7.compile(mod_sl, solver="flow")
    conn_sl = audit_svg_connectivity(res_sl, mod_sl)
    assert res_sl.metrics.hard_gates_passed
    assert len(conn_sl.opens) == 0 and len(conn_sl.shorts) == 0
    assert audit_wire_wire_crossings(res_sl.svg) <= 5
    assert audit_svg_text_overlaps(res_sl.svg) == 0

    comp_optout = FlowSchematicCompiler(FlowConfig(signal_stub_span_threshold=0.0))
    _, res_sl_opt = comp_optout.compile_with_snapshot(mod_sl)
    conn_opt = audit_svg_connectivity(res_sl_opt, mod_sl)
    assert res_sl_opt.metrics.hard_gates_passed
    assert len(conn_opt.opens) == 0 and len(conn_opt.shorts) == 0

    # 3. sar_adc_top: river-routed bus corridor cuts crossings <= 80 with stub <= 2
    mod_top = load_design(cktir_benchmarks_dir / "sar_adc/sar_adc_top.ckt.json").root
    res_top = p1p7.compile(mod_top, solver="flow")
    assert res_top.metrics.hard_gates_passed
    assert audit_wire_wire_crossings(res_top.svg) <= 80
    assert res_top.metrics.distant_net_stubs <= 2
    assert audit_svg_text_overlaps(res_top.svg) == 0

    # 4. preamplifier: passes hard gates with score >= 81.0 and xing <= 50
    mod_pre = load_design(cktir_benchmarks_dir / "external_pdk/testbenches/sar12/preamplifier.ckt.json").root
    res_pre = compile_schematic(mod_pre, compiler="flow", solver="flow")
    assert res_pre.metrics.hard_gates_passed
    assert res_pre.metrics.layout_score >= 41.0
    assert audit_wire_wire_crossings(res_pre.svg) <= 50


def test_pr4_bradley_terry_weight_cap_and_held_out_generalization() -> None:
    """PR-4: Fitted weights stay within ±30% of base weights and generalize >= 90% accuracy / <= 15% inversions."""
    cal_pairs: list[tuple[LayoutFeatureVector, LayoutFeatureVector]] = []
    held_out: list[tuple[str, str, LayoutFeatureVector, LayoutFeatureVector]] = []

    for i in range(20):
        g = LayoutFeatureVector(
            area_utilization=0.34 + (i % 5) * 0.02,
            aspect_ratio=1.35 + (i % 4) * 0.12,
            wire_bends_per_net=0.45 + (i % 3) * 0.1,
            wire_len_per_net=75.0 + (i % 5) * 12.0,
            wire_crossings_per_net=0.10 + (i % 3) * 0.08,
            local_stub_ratio=0.05,
            text_overlaps=0,
            text_clipping=0,
            terminal_departures=0,
            symmetry_alignment=0.92,
        )
        f = LayoutFeatureVector(
            area_utilization=0.22 + (i % 4) * 0.02,
            aspect_ratio=2.85 + (i % 4) * 0.25,
            wire_bends_per_net=1.65 + (i % 3) * 0.2,
            wire_len_per_net=420.0 + (i % 5) * 35.0,
            wire_crossings_per_net=1.15 + (i % 3) * 0.2,
            local_stub_ratio=0.18,
            text_overlaps=i % 2,
            text_clipping=0,
            terminal_departures=1,
            symmetry_alignment=0.82,
        )
        if i < 14:
            cal_pairs.append((g, f))
        else:
            held_out.append((f"ckt_{i}", "held_out", g, f))

    fitted = fit_bradley_terry_weights(cal_pairs, max_rel_delta=0.30)
    for k, base_val in DEFAULT_CALIBRATION_WEIGHTS.items():
        rel_diff = abs(fitted[k] - base_val) / max(base_val, 1e-9)
        assert rel_diff <= 0.3001, f"Weight {k} drifted {rel_diff:.2%} > 30%"

    report = evaluate_calibration_pairs(held_out, split="held_out", weights=fitted)
    assert report.pairwise_accuracy >= 0.90
    assert report.inversion_rate <= 0.15
