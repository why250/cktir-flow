#!/usr/bin/env python3
"""Evaluate the relational sketch micro-kernel on 12 non-blind canonical analog/RF touchstones."""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any

from cktir import audit_svg_connectivity, parse_design_dict
from cktir.model import Module

from cktir_flow.sketch import (
    BranchSpec,
    MarkerSpec,
    MirrorSpec,
    PlaceSpec,
    RailSpec,
    RouteSpec,
    SketchGeometryLock,
    SketchSpec,
    StubSpec,
    audit_sketch_aesthetics,
    compute_sketch_area_utilization,
    render_from_lockfile,
    synthesize_sketch_loop,
)
from cktir_flow.sketch.labels import count_label_collisions

TOUCHSTONE_NAMES: tuple[str, ...] = (
    "current_mirror",
    "ota_5t",
    "folded_cascode_ota",
    "ahuja_ota",
    "miller_ota_rz",
    "strongarm_comp",
    "bandgap_startup",
    "sg13g2_lc_vco",
    "sg13g2_loop_filter",
    "sky130_ctle_5g",
    "sky130_ldo_hv18",
    "sar_subblock",
)


def _mod(name: str, ports: dict[str, str], devices: dict[str, str]) -> Module:
    res = parse_design_dict({"$schema": "cktir/v0.2", "module": name, "ports": ports, "devices": devices})
    assert res.ok, [d.to_dict() for d in res.diagnostics]
    return res.root


