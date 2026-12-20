"""v0.21 regression tests for C1 (p6_ports + post-wrap MILP), C2 (motif ordering), C3 (CMOS comb), and C4 (inter-band cuts)."""
from __future__ import annotations

from pathlib import Path

from cktir.model import Device, Module, Port
from cktir.motifs import Motif

from cktir_flow.compiler import FlowSchematicCompiler
from cktir_flow.config import FlowConfig
from cktir_flow.layer_b.p4_cmos_comb import is_pure_cmos_combinational
from cktir_flow.layer_c.corridor_expand import refine_inter_band_assignment
from cktir_flow.layer_c.motif_order import order_motifs_by_signal_flow


def _make_cmos_comb_chain(stages: int = 6) -> Module:
    """Build a pure CMOS combinational inverter/buffer chain (2*stages MOSFETs, 100% shared gates)."""
    ports = {
        "VDD": Port("VDD", "inout"),
        "VSS": Port("VSS", "inout"),
        "IN": Port("IN", "in"),
        "OUT": Port("OUT", "out"),
    }
    devs: dict[str, Device] = {}
    for i in range(stages):
        g_net = "IN" if i == 0 else f"n{i}"
        d_net = "OUT" if i == stages - 1 else f"n{i + 1}"
        devs[f"MP{i}"] = Device(f"MP{i}", "pmos", "", {"D": d_net, "G": g_net, "S": "VDD", "B": "VDD"})
        devs[f"MN{i}"] = Device(f"MN{i}", "nmos", "", {"D": d_net, "G": g_net, "S": "VSS", "B": "VSS"})
    return Module("CMOS_COMB_CHAIN", ports=ports, devices=devs)


def _make_analog_mirror_bank(branches: int = 6) -> Module:
    """Build a pure-MOSFET analog bias bank with diode-connected mirrors (must NOT trigger CMOS combinational)."""
    ports = {
        "VDD": Port("VDD", "inout"),
        "VSS": Port("VSS", "inout"),
        "IREF": Port("IREF", "in"),
    }
    devs: dict[str, Device] = {
        "MP0": Device("MP0", "pmos", "", {"D": "VBP", "G": "VBP", "S": "VDD", "B": "VDD"}),
        "MN0": Device("MN0", "nmos", "", {"D": "VBN", "G": "VBN", "S": "VSS", "B": "VSS"}),
    }
    for i in range(1, branches + 1):
        devs[f"MP{i}"] = Device(f"MP{i}", "pmos", "", {"D": f"o{i}", "G": "VBP", "S": "VDD", "B": "VDD"})
        devs[f"MN{i}"] = Device(f"MN{i}", "nmos", "", {"D": f"o{i}", "G": "VBN", "S": "VSS", "B": "VSS"})
    return Module("ANALOG_MIRROR_BANK", ports=ports, devices=devs)


def test_c1_p6_closure_split_and_post_wrap_milp_flag() -> None:
    """C1: p6_closure.py stays well under 560 lines after p6_ports extraction and FlowConfig exposes toggle."""
    p6_path = Path(__file__).resolve().parents[1] / "src/cktir_flow/layer_b/p6_closure.py"
    lines = p6_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) <= 560, f"Expected p6_closure.py <= 560 lines, got {len(lines)}"
    assert FlowConfig().enable_post_wrap_milp is True
    assert FlowConfig(enable_post_wrap_milp=False).enable_post_wrap_milp is False


