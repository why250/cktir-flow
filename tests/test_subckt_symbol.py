"""Unit tests for the canonical Layer A hierarchical subcircuit symbol engine."""
from __future__ import annotations

from cktir.model import Instance, Module, Port

from cktir_flow.layer_a.box import build_instance_box
from cktir_flow.layer_a.primitives import draw_subckt_block
from cktir_flow.layer_a.subckt_symbol import (
    SubcktPinLayout,
    classify_subckt_pins,
    compute_subckt_geometry,
    detect_subckt_shape,
)
from cktir_flow.layer_a.symbols import render_instance_box


def test_five_bucket_semantic_pin_classification() -> None:
    """Positive supplies top, negative/ground bottom, inputs left-upper, controls left-lower, outputs right."""
    bindings = {
        "AVDD": "VDD",
        "DVDD": "VDD_DIG",
        "AVSS": "VSS",
        "VEE": "VEE",
        "INP": "vip",
        "INN": "vin",
        "CLK": "clk_in",
        "EN": "en_blk",
        "RST_B": "rst_n",
        "TRIM0": "trim_0",
        "VOUTP": "vop",
        "VOUTN": "von",
    }
    layout = classify_subckt_pins(
        bindings,
        module_name="diff_pga_stage",
        power_rails={"VDD", "VDD_DIG"},
        ground_rails={"VSS", "VEE"},
    )
    assert list(layout.top_power) == ["AVDD", "DVDD"]
    assert list(layout.bottom_ground_neg) == ["AVSS", "VEE"]
    assert list(layout.left_inputs) == ["INP", "INN", "CLK"]
    assert list(layout.left_controls) == ["EN", "RST_B", "TRIM0"]
    assert list(layout.right_outputs) == ["VOUTP", "VOUTN"]
    assert layout.shape == "rect"


def test_signal_pins_tied_to_rails_and_bus_indexed_suffixes() -> None:
    """Explicit signal pins tied to rails stay on signal sides; bus-indexed _O/_I pins classify cleanly."""
    bindings = {
        "VDD": "VDD",
        "VSS": "VSS",
        "D_IN": "VDD",
        "EN_VREF_Z[0]": "n_en",
        "VSS_O[0]": "n_vss_o",
        "VCM_O[0]": "n_vcm_o",
        "CLK": "clk_main",
        "CLK_COMP": "clk_c",
    }
    layout = classify_subckt_pins(
        bindings,
        module_name="sar_seq_stage",
        power_rails={"VDD"},
        ground_rails={"VSS"},
    )
    assert list(layout.top_power) == ["VDD"]
    assert list(layout.bottom_ground_neg) == ["VSS"]
    assert "D_IN" in layout.left_inputs
    assert "CLK" in layout.left_inputs
    assert "EN_VREF_Z[0]" in layout.left_controls
    assert set(layout.right_outputs) == {"VSS_O[0]", "VCM_O[0]", "CLK_COMP"}


def test_logic_controller_bit_bus_outputs_vs_dac_inputs() -> None:
    """Bit-control buses are outputs on LOGIC/FSM drivers and control/signal inputs on CDAC/MUX blocks."""
    bindings = {
        "VDD": "VDD",
        "VSS": "VSS",
        "CLK": "clk",
        "B_P0": "bp0",
        "B_N0": "bn0",
        "DONE": "done",
    }
    logic_layout = classify_subckt_pins(bindings, module_name="SAR_LOGIC_8B", power_rails={"VDD"}, ground_rails={"VSS"})
    cdac_layout = classify_subckt_pins(bindings, module_name="CDAC_ARRAY_8B", power_rails={"VDD"}, ground_rails={"VSS"})
    assert "B_P0" in logic_layout.right_outputs and "B_N0" in logic_layout.right_outputs
    assert "B_P0" not in cdac_layout.right_outputs and "B_N0" not in cdac_layout.right_outputs


