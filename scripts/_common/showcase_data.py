"""Curated calibration showcase specs, semantic plans, and demo benchmark definitions."""
from __future__ import annotations

from dataclasses import dataclass

THEMES: tuple[str, ...] = ("classic", "paper", "dark", "xschem")


@dataclass(frozen=True)
class ShowcaseSpec:
    """Curated calibration CC0 circuit specification for side-by-side comparison."""

    circuit_id: str
    title: str
    category: str
    blurb: str


CURATED_CALIBRATION: tuple[ShowcaseSpec, ...] = (
    ShowcaseSpec(
        "efx8jakksk",
        "5T OTA (Current-Mirror Bias)",
        "Analog OTA",
        "6-transistor five-transistor OTA with current-mirror bias compiled via semantic-layout-plan-v2 with textbook symmetry and 0 Layer-D defects.",
    ),
    ShowcaseSpec(
        "s5rbxwx9e9",
        "Cascode LNA",
        "RF / Analog",
        "9-device inductively degenerated cascode LNA compiled via semantic-layout-plan-v2 with clean vertical cascode stacking and L/C matching.",
    ),
    ShowcaseSpec(
        "jpqq8zh7r4",
        "StrongARM Comparator",
        "Mixed-Signal",
        "15-device StrongARM dynamic latched comparator compiled via semantic-layout-plan-v2 with symmetric precharge, cross-coupled latch, and output buffers.",
    ),
    ShowcaseSpec(
        "e2gfbh8ef6",
        "Feedforward Two-Stage OTA",
        "Analog OpAmp",
        "16-device two-stage feedforward-compensated OTA compiled via semantic-layout-plan-v2 with telescopic Stage 1 and feedforward Stage 2.",
    ),
    ShowcaseSpec(
        "y79rxtyrc6",
        "Widlar Bandgap Reference",
        "Analog Reference",
        "15-device Widlar bandgap voltage reference compiled via semantic-layout-plan-v2 with startup, cascoded PMOS mirror, and BJT PTAT/CTAT core.",
    ),
    ShowcaseSpec(
        "9gywtcdpjz",
        "Folded-Cascode Op-Amp (Ahuja)",
        "Analog Multi-Stage",
        "24-device two-stage folded-cascode op-amp with Ahuja compensation and integrated bias generator compiled via semantic-layout-plan-v2.",
    ),
)


