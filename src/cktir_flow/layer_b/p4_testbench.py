"""Layer B — P4 Testbench & Top Chip: Single-DUT testbenches and small hierarchical top chips."""
from __future__ import annotations

import math
import re
from collections import defaultdict

from cktir.model import Module

from ..config import FlowConfig
from ..layer_a import D4_IDENTITY, D4_ROT90, build_device_box, render_device_box, snap_to_grid
from ..layer_a.primitives import SymbolRender, draw_subckt_block
from ..layer_a.subckt_symbol import _is_control_pin, _is_negative_or_ground, _is_positive_supply, classify_subckt_pins


def _place_single_dut_testbench(
    module: Module,
    power_rails: set[str],
    ground_rails: set[str],
    config: FlowConfig,
) -> tuple[dict[str, SymbolRender], dict[str, SymbolRender]]:
    """Place a single-DUT testbench (e.g., SAR_ADC_8B_TB) as stimulus-left / DUT-center / load-right."""
    g = config.grid_unit
    all_rails = power_rails | ground_rails
    dut_name = next(iter(sorted(module.instances)))
    dut_inst = module.instances[dut_name]

    # Classify DUT pins into stimulus (left) vs load/output (right)
    src_nets: set[str] = set()
    for dev in module.devices.values():
        if dev.kind.lower() in ("vsrc", "isrc"):
            src_nets.update(n for n in dev.pins.values() if n and n not in all_rails)

    left_in: list[str] = []
    left_ctrl: list[str] = []
    right_p: list[str] = []
    top_p: list[str] = []
    bot_p: list[str] = []
    for pname, net in dut_inst.pin_bindings.items():
        if _is_positive_supply(pname, net, power_rails):
            top_p.append(pname)
        elif _is_negative_or_ground(pname, net, ground_rails):
            bot_p.append(pname)
        elif net in src_nets:
            if _is_control_pin(pname):
                left_ctrl.append(pname)
            else:
                left_in.append(pname)
        else:
            right_p.append(pname)

    # Sort D0..D7 naturally on right side
    right_p.sort(key=lambda s: (0 if re.match(r"^D\d+$", s) else 1, s))
    dut_cx = snap_to_grid(460.0, g)
    dut_cy = snap_to_grid(320.0, g)
    dut_sym = draw_subckt_block(
        dut_cx,
        dut_cy,
        name=dut_name,
        module_name=dut_inst.module_name,
        ports=list(dut_inst.pin_bindings.keys()),
        left_ports=left_in,
        left_controls=left_ctrl,
        right_ports=right_p,
        top_ports=top_p,
        bottom_ports=bot_p,
    )
    placed_insts = {dut_name: dut_sym}
    placed_devs: dict[str, SymbolRender] = {}

    # Partition devices into left (sources + source-only passives) vs right (DUT output loads)
    right_nets = {dut_inst.pin_bindings[p] for p in right_p}
    left_refs: list[str] = []
    right_refs: list[str] = []
    for ref in sorted(module.devices):
        dev = module.devices[ref]
        if dev.kind.lower() in ("vsrc", "isrc"):
            left_refs.append(ref)
        elif any(n in right_nets for n in dev.pins.values()):
            right_refs.append(ref)
        elif any(n in src_nets for n in dev.pins.values()):
            left_refs.append(ref)
        else:
            right_refs.append(ref)

    # Place left stimulus devices in a compact 2-column grid
    left_cols = 2
    for idx, ref in enumerate(left_refs):
        c = idx % left_cols
        r = idx // left_cols
        cx = snap_to_grid(140.0 + c * 140.0, g)
        cy = snap_to_grid(160.0 + r * 140.0, g)
        dev = module.devices[ref]
        placed_devs[ref] = render_device_box(build_device_box(dev), dev, cx, cy)

    # Place right load passives in a compact 3-column grid (horizontal resistors for compact busing)
    right_cols = max(2, min(3, math.ceil(math.sqrt(max(1, len(right_refs))))))
    for idx, ref in enumerate(right_refs):
        c = idx % right_cols
        r = idx // right_cols
        cx = snap_to_grid(660.0 + c * 160.0, g)
        cy = snap_to_grid(160.0 + r * 140.0, g)
        dev = module.devices[ref]
        t = D4_ROT90 if dev.kind.lower() == "res" and len(right_refs) >= 6 else D4_IDENTITY
        placed_devs[ref] = render_device_box(build_device_box(dev, transform=t), dev, cx, cy)

    return placed_devs, placed_insts


