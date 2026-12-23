"""Tests for PR-F3 (Wave 2A / Touchstone 2): Folded DeviceArray/InstanceArray/PortBus symbols on SAR_ADC_12bit."""
from __future__ import annotations

import cktir.model as _cktir_model
import pytest

if not hasattr(_cktir_model, "DeviceArray"):
    pytest.skip(
        "requires host cktir with CMOS DeviceArray/InstanceArray/PortBus contracts",
        allow_module_level=True,
    )

from cktir.model import Device, DeviceArray, Instance, InstanceArray, Module, Port, PortBus
from cktir.schematic import audit_svg_connectivity
from cktir.schematic.api import validate_geometry_plan

from cktir_flow.compiler import FlowSchematicCompiler
from cktir_flow.layer_a.bus import fold_module_arrays, is_vector_bus_name
from cktir_flow.layer_b import run_layer_b_pipeline


def _build_sar_adc_12bit_module() -> Module:
    """Construct a realistic 12-bit differential SAR ADC with expanded scalars + folded array descriptors."""
    ports: dict[str, Port] = {
        "VDD": Port("VDD", "inout", "power"),
        "VSS": Port("VSS", "inout", "ground"),
        "VINP": Port("VINP", "in", "signal"),
        "VINN": Port("VINN", "in", "signal"),
        "VREF": Port("VREF", "in", "bias"),
        "CLK": Port("CLK", "in", "clock"),
    }
    dout_members = tuple(f"DOUT<{i}>" for i in range(12))
    for dm in dout_members:
        ports[dm] = Port(dm, "out", "digital")

    devices: dict[str, Device] = {}
    cp_members: list[str] = []
    cn_members: list[str] = []
    for i in range(12):
        rp, rn = f"C_P<{i}>", f"C_N<{i}>"
        cp_members.append(rp)
        cn_members.append(rn)
        devices[rp] = Device(rp, "cap", "mim", {"P": "VTOP_P", "N": f"B_P<{i}>"}, value=f"{1 << i}f")
        devices[rn] = Device(rn, "cap", "mim", {"P": "VTOP_N", "N": f"B_N<{i}>"}, value=f"{1 << i}f")

    instances: dict[str, Instance] = {
        "XCOMP": Instance(
            "XCOMP", "STRONGARM_COMP",
            {"INP": "VTOP_P", "INN": "VTOP_N", "CLK": "CLK", "OUTP": "CMP_P", "OUTN": "CMP_N", "VDD": "VDD", "VSS": "VSS"},
        ),
        "XSAR_LOGIC": Instance(
            "XSAR_LOGIC", "SAR_CTRL_12B",
            {"INP": "CMP_P", "INN": "CMP_N", "CLK": "CLK", "CTRL_P": "CTRL_P<0:11>", "CTRL_N": "CTRL_N<0:11>", "DOUT": "DOUT<0:11>", "VDD": "VDD", "VSS": "VSS"},
        ),
    }
    swp_members: list[str] = []
    swn_members: list[str] = []
    for i in range(12):
        sp, sn = f"XSW_P<{i}>", f"XSW_N<{i}>"
        swp_members.append(sp)
        swn_members.append(sn)
        instances[sp] = Instance(sp, "DAC_SW", {"IN": "VINP", "VREF": "VREF", "SEL": f"CTRL_P<{i}>", "OUT": f"B_P<{i}>", "VDD": "VDD", "VSS": "VSS"})
        instances[sn] = Instance(sn, "DAC_SW", {"IN": "VINN", "VREF": "VREF", "SEL": f"CTRL_N<{i}>", "OUT": f"B_N<{i}>", "VDD": "VDD", "VSS": "VSS"})

    return Module(
        name="SAR_ADC_12bit",
        kind="mixed",
        ports=ports,
        devices=devices,
        instances=instances,
        port_buses=(PortBus("DOUT<0:11>", dout_members, "out", "digital"),),
        device_arrays=(
            DeviceArray("C_P<0:11>", "cap", "mim", tuple(cp_members), {"P": "VTOP_P", "N": "B_P<0:11>"}, value="1f", weight_mode="binary_weighted"),
            DeviceArray("C_N<0:11>", "cap", "mim", tuple(cn_members), {"P": "VTOP_N", "N": "B_N<0:11>"}, value="1f", weight_mode="binary_weighted"),
        ),
        instance_arrays=(
            InstanceArray("XSW_P<0:11>", "DAC_SW", tuple(swp_members), {"IN": "VINP", "VREF": "VREF", "SEL": "CTRL_P<0:11>", "OUT": "B_P<0:11>", "VDD": "VDD", "VSS": "VSS"}),
            InstanceArray("XSW_N<0:11>", "DAC_SW", tuple(swn_members), {"IN": "VINN", "VREF": "VREF", "SEL": "CTRL_N<0:11>", "OUT": "B_N<0:11>", "VDD": "VDD", "VSS": "VSS"}),
        ),
    )


