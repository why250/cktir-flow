"""Mock-transport tests for Milestone M2 Track PR-M2-B (docs/sketch-synthesis-prompt.md & scripts/synthesize_sketch.py)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from scripts.synthesize_sketch import DEFAULT_PROMPT_PATH, main, run_live_synthesis


def _sample_ckt_and_valid_spec() -> tuple[dict[str, Any], dict[str, Any]]:
    ckt_doc = {
        "$schema": "cktir/v0.2",
        "module": "SYNTH_CS",
        "ports": {
            "vin": "in signal",
            "vout": "out signal",
            "vb": "in signal",
            "VDD": "inout power",
            "VSS": "inout power",
        },
        "devices": {
            "M1": "nmos (vout vin VSS B=VSS) w=2u l=180n",
            "M2": "pmos (vout vb VDD B=VDD) w=4u l=180n",
        },
    }
    valid_spec = {
        "module_name": "SYNTH_CS",
        "branches": [{"id": "main", "items": ["M2", "M1"], "axis_x": 100, "top_y": 60, "gap": 20}],
        "rails": [{"net": "VDD", "role": "power", "y": 20, "x_span": [60, 140], "marker_x": 100, "taps": [["M2", "S"]]}],
        "routes": [{"net": "vout", "kind": "direct", "a": ["M2", "D"], "b": ["M1", "D"]}],
        "stubs": [
            {"ref": "M1", "pin": "G", "net": "vin", "direction": "left", "length": 20},
            {"ref": "M2", "pin": "G", "net": "vb", "direction": "left", "length": 20},
            {"ref": "M1", "pin": "D", "net": "vout", "direction": "right", "length": 30},
        ],
        "markers": [{"ref": "M1", "pin": "S", "net": "VSS", "role": "ground", "direction": "down", "length": 10}],
    }
    return ckt_doc, valid_spec


def test_prompt_contract_exists_and_documents_core_schema() -> None:
    text = DEFAULT_PROMPT_PATH.read_text(encoding="utf-8")
    for token in ("SketchSpec", "SCHEMA_ERROR", "FOREIGN_BODY_OR_PIN_CROSSING", "corridor", "label_overrides", "MarkerSpec"):
        assert token in text


def test_cli_zero_turn_valid_synthesis_and_json_contract(tmp_path: Path, capsys) -> None:
    ckt_doc, valid_spec = _sample_ckt_and_valid_spec()
    ckt_path = tmp_path / "cs.ckt.json"
    ckt_path.write_text(json.dumps(ckt_doc), encoding="utf-8")
    svg_out = tmp_path / "cs.svg"
    lock_out = tmp_path / "cs.geom.json"
    sketch_out = tmp_path / "cs.sketch.json"
    html_out = tmp_path / "cs.html"

    def _mock_llm(_messages: list[dict[str, Any]]) -> str:
        return f"```json\n{json.dumps(valid_spec)}\n```"

    rc = main(
        [
            str(ckt_path),
            "-o", str(svg_out),
            "--save-lock", str(lock_out),
            "--save-sketch", str(sketch_out),
            "--html", str(html_out),
            "--json",
        ],
        llm_transport=_mock_llm,
    )
    assert rc == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["module"] == "SYNTH_CS"
    assert summary["attempts"] == 1
    assert summary["violations"] == 0
    assert summary["svg_audit_passed"] is True
    assert summary["vlm_polished"] is False
    assert svg_out.is_file() and lock_out.is_file() and sketch_out.is_file() and html_out.is_file()


def test_repair_recovery_from_schema_error_and_body_crossing() -> None:
    from cktir.parser import parse_design_dict

    ckt_doc, valid_spec = _sample_ckt_and_valid_spec()
    mod = parse_design_dict(ckt_doc).root
    crossing_spec = json.loads(json.dumps(valid_spec))
    # Force inward stub across M1 body -> FOREIGN_BODY_OR_PIN_CROSSING
    crossing_spec["stubs"][0]["direction"] = "right"

    calls = 0

    def _mock_llm(messages: list[dict[str, Any]]) -> str:
        nonlocal calls
        calls += 1
        if calls == 1:
            return '{"branches": [{"id": "missing_module_name"}]}'
        if calls == 2:
            last_user = json.loads(messages[-1]["content"])
            assert any(v["code"] == "SCHEMA_ERROR" for v in last_user["violations"])
            return json.dumps(crossing_spec)
        last_user = json.loads(messages[-1]["content"])
        assert any(v["code"] == "FOREIGN_BODY_OR_PIN_CROSSING" for v in last_user["violations"])
        return json.dumps(valid_spec)

    res = run_live_synthesis(mod, llm_transport=_mock_llm, max_repairs=3)
    assert res["attempts"] == 3
    assert res["violations"] == ()
    assert res["audit"].passed is True


def test_vlm_polish_preserves_topology_and_rejects_colliding_override() -> None:
    from cktir.parser import parse_design_dict

    ckt_doc, valid_spec = _sample_ckt_and_valid_spec()
    mod = parse_design_dict(ckt_doc).root

    def _mock_llm(_messages: list[dict[str, Any]]) -> str:
        return json.dumps(valid_spec)

    # 1. Clean VLM override in open whitespace is accepted with zero wire/device mutation
    def _mock_vlm_good(_messages: list[dict[str, Any]]) -> str:
        return json.dumps({"label_overrides": {"M1": {"x": 130, "y": 150, "anchor": "start"}}})

    base_res = run_live_synthesis(mod, llm_transport=_mock_llm, vlm_polish=False)
    pol_res = run_live_synthesis(mod, llm_transport=_mock_llm, vlm_transport=_mock_vlm_good, vlm_polish=True)
    assert pol_res["vlm_polished"] is True
    assert pol_res["audit"].passed is True
    assert pol_res["lock"].elements == base_res["lock"].elements
    assert pol_res["lock"].wires == base_res["lock"].wires
    assert pol_res["lock"].stubs == base_res["lock"].stubs
    assert pol_res["lock"].markers == base_res["lock"].markers
    assert pol_res["lock"].rails == base_res["lock"].rails
    assert pol_res["lock"].junctions == base_res["lock"].junctions

    # 2. Bad VLM override placing M1 label directly on top of M1 keepout (90, 140) is rejected
    def _mock_vlm_bad(_messages: list[dict[str, Any]]) -> str:
        return json.dumps({"label_overrides": {"M1": {"x": 90, "y": 140, "anchor": "middle"}}})

    rej_res = run_live_synthesis(mod, llm_transport=_mock_llm, vlm_transport=_mock_vlm_bad, vlm_polish=True)
    assert rej_res["vlm_polished"] is False
    assert rej_res["lock"].labels == base_res["lock"].labels