def build_touchstone_cases() -> list[tuple[str, Module, SketchSpec]]:
    """Return 12 non-blind canonical analog/RF touchstones (Module + relational SketchSpec)."""
    cases: list[tuple[str, Module, SketchSpec]] = []

    # 1. current_mirror
    cases.append((
        "current_mirror",
        _mod(
            "current_mirror",
            {"iref": "in", "iout": "out", "VDD": "inout", "VSS": "inout"},
            {
                "M1": "nmos (iref iref VSS B=VSS) w=2u l=180n",
                "M2": "nmos (iout iref VSS B=VSS) w=4u l=180n",
                "R1": "res (VDD iref) 10k",
                "R2": "res (VDD iout) 10k",
            },
        ),
        SketchSpec(
            "current_mirror",
            branches=(BranchSpec("left", ("R1", "M1"), axis_x=100, top_y=60, gap=20, orients=("R0", "MY")),),
            mirrors=(MirrorSpec("right", "left", symmetry_x=160, ref_map=(("R1", "R2"), ("M1", "M2"))),),
            rails=(RailSpec("VDD", "power", 40, (80, 240), 160),),
            markers=(MarkerSpec("M1", "S", "VSS", "ground", "down", 10), MarkerSpec("M2", "S", "VSS", "ground", "down", 10)),
            routes=(
                RouteSpec("iref", "diode", diode_ref="M1"),
                RouteSpec("iref", "trunk", axis="h", coord=140, taps=(("M1", "G"), ("M2", "G"))),
            ),
            stubs=(
                StubSpec("M1", "D", "iref", "left", 20),
                StubSpec("M2", "D", "iout", "right", 20),
            ),
        ),
    ))

    # 2. ota_5t
    cases.append((
        "ota_5t",
        _mod(
            "ota_5t",
            {"vinp": "in", "vinm": "in", "vout": "out", "vb": "in", "VDD": "inout", "VSS": "inout"},
            {
                "M3": "pmos (n_l n_l VDD B=VDD) w=4u l=180n",
                "M4": "pmos (vout n_l VDD B=VDD) w=4u l=180n",
                "M1": "nmos (n_l vinp v_tail B=VSS) w=2u l=180n",
                "M2": "nmos (vout vinm v_tail B=VSS) w=2u l=180n",
                "M5": "nmos (v_tail vb VSS B=VSS) w=4u l=180n",
            },
        ),
        SketchSpec(
            "ota_5t",
            branches=(BranchSpec("left", ("M3", "M1"), axis_x=100, top_y=60, gap=20, orients=("MY", "R0")),),
            mirrors=(MirrorSpec("right", "left", symmetry_x=160, ref_map=(("M3", "M4"), ("M1", "M2"))),),
            places=(PlaceSpec("M5", "R0", at=(150, 220)),),
            rails=(RailSpec("VDD", "power", 40, (80, 240), 160),),
            markers=(MarkerSpec("M5", "S", "VSS", "ground", "down", 10),),
            routes=(
                RouteSpec("n_l", "diode", diode_ref="M3"),
                RouteSpec("n_l", "trunk", axis="h", coord=80, taps=(("M3", "G"), ("M4", "G"))),
                RouteSpec("v_tail", "trunk", axis="h", coord=180, taps=(("M1", "S"), ("M2", "S"), ("M5", "D"))),
            ),
            stubs=(
                StubSpec("M1", "G", "vinp", "left", 20),
                StubSpec("M2", "G", "vinm", "right", 20),
                StubSpec("M5", "G", "vb", "left", 20),
                StubSpec("M4", "D", "vout", "right", 20),
            ),
        ),
    ))

    # 3. folded_cascode_ota
    cases.append((
        "folded_cascode_ota",
        _mod(
            "folded_cascode_ota",
            {"vinp": "in", "vinm": "in", "vout": "out", "vbp": "in", "vbn": "in", "VDD": "inout", "VSS": "inout"},
            {
                "M1": "pmos (nf_l vbp VDD B=VDD) w=4u l=180n",
                "M2": "pmos (nf_r vbp VDD B=VDD) w=4u l=180n",
                "M3": "pmos (n_l vbp nf_l B=VDD) w=4u l=180n",
                "M4": "pmos (vout vbp nf_r B=VDD) w=4u l=180n",
                "M5": "nmos (n_l vbn VSS B=VSS) w=2u l=180n",
                "M6": "nmos (vout vbn VSS B=VSS) w=2u l=180n",
            },
        ),
        SketchSpec(
            "folded_cascode_ota",
            branches=(BranchSpec("left", ("M1", "M3", "M5"), axis_x=100, top_y=60, gap=20),),
            mirrors=(MirrorSpec("right", "left", symmetry_x=160, ref_map=(("M1", "M2"), ("M3", "M4"), ("M5", "M6"))),),
            rails=(RailSpec("VDD", "power", 40, (80, 240), 160),),
            markers=(MarkerSpec("M5", "S", "VSS", "ground", "down", 10), MarkerSpec("M6", "S", "VSS", "ground", "down", 10)),
            routes=(
                RouteSpec("nf_l", "direct", a=("M1", "D"), b=("M3", "S")),
                RouteSpec("nf_r", "direct", a=("M2", "D"), b=("M4", "S")),
            ),
            stubs=(
                StubSpec("M1", "G", "vbp", "left", 20), StubSpec("M2", "G", "vbp", "right", 20, show_port_circle=False),
                StubSpec("M3", "G", "vbp", "left", 20, show_port_circle=False), StubSpec("M4", "G", "vbp", "right", 20, show_port_circle=False),
                StubSpec("M5", "G", "vbn", "left", 20), StubSpec("M6", "G", "vbn", "right", 20, show_port_circle=False),
                StubSpec("M4", "D", "vout", "right", 20),
            ),
        ),
    ))

    # 4. ahuja_ota (includes corridor compensation loop around core!)
    cases.append((
        "ahuja_ota",
        _mod(
            "ahuja_ota",
            {"vin": "in", "vout": "out", "vb": "in", "VDD": "inout", "VSS": "inout"},
            {
                "M1": "pmos (n_cas vb VDD B=VDD) w=4u l=180n",
                "M2": "pmos (n_g1 vb n_cas B=VDD) w=4u l=180n",
                "M3": "nmos (n_g1 vin VSS B=VSS) w=2u l=180n",
                "M4": "pmos (vout n_g1 VDD B=VDD) w=8u l=180n",
                "M5": "nmos (vout vb VSS B=VSS) w=4u l=180n",
                "Cc": "cap (n_cas vout) 2p",
            },
        ),
        SketchSpec(
            "ahuja_ota",
            branches=(
                BranchSpec("s1", ("M1", "M2", "M3"), axis_x=100, top_y=60, gap=20),
                BranchSpec("s2", ("M4", "M5"), axis_x=240, top_y=60, gap=80),
            ),
            places=(PlaceSpec("Cc", "R90", align_pin=("P", "M1", "D", 40, 0)),),
            rails=(RailSpec("VDD", "power", 40, (80, 260), 170),),
            markers=(MarkerSpec("M3", "S", "VSS", "ground", "down", 10), MarkerSpec("M5", "S", "VSS", "ground", "down", 10)),
            routes=(
                RouteSpec("n_cas", "direct", a=("M1", "D"), b=("M2", "S")),
                RouteSpec("n_cas", "direct", a=("M1", "D"), b=("Cc", "P")),
                RouteSpec("vout", "corridor", a=("Cc", "N"), b=("M4", "D"), side="auto", pad_grids=4, max_bends=4),
            ),
            stubs=(
                StubSpec("M1", "G", "vb", "left", 20), StubSpec("M2", "G", "vb", "left", 20, show_port_circle=False),
                StubSpec("M5", "G", "vb", "left", 20, show_port_circle=False), StubSpec("M3", "G", "vin", "left", 20),
                StubSpec("M2", "D", "n_g1", "right", 20), StubSpec("M4", "G", "n_g1", "left", 20),
                StubSpec("M4", "D", "vout", "right", 20),
            ),
        ),
    ))

    # 5. miller_ota_rz (2-stage with Rz + Cc horizontal compensation branch)
    cases.append((
        "miller_ota_rz",
        _mod(
            "miller_ota_rz",
            {"vin": "in", "vout": "out", "vb": "in", "VDD": "inout", "VSS": "inout"},
            {
                "M1": "pmos (n1 vb VDD B=VDD) w=4u l=180n",
                "M2": "nmos (n1 vin VSS B=VSS) w=2u l=180n",
                "M3": "pmos (vout n1 VDD B=VDD) w=8u l=180n",
                "M4": "nmos (vout vb VSS B=VSS) w=4u l=180n",
                "Rz": "res (n1 n_rc) 2k",
                "Cc": "cap (n_rc vout) 1p",
            },
        ),
        SketchSpec(
            "miller_ota_rz",
            branches=(
                BranchSpec("s1", ("M1", "M2"), axis_x=100, top_y=60, gap=20),
                BranchSpec("s2", ("M3", "M4"), axis_x=280, top_y=60, gap=20),
            ),
            places=(
                PlaceSpec("Rz", "R90", align_pin=("P", "M1", "D", 40, 20)),
                PlaceSpec("Cc", "R90", align_pin=("P", "Rz", "N", 20, 0)),
            ),
            rails=(RailSpec("VDD", "power", 40, (80, 300), 190),),
            markers=(MarkerSpec("M2", "S", "VSS", "ground", "down", 10), MarkerSpec("M4", "S", "VSS", "ground", "down", 10)),
            routes=(
                RouteSpec("n1", "direct", a=("M1", "D"), b=("M3", "G")),
                RouteSpec("n1", "corridor", a=("M1", "D"), b=("Rz", "P"), pad_grids=4, max_bends=4),
                RouteSpec("n_rc", "direct", a=("Rz", "N"), b=("Cc", "P")),
                RouteSpec("vout", "corridor", a=("Cc", "N"), b=("M3", "D"), pad_grids=4, max_bends=4),
            ),
            stubs=(
                StubSpec("M1", "G", "vb", "left", 20), StubSpec("M4", "G", "vb", "left", 20, show_port_circle=False),
                StubSpec("M2", "G", "vin", "left", 20), StubSpec("M3", "D", "vout", "right", 20),
            ),
        ),
    ))

    # 6. strongarm_comp (symmetric latch core)
    cases.append((
        "strongarm_comp",
        _mod(
            "strongarm_comp",
            {"clk": "in", "vinp": "in", "vinm": "in", "vop": "out", "von": "out", "VDD": "inout", "VSS": "inout"},
            {
                "MP1": "pmos (vop von VDD B=VDD) w=4u l=180n",
                "MP2": "pmos (von vop VDD B=VDD) w=4u l=180n",
                "MN1": "nmos (vop von fn B=VSS) w=2u l=180n",
                "MN2": "nmos (von vop fp B=VSS) w=2u l=180n",
                "MI1": "nmos (fn vinp tail B=VSS) w=4u l=180n",
                "MI2": "nmos (fp vinm tail B=VSS) w=4u l=180n",
                "MT": "nmos (tail clk VSS B=VSS) w=6u l=180n",
            },
        ),
        SketchSpec(
            "strongarm_comp",
            branches=(BranchSpec("left", ("MP1", "MN1", "MI1"), axis_x=100, top_y=60, gap=20),),
            mirrors=(MirrorSpec("right", "left", symmetry_x=160, ref_map=(("MP1", "MP2"), ("MN1", "MN2"), ("MI1", "MI2"))),),
            places=(PlaceSpec("MT", "R0", at=(150, 280)),),
            rails=(RailSpec("VDD", "power", 40, (80, 240), 160),),
            markers=(MarkerSpec("MT", "S", "VSS", "ground", "down", 10),),
            routes=(
                RouteSpec("vop", "direct", a=("MP1", "D"), b=("MN1", "D")),
                RouteSpec("von", "direct", a=("MP2", "D"), b=("MN2", "D")),
                RouteSpec("tail", "trunk", axis="h", coord=240, taps=(("MI1", "S"), ("MI2", "S"), ("MT", "D"))),
            ),
            stubs=(
                StubSpec("MP1", "G", "von", "left", 20, show_port_circle=False), StubSpec("MN1", "G", "von", "left", 20, show_port_circle=False),
                StubSpec("MP2", "G", "vop", "right", 20, show_port_circle=False), StubSpec("MN2", "G", "vop", "right", 20, show_port_circle=False),
                StubSpec("MP1", "D", "vop", "left", 20), StubSpec("MP2", "D", "von", "right", 20),
                StubSpec("MI1", "G", "vinp", "left", 20), StubSpec("MI2", "G", "vinm", "right", 20),
                StubSpec("MT", "G", "clk", "left", 20),
            ),
        ),
    ))

    # 7. bandgap_startup
    cases.append((
        "bandgap_startup",
        _mod(
            "bandgap_startup",
            {"vbg": "out", "VDD": "inout", "VSS": "inout"},
            {
                "MP1": "pmos (n1 vbg VDD B=VDD) w=4u l=500n",
                "MP2": "pmos (vbg vbg VDD B=VDD) w=4u l=500n",
                "Q1": "pnp (VSS VSS n1) area=1",
                "R1": "res (vbg n2) 5k",
                "Q2": "pnp (VSS VSS n2) area=8",
            },
        ),
        SketchSpec(
            "bandgap_startup",
            branches=(
                BranchSpec("b1", ("MP1", "Q1"), axis_x=100, top_y=60, gap=40, orients=("MY", "R0")),
                BranchSpec("b2", ("MP2", "R1", "Q2"), axis_x=220, top_y=60, gap=20, orients=("R0", "R0", "MY")),
            ),
            rails=(RailSpec("VDD", "power", 40, (60, 260), 160),),
            markers=(MarkerSpec("Q1", "C", "VSS", "ground", "down", 10), MarkerSpec("Q2", "C", "VSS", "ground", "down", 10)),
            routes=(
                RouteSpec("VSS", "ortho", a=("Q1", "B"), b=("Q1", "C"), via=((70, 180),)),
                RouteSpec("VSS", "ortho", a=("Q2", "B"), b=("Q2", "C"), via=((250, 220),)),
                RouteSpec("vbg", "diode", diode_ref="MP2"),
                RouteSpec("vbg", "trunk", axis="h", coord=80, taps=(("MP1", "G"), ("MP2", "G"))),
            ),
            stubs=(StubSpec("MP2", "D", "vbg", "right", 20),),
        ),
    ))

    # 8. sg13g2_lc_vco (cross-coupled LC tank)
    cases.append((
        "sg13g2_lc_vco",
        _mod(
            "sg13g2_lc_vco",
            {"vop": "out", "von": "out", "vb": "in", "VDD": "inout", "VSS": "inout"},
            {
                "L1": "ind (VDD vop) 2n",
                "L2": "ind (VDD von) 2n",
                "C1": "cap (vop von) 1p",
                "M1": "nmos (vop von vtail B=VSS) w=10u l=130n",
                "M2": "nmos (von vop vtail B=VSS) w=10u l=130n",
                "MT": "nmos (vtail vb VSS B=VSS) w=20u l=260n",
            },
        ),
        SketchSpec(
            "sg13g2_lc_vco",
            branches=(BranchSpec("left", ("L1", "M1"), axis_x=100, top_y=60, gap=40),),
            mirrors=(MirrorSpec("right", "left", symmetry_x=180, ref_map=(("L1", "L2"), ("M1", "M2"))),),
            places=(
                PlaceSpec("C1", "R90", at=(180, 120)),
                PlaceSpec("MT", "R0", at=(170, 240)),
            ),
            rails=(RailSpec("VDD", "power", 40, (80, 280), 180),),
            markers=(MarkerSpec("MT", "S", "VSS", "ground", "down", 10),),
            routes=(
                RouteSpec("vop", "direct", a=("L1", "N"), b=("C1", "P")),
                RouteSpec("von", "direct", a=("L2", "N"), b=("C1", "N")),
                RouteSpec("vtail", "trunk", axis="h", coord=200, taps=(("M1", "S"), ("M2", "S"), ("MT", "D"))),
            ),
            stubs=(
                StubSpec("M1", "G", "von", "left", 20, show_port_circle=False), StubSpec("M2", "G", "vop", "right", 20, show_port_circle=False),
                StubSpec("L1", "N", "vop", "left", 20), StubSpec("L2", "N", "von", "right", 20),
                StubSpec("MT", "G", "vb", "left", 20),
            ),
        ),
    ))

    # 9. sg13g2_loop_filter (3rd-order passive RC PLL loop filter)
    cases.append((
        "sg13g2_loop_filter",
        _mod(
            "sg13g2_loop_filter",
            {"icp": "in", "vctrl": "out", "VSS": "inout"},
            {
                "C1": "cap (icp VSS) 2p",
                "R1": "res (icp n1) 10k",
                "C2": "cap (n1 VSS) 20p",
                "R2": "res (icp vctrl) 20k",
                "C3": "cap (vctrl VSS) 1p",
            },
        ),
        SketchSpec(
            "sg13g2_loop_filter",
            branches=(
                BranchSpec("b1", ("C1",), axis_x=80, top_y=120, gap=20),
                BranchSpec("b2", ("R1", "C2"), axis_x=160, top_y=60, gap=20),
                BranchSpec("b3", ("C3",), axis_x=260, top_y=120, gap=20),
            ),
            places=(PlaceSpec("R2", "R90", at=(210, 60)),),
            markers=(
                MarkerSpec("C1", "N", "VSS", "ground", "down", 10),
                MarkerSpec("C2", "N", "VSS", "ground", "down", 10),
                MarkerSpec("C3", "N", "VSS", "ground", "down", 10),
            ),
            routes=(
                RouteSpec("icp", "trunk", axis="h", coord=60, taps=(("C1", "P"), ("R1", "P"), ("R2", "P"))),
                RouteSpec("vctrl", "direct", a=("R2", "N"), b=("C3", "P")),
            ),
            stubs=(
                StubSpec("C1", "P", "icp", "left", 20),
                StubSpec("C3", "P", "vctrl", "right", 20),
            ),
        ),
    ))

    # 10. sky130_ctle_5g (degenerated differential CTLE)
    cases.append((
        "sky130_ctle_5g",
        _mod(
            "sky130_ctle_5g",
            {"vinp": "in", "vinm": "in", "vop": "out", "von": "out", "vb": "in", "VDD": "inout", "VSS": "inout"},
            {
                "RD1": "res (VDD vop) 500",
                "RD2": "res (VDD von) 500",
                "M1": "nmos (vop vinp vs1 B=VSS) w=8u l=150n",
                "M2": "nmos (von vinm vs2 B=VSS) w=8u l=150n",
                "RS": "res (vs1 vs2) 400",
                "CS": "cap (vs1 vs2) 200f",
                "MB1": "nmos (vs1 vb VSS B=VSS) w=8u l=300n",
                "MB2": "nmos (vs2 vb VSS B=VSS) w=8u l=300n",
            },
        ),
        SketchSpec(
            "sky130_ctle_5g",
            branches=(BranchSpec("left", ("RD1", "M1", "MB1"), axis_x=100, top_y=60, gap=20),),
            mirrors=(MirrorSpec("right", "left", symmetry_x=180, ref_map=(("RD1", "RD2"), ("M1", "M2"), ("MB1", "MB2"))),),
            places=(
                PlaceSpec("RS", "R90", at=(180, 160)),
                PlaceSpec("CS", "R90", at=(180, 190)),
            ),
            rails=(RailSpec("VDD", "power", 40, (80, 280), 180),),
            markers=(MarkerSpec("MB1", "S", "VSS", "ground", "down", 10), MarkerSpec("MB2", "S", "VSS", "ground", "down", 10)),
            routes=(
                RouteSpec("vs1", "direct", a=("M1", "S"), b=("RS", "P")),
                RouteSpec("vs2", "direct", a=("M2", "S"), b=("RS", "N")),
                RouteSpec("vs1", "corridor", a=("RS", "P"), b=("CS", "P"), pad_grids=4, max_bends=4),
                RouteSpec("vs2", "corridor", a=("RS", "N"), b=("CS", "N"), pad_grids=4, max_bends=4),
            ),
            stubs=(
                StubSpec("M1", "G", "vinp", "left", 20), StubSpec("M2", "G", "vinm", "right", 20),
                StubSpec("MB1", "G", "vb", "left", 20), StubSpec("MB2", "G", "vb", "right", 20, show_port_circle=False),
                StubSpec("RD1", "N", "vop", "left", 20), StubSpec("RD2", "N", "von", "right", 20),
            ),
        ),
    ))

    # 11. sky130_ldo_hv18 (pass transistor + feedback divider)
    cases.append((
        "sky130_ldo_hv18",
        _mod(
            "sky130_ldo_hv18",
            {"vgate": "in", "vout": "out", "vfb": "out", "VDD": "inout", "VSS": "inout"},
            {
                "MPASS": "pmos (vout vgate VDD B=VDD) w=200u l=500n",
                "RF1": "res (vout vfb) 100k",
                "RF2": "res (vfb VSS) 100k",
                "CL": "cap (vout VSS) 10p",
            },
        ),
        SketchSpec(
            "sky130_ldo_hv18",
            branches=(
                BranchSpec("pass", ("MPASS", "RF1", "RF2"), axis_x=100, top_y=60, gap=20),
                BranchSpec("load", ("CL",), axis_x=180, top_y=120, gap=20),
            ),
            rails=(RailSpec("VDD", "power", 40, (80, 200), 140),),
            markers=(MarkerSpec("RF2", "N", "VSS", "ground", "down", 10), MarkerSpec("CL", "N", "VSS", "ground", "down", 10)),
            routes=(RouteSpec("vout", "direct", a=("MPASS", "D"), b=("CL", "P")),),
            stubs=(
                StubSpec("MPASS", "G", "vgate", "left", 20),
                StubSpec("CL", "P", "vout", "right", 20),
                StubSpec("RF1", "N", "vfb", "left", 20),
            ),
        ),
    ))

    # 12. sar_subblock (sampled switch + binary cap + dummy cap)
    cases.append((
        "sar_subblock",
        _mod(
            "sar_subblock",
            {"vin": "in", "phi": "in", "vtop": "out", "b0": "in", "vcm": "in", "VSS": "inout"},
            {
                "MSW": "nmos (vtop phi vin B=VSS) w=4u l=180n",
                "C0": "cap (vtop b0) 32f",
                "CD": "cap (vtop vcm) 16f",
            },
        ),
        SketchSpec(
            "sar_subblock",
            branches=(
                BranchSpec("b0", ("C0",), axis_x=160, top_y=100, gap=20),
                BranchSpec("bd", ("CD",), axis_x=220, top_y=100, gap=20),
            ),
            places=(PlaceSpec("MSW", "R270", at=(80, 90)),),
            routes=(
                RouteSpec("vtop", "trunk", axis="h", coord=100, taps=(("MSW", "D"), ("C0", "P"), ("CD", "P"))),
            ),
            stubs=(
                StubSpec("MSW", "G", "phi", "up", 20),
                StubSpec("MSW", "S", "vin", "left", 20),
                StubSpec("C0", "N", "b0", "down", 20),
                StubSpec("CD", "N", "vcm", "down", 20),
                StubSpec("CD", "P", "vtop", "right", 20),
            ),
        ),
    ))

    assert tuple(name for name, _, _ in cases) == TOUCHSTONE_NAMES
    return cases


