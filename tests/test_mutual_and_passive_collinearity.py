"""Unit tests for mutual coupling arc rendering, series-passive collinearity, shunt pin snap, and label clearance."""
from __future__ import annotations

from cktir.model import Device, Module, Port

from cktir_flow.layer_a.primitives import render_device_symbol
from cktir_flow.layer_c.ortho_router import _place_label_clear
from cktir_flow.layer_d.routing_aesthetics import detect_floating_mutual_boxes


def _build_bridged_tcoil_module() -> Module:
    """Build a minimal bridged T-coil module with series R/L chain, bridge caps, and K_ab mutual coupling."""
    return Module(
        name="tcoil_unit",
        ports={
            "pad": Port("pad", "inout"),
            "tap": Port("tap", "inout"),
            "core": Port("core", "inout"),
            "sub": Port("sub", "inout"),
        },
        devices={
            "Ra": Device("Ra", "res", "std", {"P": "pad", "N": "n_a"}, value="1.9"),
            "La": Device("La", "ind", "std", {"P": "n_a", "N": "tap"}, value="233p"),
            "Rb": Device("Rb", "res", "std", {"P": "tap", "N": "n_b"}, value="2.2"),
            "Lb": Device("Lb", "ind", "std", {"P": "n_b", "N": "core"}, value="250p"),
            "Cab": Device("Cab", "cap", "std", {"P": "pad", "N": "core"}, value="9f"),
            "Csub": Device("Csub", "cap", "std", {"P": "tap", "N": "sub"}, value="3f"),
            "K_ab": Device("K_ab", "mutual", "std", {}, value="0.5655", params={"l1": "La", "l2": "Lb"}),
        },
    )


def _build_hbm_switch_module() -> Module:
    """Build a minimal HBM-style switch + series RL + shunt capacitors module."""
    return Module(
        name="hbm_unit",
        ports={
            "out": Port("out", "output"),
            "ref": Port("ref", "inout"),
        },
        devices={
            "Vctrl": Device("Vctrl", "vsrc", "pulse", {"P": "ctrl", "N": "ref"}, value="pulse"),
            "Ssw": Device("Ssw", "vswitch", "std", {"CP": "ctrl", "CN": "ref", "P": "n_cap", "N": "n_r"}, value="sw"),
            "Chbm": Device("Chbm", "cap", "std", {"P": "n_cap", "N": "ref"}, value="100p"),
            "Rhbm": Device("Rhbm", "res", "std", {"P": "n_r", "N": "n_l"}, value="1.5k"),
            "Lhbm": Device("Lhbm", "ind", "std", {"P": "n_l", "N": "out"}, value="4.5u"),
            "Cpar": Device("Cpar", "cap", "std", {"P": "out", "N": "ref"}, value="1p"),
        },
    )


def test_mutual_device_renders_pinless_badge_fallback() -> None:
    """A standalone mutual device must never fall back to a 2-pin P/N box."""
    dev = Device("K1", "mutual", "std", {}, value="0.5", params={"l1": "L1", "l2": "L2"})
    sym = render_device_symbol(dev, 200.0, 150.0)
    assert sym.pins == {}
    assert 'class="device mutual mutual-badge"' in sym.svg
    assert 'data-ref="K1"' in sym.svg
    assert detect_floating_mutual_boxes(sym.svg) == ()


def test_detect_floating_mutual_boxes_catches_legacy_2pin_box() -> None:
    """Anti-pattern detector flags legacy 2-pin <rect>+<line> mutual boxes."""
    legacy_svg = (
        '<svg><g class="device mutual" data-ref="K_old">'
        '<line x1="100" y1="10" x2="100" y2="30"/>'
        '<rect x="88" y="30" width="24" height="28"/>'
        '<line x1="100" y1="58" x2="100" y2="78"/>'
        "</g></svg>"
    )
    assert detect_floating_mutual_boxes(legacy_svg) == ("K_old",)


def test_vertical_wire_net_label_clears_wire() -> None:
    """Net label on a vertical wire must offset horizontally instead of crossing the wire."""
    wire_segs = [(474.0, 150.0, 474.0, 350.0)]
    nlx, _nly, box = _place_label_clear(474.0, 250.0, "n_cap", [], [], wire_segs=wire_segs)
    assert abs(nlx - 474.0) > 10.0
    assert not (box[0] <= 474.0 <= box[2])
