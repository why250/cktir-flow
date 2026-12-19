"""Anti-regression ratchet tests: routing aesthetic anti-patterns & showcase invariants."""
from __future__ import annotations

from pathlib import Path

import pytest
from cktir.model import Device, Module, Port
from cktir.motifs import classify_rails

from cktir_flow import FlowConfig, FlowSchematicCompiler
from cktir_flow.layer_d import (
    audit_micro_geometry,
    audit_routing_aesthetics,
    detect_parallel_double_lines,
    detect_short_jog_stubs,
    extract_svg_wire_segments,
)


def test_routing_aesthetics_catches_offgrid_snap_stub_and_parallel_double_line() -> None:
    """The legacy 4-bend A* loop around a local passive must be flagged; the 2-bend U-detour must pass clean."""
    ugly_svg = """<svg xmlns="http://www.w3.org/2000/svg">
    <path d="M 1066.0 400.0 L 1060.0 400.0 L 1060.0 360.0 L 1240.0 360.0 L 1240.0 394.0 L 1256.0 394.0 M 1066.0 400.0 L 1066.0 320.0" fill="none" stroke="#0369a1" stroke-width="1.8"/>
    </svg>"""
    jogs = detect_short_jog_stubs(ugly_svg)
    doubles = detect_parallel_double_lines(ugly_svg)
    assert len(jogs) >= 2
    assert len(doubles) >= 1
    assert any(d.orientation == "V" and abs(d.gap - 6.0) < 0.5 for d in doubles)

    clean_svg = """<svg xmlns="http://www.w3.org/2000/svg">
    <path d="M 1066.0 400.0 L 1066.0 442.0 L 1256.0 442.0 L 1256.0 394.0 M 1256.0 442.0 L 1256.0 526.0 M 1066.0 400.0 L 1066.0 320.0" fill="none" stroke="#0369a1" stroke-width="1.8"/>
    </svg>"""
    rep = audit_routing_aesthetics(clean_svg)
    assert rep.total_defects == 0


def test_self_contained_folded_cascode_ratchet_invariants() -> None:
    """Self-contained two-stage cascode with local RC compensation holds monotonic readability invariants."""
    mod = Module(
        name="cascode_ratchet_ref",
        ports={
            "VDD": Port(name="VDD", direction="power"),
            "VSS": Port(name="VSS", direction="ground"),
            "vinp": Port(name="vinp", direction="in"),
            "vinn": Port(name="vinn", direction="in"),
            "vout": Port(name="vout", direction="out"),
        },
    )
    mod.devices["XM1"] = Device(ref="XM1", kind="nmos", variant="nfet", pins={"D": "n_l", "G": "vinp", "S": "tail", "B": "VSS"})
    mod.devices["XM2"] = Device(ref="XM2", kind="nmos", variant="nfet", pins={"D": "n_r", "G": "vinn", "S": "tail", "B": "VSS"})
    mod.devices["XMT"] = Device(ref="XMT", kind="nmos", variant="nfet", pins={"D": "tail", "G": "vb", "S": "VSS", "B": "VSS"})
    mod.devices["XM3"] = Device(ref="XM3", kind="pmos", variant="pfet", pins={"D": "n_l", "G": "vbp", "S": "VDD", "B": "VDD"})
    mod.devices["XM4"] = Device(ref="XM4", kind="pmos", variant="pfet", pins={"D": "n_r", "G": "vbp", "S": "VDD", "B": "VDD"})
    mod.devices["XM5"] = Device(ref="XM5", kind="pmos", variant="pfet", pins={"D": "vout", "G": "vbp", "S": "VDD", "B": "VDD"})
    mod.devices["XM6"] = Device(ref="XM6", kind="nmos", variant="nfet", pins={"D": "vout", "G": "n_r", "S": "VSS", "B": "VSS"})
    mod.devices["CC"] = Device(ref="CC", kind="cap", variant="cap", pins={"P": "n_r", "N": "vout"}, params={"c": "2p"})

    snap, res = FlowSchematicCompiler(FlowConfig(theme="classic")).compile_with_snapshot(mod, solver="flow")
    assert res.metrics.hard_gates_passed
    assert snap.stubbed_nets == ()
    assert res.metrics.device_overlaps == 0
    assert res.metrics.wire_device_crossings == 0
    aes = audit_routing_aesthetics(res.svg)
    assert aes.short_jog_stubs == ()
    assert aes.parallel_double_lines == ()