def test_c2_order_motifs_by_signal_flow_deterministic() -> None:
    """C2: order_motifs_by_signal_flow orders chained motifs from input stage to output stage deterministically."""
    ports = {
        "VDD": Port("VDD", "inout"),
        "VSS": Port("VSS", "inout"),
        "VIN": Port("VIN", "in"),
        "VOUT": Port("VOUT", "out"),
    }
    devs = {
        # Stage 2 (output)
        "M5": Device("M5", "nmos", "", {"D": "VOUT", "G": "mid2", "S": "tail2", "B": "VSS"}),
        "M6": Device("M6", "nmos", "", {"D": "VOUT", "G": "mid2", "S": "tail2", "B": "VSS"}),
        # Stage 0 (input)
        "M1": Device("M1", "nmos", "", {"D": "mid1", "G": "VIN", "S": "tail0", "B": "VSS"}),
        "M2": Device("M2", "nmos", "", {"D": "mid1", "G": "VIN", "S": "tail0", "B": "VSS"}),
        # Stage 1 (middle)
        "M3": Device("M3", "nmos", "", {"D": "mid2", "G": "mid1", "S": "tail1", "B": "VSS"}),
        "M4": Device("M4", "nmos", "", {"D": "mid2", "G": "mid1", "S": "tail1", "B": "VSS"}),
    }
    mod = Module("THREE_STAGE_AMP", ports=ports, devices=devs)
    m_out = Motif(kind="diff_pair", devices=("M5", "M6"), nets={"tail": "tail2"})
    m_in = Motif(kind="diff_pair", devices=("M1", "M2"), nets={"tail": "tail0"})
    m_mid = Motif(kind="diff_pair", devices=("M3", "M4"), nets={"tail": "tail1"})

    ordered = order_motifs_by_signal_flow(
        mod,
        [m_out, m_mid, m_in],
        col_map={"M1": 0, "M2": 0, "M3": 1, "M4": 1, "M5": 2, "M6": 2},
        all_rails={"VDD", "VSS"},
    )
    assert [m.devices for m in ordered] == [("M1", "M2"), ("M3", "M4"), ("M5", "M6")]


def test_c3_pure_cmos_combinational_detection_placement_and_opt_out() -> None:
    """C3: Pure CMOS combinational cells use gate-aligned PMOS-over-NMOS placement; analog banks are excluded."""
    comb_mod = _make_cmos_comb_chain(stages=8)  # 16 MOSFETs -> wraps into 2 bands
    analog_mod = _make_analog_mirror_bank(branches=6)  # 14 MOSFETs with diode mirrors

    assert is_pure_cmos_combinational(comb_mod, ()) is True
    assert is_pure_cmos_combinational(analog_mod, ()) is False

    snap_on, res_on = FlowSchematicCompiler().compile_with_snapshot(comb_mod, solver="flow")
    assert snap_on.placement_strategy == "cmos_combinational"
    assert res_on.metrics.hard_gates_passed
    assert res_on.metrics.device_overlaps == 0

    # Verify determinism
    _, res_on2 = FlowSchematicCompiler().compile_with_snapshot(comb_mod, solver="flow")
    assert res_on.svg == res_on2.svg

    # Verify opt-out restores general analog strategy
    snap_off, res_off = FlowSchematicCompiler(
        FlowConfig(enable_cmos_combinational_placer=False)
    ).compile_with_snapshot(comb_mod, solver="flow")
    assert snap_off.placement_strategy != "cmos_combinational"
    assert res_off.metrics.hard_gates_passed


def test_c4_refine_inter_band_assignment_reduces_inter_band_cuts() -> None:
    """C4: Inter-band swap/move refinement groups strongly coupled clusters into the same band."""
    devs = {
        "R1": Device("R1", "res", "", {"P": "netA", "N": "netA2"}),
        "R2": Device("R2", "res", "", {"P": "netA", "N": "netA2"}),
        "R3": Device("R3", "res", "", {"P": "netB", "N": "netB2"}),
        "R4": Device("R4", "res", "", {"P": "netB", "N": "netB2"}),
    }
    mod = Module("TWO_PAIRS", ports={}, devices=devs)
    # Initial bands intentionally split coupled pairs (R1,R2) and (R3,R4) across bands
    cl1 = (0.0, 100.0, ["d:R1"])
    cl2 = (150.0, 250.0, ["d:R2"])
    cl3 = (300.0, 400.0, ["d:R3"])
    cl4 = (450.0, 550.0, ["d:R4"])
    init_bands = [[cl1, cl3], [cl2, cl4]]

    refined = refine_inter_band_assignment(init_bands, mod, rails=set(), target_w=300.0)
    assert len(refined) == 2
    band_sets = [{k for _, _, mems in b for k in mems} for b in refined]
    assert {"d:R1", "d:R2"} in band_sets
    assert {"d:R3", "d:R4"} in band_sets
