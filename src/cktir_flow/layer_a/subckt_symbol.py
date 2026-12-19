"""Layer A: Canonical semantic pin classifier and adaptive/iconic subcircuit symbol engine.

Single source of truth for hierarchical subcircuit symbol pin roles, geometry, and SVG
rendering across all placement engines (semantic, hierarchical, array, testbench, and
Layer A GeometricBox).

Semantic pin-side contract (strictly fixed — no column-facing overrides):
  - Top: Positive supply rails (VDD, AVDD, DVDD, VCC, VPWR, VPOS, VPLUS, VPB, ...)
  - Bottom: Negative supply rails and Ground (VSS, AVSS, GND, VEE, VNEG, VBB, SUB, 0, ...)
  - Left (Upper group): Signal / analog / data / clock / reference / bias inputs
  - Left (Lower group, below inputs): Control / enable / reset / select / trim / mode pins
  - Right: Outputs
"""
from __future__ import annotations

import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from xml.sax.saxutils import escape

from .grid import Direction

_POS_SUPPLY_RE = re.compile(
    r"^(?:[ADI]O?)?V(?:DD|CC|PWR|POS|PLUS|PB|BAT|SUP|PP|HI)(?:[_0-9A-Z]*)?$"
)
_NEG_GROUND_RE = re.compile(
    r"^(?:0|COM|P?SUB|V(?:SS|EE|NEG|NN|MINUS|BB|NB|SUB|GND|LO)(?:[_0-9A-Z]*)?|[ADIP]?GND(?:[_0-9A-Z]*)?)$"
)

_OUTPUT_EXACT = frozenset({
    "O", "OB", "OP", "ON", "Y", "YB", "YP", "YN", "Y_B", "Y_N", "Y_P",
    "Z", "ZB", "ZP", "ZN", "Z_B", "Z_N", "Z_P",
    "Q", "QB", "QP", "QN", "Q_B", "Q_N", "Q_P", "Q_OUT", "QB_OUT",
    "VO", "VOP", "VON", "VO_P", "VO_N", "VOUT", "VOUTP", "VOUTN", "VOUT_P", "VOUT_N",
    "IOUT", "IOUTP", "IOUTN", "DOUT", "DOUTP", "DOUTN",
    "OUT", "OUTP", "OUTN", "OUTB", "OUT_P", "OUT_N", "OUT_B",
    "OUTI", "OUTQ", "OUT_I", "OUT_Q", "OUT_IP", "OUT_IN", "OUT_QP", "OUT_QN",
    "EOC", "RDY", "READY", "DONE", "VALID", "FLAG", "ERR", "DET",
    "CKOUT", "CLKOUT", "CLK_OUT", "CK_OUT", "CKD", "CKE", "DIV_OUT", "VCO_OUT",
    "UP", "QUIET", "DRV", "DRVP", "DRVN", "SUM", "COUT", "SDO", "MISO",
    "TX", "TXP", "TXN", "VREG", "VBG", "LO_I", "LO_Q", "BOT",
    "CTRL_P", "CTRL_N", "TOP", "TOP_P", "TOP_N", "VTOP",
})
_OUTPUT_PREFIX_RE = re.compile(
    r"^(?:V?OUT|IOUT|DOUT|Q_?OUT|Y_?OUT|CLK_?OUT|CK_?OUT|DIV_?OUT|DRV|TX|VO[PN]?|EOC|RDY|FLAG|DET|ERR)(?:[_0-9A-Z]*)$"
)
_BUS_IDX_RE = re.compile(r"(?:\[[0-9:]+\]|<[0-9:]+>)$")
_PRIMARY_CLK_RE = re.compile(r"^(?:CLK|CK)(?:_?IN|_?REF|[PNB])?$")
_COMPLEMENT_CLK_RE = re.compile(r"^(?:CLK|CK)(?:B|N|P|_B|_N|_P|_BAR)$")
_OUTPUT_SUFFIX_RE = re.compile(
    r"^[A-Z0-9_]+_(?:OUT|OUTP|OUTN|OUTB|O|OB|OP|ON|VOP|VON|RDY|DONE|EOC|FLAG|DET|DRV|RESULT)$"
)
_INPUT_PREFIX_RE = re.compile(
    r"^(?:V?IN|IIN|DIN|D_IN|RX|SDI|MOSI|CLK|CK|REF|VREF|IREF|VCM|VBIAS|IBIAS|FB|FBP|FBN|SENSE)(?:$|[_0-9PNB].*$)"
)