def _place_hierarchical_top_chip(
    module: Module,
    power_rails: set[str],
    ground_rails: set[str],
    config: FlowConfig,
) -> tuple[dict[str, SymbolRender], dict[str, tuple[float, float]], dict[str, tuple[float, float]]]:
    """Place a small multi-instance top-level chip (2..12 instances) in signal-flow columns."""
    g = config.grid_unit
    all_rails = power_rails | ground_rails
    in_ports = {p.name for p in module.ports.values() if p.direction == "in" and p.name not in all_rails}
    out_ports = {p.name for p in module.ports.values() if p.direction == "out" and p.name not in all_rails}

    # Assign each instance to column 0 (inputs/bias), 1 (core/DAC/comp), or 2 (digital/outputs)
    col_buckets: dict[int, list[str]] = {0: [], 1: [], 2: []}
    for iname in sorted(module.instances):
        inst = module.instances[iname]
        nets = set(inst.pin_bindings.values()) - all_rails
        has_in = bool(nets & in_ports)
        has_out = bool(nets & out_ports)
        up = (iname + "_" + inst.module_name).upper()
        if (has_out and not has_in) or "LOGIC" in up or "CLK" in up:
            col_buckets[2].append(iname)
        elif has_in or "BIAS" in up or "SW" in up:
            col_buckets[0].append(iname)
        else:
            col_buckets[1].append(iname)

    non_empty_cols = [
        sorted(col_buckets[c], key=lambda n: (-len(module.instances[n].pin_bindings), n))
        for c in (0, 1, 2)
        if col_buckets[c]
    ]
    placed_insts: dict[str, SymbolRender] = {}
    local_left: dict[str, tuple[float, float]] = {}
    local_right: dict[str, tuple[float, float]] = {}

    inst_col: dict[str, int] = {
        iname: c_idx for c_idx, names in enumerate(non_empty_cols) for iname in names
    }
    net_cols: dict[str, set[int]] = defaultdict(set)
    for iname, c_idx in inst_col.items():
        for net in module.instances[iname].pin_bindings.values():
            if net and net not in all_rails:
                net_cols[net].add(c_idx)

    col_pitch = 320.0
    start_x = snap_to_grid(260.0, g)

    for c_idx, names in enumerate(non_empty_cols):
        cx = snap_to_grid(start_x + c_idx * col_pitch, g)
        cur_y = 140.0
        for iname in names:
            inst = module.instances[iname]
            layout = classify_subckt_pins(
                inst.pin_bindings,
                module_name=inst.module_name,
                power_rails=power_rails,
                ground_rails=ground_rails,
                module_ports=module.ports,
            )
            probe = draw_subckt_block(
                0.0,
                0.0,
                name=iname,
                module_name=inst.module_name,
                ports=list(inst.pin_bindings.keys()),
                left_ports=list(layout.left_inputs),
                left_controls=list(layout.left_controls),
                right_ports=list(layout.right_outputs),
                top_ports=list(layout.top_power),
                bottom_ports=list(layout.bottom_ground_neg),
                shape=layout.shape,
            )
            block_h = probe.bbox[3] - probe.bbox[1]
            cy = snap_to_grid(cur_y + block_h / 2.0, g)
            sym = draw_subckt_block(
                cx,
                cy,
                name=iname,
                module_name=inst.module_name,
                ports=list(inst.pin_bindings.keys()),
                left_ports=list(layout.left_inputs),
                left_controls=list(layout.left_controls),
                right_ports=list(layout.right_outputs),
                top_ports=list(layout.top_power),
                bottom_ports=list(layout.bottom_ground_neg),
                shape=layout.shape,
            )
            placed_insts[iname] = sym
            cur_y = snap_to_grid(sym.bbox[3] + 80.0, g)

    return placed_insts, local_left, local_right
