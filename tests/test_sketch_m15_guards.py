"""M15 Slice 3 tests: TIER1_SIGNAL_STUB_ABUSE, TERMINAL_DEPARTURE_VIOLATION, no_connect, CLI & MCP."""
from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from cktir import parse_design_dict

from cktir_flow.cli import main
from cktir_flow.sketch import (
    BranchSpec,
    MarkerSpec,
    PlaceSpec,
    RailSpec,
    RouteSpec,
    SketchSpec,
    StubSpec,
    audit_sketch_aesthetics,
    audit_sketch_lock,
    compile_sketch,
    compute_sketch_layout_metrics,
    render_sketch_svg,
)
from cktir_flow.sketch.mcp_server import SketchMCPServer


def _two_stage_module():
    return parse_design_dict({
        "$schema": "cktir/v0.2",
        "module": "M15_GUARD_AMP",
        "ports": {"vin": "in signal", "vout": "out signal", "VDD": "inout power", "VSS": "inout power"},
        "devices": {
            "R1": "res (VDD nmid) r=10k",
            "M1": "nmos (nmid vin VSS B=VSS) w=2u l=180n",
            "R2": "res (VDD vout) r=10k",
            "M2": "nmos (vout nmid VSS B=VSS) w=2u l=180n",
        },
    }).root


def test_tier1_signal_stub_abuse_detected_in_aesthetics_metrics_strict_cli_and_mcp(tmp_path: Path, capsys) -> None:
    mod = _two_stage_module()
    stub_spec = SketchSpec(
        module_name="M15_GUARD_AMP",
        branches=(
            BranchSpec("s1", ("R1", "M1"), axis_x=100, top_y=60, gap=20),
            BranchSpec("s2", ("R2", "M2"), axis_x=220, top_y=60, gap=20),
        ),
        rails=(
            RailSpec("VDD", "power", 40, (80, 240), 160, taps=(("R1", "P"), ("R2", "P"))),
            RailSpec("VSS", "ground", 200, (80, 240), 160, taps=(("M1", "S"), ("M2", "S"))),
        ),
        stubs=(
            StubSpec("M1", "G", "vin", "left", 20),
            StubSpec("M1", "D", "nmid", "right", 20),
            StubSpec("M2", "G", "nmid", "left", 20),
            StubSpec("M2", "D", "vout", "right", 20),
        ),
    )
    lock, cv = compile_sketch(mod, stub_spec)
    assert cv == ()
    # Default audit_sketch_lock stays backward-compatible (False)
    assert audit_sketch_lock(mod, lock, check_port_terminals=True) == ()
    # Opt-in strict continuity blocks TIER1_SIGNAL_STUB_ABUSE
    strict_v = audit_sketch_lock(mod, lock, check_port_terminals=True, check_signal_continuity=True)
    assert [v.code for v in strict_v] == ["TIER1_SIGNAL_STUB_ABUSE"]
    assert "nmid" in strict_v[0].refs and "auto_net" in strict_v[0].hint
    # Always reported in aesthetics and honest LayoutMetrics.tier1_distant_stubs
    assert any(w.code == "TIER1_SIGNAL_STUB_ABUSE" for w in audit_sketch_aesthetics(mod, lock))
    metrics = compute_sketch_layout_metrics(mod, lock)
    assert metrics.tier1_distant_stubs == 1

    # CLI audit --strict-continuity fails with exit 2
    ckt_p = tmp_path / "amp.ckt.json"
    sk_p = tmp_path / "amp.sketch.json"
    ckt_p.write_text(json.dumps({
        "$schema": "cktir/v0.2",
        "module": "M15_GUARD_AMP",
        "ports": {"vin": "in signal", "vout": "out signal", "VDD": "inout power", "VSS": "inout power"},
        "devices": {
            "R1": "res (VDD nmid) r=10k",
            "M1": "nmos (nmid vin VSS B=VSS) w=2u l=180n",
            "R2": "res (VDD vout) r=10k",
            "M2": "nmos (vout nmid VSS B=VSS) w=2u l=180n",
        },
    }), encoding="utf-8")
    sk_p.write_text(json.dumps(asdict(stub_spec)), encoding="utf-8")
    rc = main(["audit", str(ckt_p), "--sketch", str(sk_p), "--strict-continuity", "--json"])
    assert rc == 2
    out = json.loads(capsys.readouterr().out)
    assert out["passed"] is False and out["violations"] >= 1

    # MCP defaults check_signal_continuity=True, and allows opt-out False
    srv = SketchMCPServer()
    sid = srv.call_tool("load_circuit", {"path": str(ckt_p)})["session_id"]
    res_strict = srv.call_tool("compile_and_guard", {"session_id": sid, "sketch": asdict(stub_spec)})
    assert res_strict["ok"] is False
    assert any(v["code"] == "TIER1_SIGNAL_STUB_ABUSE" for v in res_strict["violations"])
    res_relaxed = srv.call_tool("compile_and_guard", {"session_id": sid, "sketch": asdict(stub_spec), "check_signal_continuity": False})
    assert res_relaxed["ok"] is True


def test_real_wire_clears_tier1_signal_stub_abuse() -> None:
    mod = _two_stage_module()
    wired_spec = SketchSpec(
        module_name="M15_GUARD_AMP",
        branches=(
            BranchSpec("s1", ("R1", "M1"), axis_x=100, top_y=60, gap=20),
            BranchSpec("s2", ("R2", "M2"), axis_x=220, top_y=60, gap=20),
        ),
        rails=(
            RailSpec("VDD", "power", 40, (80, 240), 160, taps=(("R1", "P"), ("R2", "P"))),
            RailSpec("VSS", "ground", 200, (80, 240), 160, taps=(("M1", "S"), ("M2", "S"))),
        ),
        routes=(RouteSpec("nmid", "ortho", a=("M1", "D"), b=("M2", "G"), via=((150, 120), (150, 140))),),
        stubs=(
            StubSpec("M1", "G", "vin", "left", 20),
            StubSpec("M2", "D", "vout", "right", 20),
        ),
    )
    lock, cv = compile_sketch(mod, wired_spec)
    assert cv == ()
    assert audit_sketch_lock(mod, lock, check_port_terminals=True, check_signal_continuity=True) == ()
    assert compute_sketch_layout_metrics(mod, lock).tier1_distant_stubs == 0