_CONTROL_EXACT = frozenset({
    "EN", "ENB", "EN_B", "EN_N", "ENABLE", "EN_P",
    "PD", "PDB", "PD_B", "PD_N", "PWRDN", "PWDN", "SHDN", "SD", "SLEEP", "STBY", "PU", "PUB",
    "RST", "RSTB", "RSTN", "RST_B", "RST_N", "RESET", "RESETB", "RESETN", "RESET_B", "RESET_N",
    "CLR", "CLRB", "CLRN", "SET", "SETB", "LOAD", "HOLD", "SAMP", "SAMPLE",
    "SEL", "SELB", "MUX", "MODE", "CFG", "CONF", "CTRL", "CTL", "CNTL", "CMD", "PROG",
    "TEST", "BIST", "SCAN", "BYP", "BYPASS", "FORCE", "POL", "SWAP", "DIR",
    "TRIM", "CAL", "CODE", "GAIN", "DLY", "DELAY", "PHASE", "WEIGHT", "WT", "TUNE",
    "VTUNE", "VCTRL", "VCTL", "VCON", "VCONT",
    "SW", "SWB", "SWP", "SWN", "SA", "SB", "SAB", "SBB", "GATE",
    "COARSE", "FINE", "BAND", "STEP", "BOOST", "PEAK", "EQ",
})
_CONTROL_TOKEN_RE = re.compile(
    r"^(?:EN|ENB|PD|PDB|PWRDN|SHDN|RST|RESET|CLR|SET|SEL|MODE|CFG|CONF|CTRL|CTL|CNTL|"
    r"TRIM|CAL|CODE|GAIN|DLY|DELAY|TUNE|VTUNE|VCTRL|VCTL|VCON|BYP|TEST|SCAN|SW|EQ|BOOST|PEAK|BAND|COARSE|FINE)"
    r"(?:[_0-9][A-Z0-9_]*)?$"
)
_CONTROL_BUS_RE = re.compile(r"^(?:F|FB|T|S|C|W|K|B|SA|SB|SAB|SBB|SEL|CTL|CTRL|SW|CAL|TRIM|CODE|DLY)[0-9]+B?$")
_CONTROL_SUFFIX_RE = re.compile(
    r"^[A-Z0-9_]+_(?:EN|ENB|PD|RST|RSTB|SEL|CTRL|CTL|MODE|CFG|TRIM|CAL|CODE|SW|TUNE|DLY|GAIN|B)$"
)
_SYMMETRIC_PAIRS = frozenset({
    ("P", "N"), ("PLUS", "MINUS"), ("POS", "NEG"), ("A", "B"), ("1", "2"), ("IN", "OUT"), ("T1", "T2"),
})

_INV_TOKENS = frozenset({"INV", "INVERTER", "NOT"})
_BUF_TOKENS = frozenset({"BUF", "BUFFER"})
_OPAMP_TOKENS = frozenset({"OPAMP", "OTA", "COMP", "COMPARATOR", "DIFFAMP", "AMP", "SENSEAMP"})
_SHAPE_DISQUALIFY = frozenset({
    "DIV", "MIX", "MIXER", "VCO", "PLL", "LDO", "LATCH", "FF", "DFF", "NAND", "NOR", "XOR", "XNOR",
    "MUX", "DEMUX", "PI", "CTLE", "PFD", "CP", "DAC", "ADC", "SAR", "BGR", "BG", "ESD", "TCOIL",
    "CLAMP", "SAMPLE", "RAMP", "STAMP", "BIAS", "SWITCH", "SW", "REG", "LOGIC", "ARRAY", "BANK",
    "CML", "DIST", "GEN", "FILTER", "LF", "SSPD",
})


@dataclass(frozen=True)
class SubcktPinLayout:
    """Canonical 5-bucket semantic pin assignment and recognized iconic shape."""

    left_inputs: tuple[str, ...]
    left_controls: tuple[str, ...]
    right_outputs: tuple[str, ...]
    top_power: tuple[str, ...]
    bottom_ground_neg: tuple[str, ...]
    shape: str = "rect"

    @property
    def left_all(self) -> tuple[str, ...]:
        return self.left_inputs + self.left_controls


@dataclass(frozen=True)
class SubcktGeometry:
    """Exact local geometry for a subcircuit symbol centered at (0, 0)."""

    width: float
    height: float
    keepout_half_w: float
    keepout_half_h: float
    pins: dict[str, tuple[float, float, Direction]]
    left_divider_y: float | None = None
    shape: str = "rect"
    name_above_rails: bool = False


