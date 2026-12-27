"""Clean-room Apache-2.0 Razavi textbook parity benchmark suite (8 circuits)."""
from __future__ import annotations

from cktir.model import Device, Module, Port

from cktir_flow.sketch.auto_sketch import build_auto_sketch_spec
from cktir_flow.sketch.types import SketchSpec

RAZAVI_PARITY_NAMES: tuple[str, ...] = (
    "razavi_01_cs_active_load",
    "razavi_02_5t_ota",
    "razavi_03_folded_cascode_ota",
    "razavi_04_fully_diff_ota_cmfb",
    "razavi_05_strongarm_comp",
    "razavi_06_bandgap_ref",
    "razavi_07_lc_vco",
    "razavi_08_charge_pump",
)


def _d(ref: str, kind: str, pins: dict[str, str], **params: str) -> Device:
    variant = {"nmos": "nfet", "pmos": "pfet", "npn": "bjt_npn", "pnp": "bjt_pnp"}.get(kind, "ideal")
    return Device(ref=ref, kind=kind, variant=variant, pins=pins, params=params)


def _ports(*specs: tuple[str, str]) -> dict[str, Port]:
    return {name: Port(name=name, direction=direction) for name, direction in specs}


def _cs_active_load() -> Module:
    return Module(
        name="razavi_01_cs_active_load",
        ports=_ports(("VDD", "inout"), ("VSS", "inout"), ("VIN", "in"), ("VBIAS", "in"), ("VOUT", "out")),
        devices={
            "M1": _d("M1", "nmos", {"D": "VOUT", "G": "VIN", "S": "VSS", "B": "VSS"}),
            "M2": _d("M2", "pmos", {"D": "VOUT", "G": "VBIAS", "S": "VDD", "B": "VDD"}),
            "M3": _d("M3", "pmos", {"D": "VBIAS", "G": "VBIAS", "S": "VDD", "B": "VDD"}),
            "I1": _d("I1", "isrc", {"P": "VBIAS", "N": "VSS"}, value="50u"),
        },
    )


def _five_t_ota() -> Module:
    return Module(
        name="razavi_02_5t_ota",
        ports=_ports(("VDD", "inout"), ("VSS", "inout"), ("VINP", "in"), ("VINN", "in"), ("VBIAS", "in"), ("VOUT", "out")),
        devices={
            "M1": _d("M1", "nmos", {"D": "n_mir", "G": "VINP", "S": "n_tail", "B": "VSS"}),
            "M2": _d("M2", "nmos", {"D": "VOUT", "G": "VINN", "S": "n_tail", "B": "VSS"}),
            "M3": _d("M3", "pmos", {"D": "n_mir", "G": "n_mir", "S": "VDD", "B": "VDD"}),
            "M4": _d("M4", "pmos", {"D": "VOUT", "G": "n_mir", "S": "VDD", "B": "VDD"}),
            "M5": _d("M5", "nmos", {"D": "n_tail", "G": "VBIAS", "S": "VSS", "B": "VSS"}),
        },
    )


def _folded_cascode_ota() -> Module:
    return Module(
        name="razavi_03_folded_cascode_ota",
        ports=_ports(("VDD", "inout"), ("VSS", "inout"), ("VINP", "in"), ("VINN", "in"), ("VB1", "in"), ("VB2", "in"), ("VB3", "in"), ("VOUT", "out")),
        devices={
            "M1": _d("M1", "nmos", {"D": "n_fold_l", "G": "VINP", "S": "n_tail", "B": "VSS"}),
            "M2": _d("M2", "nmos", {"D": "n_fold_r", "G": "VINN", "S": "n_tail", "B": "VSS"}),
            "M3": _d("M3", "nmos", {"D": "n_tail", "G": "VB1", "S": "VSS", "B": "VSS"}),
            "M4": _d("M4", "pmos", {"D": "n_fold_l", "G": "VB2", "S": "VDD", "B": "VDD"}),
            "M5": _d("M5", "pmos", {"D": "n_fold_r", "G": "VB2", "S": "VDD", "B": "VDD"}),
            "M6": _d("M6", "pmos", {"D": "n_mid_l", "G": "VB3", "S": "n_fold_l", "B": "VDD"}),
            "M7": _d("M7", "pmos", {"D": "VOUT", "G": "VB3", "S": "n_fold_r", "B": "VDD"}),
            "M8": _d("M8", "nmos", {"D": "n_mid_l", "G": "n_mid_l", "S": "n_bot_l", "B": "VSS"}),
            "M9": _d("M9", "nmos", {"D": "VOUT", "G": "n_mid_l", "S": "n_bot_r", "B": "VSS"}),
            "M10": _d("M10", "nmos", {"D": "n_bot_l", "G": "VB1", "S": "VSS", "B": "VSS"}),
            "M11": _d("M11", "nmos", {"D": "n_bot_r", "G": "VB1", "S": "VSS", "B": "VSS"}),
        },
    )


