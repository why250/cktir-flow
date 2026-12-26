"""Tests for Milestone M16 G1: SVS-preserving virtual CMOS cell folding."""
from __future__ import annotations

import pytest
from cktir.model import Device, Module, Port

from cktir_flow.sketch.virtual_fold import (
    detect_virtual_cells,
    fold_virtual_cells,
    verify_virtual_fold_svs,
)


def _mos(ref: str, kind: str, d: str, g: str, s: str, b: str | None = None) -> Device:
    pins = {"D": d, "G": g, "S": s}
    if b is not None:
        pins["B"] = b
    return Device(ref=ref, kind=kind, variant="std", pins=pins, params={"W": "1u", "L": "180n"})


def _build_mixed_cmos_module() -> Module:
    """Module containing 1 inv, 1 tgate, 1 nand2, 1 nor2 (12 MOS total)."""
    devs = {
        # inv: A=in1, Y=y_inv
        "MP_INV": _mos("MP_INV", "pmos", "y_inv", "in1", "VDD", "VDD"),
        "MN_INV": _mos("MN_INV", "nmos", "y_inv", "in1", "VSS", "VSS"),
        # tgate: A=sig_a, B=sig_b, EN=en, ENB=enb
        "MP_TG": _mos("MP_TG", "pmos", "sig_a", "enb", "sig_b", "VDD"),
        "MN_TG": _mos("MN_TG", "nmos", "sig_a", "en", "sig_b", "VSS"),
        # nand2: A=na, B=nb, Y=y_nand
        "MP_NA1": _mos("MP_NA1", "pmos", "y_nand", "na", "VDD", "VDD"),
        "MP_NA2": _mos("MP_NA2", "pmos", "y_nand", "nb", "VDD", "VDD"),
        "MN_NA1": _mos("MN_NA1", "nmos", "y_nand", "na", "n_mid_nand", "VSS"),
        "MN_NA2": _mos("MN_NA2", "nmos", "n_mid_nand", "nb", "VSS", "VSS"),
        # nor2: A=ra, B=rb, Y=y_nor
        "MP_NO1": _mos("MP_NO1", "pmos", "n_mid_nor", "ra", "VDD", "VDD"),
        "MP_NO2": _mos("MP_NO2", "pmos", "y_nor", "rb", "n_mid_nor", "VDD"),
        "MN_NO1": _mos("MN_NO1", "nmos", "y_nor", "ra", "VSS", "VSS"),
        "MN_NO2": _mos("MN_NO2", "nmos", "y_nor", "rb", "VSS", "VSS"),
    }
    ports = {
        k: Port(name=k, direction="inout")
        for k in ("VDD", "VSS", "in1", "y_inv", "sig_a", "sig_b", "en", "enb", "na", "nb", "y_nand", "ra", "rb", "y_nor")
    }
    return Module(name="mixed_cmos", ports=ports, devices=devs)


def test_fold_all_four_cmos_gate_kinds_with_svs_proof() -> None:
    mod = _build_mixed_cmos_module()
    groups = detect_virtual_cells(mod)
    assert len(groups) == 4
    res = fold_virtual_cells(mod)
    assert res.summary == {"inv": 1, "tgate": 1, "nand2": 1, "nor2": 1}
    assert len(res.top_module.devices) == 0
    assert len(res.top_module.instances) == 4
    assert len(res.sub_modules) == 4
    inv_grp = next(g for g in res.folded_groups if g.kind == "inv")
    assert inv_grp.symbol_hint == "inv"
    assert verify_virtual_fold_svs(mod, res) is True


def test_analog_motif_protection_never_folds_5t_ota_or_folded_cascode() -> None:
    from scripts.eval_sketch_live_benchmark import build_benchmark_cases

    cases = dict((name, mod) for name, mod, _ in build_benchmark_cases())
    for name in ("ota_5t", "folded_cascode_ota"):
        mod = cases[name]
        res = fold_virtual_cells(mod)
        assert res.folded_groups == (), f"Analog core {name} must not be folded: {res.folded_groups}"
        assert len(res.top_module.devices) == len(mod.devices)


def test_verify_virtual_fold_svs_rejects_corrupted_net() -> None:
    mod = _build_mixed_cmos_module()
    res = fold_virtual_cells(mod, kinds=("inv",))
    assert res.summary["inv"] == 1
    # Corrupt an instance pin binding and ensure verification raises
    bad_insts = dict(res.top_module.instances)
    k = next(iter(bad_insts))
    orig_inst = bad_insts[k]
    bad_pins = dict(orig_inst.pin_bindings)
    bad_pins["Y"] = "corrupted_net"
    bad_insts[k] = orig_inst.__class__(
        name=orig_inst.name,
        module_name=orig_inst.module_name,
        pin_bindings=bad_pins,
    )
    from dataclasses import replace

    bad_res = replace(res, top_module=replace(res.top_module, instances=bad_insts))
    with pytest.raises(ValueError, match="SVS"):
        verify_virtual_fold_svs(mod, bad_res)