def _norm_pin(pname: str) -> str:
    return _BUS_IDX_RE.sub("", pname.strip().upper())


def _is_explicit_signal_pin(pname: str) -> bool:
    up = _norm_pin(pname)
    return bool(
        up in _OUTPUT_EXACT
        or up in _CONTROL_EXACT
        or _INPUT_PREFIX_RE.match(up)
        or _OUTPUT_PREFIX_RE.match(up)
        or _CONTROL_TOKEN_RE.match(up)
        or _CONTROL_BUS_RE.match(up)
    )


def _is_positive_supply(pname: str, net: str, power_rails: Collection[str]) -> bool:
    up = _norm_pin(pname)
    if _OUTPUT_SUFFIX_RE.match(up) or _CONTROL_SUFFIX_RE.match(up):
        return False
    if _POS_SUPPLY_RE.match(up):
        return True
    return bool(net and net in power_rails and not _is_explicit_signal_pin(pname))


def _is_negative_or_ground(pname: str, net: str, ground_rails: Collection[str]) -> bool:
    up = _norm_pin(pname)
    if _OUTPUT_SUFFIX_RE.match(up) or _CONTROL_SUFFIX_RE.match(up):
        return False
    if _NEG_GROUND_RE.match(up):
        return True
    return bool(net and net in ground_rails and not _is_explicit_signal_pin(pname))


def _is_control_pin(pname: str) -> bool:
    up = _norm_pin(pname)
    if up in _OUTPUT_EXACT:
        return False
    if up in _CONTROL_EXACT or _CONTROL_BUS_RE.match(up):
        return True
    if _CONTROL_TOKEN_RE.match(up) and not up.startswith(("OUT", "VOUT", "IOUT", "DOUT")):
        return True
    return bool(_CONTROL_SUFFIX_RE.match(up) and not up.startswith(("OUT", "VOUT", "Q_", "Y_")))


def _is_output_pin(pname: str) -> bool:
    up = _norm_pin(pname)
    if up in _OUTPUT_EXACT:
        return True
    if _OUTPUT_SUFFIX_RE.match(up):
        return True
    if _INPUT_PREFIX_RE.match(up):
        return False
    return bool(_OUTPUT_PREFIX_RE.match(up))


def _module_tokens(module_name: str) -> set[str]:
    tokens = {t for t in re.split(r"[^A-Za-z0-9]+", module_name.upper()) if t}
    expanded = set(tokens)
    for t in tokens:
        m = re.match(r"^([A-Z]+)(?:X?[0-9]+[A-Z0-9]*)$", t)
        if m:
            expanded.add(m.group(1))
    return expanded


def detect_subckt_shape(
    module_name: str,
    left_inputs: Collection[str],
    left_controls: Collection[str],
    right_outputs: Collection[str],
    top_power: Collection[str],
    bottom_ground_neg: Collection[str],
) -> str:
    """Return an iconic shape name ('inverter', 'buffer', 'opamp') only when unambiguously matched."""
    tokens = _module_tokens(module_name)
    if not tokens or (tokens & _SHAPE_DISQUALIFY):
        return "rect"
    n_in, n_ctrl, n_out = len(left_inputs), len(left_controls), len(right_outputs)
    n_top, n_bot = len(top_power), len(bottom_ground_neg)
    if n_in == 1 and n_ctrl == 0 and n_out == 1 and n_top <= 1 and n_bot <= 1:
        if tokens & _INV_TOKENS:
            return "inverter"
        if tokens & _BUF_TOKENS:
            return "buffer"
    if n_in == 2 and n_out in (1, 2) and n_ctrl <= 2 and n_top <= 1 and n_bot <= 1 and (tokens & _OPAMP_TOKENS):
        return "opamp"
    return "rect"