def test_iconic_shape_detection_and_geometry_parity() -> None:
    """Inverter, buffer, and opamp/comparator detect iconic shapes with exact box<->render pin parity."""
    # Inverter
    inv_lay = classify_subckt_pins(
        {"A": "in1", "Y": "out1", "VDD": "VDD", "VSS": "VSS"},
        module_name="inv_x1",
        power_rails={"VDD"},
        ground_rails={"VSS"},
    )
    assert inv_lay.shape == "inverter"
    assert detect_subckt_shape("buf_x2", ["IN"], [], ["OUT"], ["VDD"], ["VSS"]) == "buffer"

    # Op-amp with differential inputs, control bias, single output, and rails
    op_inst = Instance(
        name="XOP1",
        module_name="ota_folded_cascode",
        pin_bindings={
            "VINP": "vp",
            "VINN": "vn",
            "EN": "en",
            "VOUT": "vo",
            "VDD": "VDD",
            "VSS": "VSS",
        },
    )
    mod = Module(
        name="tb",
        ports={"vp": Port(name="vp", direction="in"), "vo": Port(name="vo", direction="out")},
        instances={"XOP1": op_inst},
    )
    box = build_instance_box(
        op_inst,
        power_rails={"VDD"},
        ground_rails={"VSS"},
        module_ports=mod.ports,
    )
    assert box.shape == "opamp"
    sym = render_instance_box(box, op_inst, 300.0, 240.0)
    assert sym.pins == {pt.name: (300.0 + pt.local_dx, 240.0 + pt.local_dy) for pt in box.pins}
    assert sym.pins["VDD"][1] < sym.pins["VINP"][1] < sym.pins["VSS"][1]
    assert sym.pins["VINP"][0] < sym.pins["VOUT"][0]
    assert "<polygon" in sym.svg
    assert "+" in sym.svg and "-" in sym.svg


def test_grouped_rect_control_divider_and_adaptive_width() -> None:
    """Grouped rect emits visual divider between inputs and controls and expands width for long labels."""
    geom_narrow = compute_subckt_geometry(
        "X1",
        "blk",
        SubcktPinLayout(
            left_inputs=("A",),
            left_controls=("EN",),
            right_outputs=("Y",),
            top_power=("VDD",),
            bottom_ground_neg=("VSS",),
            shape="rect",
        ),
    )
    geom_wide = compute_subckt_geometry(
        "XCTLE",
        "serdes_rx_ctle_shunt_5g_w3_pdk",
        SubcktPinLayout(
            left_inputs=("VIN_DIFF_P",),
            left_controls=("CTRL_GAIN_TRIM_0",),
            right_outputs=("VOUT_DIFF_P",),
            top_power=("AVDD_1P8",),
            bottom_ground_neg=("AVSS_1P8",),
            shape="rect",
        ),
    )
    assert geom_wide.width > geom_narrow.width
    sym = draw_subckt_block(
        400.0,
        300.0,
        name="XCTLE",
        module_name="serdes_rx_ctle_shunt_5g_w3_pdk",
        ports=["VIN_DIFF_P", "CTRL_GAIN_TRIM_0", "VOUT_DIFF_P", "AVDD_1P8", "AVSS_1P8"],
        left_ports=["VIN_DIFF_P"],
        left_controls=["CTRL_GAIN_TRIM_0"],
        right_ports=["VOUT_DIFF_P"],
        top_ports=["AVDD_1P8"],
        bottom_ports=["AVSS_1P8"],
        shape="rect",
    )
    assert geom_wide.left_divider_y is not None and "stroke-dasharray" in sym.svg
    assert sym.pins["VIN_DIFF_P"][1] < sym.pins["CTRL_GAIN_TRIM_0"][1]
    assert sym.pins["AVDD_1P8"][1] < sym.pins["VIN_DIFF_P"][1] < sym.pins["AVSS_1P8"][1]
