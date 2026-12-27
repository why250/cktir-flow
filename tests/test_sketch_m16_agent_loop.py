"""Tests for Milestone M16 G3 & G4: unified stateful agent loop, structural VLM rollback, and CLI flags."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from cktir.model import Device, Module, Port

from cktir_flow import cli
from cktir_flow.sketch import run_agentic_sketch_synthesis


def _build_inv_module() -> Module:
    return Module(
        name="inv_m16",
        ports={k: Port(name=k, direction="inout") for k in ("IN", "OUT", "VDD", "VSS")},
        devices={
            "MP1": Device(ref="MP1", kind="pmos", variant="pch", pins={"D": "OUT", "G": "IN", "S": "VDD", "B": "VDD"}, params={"W": "2u", "L": "180n"}),
            "MN1": Device(ref="MN1", kind="nmos", variant="nch", pins={"D": "OUT", "G": "IN", "S": "VSS", "B": "VSS"}, params={"W": "1u", "L": "180n"}),
        },
    )


def test_agent_loop_two_phase_placement_inspect_pins_then_patch_auto_net() -> None:
    """Phase 1 placement-only -> inspect_pins readback -> Phase 2 incremental patch_sketch with auto_net."""
    mod = _build_inv_module()
    seen_msgs: list[dict[str, Any]] = []

    def _llm(msgs: list[dict[str, Any]]) -> str:
        user_payload = json.loads(msgs[-1]["content"])
        seen_msgs.append(user_payload)
        if len(seen_msgs) == 1:
            # Phase 1: placement-only (no wires yet)
            return json.dumps({
                "module_name": "inv_m16",
                "places": [
                    {"ref": "MP1", "at": [120, 80], "orient": "R0"},
                    {"ref": "MN1", "at": [120, 180], "orient": "R0"},
                ],
                "routes": [],
                "stubs": [],
            })
        # Phase 2: must receive inspect_pins readback with resolved coords and unconnected_nets
        assert "inspect_pins" in user_payload
        insp = user_payload["inspect_pins"]
        assert insp["elements"]["MP1"]["pins"]["G"]["dir"] == "left"
        assert {"IN", "OUT"} <= {u["net"] for u in insp["unconnected_nets"]}
        return json.dumps({
            "patch": {
                "upsert": {
                    "routes": [
                        {"net": "OUT", "kind": "auto_net", "taps": [["MP1", "D"], ["MN1", "D"]]},
                        {"net": "IN", "kind": "auto_net", "taps": [["MP1", "G"], ["MN1", "G"]]},
                    ],
                    "stubs": [
                        {"ref": "MP1", "pin": "G", "net": "IN", "direction": "left", "length": 30},
                        {"ref": "MP1", "pin": "D", "net": "OUT", "direction": "right", "length": 40},
                    ],
                    "markers": [
                        {"ref": "MP1", "pin": "S", "net": "VDD", "role": "power", "direction": "up", "length": 20},
                        {"ref": "MN1", "pin": "S", "net": "VSS", "role": "ground", "direction": "down", "length": 20},
                    ],
                }
            }
        })

    res = run_agentic_sketch_synthesis(mod, llm_transport=_llm, max_repairs=2)
    assert res["attempts"] == 2
    assert res["violations"] == ()
    assert res["audit"].passed is True
    assert res["vlm_telemetry"] == {"rounds": 0, "accepted_patches": 0, "accepted_actions": 0, "errors": [], "skipped_reason": "disabled"}


def test_agent_loop_structural_vlm_accepts_good_patch_and_rolls_back_bad_patch() -> None:
    """Round 1 accepts valid label_overrides; Round 2 rejects SVS-breaking structural patch and logs error."""
    mod = _build_inv_module()
    full_spec = {
        "module_name": "inv_m16",
        "places": [
            {"ref": "MP1", "at": [120, 80], "orient": "R0"},
            {"ref": "MN1", "at": [120, 180], "orient": "R0"},
        ],
        "routes": [
            {"net": "OUT", "kind": "auto_net", "taps": [["MP1", "D"], ["MN1", "D"]]},
            {"net": "IN", "kind": "auto_net", "taps": [["MP1", "G"], ["MN1", "G"]]},
        ],
        "stubs": [
            {"ref": "MP1", "pin": "G", "net": "IN", "direction": "left", "length": 30},
            {"ref": "MP1", "pin": "D", "net": "OUT", "direction": "right", "length": 40},
        ],
        "markers": [
            {"ref": "MP1", "pin": "S", "net": "VDD", "role": "power", "direction": "up", "length": 20},
            {"ref": "MN1", "pin": "S", "net": "VSS", "role": "ground", "direction": "down", "length": 20},
        ],
    }

    vlm_calls = 0

    def _vlm(_msgs: list[dict[str, Any]]) -> str:
        nonlocal vlm_calls
        vlm_calls += 1
        if vlm_calls == 1:
            return json.dumps({
                "done": False,
                "rationale": "Nudge MP1 label slightly right for breathing room",
                "label_overrides": {"MP1": {"x": 146, "y": 80, "anchor": "start"}},
            })
        # Round 2 attempts a destructive patch removing OUT route -> must be rolled back & recorded in vlm_errors!
        return json.dumps({
            "done": False,
            "rationale": "Bad patch removing OUT route",
            "patch": {"upsert": {"places": [{"ref": "MP1", "at": [120, 180], "orient": "R0"}]}},
        })

    res = run_agentic_sketch_synthesis(
        mod,
        llm_transport=lambda _m: json.dumps(full_spec),
        vlm_transport=_vlm,
        max_repairs=0,
        vlm_polish=True,
        max_vlm_rounds=2,
    )
    assert res["attempts"] == 1
    assert res["violations"] == ()
    assert res["audit"].passed is True
    assert res["vlm_polished"] is True
    assert res["vlm_telemetry"]["rounds"] == 2
    assert res["vlm_telemetry"]["accepted_patches"] == 1
    assert len(res["vlm_telemetry"]["errors"]) == 1
    assert "rejected" in res["vlm_telemetry"]["errors"][0]


def test_cli_render_llm_auto_fold_max_vlm_rounds_and_recursive_html(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    sp_path = tmp_path / "inv_m16.sp"
    sp_path.write_text(
        "* inv\n.subckt inv_m16 IN OUT VDD VSS\n"
        "MP1 OUT IN VDD VDD pch w=2u l=0.18u\n"
        "MN1 OUT IN VSS VSS nch w=1u l=0.18u\n"
        ".ends inv_m16\n",
        encoding="utf-8",
    )
    html_p = tmp_path / "inv_m16.html"

    def _fake_transport(**_kwargs: Any):
        def _fn(msgs: list[dict[str, Any]]) -> str:
            # VLM call uses list content
            if isinstance(msgs[-1]["content"], list):
                return json.dumps({"done": True})
            return json.dumps({
                "module_name": "inv_m16",
                "places": [{"ref": "XV_INV_0", "at": [120, 120], "orient": "R0", "symbol_hint": "inv"}],
                "stubs": [
                    {"ref": "XV_INV_0", "pin": "A", "net": "IN", "direction": "left", "length": 30},
                    {"ref": "XV_INV_0", "pin": "Y", "net": "OUT", "direction": "right", "length": 30},
                ],
                "markers": [
                    {"ref": "XV_INV_0", "pin": "VDD", "net": "VDD", "role": "power", "direction": "up", "length": 20},
                    {"ref": "XV_INV_0", "pin": "VSS", "net": "VSS", "role": "ground", "direction": "down", "length": 20},
                ],
            })
        return _fn

    monkeypatch.setattr("cktir_flow.sketch.live_synth.make_llm_transport", _fake_transport)
    rc = cli.main([
        "render", str(sp_path), "--subckt", "inv_m16", "--llm", "--auto-fold",
        "--vlm-polish", "--max-vlm-rounds", "1", "--html", str(html_p), "--json",
    ])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["virtual_cells_folded"]["inv"] == 1
    assert payload["vlm_rounds"] == 1
    assert payload["vlm_accepted_patches"] == 0
    assert payload["vlm_errors"] == []
    assert html_p.is_file()
    assert "_virt_inv_0" in html_p.read_text(encoding="utf-8")
