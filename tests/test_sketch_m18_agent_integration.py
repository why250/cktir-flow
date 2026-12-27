"""Wave 2A integration tests: sketch exports, 11-tool MCP server, and agent_loop M18 join."""
from __future__ import annotations

import json
from dataclasses import asdict

from cktir.model import Device, Module, Port

from cktir_flow.sketch import (
    SUPPORTED_SEMANTIC_ACTIONS,
    BranchSpec,
    CompactResult,
    MarkerSpec,
    MirrorSpec,
    PlaceSpec,
    RailSpec,
    RouteSpec,
    SemanticActionResult,
    SketchSpec,
    StubSpec,
    apply_semantic_action,
    build_seed_sketch_prior,
    compact_sketch_spec,
    reroute_high_crossing_auto_nets,
    run_agentic_sketch_synthesis,
)
from cktir_flow.sketch.mcp_server import SketchMCPServer


def _make_8dev_ota() -> tuple[Module, SketchSpec]:
    """Clean-room 8-device analog stage triggering Turn-0 seed_skeleton (>= 8 elements)."""
    m = Module(
        name="m18_ota8",
        ports={n: Port(n, "inout") for n in ("VDD", "VSS", "vinp", "vinm", "vout", "vb1", "vb2")},
    )
    m.devices["M1"] = Device("M1", "nmos", "nmos", {"D": "n1", "G": "vinp", "S": "tail", "B": "VSS"})
    m.devices["M2"] = Device("M2", "nmos", "nmos", {"D": "n2", "G": "vinm", "S": "tail", "B": "VSS"})
    m.devices["M3"] = Device("M3", "pmos", "pmos", {"S": "VDD", "G": "n1", "D": "n1", "B": "VDD"})
    m.devices["M4"] = Device("M4", "pmos", "pmos", {"S": "VDD", "G": "n1", "D": "n2", "B": "VDD"})
    m.devices["M5"] = Device("M5", "nmos", "nmos", {"D": "tail", "G": "vb1", "S": "VSS", "B": "VSS"})
    m.devices["M6"] = Device("M6", "pmos", "pmos", {"S": "VDD", "G": "n2", "D": "vout", "B": "VDD"})
    m.devices["M7"] = Device("M7", "nmos", "nmos", {"D": "vout", "G": "vb2", "S": "VSS", "B": "VSS"})
    m.devices["C1"] = Device("C1", "cap", "cap", {"P": "n2", "N": "vout"})
    spec = SketchSpec(
        module_name="m18_ota8",
        branches=(
            BranchSpec("left", ("M3", "M1"), axis_x=100, top_y=60, gap=40, orients=("R0", "R0")),
            BranchSpec("out_stage", ("M6", "M7"), axis_x=380, top_y=60, gap=40, orients=("R0", "R0")),
        ),
        mirrors=(
            MirrorSpec("right", "left", symmetry_x=180, ref_map=(("M3", "M4"), ("M1", "M2"))),
        ),
        places=(
            PlaceSpec("M5", "R0", (170, 220)),
            PlaceSpec("C1", "R90", (310, 120)),
        ),
        rails=(
            RailSpec("VDD", "power", y=20, x_span=(60, 420), marker_x=240, taps=(("M3", "S"), ("M4", "S"), ("M6", "S"))),
            RailSpec("VSS", "ground", y=280, x_span=(60, 420), marker_x=240, taps=(("M5", "S"), ("M7", "S"))),
        ),
        routes=(
            RouteSpec("n1", "diode", diode_ref="M3", diode_side="inner"),
            RouteSpec("n1", "auto_net", taps=(("M3", "D"), ("M3", "G"), ("M4", "G"), ("M1", "D"))),
            RouteSpec("tail", "auto_net", taps=(("M1", "S"), ("M2", "S"), ("M5", "D"))),
            RouteSpec("n2", "auto_net", taps=(("M4", "D"), ("M2", "D"), ("M6", "G"), ("C1", "P"))),
            RouteSpec("vout", "auto_net", taps=(("M6", "D"), ("M7", "D"), ("C1", "N"))),
        ),
        stubs=(
            StubSpec("M1", "G", "vinp", "left", 20),
            StubSpec("M2", "G", "vinm", "right", 20),
            StubSpec("M5", "G", "vb1", "left", 20),
            StubSpec("M7", "G", "vb2", "left", 20),
            StubSpec("M6", "D", "vout", "right", 20),
        ),
    )
    return m, spec


