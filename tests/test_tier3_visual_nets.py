"""Tests for PR-F2 (Wave 1B-1): 3-tier CMOS visual net stratification & tier1_distant_stubs."""
from __future__ import annotations

import dataclasses

import cktir.schematic as cktir_sch
import pytest

_LM = getattr(cktir_sch, "LayoutMetrics", None)
_HAS_TIER1_STUBS = _LM is not None and any(
    f.name == "tier1_distant_stubs" for f in dataclasses.fields(_LM)
)
if not _HAS_TIER1_STUBS:
    pytest.skip(
        "requires host cktir with LayoutMetrics.tier1_distant_stubs CMOS contract",
        allow_module_level=True,
    )
from cktir.model import Device, Module, Port
from cktir.schematic import audit_svg_connectivity

from cktir_flow.layer_b import run_layer_b_pipeline


def _build_5t_ota_module() -> Module:
    return Module(
        name="FIVE_T_OTA",
        kind="analog",
        ports={
            "VDD": Port("VDD", "inout", "power"),
            "VSS": Port("VSS", "inout", "ground"),
            "INP": Port("INP", "in", "signal"),
            "INN": Port("INN", "in", "signal"),
            "VBIAS": Port("VBIAS", "in", "bias"),
            "VOUT": Port("VOUT", "out", "signal"),
        },
        devices={
            "M1": Device("M1", "nmos", "lv", {"G": "INP", "D": "N_MIR", "S": "TAIL", "B": "VSS"}),
            "M2": Device("M2", "nmos", "lv", {"G": "INN", "D": "VOUT", "S": "TAIL", "B": "VSS"}),
            "M3": Device("M3", "pmos", "lv", {"G": "N_MIR", "D": "N_MIR", "S": "VDD", "B": "VDD"}),
            "M4": Device("M4", "pmos", "lv", {"G": "N_MIR", "D": "VOUT", "S": "VDD", "B": "VDD"}),
            "M5": Device("M5", "nmos", "lv", {"G": "VBIAS", "D": "TAIL", "S": "VSS", "B": "VSS"}),
        },
    )


def _build_clocked_cmos_bank_module() -> Module:
    devices: dict[str, Device] = {}
    for i in range(6):
        n_in = "IN" if i == 0 else f"N{i}"
        n_out = "OUT" if i == 5 else f"N{i + 1}"
        devices[f"MP{i}"] = Device(f"MP{i}", "pmos", "lv", {"G": "CLK", "D": n_out, "S": "VDD", "B": "VDD"})
        devices[f"MN{i}"] = Device(f"MN{i}", "nmos", "lv", {"G": n_in, "D": n_out, "S": "VSS", "B": "VSS"})
    return Module(
        name="CLOCKED_CMOS_BANK",
        kind="mixed",
        ports={
            "VDD": Port("VDD", "inout", "power"),
            "VSS": Port("VSS", "inout", "ground"),
            "CLK": Port("CLK", "in", "clock"),
            "IN": Port("IN", "in", "signal"),
            "OUT": Port("OUT", "out", "signal"),
        },
        devices=devices,
    )


def test_single_page_analog_ota_zero_tier1_stubs_and_tier2_micro_ties() -> None:
    mod = _build_5t_ota_module()
    snap, compiled = run_layer_b_pipeline(mod)
    assert compiled.metrics.hard_gates_passed is True
    assert compiled.metrics.tier1_distant_stubs == 0
    assert ("M3", "D", "G") in snap.tier2_micro_ties
    assert "VOUT" in snap.tier1_signal_nets
    assert audit_svg_connectivity(compiled, mod).passed is True


def test_clocked_cmos_bank_stubs_tier3_clock_without_tier1_penalty() -> None:
    mod = _build_clocked_cmos_bank_module()
    snap, compiled = run_layer_b_pipeline(mod)
    assert "CLK" in snap.tier3_stub_nets
    assert "CLK" in snap.declared_stub_nets
    assert compiled.metrics.tier1_distant_stubs == 0
    assert audit_svg_connectivity(compiled, mod).passed is True


def test_backward_compat_when_host_lacks_classify_visual_nets(monkeypatch) -> None:
    monkeypatch.setattr(cktir_sch, "classify_visual_nets", None, raising=False)
    mod = _build_5t_ota_module()
    snap, compiled = run_layer_b_pipeline(mod)
    assert snap.tier1_signal_nets == frozenset()
    assert snap.tier3_stub_nets == frozenset()
    assert compiled.metrics.hard_gates_passed is True


def test_tier2_micro_tie_diode_hook_routed_locally_with_zero_defects() -> None:
    from cktir.schematic import audit_svg_connectivity

    mod = _build_5t_ota_module()
    snap, compiled = run_layer_b_pipeline(mod)
    assert ("M3", "D", "G") in snap.tier2_micro_ties
    assert compiled.metrics.device_overlaps == 0
    assert compiled.metrics.wire_device_crossings == 0
    assert compiled.metrics.hard_gates_passed is True
    audit = audit_svg_connectivity(compiled, mod)
    assert audit.passed is True, f"5T OTA audit failed: {audit}"
    assert 'data-net="N_MIR"' in compiled.svg
    # Bulk ties (B==S on rails/missing B pin) never cause spurious defects
    assert ("M3", "B", "S") in snap.tier2_micro_ties