def classify_subckt_pins(
    pin_bindings: Mapping[str, str],
    *,
    module_name: str = "",
    power_rails: Collection[str] = (),
    ground_rails: Collection[str] = (),
    module_ports: Mapping[str, object] | None = None,
    port_directions: Mapping[str, str] | None = None,
) -> SubcktPinLayout:
    """Classify subcircuit pins into strictly semantic top/bottom/left-in/left-ctrl/right-out buckets."""
    p_rails, g_rails = set(power_rails), set(ground_rails)
    mod_ports = module_ports or {}
    pdirs = port_directions or {}
    norm_pins = {_norm_pin(pn) for pn in pin_bindings}
    has_primary_clk = any(_PRIMARY_CLK_RE.match(up) for up in norm_pins)
    has_explicit_pos_rail = any(
        _norm_pin(pn) != "VP" and _is_positive_supply(pn, net, p_rails) for pn, net in pin_bindings.items()
    )
    has_explicit_neg_rail = any(
        _norm_pin(pn) != "VN" and _is_negative_or_ground(pn, net, g_rails) for pn, net in pin_bindings.items()
    )
    has_quad_iq = {"IP", "IN", "QP", "QN"}.issubset(norm_pins)
    has_vp_vn_pair = "VP" in norm_pins and "VN" in norm_pins
    mod_toks = _module_tokens(module_name)
    is_quad_source = bool(mod_toks & {"DIV", "DIV2", "VCO", "OSC", "GEN", "PLL"})
    is_quad_sink = has_quad_iq and not is_quad_source and any(
        _is_output_pin(pn) and _norm_pin(pn) not in {"QP", "QN"} for pn in pin_bindings
    )
    is_logic_driver = bool(mod_toks & {"LOGIC", "CTRL", "FSM", "CONTROLLER", "DECODER", "ENCODER"})
    top_p: list[str] = []
    bot_p: list[str] = []
    left_in: list[str] = []
    left_ctrl: list[str] = []
    right_out: list[str] = []

    for pname, net in pin_bindings.items():
        up_raw = _norm_pin(pname)
        if up_raw == "VP" and has_explicit_pos_rail:
            pass
        elif _is_positive_supply(pname, net, p_rails) or (up_raw == "VP" and not has_explicit_pos_rail):
            top_p.append(pname)
            continue
        if up_raw == "VN" and has_explicit_neg_rail:
            pass
        elif _is_negative_or_ground(pname, net, g_rails) or (up_raw == "VN" and not has_explicit_neg_rail):
            bot_p.append(pname)
            continue
        explicit_dir = str(pdirs.get(pname, "")).lower()
        if explicit_dir == "out":
            right_out.append(pname)
            continue
        if explicit_dir == "in":
            (left_ctrl if _is_control_pin(pname) else left_in).append(pname)
            continue
        up = _norm_pin(pname)
        is_derived_clk_out = (
            has_primary_clk
            and (up.startswith("CLK_") or up.startswith("CK_"))
            and not _PRIMARY_CLK_RE.match(up)
            and not _COMPLEMENT_CLK_RE.match(up)
        )
        if is_quad_sink and up in {"IP", "IN", "QP", "QN"}:
            left_in.append(pname)
            continue
        is_logic_bit_out = is_logic_driver and bool(re.match(r"^(?:B_[PN]|BIT|SW|CTRL)\d+$", up))
        is_quad_i_out = has_quad_iq and is_quad_source and up in {"IP", "IN"}
        is_diff_v_out = has_vp_vn_pair and has_explicit_pos_rail and has_explicit_neg_rail and up in {"VP", "VN"}
        if _is_output_pin(pname) or is_derived_clk_out or is_logic_bit_out or is_quad_i_out or is_diff_v_out:
            right_out.append(pname)
            continue
        if _is_control_pin(pname):
            left_ctrl.append(pname)
            continue
        parent_dir = str(getattr(mod_ports.get(net), "direction", "")).lower() if net in mod_ports else ""
        if parent_dir == "out" and not _INPUT_PREFIX_RE.match(pname.strip().upper()):
            right_out.append(pname)
            continue
        left_in.append(pname)

    if not right_out and left_in:
        mod_toks = _module_tokens(module_name)
        if not left_ctrl and len(left_in) == 2:
            pair_u = (left_in[0].strip().upper(), left_in[1].strip().upper())
            if pair_u in _SYMMETRIC_PAIRS or (pair_u[1], pair_u[0]) in _SYMMETRIC_PAIRS:
                right_out.append(left_in.pop())
        elif mod_toks & {"GEN", "BGR", "BANDGAP", "OSC"} and not (mod_toks & {"LOGIC", "SW", "SWITCH"}):
            right_out.extend(left_in)
            left_in.clear()

    shape = detect_subckt_shape(module_name, left_in, left_ctrl, right_out, top_p, bot_p)
    return SubcktPinLayout(
        left_inputs=tuple(left_in),
        left_controls=tuple(left_ctrl),
        right_outputs=tuple(right_out),
        top_power=tuple(top_p),
        bottom_ground_neg=tuple(bot_p),
        shape=shape,
    )


