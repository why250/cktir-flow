"""Unit tests for the canonical Layer A hierarchical subcircuit symbol engine."""
from __future__ import annotations

from cktir_flow.layer_a.subckt_symbol import (
    SubcktPinLayout,
    classify_subckt_pins,
    compute_subckt_geometry,
    detect_subckt_shape,
    render_subckt_symbol,
)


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
    """Inverter, buffer, and opamp/comparator detect iconic shapes with exact geometry<->render pin parity."""
    inv_lay = classify_subckt_pins(
        {"A": "in1", "Y": "out1", "VDD": "VDD", "VSS": "VSS"},
        module_name="inv_x1",
        power_rails={"VDD"},
        ground_rails={"VSS"},
    )
    assert inv_lay.shape == "inverter"
    assert detect_subckt_shape("buf_x2", ["IN"], [], ["OUT"], ["VDD"], ["VSS"]) == "buffer"

    op_lay = classify_subckt_pins(
        {"VINP": "vp", "VINN": "vn", "EN": "en", "VOUT": "vo", "VDD": "VDD", "VSS": "VSS"},
        module_name="ota_folded_cascode",
        power_rails={"VDD"},
        ground_rails={"VSS"},
    )
    assert op_lay.shape == "opamp"
    assert compute_subckt_geometry("XOP1", "ota_folded_cascode", op_lay).width > 0
    svg, pins, _bbox = render_subckt_symbol(300.0, 240.0, name="XOP1", module_name="ota_folded_cascode", layout=op_lay)
    assert pins["VDD"][1] < pins["VINP"][1] < pins["VSS"][1]
    assert pins["VINP"][0] < pins["VOUT"][0]
    assert "<polygon" in svg
    assert "+" in svg and "-" in svg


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
    svg, pins, _bbox = render_subckt_symbol(400.0, 300.0, name="XCTLE", module_name="serdes_rx_ctle_shunt_5g_w3_pdk", layout=SubcktPinLayout(left_inputs=("VIN_DIFF_P",), left_controls=("CTRL_GAIN_TRIM_0",), right_outputs=("VOUT_DIFF_P",), top_power=("AVDD_1P8",), bottom_ground_neg=("AVSS_1P8",), shape="rect"))
    assert geom_wide.left_divider_y is not None and "stroke-dasharray" in svg
    assert pins["VIN_DIFF_P"][1] < pins["CTRL_GAIN_TRIM_0"][1]
    assert pins["AVDD_1P8"][1] < pins["VIN_DIFF_P"][1] < pins["AVSS_1P8"][1]


def test_stdcell_left_in_right_out_heuristic_and_explicit_precedence() -> None:
    """SKY130 stdcells partition trailing positional or X/Y/Q output pins to right while preserving explicit overrides."""
    inv_pos = classify_subckt_pins(
        {"P1": "a_in", "P2": "VSS", "P3": "VSS", "P4": "VDD", "P5": "VDD", "P6": "y_out"},
        module_name="sky130_fd_sc_hd__inv_2",
        power_rails={"VDD"},
        ground_rails={"VSS"},
    )
    assert inv_pos.left_inputs == ("P1",)
    assert inv_pos.right_outputs == ("P6",)
    assert inv_pos.top_power == ("P4", "P5")
    assert inv_pos.bottom_ground_neg == ("P2", "P3")

    and_x = classify_subckt_pins(
        {"A": "in_a", "B": "in_b", "VPWR": "VDD", "VGND": "VSS", "X": "out_x"},
        module_name="sky130_fd_sc_hd__and2_1",
        power_rails={"VDD"},
        ground_rails={"VSS"},
    )
    assert and_x.left_inputs == ("A", "B")
    assert and_x.right_outputs == ("X",)
    assert and_x.top_power == ("VPWR",)
    assert and_x.bottom_ground_neg == ("VGND",)

    dff_pos = classify_subckt_pins(
        {"P1": "clk", "P2": "d", "P3": "rst_b", "P4": "VSS", "P5": "VSS", "P6": "VDD", "P7": "VDD", "P8": "q_out"},
        module_name="sky130_fd_sc_hd__dfrtp_1",
        power_rails={"VDD"},
        ground_rails={"VSS"},
    )
    assert dff_pos.left_inputs == ("P1", "P2", "P3")
    assert dff_pos.right_outputs == ("P8",)

    # Explicit port_directions precedence remains untouched
    explicit = classify_subckt_pins(
        {"P1": "a_in", "P6": "y_out", "VDD": "VDD", "VSS": "VSS"},
        module_name="sky130_fd_sc_hd__inv_2",
        power_rails={"VDD"},
        ground_rails={"VSS"},
        port_directions={"P1": "out", "P6": "in"},
    )
    assert explicit.right_outputs == ("P1",)
    assert explicit.left_inputs == ("P6",)


def test_symmetric_pa_pb_ap_an_and_dly_stdcell_classification() -> None:
    ind = classify_subckt_pins(
        {"pa": "outp", "pb": "outn", "ct": "vdd"},
        module_name="serdes_ind_oct",
        power_rails={"vdd"},
    )
    assert ind.left_inputs == ("pa",)
    assert ind.right_outputs == ("pb",)
    assert ind.top_power == ("ct",)

    var = classify_subckt_pins(
        {"ap": "tank_p", "an": "tank_n"},
        module_name="sky130_varactor_cell",
    )
    assert var.left_inputs == ("ap",)
    assert var.right_outputs == ("an",)

    dly = classify_subckt_pins(
        {"P1": "clk_in", "P2": "VSS", "P3": "VSS", "P4": "VDD", "P5": "VDD", "P6": "clk_dly"},
        module_name="sky130_fd_sc_hd__dlygate4sd3_1",
        power_rails={"VDD"},
        ground_rails={"VSS"},
    )
    assert dly.left_inputs == ("P1",)
    assert dly.right_outputs == ("P6",)