def compute_area_utilization(lock: SketchGeometryLock) -> float:
    """Return canonical keepout-to-viewbox area utilization ratio."""
    return compute_sketch_area_utilization(lock)


def count_wire_crossings(lock: SketchGeometryLock) -> int:
    """Count orthogonal foreign-net wire crossings in a compiled lockfile."""
    segs = [(n, s) for n, ss in lock.wires for s in ss]
    hits = 0
    for i, (n1, (ax1, ay1, ax2, ay2)) in enumerate(segs):
        ax1, ax2 = min(ax1, ax2), max(ax1, ax2)
        ay1, ay2 = min(ay1, ay2), max(ay1, ay2)
        for n2, (bx1, by1, bx2, by2) in segs[i + 1 :]:
            if n1 == n2:
                continue
            bx1, bx2 = min(bx1, bx2), max(bx1, bx2)
            by1, by2 = min(by1, by2), max(by1, by2)
            if (ay1 == ay2 and bx1 == bx2 and ax1 < bx1 < ax2 and by1 < ay1 < by2) or (
                ax1 == ax2 and by1 == by2 and bx1 < ax1 < bx2 and ay1 < by1 < ay2
            ):
                hits += 1
    return hits


def evaluate_touchstones(out_dir: Path) -> list[dict[str, Any]]:
    """Run all 12 touchstones end-to-end and return per-circuit telemetry rows."""
    out_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    for name, module, spec in build_touchstone_cases():
        lock, compiled, viols = synthesize_sketch_loop(
            module, lambda _p, _s=spec: _s, max_repairs=2, check_port_terminals=True
        )
        audit = audit_svg_connectivity(compiled, module)

        lock_path = out_dir / f"{name}.geom.json"
        svg_path = out_dir / f"{name}.svg"
        lock_path.write_text(json.dumps(lock.to_dict(), indent=2), encoding="utf-8")
        svg_path.write_text(compiled.svg, encoding="utf-8")

        t0 = time.perf_counter()
        rerendered = render_from_lockfile(module, lock_path)
        rerender_ms = (time.perf_counter() - t0) * 1000.0
        audit_rr = audit_svg_connectivity(rerendered, module)

        ll_ov, lw_hit = count_label_collisions(lock, lock.labels, port_nets=frozenset(module.ports))
        crossings = count_wire_crossings(lock)
        rows.append({
            "name": name,
            "devices": len(module.devices),
            "guard_violations": len(viols),
            "aesthetic_warnings": len(audit_sketch_aesthetics(module, lock)),
            "svg_audit_passed": audit.passed and audit_rr.passed,
            "opens": audit.opens,
            "shorts": audit.shorts,
            "floating_ports": audit.floating_ports,
            "crossings": crossings,
            "label_label_overlaps": ll_ov,
            "label_wire_hits": lw_hit,
            "rerender_ms": round(rerender_ms, 3),
            "area_utilization": round(compute_area_utilization(lock), 3),
        })
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate sketch micro-kernel on 12 canonical touchstones.")
    parser.add_argument("--out-dir", type=Path, default=Path("/tmp/sketch_eval"))
    args = parser.parse_args(argv)

    rows = evaluate_touchstones(args.out_dir)
    med_ms = statistics.median(r["rerender_ms"] for r in rows)
    passed = sum(
        1 for r in rows
        if r["guard_violations"] == 0 and r["svg_audit_passed"]
        and r["crossings"] == 0 and r["label_label_overlaps"] == 0 and r["label_wire_hits"] == 0
    )
    print(f"Sketch Touchstones: {passed}/{len(rows)} passed | median lockfile re-render: {med_ms:.2f} ms")
    for r in rows:
        ok = (
            r["guard_violations"] == 0 and r["svg_audit_passed"]
            and r["crossings"] == 0 and r["label_label_overlaps"] == 0 and r["label_wire_hits"] == 0
        )
        status = "PASS" if ok else "FAIL"
        print(
            f"  [{status}] {r['name']:20s} devs={r['devices']:2d} viols={r['guard_violations']} "
            f"cross={r['crossings']} ll={r['label_label_overlaps']} lw={r['label_wire_hits']} "
            f"rerender={r['rerender_ms']:5.2f}ms util={r['area_utilization']:.2f}"
        )
    return 0 if passed == len(rows) and med_ms < 20.0 else 1


if __name__ == "__main__":
    sys.exit(main())