def _order_diff_inputs(inputs: tuple[str, ...]) -> tuple[str, str]:
    if len(inputs) != 2:
        return (inputs[0], inputs[1])
    a, b = inputs[0], inputs[1]
    ua, ub = a.upper(), b.upper()
    if ua.endswith(("N", "M", "MINUS", "-")) and not ua.endswith(("IN", "EN")) and ub.endswith(("P", "PLUS", "+")):
        return (b, a)
    return (a, b)


def compute_subckt_geometry(name: str, module_name: str, layout: SubcktPinLayout) -> SubcktGeometry:
    """Compute exact local pin coordinates and keepout extents for any SubcktPinLayout."""
    if layout.shape in ("inverter", "buffer"):
        w, h = 72.0, 56.0
        bubble_d = 9.0 if layout.shape == "inverter" else 0.0
        total_hw = (w + bubble_d) / 2.0
        hh = h / 2.0
        pins: dict[str, tuple[float, float, Direction]] = {}
        if layout.left_inputs:
            pins[layout.left_inputs[0]] = (-total_hw - 14.0, 0.0, Direction.LEFT)
        if layout.right_outputs:
            pins[layout.right_outputs[0]] = (total_hw + 14.0, 0.0, Direction.RIGHT)
        if layout.top_power:
            pins[layout.top_power[0]] = (0.0, -hh - 12.0, Direction.UP)
        if layout.bottom_ground_neg:
            pins[layout.bottom_ground_neg[0]] = (0.0, hh + 12.0, Direction.DOWN)
        return SubcktGeometry(w, h, total_hw + 16.0, hh + 14.0, pins, shape=layout.shape)

    if layout.shape == "opamp":
        w = 104.0
        h = 84.0 + 16.0 * len(layout.left_controls)
        hw, hh = w / 2.0, h / 2.0
        pins = {}
        inp_top, inp_bot = _order_diff_inputs(layout.left_inputs)
        pins[inp_top] = (-hw - 16.0, -20.0, Direction.LEFT)
        pins[inp_bot] = (-hw - 16.0, 14.0, Direction.LEFT)
        for idx, ctrl in enumerate(layout.left_controls):
            pins[ctrl] = (-hw - 16.0, 32.0 + idx * 18.0, Direction.LEFT)
        if len(layout.right_outputs) == 1:
            pins[layout.right_outputs[0]] = (hw + 16.0, 0.0, Direction.RIGHT)
        elif len(layout.right_outputs) == 2:
            pins[layout.right_outputs[0]] = (hw + 16.0, -14.0, Direction.RIGHT)
            pins[layout.right_outputs[1]] = (hw + 16.0, 14.0, Direction.RIGHT)
        if layout.top_power:
            pins[layout.top_power[0]] = (0.0, -hh - 12.0, Direction.UP)
        if layout.bottom_ground_neg:
            pins[layout.bottom_ground_neg[0]] = (0.0, hh + 12.0, Direction.DOWN)
        return SubcktGeometry(w, h, hw + 18.0, hh + 14.0, pins, shape="opamp")

    left_all, right_all = layout.left_all, layout.right_outputs
    top_all, bot_all = layout.top_power, layout.bottom_ground_neg
    left_lbl_w = (max((len(p) for p in left_all), default=0) * 5.5 + 12.0) if left_all else 14.0
    right_lbl_w = (max((len(p) for p in right_all), default=0) * 5.5 + 12.0) if right_all else 14.0
    header_w = len(module_name) * 5.6 + 22.0
    rail_span = max(len(top_all), len(bot_all)) * 32.0 + 24.0
    total_ports = len(left_all) + len(right_all) + len(top_all) + len(bot_all)
    min_w = 148.0 if total_ports >= 8 else 130.0
    raw_w = max(min_w, left_lbl_w + right_lbl_w + 18.0, header_w, rail_span)
    w = min(280.0, float(int((raw_w + 3.99) // 4) * 4))

    has_group_gap = bool(layout.left_inputs and layout.left_controls)
    gap_px = 14.0 if has_group_gap else 0.0
    rows = max(len(left_all), len(right_all), 1)
    h = max(86.0, 26.0 + rows * 22.0 + gap_px)
    x1, y1, x2, y2 = -w / 2.0, -h / 2.0, w / 2.0, h / 2.0

    pins = {}
    cur_y = y1 + 32.0
    for pname in layout.left_inputs:
        pins[pname] = (x1 - 14.0, cur_y, Direction.LEFT)
        cur_y += 20.0
    divider_y: float | None = None
    if has_group_gap:
        divider_y = cur_y - 10.0 + gap_px / 2.0
        cur_y += gap_px
    for pname in layout.left_controls:
        pins[pname] = (x1 - 14.0, cur_y, Direction.LEFT)
        cur_y += 20.0
    for idx, pname in enumerate(right_all):
        pins[pname] = (x2 + 14.0, y1 + 32.0 + idx * 20.0, Direction.RIGHT)
    rail_step = 40.0 if max(len(top_all), len(bot_all)) <= 2 else 32.0
    for idx, pname in enumerate(top_all):
        pins[pname] = ((idx - (len(top_all) - 1) / 2.0) * rail_step, y1 - 12.0, Direction.UP)
    for idx, pname in enumerate(bot_all):
        pins[pname] = ((idx - (len(bot_all) - 1) / 2.0) * rail_step, y2 + 12.0, Direction.DOWN)

    leftmost_top_x = min((pins[p][0] for p in top_all), default=0.0)
    name_above_rails = bool(top_all) and (x1 + 2.0 + len(name) * 6.5 > leftmost_top_x - 8.0)
    top_pad = 22.0 if top_all else 18.0
    bot_pad = 16.0 if bot_all else 6.0
    return SubcktGeometry(
        width=w, height=h, keepout_half_w=w / 2.0 + 16.0,
        keepout_half_h=max(h / 2.0 + top_pad, h / 2.0 + bot_pad),
        pins=pins, left_divider_y=divider_y, shape="rect", name_above_rails=name_above_rails,
    )


def _render_iconic(
    cx: float, cy: float, *, name: str, module_name: str, layout: SubcktPinLayout, geom: SubcktGeometry
) -> tuple[str, dict[str, tuple[float, float]], tuple[float, float, float, float]]:
    hw, hh = geom.width / 2.0, geom.height / 2.0
    is_inv, is_opamp = layout.shape == "inverter", layout.shape == "opamp"
    bubble_r = 4.5
    shift_x = -bubble_r if is_inv else 0.0
    x1, x2, y1, y2 = cx - hw + shift_x, cx + hw + shift_x, cy - hh, cy + hh
    lines = [
        f'  <g class="instance subckt subckt-{layout.shape}" data-ref="{escape(name)}">',
        f"    <title>{escape(name)} [{escape(module_name)}]</title>",
        f'    <polygon points="{x1:.1f},{y1:.1f} {x2:.1f},{cy:.1f} {x1:.1f},{y2:.1f}" class="subckt-body" fill="#f8fafc" stroke="#1d4ed8" stroke-width="1.8" stroke-linejoin="round"/>',
    ]
    if is_inv:
        lines.append(f'    <circle cx="{x2 + bubble_r:.1f}" cy="{cy:.1f}" r="{bubble_r:.1f}" fill="#f8fafc" stroke="#1d4ed8" stroke-width="1.8"/>')

    world_pins: dict[str, tuple[float, float]] = {}
    if is_opamp:
        inp_top, inp_bot = _order_diff_inputs(layout.left_inputs)
        for pname, sign in ((inp_top, "+"), (inp_bot, "−")):
            px, py = cx + geom.pins[pname][0], cy + geom.pins[pname][1]
            lines.append(f'    <line x1="{px:.1f}" y1="{py:.1f}" x2="{x1:.1f}" y2="{py:.1f}" class="subckt-pin-lead" stroke="#0f172a" stroke-width="1.8"/>')
            lines.append(f'    <text x="{x1 + 6:.1f}" y="{py + 4:.1f}" font-size="11" font-weight="700" fill="#1e40af">{sign}</text>')
            lines.append(f'    <text x="{x1 + 17:.1f}" y="{py + 3:.1f}" class="subckt-pin" font-size="8.5" fill="#334155">{escape(pname)}</text>')
            world_pins[pname] = (px, py)
        for ctrl in layout.left_controls:
            px, py = cx + geom.pins[ctrl][0], cy + geom.pins[ctrl][1]
            lines.append(f'    <line x1="{px:.1f}" y1="{py:.1f}" x2="{x1:.1f}" y2="{py:.1f}" class="subckt-pin-lead" stroke="#475569" stroke-width="1.5"/>')
            lines.append(f'    <text x="{x1 + 6:.1f}" y="{py + 3:.1f}" class="subckt-pin" font-size="8" fill="#475569">{escape(ctrl)}</text>')
            world_pins[ctrl] = (px, py)
        for pname in layout.right_outputs:
            px, py = cx + geom.pins[pname][0], cy + geom.pins[pname][1]
            sx = x2 - (abs(py - cy) / max(hh, 1.0)) * geom.width
            lines.append(f'    <line x1="{sx:.1f}" y1="{py:.1f}" x2="{px:.1f}" y2="{py:.1f}" class="subckt-pin-lead" stroke="#0f172a" stroke-width="1.8"/>')
            lines.append(f'    <text x="{px - 2:.1f}" y="{py - 4:.1f}" text-anchor="end" class="subckt-pin" font-size="8" fill="#334155">{escape(pname)}</text>')
            world_pins[pname] = (px, py)
    else:
        if layout.left_inputs:
            pname = layout.left_inputs[0]
            px, py = cx + geom.pins[pname][0], cy + geom.pins[pname][1]
            lines.append(f'    <line x1="{px:.1f}" y1="{py:.1f}" x2="{x1:.1f}" y2="{py:.1f}" class="subckt-pin-lead" stroke="#0f172a" stroke-width="1.8"/>')
            lines.append(f'    <text x="{x1 + 5:.1f}" y="{py + 3:.1f}" class="subckt-pin" font-size="8.5" fill="#334155">{escape(pname)}</text>')
            world_pins[pname] = (px, py)
        if layout.right_outputs:
            pname = layout.right_outputs[0]
            px, py = cx + geom.pins[pname][0], cy + geom.pins[pname][1]
            sx = x2 + (2 * bubble_r if is_inv else 0.0)
            lines.append(f'    <line x1="{sx:.1f}" y1="{py:.1f}" x2="{px:.1f}" y2="{py:.1f}" class="subckt-pin-lead" stroke="#0f172a" stroke-width="1.8"/>')
            world_pins[pname] = (px, py)

    if layout.top_power:
        pname = layout.top_power[0]
        px, py = cx + geom.pins[pname][0], cy + geom.pins[pname][1]
        lines.append(f'    <line x1="{px:.1f}" y1="{py:.1f}" x2="{px:.1f}" y2="{(y1 + cy) * 0.5:.1f}" stroke="#dc2626" stroke-width="1.6"/>')
        world_pins[pname] = (px, py)
    if layout.bottom_ground_neg:
        pname = layout.bottom_ground_neg[0]
        px, py = cx + geom.pins[pname][0], cy + geom.pins[pname][1]
        lines.append(f'    <line x1="{px:.1f}" y1="{(y2 + cy) * 0.5:.1f}" x2="{px:.1f}" y2="{py:.1f}" stroke="#334155" stroke-width="1.6"/>')
        world_pins[pname] = (px, py)

    lines.append(f'    <text x="{x1:.1f}" y="{y1 - 6:.1f}" class="instance-name" text-anchor="start" font-size="11" font-weight="700" fill="#0f172a">{escape(name)}</text>')
    lines.append(f'    <text x="{x1:.1f}" y="{y2 + 12:.1f}" class="subckt-module" text-anchor="start" font-size="8.5" font-weight="600" fill="#1e40af">{escape(module_name)}</text>')
    lines.append("  </g>")
    bbox = (cx - geom.keepout_half_w, cy - geom.keepout_half_h, cx + geom.keepout_half_w, cy + geom.keepout_half_h)
    return "\n".join(lines), world_pins, bbox


def render_subckt_symbol(
    cx: float, cy: float, *, name: str, module_name: str, layout: SubcktPinLayout
) -> tuple[str, dict[str, tuple[float, float]], tuple[float, float, float, float]]:
    """Render SVG, exact world pin map, and keepout bbox for a classified SubcktPinLayout."""
    geom = compute_subckt_geometry(name, module_name, layout)
    if layout.shape != "rect":
        return _render_iconic(cx, cy, name=name, module_name=module_name, layout=layout, geom=geom)

    w, h = geom.width, geom.height
    x1, y1, x2, y2 = cx - w / 2.0, cy - h / 2.0, cx + w / 2.0, cy + h / 2.0
    title_x = (x1 + 2.0) if layout.top_power else cx
    title_anchor = "start" if layout.top_power else "middle"
    title_y = (y1 - 15.0) if geom.name_above_rails else (y1 - 7.0)

    lines = [
        f'  <g class="instance subckt" data-ref="{escape(name)}">',
        f"    <title>{escape(name)} [{escape(module_name)}]</title>",
        f'    <rect x="{x1:.1f}" y="{y1:.1f}" width="{w:.1f}" height="{h:.1f}" rx="6" class="subckt-body" fill="#f8fafc" stroke="#1d4ed8" stroke-width="1.8"/>',
        f'    <rect x="{x1 + 1:.1f}" y="{y1 + 1:.1f}" width="{w - 2:.1f}" class="subckt-header" height="22.0" rx="5" fill="#dbeafe"/>',
        f'    <line x1="{x1:.1f}" y1="{y1 + 23:.1f}" x2="{x2:.1f}" y2="{y1 + 23:.1f}" class="subckt-divider" stroke="#93c5fd" stroke-width="1"/>',
        f'    <text x="{title_x:.1f}" y="{title_y:.1f}" class="instance-name" text-anchor="{title_anchor}" font-size="11.5" font-weight="700" fill="#0f172a">{escape(name)}</text>',
        f'    <text x="{cx:.1f}" y="{y1 + 16:.1f}" class="subckt-module" text-anchor="middle" font-size="9.5" font-weight="700" fill="#1e40af">{escape(module_name)}</text>',
    ]
    world_pins: dict[str, tuple[float, float]] = {}

    for pname in layout.left_inputs:
        px, py = cx + geom.pins[pname][0], cy + geom.pins[pname][1]
        lines.append(f'    <line x1="{px:.1f}" y1="{py:.1f}" x2="{x1:.1f}" y2="{py:.1f}" class="subckt-pin-lead" stroke="#0f172a" stroke-width="1.8"/>')
        lines.append(f'    <text x="{x1 + 6:.1f}" y="{py + 3:.1f}" class="subckt-pin" font-size="9" fill="#1e293b">{escape(pname)}</text>')
        world_pins[pname] = (px, py)

    if geom.left_divider_y is not None:
        div_y = cy + geom.left_divider_y
        div_x2 = x1 + min(w * 0.52, w - 12.0)
        lines.append(f'    <line x1="{x1 + 5:.1f}" y1="{div_y:.1f}" x2="{div_x2:.1f}" y2="{div_y:.1f}" class="subckt-group-divider" stroke="#cbd5e1" stroke-width="1" stroke-dasharray="3,2"/>')

    for pname in layout.left_controls:
        px, py = cx + geom.pins[pname][0], cy + geom.pins[pname][1]
        lines.append(f'    <line x1="{px:.1f}" y1="{py:.1f}" x2="{x1:.1f}" y2="{py:.1f}" class="subckt-pin-lead subckt-ctrl-lead" stroke="#475569" stroke-width="1.6"/>')
        lines.append(f'    <text x="{x1 + 6:.1f}" y="{py + 3:.1f}" class="subckt-pin subckt-ctrl-pin" font-size="8.8" fill="#475569">{escape(pname)}</text>')
        world_pins[pname] = (px, py)

    for pname in layout.right_outputs:
        px, py = cx + geom.pins[pname][0], cy + geom.pins[pname][1]
        lines.append(f'    <line x1="{x2:.1f}" y1="{py:.1f}" x2="{px:.1f}" y2="{py:.1f}" class="subckt-pin-lead" stroke="#0f172a" stroke-width="1.8"/>')
        lines.append(f'    <text x="{x2 - 6:.1f}" y="{py + 3:.1f}" text-anchor="end" class="subckt-pin" font-size="9" fill="#1e293b">{escape(pname)}</text>')
        world_pins[pname] = (px, py)

    for pname in layout.top_power:
        px, py = cx + geom.pins[pname][0], cy + geom.pins[pname][1]
        lines.append(f'    <line x1="{px:.1f}" y1="{py:.1f}" x2="{px:.1f}" y2="{y1:.1f}" stroke="#dc2626" stroke-width="1.6"/>')
        lines.append(f'    <text x="{px + 3:.1f}" y="{y1 - 3:.1f}" class="subckt-rail-pin" font-size="7.5" fill="#b91c1c">{escape(pname)}</text>')
        world_pins[pname] = (px, py)

    for pname in layout.bottom_ground_neg:
        px, py = cx + geom.pins[pname][0], cy + geom.pins[pname][1]
        lines.append(f'    <line x1="{px:.1f}" y1="{y2:.1f}" x2="{px:.1f}" y2="{py:.1f}" stroke="#334155" stroke-width="1.6"/>')
        lines.append(f'    <text x="{px:.1f}" y="{y2 - 4:.1f}" text-anchor="middle" class="subckt-rail-pin" font-size="7.5" fill="#475569">{escape(pname)}</text>')
        world_pins[pname] = (px, py)

    lines.append("  </g>")
    bbox = (cx - geom.keepout_half_w, cy - geom.keepout_half_h, cx + geom.keepout_half_w, cy + geom.keepout_half_h)
    return "\n".join(lines), world_pins, bbox