def test_fold_module_arrays_collapses_scalars_into_compact_anchors() -> None:
    sar12 = _build_sar_adc_12bit_module()
    assert len(sar12.devices) == 24
    assert len(sar12.instances) == 26
    folded = fold_module_arrays(sar12)
    assert set(folded.devices) == {"C_P<0:11>", "C_N<0:11>"}
    assert set(folded.instances) == {"XSW_P<0:11>", "XSW_N<0:11>", "XCOMP", "XSAR_LOGIC"}
    assert "DOUT<0:11>" in folded.ports
    assert "DOUT<0>" not in folded.ports
    assert is_vector_bus_name("C_P<0:11>") and not is_vector_bus_name("M1")


def test_sar_adc_12bit_folded_compilation_passes_strict_zero_defects_and_geometry_plan() -> None:
    sar12 = _build_sar_adc_12bit_module()
    snap, compiled = run_layer_b_pipeline(sar12)

    assert compiled.metrics.device_count == 2
    assert compiled.metrics.instance_count == 4
    assert compiled.metrics.device_overlaps == 0
    assert compiled.metrics.wire_device_crossings == 0
    assert compiled.metrics.hard_gates_passed is True

    # Strict 0/0/0 array-anchor connectivity audit against the FULL expanded Module
    audit = audit_svg_connectivity(compiled, sar12)
    assert audit.passed is True, f"Folded array audit failed: {audit}"
    assert audit.opens == ()
    assert audit.shorts == ()
    assert audit.floating_ports == ()

    # Visual array badges & bus labels present in SVG
    assert "device-array-stack" in compiled.svg
    assert "subckt-array-stack" in compiled.svg
    assert "C_P&lt;0:11&gt;" in compiled.svg
    assert "XSW_P&lt;0:11&gt;" in compiled.svg

    # Versioned ModuleGeometryPlan validates cleanly against original expanded Module
    plan = FlowSchematicCompiler().compile_geometry(sar12)
    assert validate_geometry_plan(plan, sar12) == []
    assert {"C_P<0:11>", "C_N<0:11>", "XSW_P<0:11>", "XSW_N<0:11>", "XCOMP", "XSAR_LOGIC"} <= set(plan.placements)


def test_fold_module_arrays_pure_port_bus_wrapper_and_scalar_noop() -> None:
    bus_members = tuple(f"DATA<{i}>" for i in range(8))
    ports = {"VDD": Port("VDD", "inout", "power"), "VSS": Port("VSS", "inout", "ground")}
    for bm in bus_members:
        ports[bm] = Port(bm, "out", "digital")
    wrapper = Module(
        name="PURE_BUS_WRAPPER",
        kind="mixed",
        ports=ports,
        devices={},
        instances={"XCORE": Instance("XCORE", "CORE_8B", {"DATA": "DATA<0:7>", "VDD": "VDD", "VSS": "VSS"})},
        port_buses=(PortBus("DATA<0:7>", bus_members, "out", "digital"),),
    )
    folded = fold_module_arrays(wrapper)
    assert "DATA<0:7>" in folded.ports
    assert "DATA<0>" not in folded.ports

    # Unreferenced port bus or scalar-only module returns unchanged
    unref = Module(
        name="UNREF_BUS",
        kind="mixed",
        ports=ports,
        devices={"R1": Device("R1", "res", "", {"P": "VDD", "N": "VSS"}, value="1k")},
        instances={},
        port_buses=(PortBus("DATA<0:7>", bus_members, "out", "digital"),),
    )
    assert fold_module_arrays(unref) is unref

    scalar_only = Module(
        name="SCALAR_ONLY",
        kind="analog",
        ports={"VDD": Port("VDD", "inout", "power"), "VSS": Port("VSS", "inout", "ground")},
        devices={"R1": Device("R1", "res", "", {"P": "VDD", "N": "VSS"}, value="1k")},
        instances={},
    )
    assert fold_module_arrays(scalar_only) is scalar_only


def test_folded_array_allows_tier3_stubs_while_protecting_bus_signals() -> None:
    from cktir_flow.layer_b.p6_closure import _select_tier3_auto_stubs

    sar12 = _build_sar_adc_12bit_module()
    folded = fold_module_arrays(sar12)
    net_points = {
        "CLK": [(0.0, 0.0), (160.0, 0.0), (320.0, 0.0)],
        "B_P<0:11>": [(0.0, 40.0), (160.0, 40.0), (320.0, 40.0)],
        "DOUT<0:11>": [(0.0, 80.0), (160.0, 80.0), (320.0, 80.0)],
    }
    selected = _select_tier3_auto_stubs(
        folded,
        net_points,
        frozenset({"CLK", "B_P<0:11>", "DOUT<0:11>"}),
        {"VDD", "VSS"},
        protected_nets=frozenset({"B_P<0:11>"}),
        protect_vector_buses=True,
    )
    assert "CLK" in selected
    assert "B_P<0:11>" not in selected
    assert "DOUT<0:11>" not in selected