def _fully_diff_ota_cmfb() -> Module:
    return Module(
        name="razavi_04_fully_diff_ota_cmfb",
        ports=_ports(("VDD", "inout"), ("VSS", "inout"), ("VINP", "in"), ("VINN", "in"), ("VCM", "in"), ("VBIAS", "in"), ("VOUTP", "out"), ("VOUTN", "out")),
        devices={
            "M1": _d("M1", "nmos", {"D": "VOUTN", "G": "VINP", "S": "n_tail", "B": "VSS"}),
            "M2": _d("M2", "nmos", {"D": "VOUTP", "G": "VINN", "S": "n_tail", "B": "VSS"}),
            "M3": _d("M3", "pmos", {"D": "VOUTN", "G": "n_cmfb", "S": "VDD", "B": "VDD"}),
            "M4": _d("M4", "pmos", {"D": "VOUTP", "G": "n_cmfb", "S": "VDD", "B": "VDD"}),
            "M5": _d("M5", "nmos", {"D": "n_tail", "G": "VBIAS", "S": "VSS", "B": "VSS"}),
            "R1": _d("R1", "res", {"P": "VOUTP", "N": "n_sense"}, value="50k"),
            "R2": _d("R2", "res", {"P": "VOUTN", "N": "n_sense"}, value="50k"),
            "M6": _d("M6", "nmos", {"D": "n_cmfb", "G": "n_sense", "S": "n_cm_tail", "B": "VSS"}),
            "M7": _d("M7", "nmos", {"D": "n_cm_ref", "G": "VCM", "S": "n_cm_tail", "B": "VSS"}),
            "M8": _d("M8", "pmos", {"D": "n_cmfb", "G": "n_cm_ref", "S": "VDD", "B": "VDD"}),
            "M9": _d("M9", "pmos", {"D": "n_cm_ref", "G": "n_cm_ref", "S": "VDD", "B": "VDD"}),
            "M10": _d("M10", "nmos", {"D": "n_cm_tail", "G": "VBIAS", "S": "VSS", "B": "VSS"}),
        },
    )


def _strongarm_comp() -> Module:
    return Module(
        name="razavi_05_strongarm_comp",
        ports=_ports(("VDD", "inout"), ("VSS", "inout"), ("CLK", "in"), ("VINP", "in"), ("VINN", "in"), ("OUTP", "out"), ("OUTN", "out")),
        devices={
            "M0": _d("M0", "nmos", {"D": "n_tail", "G": "CLK", "S": "VSS", "B": "VSS"}),
            "M1": _d("M1", "nmos", {"D": "n_p", "G": "VINP", "S": "n_tail", "B": "VSS"}),
            "M2": _d("M2", "nmos", {"D": "n_n", "G": "VINN", "S": "n_tail", "B": "VSS"}),
            "M3": _d("M3", "nmos", {"D": "OUTN", "G": "OUTP", "S": "n_p", "B": "VSS"}),
            "M4": _d("M4", "nmos", {"D": "OUTP", "G": "OUTN", "S": "n_n", "B": "VSS"}),
            "M5": _d("M5", "pmos", {"D": "OUTN", "G": "OUTP", "S": "VDD", "B": "VDD"}),
            "M6": _d("M6", "pmos", {"D": "OUTP", "G": "OUTN", "S": "VDD", "B": "VDD"}),
            "M7": _d("M7", "pmos", {"D": "n_p", "G": "CLK", "S": "VDD", "B": "VDD"}),
            "M8": _d("M8", "pmos", {"D": "n_n", "G": "CLK", "S": "VDD", "B": "VDD"}),
            "M9": _d("M9", "pmos", {"D": "OUTN", "G": "CLK", "S": "VDD", "B": "VDD"}),
            "M10": _d("M10", "pmos", {"D": "OUTP", "G": "CLK", "S": "VDD", "B": "VDD"}),
        },
    )


