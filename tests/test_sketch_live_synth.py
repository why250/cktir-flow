"""Tests for Milestone M8 PR-M8-2: packaged stdlib sketch/live_synth.py & cross-platform rasterizer."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from cktir import parse_design_dict

from cktir_flow.sketch.live_synth import (
    extract_json_object,
    load_sketch_prompt_contract,
    make_llm_transport,
    rasterize_svg,
    run_headless_llm_synthesis,
)


def _sample_cs_module():
    doc = {
        "$schema": "cktir/v0.2",
        "module": "CS_SYNTH",
        "ports": {"vin": "in signal", "vout": "out signal", "VDD": "inout power", "VSS": "inout power"},
        "devices": {
            "M1": "nmos (vout vin VSS B=VSS) w=2u l=180n",
            "R1": "res (VDD vout) value=10k",
        },
    }
    return parse_design_dict(doc).root


def _valid_cs_spec() -> dict:
    return {
        "module_name": "CS_SYNTH",
        "branches": [{"id": "main", "items": ["R1", "M1"], "axis_x": 100, "top_y": 60, "gap": 20}],
        "rails": [{"net": "VDD", "role": "power", "y": 20, "x_span": [60, 140], "marker_x": 100, "taps": [["R1", "P"]]}],
        "routes": [{"net": "vout", "kind": "direct", "a": ["R1", "N"], "b": ["M1", "D"]}],
        "stubs": [
            {"ref": "M1", "pin": "G", "net": "vin", "direction": "left", "length": 20},
            {"ref": "M1", "pin": "D", "net": "vout", "direction": "right", "length": 20},
        ],
        "markers": [{"ref": "M1", "pin": "S", "net": "VSS", "role": "ground", "direction": "down", "length": 10}],
    }


def test_load_prompt_contract_source_and_wheel_fallback(tmp_path: Path) -> None:
    text = load_sketch_prompt_contract()
    assert "SketchSpec" in text and "10" in text
    fallback = load_sketch_prompt_contract(tmp_path / "nonexistent_prompt.md")
    assert "SketchSpec" in fallback and "10*Z^2" in fallback and "OFF_LATTICE_COORD" in fallback


def test_extract_json_object_and_missing_key_error(monkeypatch: pytest.MonkeyPatch) -> None:
    assert extract_json_object('Here:\n```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json_object('prefix {"k": "v"} suffix') == {"k": "v"}
    with pytest.raises(ValueError):
        extract_json_object("[1, 2, 3]")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="Missing LLM API key"):
        make_llm_transport()


def test_headless_llm_repair_loop_and_vlm_polish_gating() -> None:
    mod = _sample_cs_module()
    bad_spec = _valid_cs_spec()
    bad_spec["branches"][0]["axis_x"] = 105  # OFF_LATTICE_COORD
    replies = [json.dumps(bad_spec), json.dumps(_valid_cs_spec())]
    calls = {"n": 0}

    def _llm(msgs: list[dict]) -> str:
        idx = calls["n"]
        calls["n"] += 1
        if idx == 1:
            assert "OFF_LATTICE_COORD" in msgs[-1]["content"]
        return replies[idx]

    # 1. Clean VLM override is accepted
    def _vlm_accept(msgs: list[dict]) -> str:
        assert "aesthetic_warnings" in msgs[-1]["content"][0]["text"]
        return json.dumps({"label_overrides": {"M1": {"dx": 10, "dy": 0}}})

    res = run_headless_llm_synthesis(mod, llm_transport=_llm, vlm_transport=_vlm_accept, max_repairs=2, vlm_polish=True)
    assert res["attempts"] == 2
    assert res["violations"] == ()
    assert res["audit"].passed is True
    assert res["vlm_polished"] is True
    assert res["aesthetic_warnings"] == ()

    # 2. Regression VLM override (pushing M1 label onto R1) is rejected
    calls["n"] = 0

    def _vlm_reject(_msgs: list[dict]) -> str:
        return json.dumps({"label_overrides": {"M1": {"x": 100, "y": 60}}})

    res2 = run_headless_llm_synthesis(mod, llm_transport=_llm, vlm_transport=_vlm_reject, max_repairs=2, vlm_polish=True)
    assert res2["violations"] == () and res2["audit"].passed is True
    assert res2["vlm_polished"] is False


def test_rasterize_svg_png_and_pdf(tmp_path: Path) -> None:
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 80"><rect width="120" height="80" fill="#fff"/></svg>'
    png_p = tmp_path / "out.png"
    ok, backend = rasterize_svg(svg, png_p, fmt="png", scale=2.0)
    if not ok:
        assert backend == "unavailable"
        pytest.skip("No SVG rasterizer installed in environment")
    assert png_p.is_file() and png_p.read_bytes()[:4] == b"\x89PNG"
    pdf_p = tmp_path / "out.pdf"
    ok_pdf, _ = rasterize_svg(svg, pdf_p, fmt="pdf")
    if ok_pdf:
        assert pdf_p.is_file() and pdf_p.read_bytes()[:4] == b"%PDF"


def test_m10_live_synth_and_compiler_sidecar_theme_and_show_values(tmp_path: Path) -> None:
    """PR-M10-2: run_headless_llm_synthesis and FlowSchematicCompiler sidecar forward theme and show_values."""
    from cktir import load_design

    from cktir_flow import FlowConfig, FlowSchematicCompiler

    mod = _sample_cs_module()
    spec_str = json.dumps(_valid_cs_spec())
    res = run_headless_llm_synthesis(mod, llm_transport=lambda _m: spec_str, max_repairs=0, theme="dark", show_values=True)
    assert res["violations"] == () and res["audit"].passed is True
    assert "#0f172a" in res["compiled"].svg and "w=2u" in res["compiled"].svg

    ckt_p = tmp_path / "cs.ckt.json"
    ckt_p.write_text(json.dumps({
        "$schema": "cktir/v0.2", "module": "SYNTH_CS",
        "ports": {"vin": "in signal", "vout": "out signal", "VDD": "inout power", "VSS": "inout power"},
        "devices": {"R1": "res (VDD vout) value=10k", "M1": "nmos (vout vin VSS B=VSS) w=2u l=180n"},
    }), encoding="utf-8")
    (tmp_path / "cs.sketch.json").write_text(spec_str, encoding="utf-8")
    loaded = load_design(ckt_p).root
    assert loaded is not None
    comp = FlowSchematicCompiler(FlowConfig(engine="auto", theme="dark", label_style="verbose")).compile(loaded)
    assert "#0f172a" in comp.svg and "w=2u" in comp.svg