CURATED_CALIBRATION_PLANS: dict[str, dict[str, object]] = {
    "efx8jakksk": {
        "schema": "semantic-layout-plan-v2",
        "circuit_role": "5-transistor NMOS-input OTA with PMOS current-mirror load and NMOS tail bias mirror",
        "symmetry_pairs": [["XM1", "XM2"], ["XM3", "XM4"]],
        "port_sides": {
            "left": ["vinp", "ibias"],
            "right": ["vinn", "vout"],
        },
        "placements": [
            {"ref": "XM3", "col": 0.0, "tier": 0.0, "flip_x": True},
            {"ref": "XM4", "col": 2.0, "tier": 0.0, "flip_x": False},
            {"ref": "XM1", "col": 0.0, "tier": 1.0, "flip_x": False},
            {"ref": "XM2", "col": 2.0, "tier": 1.0, "flip_x": True},
            {"ref": "XM6", "col": 0.0, "tier": 2.0, "flip_x": True},
            {"ref": "XM5", "col": 1.0, "tier": 2.0, "flip_x": False},
        ],
    },
    "s5rbxwx9e9": {
        "schema": "semantic-layout-plan-v2",
        "circuit_role": "Inductively degenerated cascode low-noise amplifier (LNA)",
        "port_sides": {
            "left": ["Vin", "Vb", "Vcas"],
            "right": ["Vout"],
        },
        "placements": [
            {"ref": "L2",  "col": 2.0, "tier": 0.0},
            {"ref": "XM2", "col": 2.0, "tier": 1.0, "flip_x": False},
            {"ref": "C2",  "col": 3.0, "tier": 0.5, "horizontal": True},
            {"ref": "C1",  "col": 0.0, "tier": 2.0, "horizontal": True},
            {"ref": "L1",  "col": 1.0, "tier": 2.0, "horizontal": True},
            {"ref": "XM1", "col": 2.0, "tier": 2.0, "flip_x": False},
            {"ref": "C3",  "col": 3.8, "tier": 1.5},
            {"ref": "R1",  "col": 1.0, "tier": 3.0},
            {"ref": "L3",  "col": 2.0, "tier": 3.0},
        ],
    },
    "jpqq8zh7r4": {
        "schema": "semantic-layout-plan-v3",
        "density": "compact",
        "circuit_role": "StrongARM dynamic latched comparator with symmetric precharge, cross-coupled latch, and output inverters",
        "align_x": [
            ["XM12", "XM13"],
            ["XM14", "XM15"],
        ],
        "symmetry_pairs": [
            ["XM1", "XM2"],
            ["XM4", "XM5"],
            ["XM6", "XM7"],
            ["XM8", "XM9"],
            ["XM10", "XM11"],
            ["XM12", "XM14"],
            ["XM13", "XM15"],
        ],
        "port_sides": {
            "left": ["Vinp", "CLK"],
            "right": ["Vinn", "Vop", "Von"],
        },
        "placements": [
            {"ref": "XM10", "col": 0.0, "tier": 0.0, "flip_x": False},
            {"ref": "XM8",  "col": 1.0, "tier": 0.0, "flip_x": False},
            {"ref": "XM6",  "col": 2.0, "tier": 0.0, "flip_x": True},
            {"ref": "XM7",  "col": 3.0, "tier": 0.0, "flip_x": False},
            {"ref": "XM9",  "col": 4.0, "tier": 0.0, "flip_x": True},
            {"ref": "XM11", "col": 5.0, "tier": 0.0, "flip_x": True},
            {"ref": "XM4",  "col": 2.0, "tier": 1.0, "flip_x": True},
            {"ref": "XM5",  "col": 3.0, "tier": 1.0, "flip_x": False},
            {"ref": "XM1",  "col": 0.0, "tier": 2.0, "flip_x": False},
            {"ref": "XM2",  "col": 5.0, "tier": 2.0, "flip_x": True},
            {"ref": "XM3",  "col": 2.5, "tier": 3.0, "flip_x": False},
            {"ref": "XM12", "col": 6.2, "tier": 0.0, "flip_x": False},
            {"ref": "XM13", "col": 6.2, "tier": 2.0, "flip_x": False},
            {"ref": "XM14", "col": 7.2, "tier": 0.0, "flip_x": False},
            {"ref": "XM15", "col": 7.2, "tier": 2.0, "flip_x": False},
        ],
    },
    "e2gfbh8ef6": {
        "schema": "semantic-layout-plan-v3",
        "density": "compact",
        "circuit_role": "Feedforward-compensated two-stage differential OTA (telescopic Stage 1 + feedforward CS Stage 2)",
        "symmetry_pairs": [
            ["XM1", "XM2"],
            ["XM3", "XM4"],
            ["XM5", "XM6"],
            ["XM7", "XM8"],
            ["XM9", "XM10"],
            ["XM11", "XM12"],
            ["XM13", "XM14"],
        ],
        "port_sides": {
            "left": ["Vinp", "Vinn", "VB1", "VB2", "VB3"],
            "right": ["VB4", "Von", "Vop"],
        },
        "placements": [
            {"ref": "XM1",  "col": 0.0, "tier": 0.0, "flip_x": True},
            {"ref": "XM2",  "col": 2.0, "tier": 0.0, "flip_x": False},
            {"ref": "XM3",  "col": 0.0, "tier": 1.0, "flip_x": True},
            {"ref": "XM4",  "col": 2.0, "tier": 1.0, "flip_x": False},
            {"ref": "XM5",  "col": 0.0, "tier": 2.0, "flip_x": True},
            {"ref": "XM6",  "col": 2.0, "tier": 2.0, "flip_x": False},
            {"ref": "XM7",  "col": 0.0, "tier": 3.0, "flip_x": False},
            {"ref": "XM8",  "col": 2.0, "tier": 3.0, "flip_x": True},
            {"ref": "I1",   "col": 1.0, "tier": 4.0},
            {"ref": "XM11", "col": 4.0, "tier": 0.0, "flip_x": True},
            {"ref": "XM12", "col": 6.0, "tier": 0.0, "flip_x": False},
            {"ref": "XM9",  "col": 4.0, "tier": 2.0, "flip_x": False},
            {"ref": "XM10", "col": 6.0, "tier": 2.0, "flip_x": True},
            {"ref": "XM13", "col": 3.2, "tier": 3.0, "flip_x": False},
            {"ref": "XM14", "col": 6.8, "tier": 3.0, "flip_x": True},
            {"ref": "I2",   "col": 5.0, "tier": 4.0},
        ],
    },
    "y79rxtyrc6": {
        "schema": "semantic-layout-plan-v2",
        "circuit_role": "Widlar bandgap voltage reference with startup, cascoded PMOS self-bias mirror, and BJT PTAT/CTAT core",
        "symmetry_pairs": [["XMP1", "XMP2"], ["XMP1C", "XMP2C"]],
        "port_sides": {"right": ["vout"]},
        "placements": [
            {"ref": "RST",   "col": 0.0, "tier": 0.0},
            {"ref": "XMS1",  "col": 0.0, "tier": 2.0, "flip_x": False},
            {"ref": "XMS2",  "col": 1.0, "tier": 2.0, "flip_x": False},
            {"ref": "XMP1",  "col": 2.0, "tier": 0.0, "flip_x": True},
            {"ref": "XMP2",  "col": 3.0, "tier": 0.0, "flip_x": False},
            {"ref": "XMP1C", "col": 2.0, "tier": 1.0, "flip_x": True},
            {"ref": "XMP2C", "col": 3.0, "tier": 1.0, "flip_x": False},
            {"ref": "XQ4",   "col": 2.0, "tier": 2.0, "flip_x": True},
            {"ref": "R4",    "col": 2.0, "tier": 3.0},
            {"ref": "R1",    "col": 4.2, "tier": 1.0},
            {"ref": "XQ1",   "col": 4.2, "tier": 2.0, "flip_x": True},
            {"ref": "R2",    "col": 5.6, "tier": 1.0},
            {"ref": "XQ2",   "col": 5.6, "tier": 2.0, "flip_x": False},
            {"ref": "R3",    "col": 5.6, "tier": 3.0},
            {"ref": "XQ3",   "col": 7.0, "tier": 2.0, "flip_x": False},
        ],
    },
    "9gywtcdpjz": {
        "schema": "semantic-layout-plan-v3",
        "circuit_role": "Two-stage folded-cascode op-amp with Ahuja compensation and integrated bias generator",
        "align_x": [
            ["XM3", "XM3C", "XM5C", "XM5"],
            ["XM4", "XM4C", "XM6C", "XM6"],
            ["XM9", "XM8"],
        ],
        "symmetry_pairs": [
            ["XM1", "XM2"],
            ["XM3", "XM4"],
            ["XM3C", "XM4C"],
            ["XM5C", "XM6C"],
            ["XM5", "XM6"],
        ],
        "port_sides": {
            "left": ["vinn", "vinp"],
            "right": ["vout", "iref"],
        },
        "placements": [
            {"ref": "XM1",  "col": 0.0, "tier": 2.0, "flip_x": False},
            {"ref": "XM2",  "col": 1.2, "tier": 2.0, "flip_x": True},
            {"ref": "XMT",  "col": 0.6, "tier": 3.0, "flip_x": False},
            {"ref": "XM3",  "col": 2.3, "tier": 0.0, "flip_x": False},
            {"ref": "XM3C", "col": 2.3, "tier": 1.0, "flip_x": False},
            {"ref": "XM5C", "col": 2.3, "tier": 2.0, "flip_x": True},
            {"ref": "XM5",  "col": 2.3, "tier": 3.0, "flip_x": True},
            {"ref": "XM4",  "col": 3.4, "tier": 0.0, "flip_x": False},
            {"ref": "XM4C", "col": 3.4, "tier": 1.0, "flip_x": False},
            {"ref": "XM6C", "col": 3.4, "tier": 2.0, "flip_x": False},
            {"ref": "XM6",  "col": 3.4, "tier": 3.0, "flip_x": False},
            {"ref": "CC",   "col": 4.4, "tier": 0.8, "horizontal": True},
            {"ref": "XM9",  "col": 5.4, "tier": 0.0, "flip_x": False},
            {"ref": "XM8",  "col": 5.4, "tier": 3.0, "flip_x": False},
            {"ref": "XMBC", "col": 6.6, "tier": 0.0, "flip_x": True},
            {"ref": "CBB",  "col": 6.6, "tier": 1.0, "horizontal": True},
            {"ref": "CBP",  "col": 6.6, "tier": 2.0, "horizontal": True},
            {"ref": "XMB1", "col": 6.6, "tier": 3.0, "flip_x": True},
            {"ref": "RCP",  "col": 7.6, "tier": 1.5},
            {"ref": "XMS1", "col": 7.6, "tier": 3.0, "flip_x": False},
            {"ref": "XMS2", "col": 8.6, "tier": 0.0, "flip_x": False},
            {"ref": "RCN",  "col": 8.6, "tier": 1.5},
            {"ref": "XMBN", "col": 8.6, "tier": 3.0, "flip_x": False},
            {"ref": "CBN",  "col": 9.5, "tier": 2.0},
        ],
    },
}


DEMO_BENCHMARKS: tuple[tuple[str, str, bool, str], ...] = (
    ("strongarm_comp.html", "sar_adc/strongarm_comp.ckt.json", False, "badge-strongarm"),
    ("rrio_opamp.html", "analog_ip/05_rrio_opamp.ckt.json", False, "badge-rrio"),
    ("sar_adc_top.html", "sar_adc/sar_adc_top.ckt.json", True, "badge-sar-top"),
)