def _bandgap_ref() -> Module:
    return Module(
        name="razavi_06_bandgap_ref",
        ports=_ports(("VDD", "inout"), ("VSS", "inout"), ("VBG", "out")),
        devices={
            "M1": _d("M1", "pmos", {"D": "n_a", "G": "n_g", "S": "VDD", "B": "VDD"}),
            "M2": _d("M2", "pmos", {"D": "n_b", "G": "n_g", "S": "VDD", "B": "VDD"}),
            "M3": _d("M3", "pmos", {"D": "VBG", "G": "n_g", "S": "VDD", "B": "VDD"}),
            "M4": _d("M4", "nmos", {"D": "n_g", "G": "n_a", "S": "n_tail", "B": "VSS"}),
            "M5": _d("M5", "nmos", {"D": "n_mir", "G": "n_b", "S": "n_tail", "B": "VSS"}),
            "M6": _d("M6", "pmos", {"D": "n_g", "G": "n_mir", "S": "VDD", "B": "VDD"}),
            "M7": _d("M7", "pmos", {"D": "n_mir", "G": "n_mir", "S": "VDD", "B": "VDD"}),
            "M8": _d("M8", "nmos", {"D": "n_tail", "G": "n_tail", "S": "VSS", "B": "VSS"}),
            "R1": _d("R1", "res", {"P": "n_b", "N": "n_e2"}, value="4k"),
            "R2": _d("R2", "res", {"P": "VBG", "N": "n_e3"}, value="40k"),
            "D1": _d("D1", "diode", {"A": "n_a", "K": "VSS"}),
            "D2": _d("D2", "diode", {"A": "n_e2", "K": "VSS"}),
            "D3": _d("D3", "diode", {"A": "n_e3", "K": "VSS"}),
        },
    )


def _lc_vco() -> Module:
    return Module(
        name="razavi_07_lc_vco",
        ports=_ports(("VDD", "inout"), ("VSS", "inout"), ("VCTRL", "in"), ("VBIAS", "in"), ("VOUTP", "out"), ("VOUTN", "out")),
        devices={
            "L1": _d("L1", "ind", {"P": "VDD", "N": "VOUTP"}, value="2n"),
            "L2": _d("L2", "ind", {"P": "VDD", "N": "VOUTN"}, value="2n"),
            "C1": _d("C1", "cap", {"P": "VOUTP", "N": "VCTRL"}, value="500f"),
            "C2": _d("C2", "cap", {"P": "VOUTN", "N": "VCTRL"}, value="500f"),
            "M1": _d("M1", "nmos", {"D": "VOUTP", "G": "VOUTN", "S": "n_tail", "B": "VSS"}),
            "M2": _d("M2", "nmos", {"D": "VOUTN", "G": "VOUTP", "S": "n_tail", "B": "VSS"}),
            "M3": _d("M3", "pmos", {"D": "VOUTP", "G": "VOUTN", "S": "VDD", "B": "VDD"}),
            "M4": _d("M4", "pmos", {"D": "VOUTN", "G": "VOUTP", "S": "VDD", "B": "VDD"}),
            "M5": _d("M5", "nmos", {"D": "n_tail", "G": "VBIAS", "S": "VSS", "B": "VSS"}),
        },
    )


def _charge_pump() -> Module:
    return Module(
        name="razavi_08_charge_pump",
        ports=_ports(("VDD", "inout"), ("VSS", "inout"), ("UP", "in"), ("DN", "in"), ("VBP", "in"), ("VBN", "in"), ("VCTRL", "out")),
        devices={
            "M1": _d("M1", "pmos", {"D": "n_up_s", "G": "VBP", "S": "VDD", "B": "VDD"}),
            "M2": _d("M2", "pmos", {"D": "VCTRL", "G": "UP", "S": "n_up_s", "B": "VDD"}),
            "M3": _d("M3", "nmos", {"D": "VCTRL", "G": "DN", "S": "n_dn_s", "B": "VSS"}),
            "M4": _d("M4", "nmos", {"D": "n_dn_s", "G": "VBN", "S": "VSS", "B": "VSS"}),
            "M5": _d("M5", "pmos", {"D": "VBP", "G": "VBP", "S": "VDD", "B": "VDD"}),
            "M6": _d("M6", "nmos", {"D": "VBN", "G": "VBN", "S": "VSS", "B": "VSS"}),
            "R1": _d("R1", "res", {"P": "VCTRL", "N": "n_rc"}, value="10k"),
            "C1": _d("C1", "cap", {"P": "n_rc", "N": "VSS"}, value="2p"),
            "C2": _d("C2", "cap", {"P": "VCTRL", "N": "VSS"}, value="200f"),
        },
    )


def build_razavi_parity_cases() -> list[tuple[str, Module, SketchSpec, bool]]:
    """Return 8 clean-room Apache-2.0 Razavi textbook parity benchmark cases."""
    builders = (
        _cs_active_load,
        _five_t_ota,
        _folded_cascode_ota,
        _fully_diff_ota_cmfb,
        _strongarm_comp,
        _bandgap_ref,
        _lc_vco,
        _charge_pump,
    )
    return [(m.name, m, build_auto_sketch_spec(m), False) for m in (fn() for fn in builders)]
