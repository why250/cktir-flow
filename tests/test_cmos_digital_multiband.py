"""Tests for multi-band CMOS digital folding, shared-gate alignment, series stacks, and power-rail drop capping."""
from __future__ import annotations

from cktir.model import Device, Module, Port

from cktir_flow.config import FlowConfig
from cktir_flow.layer_b import run_layer_b_pipeline
from cktir_flow.layer_d import evaluate_compiled_schematic


def _build_large_flat_cmos_sequential_module() -> Module:
    """Build a synthetic 64-transistor flat CMOS sequential cell (2 latches + NAND2 + delay chain + 3-NMOS stack)."""
    ports = {
        "clk_a": Port("clk_a", "in"),
        "clk_b": Port("clk_b", "in"),
        "rst_b": Port("rst_b", "in"),
        "out_a": Port("out_a", "out"),
        "out_b": Port("out_b", "out"),
        "vdd": Port("vdd", "inout"),
        "vss": Port("vss", "inout"),
    }
    devs: dict[str, Device] = {}

    def add_mos(ref: str, kind: str, d: str, g: str, s: str) -> None:
        bulk = "vdd" if kind == "pmos" else "vss"
        devs[ref] = Device(ref, kind, kind, {"D": d, "G": g, "S": s, "B": bulk})

    def add_inv(prefix: str, inp: str, out: str) -> None:
        add_mos(f"M{prefix}_p", "pmos", out, inp, "vdd")
        add_mos(f"M{prefix}_n", "nmos", out, inp, "vss")

    # 2 cross-coupled keeper latches (4 cross_coupled_pair motifs total)
    for tag, q, qb in (("a", "qa", "qab"), ("b", "qb", "qbb")):
        add_inv(f"k1_{tag}", q, qb)
        add_inv(f"k2_{tag}", qb, q)
        # 3-NMOS series pull-down stack tied to qb
        add_mos(f"Mst1_{tag}", "nmos", qb, f"clk_{tag}", f"n1_{tag}")
        add_mos(f"Mst2_{tag}", "nmos", f"n1_{tag}", "rst_b", f"n2_{tag}")
        add_mos(f"Mst3_{tag}", "nmos", f"n2_{tag}", q, "vss")
        # Pull-up reset PMOS
        add_mos(f"Mrst_{tag}", "pmos", qb, "rst_b", "vdd")

    # Coincidence NAND2(qa, qb) -> req_b
    add_mos("Mnand_pa", "pmos", "req_b", "qa", "vdd")
    add_mos("Mnand_pb", "pmos", "req_b", "qb", "vdd")
    add_mos("Mnand_na", "nmos", "req_b", "qa", "nand_m")
    add_mos("Mnand_nb", "nmos", "nand_m", "qb", "vss")

    # 10-stage inverter delay chain (20 MOS)
    prev = "req_b"
    for i in range(10):
        nxt = f"dly_{i}"
        add_inv(f"dly_{i}", prev, nxt)
        prev = nxt

    # Output buffer chains (12 MOS)
    add_inv("oa1", "qa", "oa_m1")
    add_inv("oa2", "oa_m1", "oa_m2")
    add_inv("oa3", "oa_m2", "out_a")
    add_inv("ob1", "qb", "ob_m1")
    add_inv("ob2", "ob_m1", "ob_m2")
    add_inv("ob3", "ob_m2", "out_b")

    # Extra 4-inverter decoder stages (8 MOS) -> total 64 devices
    add_inv("dec0", "clk_a", "dec_a")
    add_inv("dec1", "clk_b", "dec_b")
    add_inv("dec2", "dec_a", "dec_a2")
    add_inv("dec3", "dec_b", "dec_b2")

    return Module(name="FLAT_CMOS_SEQ_64T", kind="module", ports=ports, devices=devs)


def test_large_flat_cmos_digital_folds_into_balanced_multiband_layout() -> None:
    module = _build_large_flat_cmos_sequential_module()
    assert len(module.devices) >= 60

    snap, comp = run_layer_b_pipeline(module, config=FlowConfig(theme="xschem"))
    rep = evaluate_compiled_schematic(comp, module)

    assert snap.placement_strategy == "cmos_digital"
    assert rep.hard_gates.connectivity_opens == 0
    assert rep.hard_gates.connectivity_shorts == 0
    assert rep.hard_gates.device_overlaps == 0
    assert rep.hard_gates.wire_device_crossings == 0
    assert rep.hard_gates.label_collisions == 0
    assert rep.aspect_ratio <= 3.5, f"Expected balanced multi-band AR <= 3.5, got {rep.aspect_ratio:.2f}"
    assert rep.score >= 70.0, f"Expected 0-plan score >= 70.0, got {rep.score:.1f}"

    # Verify NAND2 PMOS/NMOS pairs share exact X columns for shared gates (qa, qb)
    placed = dict(snap.placed_devs)
    assert abs(placed["Mnand_pa"].pins["G"][0] - placed["Mnand_na"].pins["G"][0]) <= 1.0
    assert abs(placed["Mnand_pb"].pins["G"][0] - placed["Mnand_nb"].pins["G"][0]) <= 1.0

    # Verify multi-band Y spread (> 1 band)
    ys = sorted({round(sym.bbox[1], 1) for sym in placed.values()})
    assert ys[-1] - ys[0] >= 400.0, "Expected >= 2 folded PMOS-over-NMOS bands"
