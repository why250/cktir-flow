"""Unit tests for Milestone M2 Track PR-M2-A (priors, SCHEMA_ERROR recovery, frozen label overrides)."""
from __future__ import annotations

import builtins
from typing import Any

import pytest
from cktir.parser import parse_design_dict
from cktir.schematic import audit_svg_connectivity

from cktir_flow.sketch import (
    BranchSpec,
    MarkerSpec,
    RailSpec,
    RouteSpec,
    SketchSpec,
    StubSpec,
    apply_label_overrides,
    extract_synthesis_priors,
    render_sketch_svg,
    sketch_spec_from_dict,
    synthesize_sketch_loop,
)


def _sample_rc_amp_module():
    doc = {
        "$schema": "cktir/v0.2",
        "module": "M2A_AMP",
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
            "R1": "res (vout n_rc) r=10k",
            "C1": "cap (n_rc VSS) c=2pF",
        },
    }
    mod = parse_design_dict(doc).root
    mod.semantics = {
        "rails": {"power": ["VDD"], "ground": ["VSS"]},
        "blocks": [{"name": "cs_stage", "devices": ["M1", "M2"]}],
        "signal_paths": [["vin", "vout"]],
        "feedback_nets": ["n_rc"],
        "matching": [["M1", "M2"]],
        "intent_notes": ["Common-source amplifier with RC load"],
    }
    return mod


def test_extract_synthesis_priors_exposes_devices_visual_tiers_and_semantics() -> None:
    mod = _sample_rc_amp_module()
    priors = extract_synthesis_priors(mod)

    assert set(priors["devices"].keys()) == {"M1", "M2", "R1", "C1"}
    assert priors["devices"]["M1"]["kind"] == "nmos"
    assert priors["devices"]["M1"]["pins"]["G"] == "vin"
    assert priors["devices"]["M1"]["value"] == ""
    assert priors["devices"]["R1"]["value"] == "10k"
    assert priors["devices"]["C1"]["value"] == "2pF"

    assert "tier1_signal" in priors["visual_tiers"]
    assert "tier2_micro_ties" in priors["visual_tiers"]
    assert "tier3_stub" in priors["visual_tiers"]
    from cktir.schematic import api as _cktir_api

    if hasattr(_cktir_api, "classify_visual_nets"):
        assert "VDD" in priors["visual_tiers"]["tier3_stub"]
    else:
        assert "vb" in priors["visual_tiers"]["tier3_stub"]
    assert "vout" in priors["visual_tiers"]["tier1_signal"]
    assert priors["ports"]["vb"] == "bias_in"

    assert priors["semantics"]["blocks"] == [{"name": "cs_stage", "devices": ["M1", "M2"]}]
    assert priors["semantics"]["signal_paths"] == [["vin", "vout"]]
    assert priors["semantics"]["feedback_nets"] == ["n_rc"]
    assert priors["semantics"]["intent_notes"] == ["Common-source amplifier with RC load"]


def test_extract_synthesis_priors_cktir_4_1_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    mod = _sample_rc_amp_module()
    real_import = builtins.__import__

    def _blocking_import(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "cktir.schematic.api":
            raise ImportError("simulated cktir 4.1.0 without classify_visual_nets")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _blocking_import)
    priors = extract_synthesis_priors(mod)
    assert "vb" in priors["visual_tiers"]["tier3_stub"]
    assert "vout" in priors["visual_tiers"]["tier1_signal"]
    assert priors["devices"]["R1"]["value"] == "10k"


def test_synthesize_sketch_loop_recovers_from_schema_error() -> None:
    doc = {
        "$schema": "cktir/v0.2",
        "module": "M2A_CS",
        "ports": {"vin": "in signal", "vout": "out signal", "vb": "in signal", "VDD": "inout power", "VSS": "inout power"},
        "devices": {
            "M1": "nmos (vout vin VSS B=VSS) w=2u l=180n",
            "M2": "pmos (vout vb VDD B=VDD) w=4u l=180n",
        },
    }
    mod = parse_design_dict(doc).root
    valid_spec = SketchSpec(
        module_name="M2A_CS",
        branches=(BranchSpec("main", ("M2", "M1"), axis_x=100, top_y=60, gap=20),),
        rails=(RailSpec("VDD", "power", y=20, x_span=(60, 140), marker_x=100, taps=(("M2", "S"),)),),
        routes=(RouteSpec("vout", "direct", a=("M2", "D"), b=("M1", "D")),),
        stubs=(
            StubSpec("M1", "G", "vin", "left", 20),
            StubSpec("M2", "G", "vb", "left", 20),
            StubSpec("M1", "D", "vout", "right", 30),
        ),
        markers=(MarkerSpec("M1", "S", "VSS", "ground", "down", 10),),
    )

    seen_payloads: list[dict[str, Any]] = []

    def _transport(payload: dict[str, Any]) -> Any:
        seen_payloads.append(payload)
        if payload["attempt"] == 0:
            # Missing required module_name key -> triggers SCHEMA_ERROR
            return {"branches": [{"id": "bad"}]}
        return valid_spec

    lock, compiled, viols = synthesize_sketch_loop(mod, _transport, max_repairs=2)
    assert viols == ()
    assert len(seen_payloads) == 2
    assert seen_payloads[1]["violations"][0]["code"] == "SCHEMA_ERROR"
    assert audit_svg_connectivity(compiled, mod).passed is True

    # Also verify sketch_spec_from_dict preserves RouteSpec.label
    parsed = sketch_spec_from_dict({"module_name": "M2A_CS", "routes": [{"net": "vout", "kind": "direct", "label": True}]})
    assert parsed.routes[0].label is True

    # Frozen-topology label overrides preserve all non-label geometry bit-identically
    updated = apply_label_overrides(
        lock,
        {
            "M1": (135, 130),
            "M2": {"x": 140, "y": 65, "anchor": "start"},
        },
    )
    assert updated.elements == lock.elements
    assert updated.wires == lock.wires
    assert updated.stubs == lock.stubs
    assert updated.markers == lock.markers
    assert updated.rails == lock.rails
    assert updated.junctions == lock.junctions
    assert updated.implicit_ties == lock.implicit_ties

    by_owner = {lb.owner: lb for lb in updated.labels}
    assert (by_owner["M1"].x, by_owner["M1"].y) == (135, 130)
    assert (by_owner["M2"].x, by_owner["M2"].y, by_owner["M2"].anchor) == (140, 65, "start")
    assert by_owner["M1"].bbox != (0, 0, 0, 0)
    compiled_ov = render_sketch_svg(mod, updated)
    assert audit_svg_connectivity(compiled_ov, mod).passed is True
