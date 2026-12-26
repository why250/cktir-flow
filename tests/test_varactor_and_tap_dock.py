"""Regression tests for 3-terminal varactor rendering, folded single-pin closure, and topological tap dock."""
from __future__ import annotations

import xml.etree.ElementTree as ET

from cktir.model import Device, Module, Port

from cktir_flow import FlowConfig, FlowSchematicCompiler
from cktir_flow.layer_a import D4_FLIP_X, D4_ROT90, build_device_box, render_device_box
from cktir_flow.layer_a.primitives import render_device_symbol
from cktir_flow.layer_b.p4_side_dock import detect_tap_devices
from cktir_flow.layer_d import evaluate_compiled_schematic


def test_varactor_symbol_and_vco_ctrl_routing() -> None:
    """Varactor with P/N/CTRL renders CTRL pin distinctly and routes VCTRL without opens."""
    var = Device(ref="Cvar1", kind="cap", variant="sg13_hv_svaricap", pins={"P": "OUTP", "N": "OUTN", "CTRL": "VCTRL", "SUB": "SUB!"})
    box_rot = build_device_box(var, transform=D4_ROT90)
    sym_rot = render_device_box(box_rot, var, 200.0, 200.0)
    assert set(sym_rot.pins) == {"P", "N", "CTRL"}
    for pname, coord in box_rot.world_pin_coords(200.0, 200.0).items():
        assert sym_rot.pins[pname] == coord

    box_flip = build_device_box(var, transform=D4_FLIP_X)
    sym_flip = render_device_box(box_flip, var, 120.0, 120.0)
    assert sym_flip.pins["CTRL"] == (154.0, 120.0)

    sym_prim = render_device_symbol(var, 160.0, 160.0, horizontal=True, flip_x=True)
    assert sym_prim.pins["CTRL"] == (160.0, 126.0)

    mod = Module(
        name="var_vco",
        kind="subckt",
        ports={
            "VDD": Port("VDD", "inout"),
            "GND": Port("GND", "inout"),
            "VCTRL": Port("VCTRL", "in"),
            "OUTP": Port("OUTP", "out"),
            "OUTN": Port("OUTN", "out"),
        },
        devices={
            "M1": Device("M1", "nmos", "lv", {"D": "OUTP", "G": "OUTN", "S": "GND", "B": "GND"}),
            "M2": Device("M2", "nmos", "lv", {"D": "OUTN", "G": "OUTP", "S": "GND", "B": "GND"}),
            "L1": Device("L1", "ind", "std", {"P": "VDD", "N": "OUTP"}),
            "L2": Device("L2", "ind", "std", {"P": "VDD", "N": "OUTN"}),
            "C1": Device("C1", "cap", "varicap", {"P": "OUTP", "N": "OUTN", "CTRL": "VCTRL"}),
            "C2": Device("C2", "cap", "varicap", {"P": "OUTP", "N": "OUTN", "CTRL": "VCTRL"}),
        },
    )
    compiled = FlowSchematicCompiler().compile(mod)
    report = evaluate_compiled_schematic(compiled, mod)
    assert compiled.metrics.hard_gates_passed
    assert report.hard_gates.connectivity_opens == 0
    assert report.hard_gates.floating_ports == 0


def test_folded_single_pin_non_rail_net_closure() -> None:
    """Parallel-folded resistors sharing an implicit bulk bias net close with zero SVS opens."""
    mod = Module(
        name="folded_well_bias",
        kind="subckt",
        ports={
            "VDD": Port("VDD", "inout"),
            "GND": Port("GND", "inout"),
            "IN": Port("IN", "in"),
            "OUT": Port("OUT", "out"),
        },
        devices={
            "M1": Device("M1", "pmos", "lv", {"D": "OUT", "G": "IN", "S": "VDD", "B": "NW"}),
            "M2": Device("M2", "nmos", "lv", {"D": "OUT", "G": "IN", "S": "GND", "B": "GND"}),
            "Rtap1": Device("Rtap1", "res", "tap", {"P": "VDD", "N": "NW"}),
            "Rtap2": Device("Rtap2", "res", "tap", {"P": "VDD", "N": "NW"}),
        },
    )
    # Test directly with tap dock disabled so parallel-fold postprocess closes the 1-pin net
    compiled = FlowSchematicCompiler(FlowConfig(isolate_tap_devices=False)).compile(mod)
    assert compiled.metrics.hard_gates_passed
    report = evaluate_compiled_schematic(compiled, mod)
    assert report.hard_gates.connectivity_opens == 0


def test_topological_tap_dock_and_port_closure() -> None:
    """Substrate/well tap resistors isolate into dock while divider/signal resistors stay in core."""
    mod = Module(
        name="amp_with_taps_and_divider",
        kind="subckt",
        ports={
            "VDD": Port("VDD", "inout"),
            "GND": Port("GND", "inout"),
            "SUB!": Port("SUB!", "inout"),
            "IN": Port("IN", "in"),
            "OUT": Port("OUT", "out"),
        },
        devices={
            "M1": Device("M1", "pmos", "lv", {"D": "OUT", "G": "IN", "S": "VDD", "B": "NW"}),
            "M2": Device("M2", "nmos", "lv", {"D": "OUT", "G": "IN", "S": "GND", "B": "SUB!"}),
            # Signal resistive divider on VDIV must NOT be classified as taps
            "Rdiv1": Device("Rdiv1", "res", "std", {"P": "VDD", "N": "VDIV"}),
            "Rdiv2": Device("Rdiv2", "res", "std", {"P": "VDIV", "N": "GND"}),
            "M3": Device("M3", "nmos", "lv", {"D": "OUT", "G": "VDIV", "S": "GND", "B": "SUB!"}),
            # True substrate/well taps
            "RR1": Device("RR1", "res", "tap", {"P": "VDD", "N": "NW"}),
            "RR2": Device("RR2", "res", "tap", {"P": "VDD", "N": "NW"}),
            "RR3": Device("RR3", "res", "tap", {"P": "GND", "N": "SUB!"}),
            "RR4": Device("RR4", "res", "tap", {"P": "GND", "N": "SUB!"}),
        },
    )
    tap_refs, tap_ports = detect_tap_devices(mod)
    assert tap_refs == frozenset({"RR1", "RR2", "RR3", "RR4"})
    assert tap_ports == frozenset({"SUB!"})

    from cktir_flow.config import FlowConfig
    compiled = FlowSchematicCompiler(FlowConfig(engine="p1p7")).compile(mod)
    assert compiled.metrics.hard_gates_passed
    root = ET.fromstring(compiled.svg)
    assert any("tap-dock" in el.attrib.get("class", "") for el in root.iter())
    report = evaluate_compiled_schematic(compiled, mod)
    assert report.hard_gates.connectivity_opens == 0
    assert report.hard_gates.floating_ports == 0