def _make_5t_ota() -> tuple[Module, SketchSpec]:
    m = Module(
        name="m18_ota5",
        ports={n: Port(n, "inout") for n in ("VDD", "VSS", "vinp", "vinm", "vout", "vb")},
    )
    m.devices["M1"] = Device("M1", "nmos", "nmos", {"D": "n1", "G": "vinp", "S": "tail", "B": "VSS"})
    m.devices["M2"] = Device("M2", "nmos", "nmos", {"D": "vout", "G": "vinm", "S": "tail", "B": "VSS"})
    m.devices["M3"] = Device("M3", "pmos", "pmos", {"S": "VDD", "G": "n1", "D": "n1", "B": "VDD"})
    m.devices["M4"] = Device("M4", "pmos", "pmos", {"S": "VDD", "G": "n1", "D": "vout", "B": "VDD"})
    m.devices["M5"] = Device("M5", "nmos", "nmos", {"D": "tail", "G": "vb", "S": "VSS", "B": "VSS"})
    spec = SketchSpec(
        module_name="m18_ota5",
        branches=(BranchSpec("left", ("M3", "M1"), axis_x=100, top_y=60, gap=40, orients=("R0", "R0")),),
        mirrors=(MirrorSpec("right", "left", symmetry_x=180, ref_map=(("M3", "M4"), ("M1", "M2"))),),
        places=(PlaceSpec("M5", "R0", (170, 220)),),
        rails=(RailSpec("VDD", "power", y=20, x_span=(60, 300), marker_x=180, taps=(("M3", "S"), ("M4", "S"))),),
        routes=(
            RouteSpec("n1", "diode", diode_ref="M3", diode_side="inner"),
            RouteSpec("n1", "auto_net", taps=(("M3", "D"), ("M3", "G"), ("M4", "G"), ("M1", "D"))),
            RouteSpec("tail", "auto_net", taps=(("M1", "S"), ("M2", "S"), ("M5", "D"))),
            RouteSpec("vout", "auto_net", taps=(("M4", "D"), ("M2", "D"))),
        ),
        stubs=(
            StubSpec("M1", "G", "vinp", "left", 20),
            StubSpec("M2", "G", "vinm", "right", 20),
            StubSpec("M5", "G", "vb", "left", 20),
            StubSpec("M4", "D", "vout", "right", 20),
        ),
        markers=(MarkerSpec("M5", "S", "VSS", "ground", "down", 10),),
    )
    return m, spec


def test_wave2a_public_exports() -> None:
    assert callable(compact_sketch_spec)
    assert CompactResult is not None
    assert callable(reroute_high_crossing_auto_nets)
    assert callable(build_seed_sketch_prior)
    assert callable(apply_semantic_action)
    assert SemanticActionResult is not None
    assert len(SUPPORTED_SEMANTIC_ACTIONS) == 6


def test_mcp_server_exposes_11_tools_and_runs_compact_and_semantic_action() -> None:
    srv = SketchMCPServer()
    resp = srv.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
    assert resp is not None
    names = {t["name"] for t in resp["result"]["tools"]}
    assert len(names) == 11
    assert {"compact_sketch", "apply_semantic_action"} <= names

    mod, spec = _make_5t_ota()
    sid = srv.register_module(mod)
    cres = srv.call_tool("compile_and_guard", {"session_id": sid, "sketch": asdict(spec)})
    assert cres["ok"], cres["violations"]

    comp = srv.call_tool("compact_sketch", {"session_id": sid, "min_col_gap": 30, "min_row_gap": 30})
    assert comp["ok"]
    assert "before_util" in comp and "after_util" in comp

    sres = srv.call_tool("apply_semantic_action", {"session_id": sid, "action": "compact_layout"})
    assert sres["action"] == "compact_layout"
    assert "area_utilization" in sres

    bad = srv.call_tool("apply_semantic_action", {"session_id": sid, "action": "shift_group", "refs": ["M5"], "dx": 5, "dy": 0})
    assert not bad["ok"]
    assert bad["reason"] == "off_lattice_shift"


def test_agent_loop_turn0_seed_skeleton_auto_compact_and_vlm_semantic_actions() -> None:
    mod, valid_spec = _make_8dev_ota()
    seen_llm_msgs: list[dict] = []
    seen_vlm_payloads: list[dict] = []

    def llm_fn(hist: list[dict]) -> str:
        seen_llm_msgs.append(json.loads(hist[-1]["content"]))
        return json.dumps(asdict(valid_spec))

    def vlm_fn(hist: list[dict]) -> str:
        payload = json.loads(hist[-1]["content"][0]["text"])
        seen_vlm_payloads.append(payload)
        if len(seen_vlm_payloads) == 1:
            return json.dumps({"done": False, "rationale": "bad off-lattice move", "actions": [{"action": "shift_group", "refs": ["M5"], "dx": 5, "dy": 0}]})
        return json.dumps({"done": True, "rationale": "clean"})

    res = run_agentic_sketch_synthesis(
        mod, llm_transport=llm_fn, vlm_transport=vlm_fn,
        vlm_polish=True, max_vlm_rounds=2, use_seed_skeleton=True, auto_compact=True,
    )
    assert res["attempts"] == 1
    assert not res["violations"]
    assert res["audit"].passed
    assert "seed_skeleton" in seen_llm_msgs[0]
    assert "compact_summary" in res
    assert len(seen_vlm_payloads) == 2
    metrics = seen_vlm_payloads[0]["metrics"]
    assert {"area_utilization", "aspect_ratio", "total_crossings", "top_crossing_nets", "compact_summary"} <= set(metrics)
    assert len(res["vlm_telemetry"]["errors"]) == 1
    assert res["vlm_telemetry"]["rounds"] == 2


def test_agent_loop_vlm_skipped_reasons_and_no_seed_toggle() -> None:
    mod, valid_spec = _make_8dev_ota()
    seen: list[dict] = []

    def llm_ok(hist: list[dict]) -> str:
        seen.append(json.loads(hist[-1]["content"]))
        return json.dumps(asdict(valid_spec))

    res_dis = run_agentic_sketch_synthesis(mod, llm_transport=llm_ok, vlm_polish=False, use_seed_skeleton=False)
    assert "seed_skeleton" not in seen[0]
    assert res_dis["vlm_telemetry"]["skipped_reason"] == "disabled"

    res_bad = run_agentic_sketch_synthesis(mod, llm_transport=lambda _h: "{not json", max_repairs=0, vlm_polish=True, max_vlm_rounds=1)
    assert res_bad["vlm_telemetry"]["skipped_reason"] == "initial_violations"