def test_terminal_departure_backward_fold_sideways_and_passthrough_exemption() -> None:
    mod = parse_design_dict({
        "$schema": "cktir/v0.2",
        "module": "DEP_TEST",
        "ports": {"vin": "in signal", "vout": "out signal", "VDD": "inout power", "VSS": "inout power"},
        "devices": {
            "R1": "res (VDD vout) r=10k",
            "M1": "nmos (vout vin VSS B=VSS) w=2u l=180n",
        },
    }).root

    # 1. Backward fold-back: M1.G has outward normal (-1, 0), stub going 'right' (+1, 0) folds over lead
    bad_back = SketchSpec(
        module_name="DEP_TEST",
        branches=(BranchSpec("b1", ("R1", "M1"), axis_x=100, top_y=60, gap=20),),
        rails=(
            RailSpec("VDD", "power", 40, (80, 140), 100, taps=(("R1", "P"),)),
            RailSpec("VSS", "ground", 200, (80, 140), 100, taps=(("M1", "S"),)),
        ),
        stubs=(
            StubSpec("M1", "G", "vin", "right", 10),
            StubSpec("M1", "D", "vout", "right", 20),
        ),
    )
    lock_back, _ = compile_sketch(mod, bad_back)
    codes_back = [v.code for v in audit_sketch_lock(mod, lock_back)]
    assert "TERMINAL_DEPARTURE_VIOLATION" in codes_back

    # 2. Single-end sideways entry into a port terminal (R0 port normal=(1,0), wire arrives vertically from below)
    bad_side = SketchSpec(
        module_name="DEP_TEST",
        branches=(BranchSpec("b1", ("R1", "M1"), axis_x=100, top_y=60, gap=20),),
        places=(PlaceSpec("vin", "R0", at=(70, 120)),),
        rails=(
            RailSpec("VDD", "power", 40, (80, 140), 100, taps=(("R1", "P"),)),
            RailSpec("VSS", "ground", 200, (80, 140), 100, taps=(("M1", "S"),)),
        ),
        routes=(RouteSpec("vin", "direct", a=("vin", "P"), b=("M1", "G")),),
        stubs=(StubSpec("M1", "D", "vout", "right", 20),),
    )
    lock_side, _ = compile_sketch(mod, bad_side)
    codes_side = [v.code for v in audit_sketch_lock(mod, lock_side)]
    assert "TERMINAL_DEPARTURE_VIOLATION" in codes_side

    # 3. Pass-through perpendicular vertical trunk across M2.G (normal (-1,0)) is explicitly EXEMPT (0 violations)
    mod_trunk = parse_design_dict({
        "$schema": "cktir/v0.2",
        "module": "TRUNK_EXEMPT",
        "ports": {"vb": "in signal", "VDD": "inout power", "VSS": "inout power"},
        "devices": {
            "M1": "nmos (VDD vb n1 B=VSS) w=2u l=180n",
            "M2": "nmos (n1 vb n2 B=VSS) w=2u l=180n",
            "M3": "nmos (n2 vb VSS B=VSS) w=2u l=180n",
        },
    }).root
    spec_trunk = SketchSpec(
        module_name="TRUNK_EXEMPT",
        branches=(BranchSpec("b1", ("M1", "M2", "M3"), axis_x=100, top_y=60, gap=20),),
        rails=(
            RailSpec("VDD", "power", 40, (80, 140), 100, taps=(("M1", "D"),)),
            RailSpec("VSS", "ground", 260, (80, 140), 100, taps=(("M3", "S"),)),
        ),
        routes=(RouteSpec("vb", "trunk", axis="v", coord=70, taps=(("M1", "G"), ("M2", "G"), ("M3", "G"))),),
        stubs=(StubSpec("M2", "G", "vb", "left", 20),),
    )
    lock_trunk, cv = compile_sketch(mod_trunk, spec_trunk)
    assert cv == ()
    assert not any(v.code == "TERMINAL_DEPARTURE_VIOLATION" for v in audit_sketch_lock(mod_trunk, lock_trunk))


def test_no_connect_marker_renders_x_and_exempts_open_pin() -> None:
    mod = parse_design_dict({
        "$schema": "cktir/v0.2",
        "module": "NC_TEST",
        "ports": {"vin": "in signal", "VSS": "inout power"},
        "devices": {
            "M1": "nmos (nc_out vin VSS B=VSS) w=2u l=180n",
        },
    }).root
    spec = SketchSpec(
        module_name="NC_TEST",
        branches=(BranchSpec("b1", ("M1",), axis_x=100, top_y=60),),
        stubs=(StubSpec("M1", "G", "vin", "left", 20),),
        markers=(
            MarkerSpec("M1", "S", "VSS", "ground", "down", 10),
            MarkerSpec("M1", "D", "nc_out", "no_connect"),
        ),
    )
    lock, cv = compile_sketch(mod, spec)
    assert cv == ()
    assert audit_sketch_lock(mod, lock, check_port_terminals=True, check_signal_continuity=True) == ()
    page = render_sketch_svg(mod, lock)
    assert 'class="no-connect"' in page.svg