def test_ahuja_ota_showcase_ratchet_when_corpus_present() -> None:
    """Lock non-brittle readability invariants on ahuja_ota (9gywtcdpjz) whenever golden corpus is available."""
    corpus_sp = Path(__file__).resolve().parents[2] / "_golden_corpus" / "circuits" / "9gywtcdpjz" / "source.sp"
    if not corpus_sp.exists():
        pytest.skip("golden corpus not present in environment")

    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import build_pages_showcase as bps
    from golden_diff_critic import _load_root_module

    plan = next(v["9gywtcdpjz"] for v in vars(bps).values() if isinstance(v, dict) and "9gywtcdpjz" in v)
    mod = _load_root_module(corpus_sp)
    assert mod is not None

    snap, res = FlowSchematicCompiler(FlowConfig(theme="classic")).compile_with_snapshot(mod, semantic_plan=plan)
    assert res.metrics.hard_gates_passed
    planned_stubs = set(plan.get("net_hints", {}).get("stub_nets", ()))
    assert set(snap.stubbed_nets) <= planned_stubs
    assert res.metrics.layout_score >= 93.0
    assert res.metrics.wire_bends <= 24

    power_rails, ground_rails = classify_rails(mod)
    segs = extract_svg_wire_segments(res.svg)
    port_anchors = {k[1]: v for k, v in res.pin_coords.items() if k[0] == "__port__"}
    micro = audit_micro_geometry(mod, dict(snap.placed_devs), segs, port_anchors, power_rails, ground_rails)
    assert micro.total_defects == 0

    aes = audit_routing_aesthetics(res.svg)
    assert len(aes.short_jog_stubs) <= 1
    assert aes.parallel_double_lines == ()


def test_strongarm_showcase_ratchet_when_corpus_present() -> None:
    """Lock non-brittle readability invariants on StrongARM (jpqq8zh7r4) whenever golden corpus is available."""
    corpus_sp = Path(__file__).resolve().parents[2] / "_golden_corpus" / "circuits" / "jpqq8zh7r4" / "source.sp"
    if not corpus_sp.exists():
        pytest.skip("golden corpus not present in environment")

    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import build_pages_showcase as bps
    from golden_diff_critic import _load_root_module

    plan = bps.CURATED_CALIBRATION_PLANS["jpqq8zh7r4"]
    mod = _load_root_module(corpus_sp)
    assert mod is not None

    snap, res = FlowSchematicCompiler(FlowConfig(theme="classic")).compile_with_snapshot(mod, semantic_plan=plan)
    assert res.metrics.hard_gates_passed
    planned_stubs = set(plan.get("net_hints", {}).get("stub_nets", ()))
    assert set(snap.stubbed_nets) <= planned_stubs
    assert res.metrics.layout_score >= 95.0
    assert res.metrics.wire_bends <= 12

    power_rails, ground_rails = classify_rails(mod)
    segs = extract_svg_wire_segments(res.svg)
    port_anchors = {k[1]: v for k, v in res.pin_coords.items() if k[0] == "__port__"}
    micro = audit_micro_geometry(mod, dict(snap.placed_devs), segs, port_anchors, power_rails, ground_rails)
    assert micro.total_defects == 0

    aes = audit_routing_aesthetics(res.svg)
    assert aes.short_jog_stubs == ()
    assert aes.parallel_double_lines == ()
