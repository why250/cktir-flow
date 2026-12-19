"""Layer B — P4 Arrays: Folded passive arrays, bit-slice instance matrices, and port classification."""
from __future__ import annotations

import re
from collections import defaultdict
from html import escape

from cktir.model import Module

from ..config import FlowConfig
from ..layer_a import D4_IDENTITY, build_device_box, render_device_box, snap_to_grid
from ..layer_a.primitives import SymbolRender, draw_subckt_block
from ..layer_a.subckt_symbol import classify_subckt_pins
from .snapshot import FoldedArrayGroup

_BIT_SUFFIX_RE = re.compile(r"^([A-Za-z_]+?)(\d+)$")


def _place_folded_passive_array_module(
    module: Module,
    group: FoldedArrayGroup,
    config: FlowConfig,
) -> tuple[
    dict[str, SymbolRender],
    dict[str, tuple[float, float]],
    dict[str, tuple[float, float]],
    list[str],
    set[tuple[str, str, str]],
]:
    """Place a folded multi-row differential/single-ended passive array (e.g., CDAC_ARRAY_8B) cleanly on Lambda."""
    g = config.grid_unit
    col_pitch = 160.0
    row_pitch = 160.0
    bank_gap = 120.0
    start_x = snap_to_grid(180.0, g)
    start_y = snap_to_grid(160.0, g)

    placed_devs: dict[str, SymbolRender] = {}
    local_left_ports: dict[str, tuple[float, float]] = {}
    local_right_ports: dict[str, tuple[float, float]] = {}
    internal_svg: list[str] = []
    routed_pairs: set[tuple[str, str, str]] = set()

    cur_bank_x = start_x
    for bank_idx, bank in enumerate(group.banks):
        row_pins: dict[int, list[tuple[str, float, float]]] = defaultdict(list)
        for idx, ref in enumerate(bank.member_refs):
            r = idx // bank.cols
            c = idx % bank.cols
            eff_c = (bank.cols - 1 - c) if bank.mirrored else c
            cx = snap_to_grid(cur_bank_x + eff_c * col_pitch, g)
            cy = snap_to_grid(start_y + r * row_pitch, g)

            dev = module.devices[ref]
            pin_swapped = dev.pins.get("N") == bank.common_net and dev.pins.get("P") != bank.common_net
            gbox = build_device_box(dev, transform=D4_IDENTITY, pin_swapped=pin_swapped)
            sym = render_device_box(gbox, dev, cx, cy)
            placed_devs[ref] = sym

            common_pin_name = "N" if pin_swapped else "P"
            other_pin_name = "P" if pin_swapped else "N"
            top_x, top_y = sym.pins[common_pin_name]
            bot_x, bot_y = sym.pins[other_pin_name]
            row_pins[r].append((ref, top_x, top_y))

            other_net = dev.pins.get(other_pin_name, "")
            if other_net in module.ports:
                deg = sum(1 for d in module.devices.values() if other_net in d.pins.values())
                if deg == 1:
                    if bank_idx == 0 and not bank.mirrored:
                        local_left_ports[other_net] = (bot_x, bot_y)
                    else:
                        local_right_ports[other_net] = (bot_x, bot_y)

        spine_x = (
            snap_to_grid(cur_bank_x - 60.0, g)
            if not bank.mirrored
            else snap_to_grid(cur_bank_x + (bank.cols - 1) * col_pitch + 90.0, g)
        )
        bus_ys: list[float] = []
        all_bank_refs: list[str] = []
        for r in sorted(row_pins):
            pts = sorted(row_pins[r], key=lambda item: item[1])
            bus_y = pts[0][2] - 20.0
            bus_ys.append(bus_y)
            x_min = min(spine_x, pts[0][1])
            x_max = max(spine_x, pts[-1][1])
            internal_svg.append(
                f'    <path d="M {x_min:.1f} {bus_y:.1f} L {x_max:.1f} {bus_y:.1f}" data-net="{escape(bank.common_net)}" data-net-class="bus" '
                f'fill="none" stroke="#0284c7" stroke-width="1.8" stroke-linecap="round"/>'
            )
            for ref, px, py in pts:
                all_bank_refs.append(ref)
                internal_svg.append(
                    f'    <path d="M {px:.1f} {py:.1f} L {px:.1f} {bus_y:.1f}" data-net="{escape(bank.common_net)}" data-net-class="bus" '
                    f'fill="none" stroke="#0284c7" stroke-width="1.8" stroke-linecap="round"/>'
                )
                if x_min + 1.0 < px < x_max - 1.0:
                    internal_svg.append(f'    <circle cx="{px:.1f}" cy="{bus_y:.1f}" r="3.0" fill="#0284c7"/>')

        if len(bus_ys) >= 2:
            internal_svg.append(
                f'    <path d="M {spine_x:.1f} {min(bus_ys):.1f} L {spine_x:.1f} {max(bus_ys):.1f}" data-net="{escape(bank.common_net)}" data-net-class="bus" '
                f'fill="none" stroke="#0284c7" stroke-width="1.8" stroke-linecap="round"/>'
            )
            for by in bus_ys[1:-1]:
                internal_svg.append(f'    <circle cx="{spine_x:.1f}" cy="{by:.1f}" r="3.0" fill="#0284c7"/>')

        for i in range(1, len(all_bank_refs)):
            routed_pairs.add((bank.common_net, all_bank_refs[0], all_bank_refs[i]))

        mid_bus_y = bus_ys[len(bus_ys) // 2] if bus_ys else start_y
        if bank.common_net in module.ports:
            if not bank.mirrored:
                local_left_ports[bank.common_net] = (spine_x, mid_bus_y)
            else:
                local_right_ports[bank.common_net] = (spine_x, mid_bus_y)

        cur_bank_x = snap_to_grid(cur_bank_x + (bank.cols - 1) * col_pitch + bank_gap + 120.0, g)

    return placed_devs, local_left_ports, local_right_ports, internal_svg, routed_pairs


def _detect_bit_slice_instance_matrix(
    module: Module,
    col_map: dict[str, int],
) -> tuple[list[str], list[int], dict[tuple[str, int], str]] | None:
    """Detect structured multi-stage bit-slice instance arrays (e.g., SAR_LOGIC_8B: XSEQ/XBIT/XDRVP/XDRVN)."""
    if module.devices or len(module.instances) < 8:
        return None
    by_prefix: dict[str, dict[int, str]] = defaultdict(dict)
    for iname in sorted(module.instances):
        m = _BIT_SUFFIX_RE.match(iname)
        if not m:
            return None
        prefix, idx = m.group(1), int(m.group(2))
        by_prefix[prefix][idx] = iname

    if len(by_prefix) < 2:
        return None
    bit_sets = [set(rows.keys()) for rows in by_prefix.values()]
    common_bits = set.intersection(*bit_sets)
    if len(common_bits) < 4 or any(len(s) != len(common_bits) for s in bit_sets):
        return None

    def _prefix_rank(pref: str) -> tuple[float, str]:
        ranks = [col_map.get(f"inst:{iname}", 0) for iname in by_prefix[pref].values()]
        return (sum(ranks) / max(1, len(ranks)), pref)

    prefixes = sorted(by_prefix, key=_prefix_rank)
    bits = sorted(common_bits, reverse=True)
    cell_map = {(pref, b): by_prefix[pref][b] for pref in prefixes for b in bits}
    return prefixes, bits, cell_map


def _classify_instance_ports(
    pin_bindings: dict[str, str],
    power_rails: set[str],
    ground_rails: set[str],
    module_ports: dict[str, object],
    *,
    module_name: str = "",
) -> tuple[list[str], list[str], list[str], list[str]]:
    """Split instance pins via the canonical Layer A semantic classifier."""
    layout = classify_subckt_pins(
        pin_bindings,
        module_name=module_name,
        power_rails=power_rails,
        ground_rails=ground_rails,
        module_ports=module_ports,
    )
    return list(layout.left_all), list(layout.right_outputs), list(layout.top_power), list(layout.bottom_ground_neg)


def _place_bit_slice_instance_array(
    module: Module,
    prefixes: list[str],
    bits: list[int],
    cell_map: dict[tuple[str, int], str],
    power_rails: set[str],
    ground_rails: set[str],
    config: FlowConfig,
) -> tuple[
    dict[str, SymbolRender],
    dict[str, tuple[float, float]],
    dict[str, tuple[float, float]],
    list[str],
    frozenset[str],
]:
    """Place a bit-slice hierarchical array into a compact matrix with dedicated vertical bus corridors."""
    g = config.grid_unit
    all_rails = power_rails | ground_rails
    max_blk_w = 160.0
    max_blk_h = 128.0
    for pref in prefixes:
        for b in bits:
            iname = cell_map[(pref, b)]
            inst = module.instances[iname]
            lay = classify_subckt_pins(
                inst.pin_bindings,
                module_name=inst.module_name,
                power_rails=power_rails,
                ground_rails=ground_rails,
                module_ports=module.ports,
            )
            pr = draw_subckt_block(
                0.0, 0.0, name=iname, module_name=inst.module_name,
                ports=list(inst.pin_bindings.keys()),
                left_ports=list(lay.left_inputs), left_controls=list(lay.left_controls),
                right_ports=list(lay.right_outputs), top_ports=list(lay.top_power),
                bottom_ports=list(lay.bottom_ground_neg), shape=lay.shape,
            )
            max_blk_w = max(max_blk_w, pr.bbox[2] - pr.bbox[0])
            max_blk_h = max(max_blk_h, pr.bbox[3] - pr.bbox[1])
    start_x = snap_to_grid(max(260.0, max_blk_w / 2.0 + 186.0), g)
    col_pitch = max(360.0, snap_to_grid(max_blk_w + 200.0, g))
    row_pitch = max(200.0, snap_to_grid(max_blk_h + 52.0, g))
    start_y = snap_to_grid(180.0, g)

    placed_insts: dict[str, SymbolRender] = {}
    local_left: dict[str, tuple[float, float]] = {}
    local_right: dict[str, tuple[float, float]] = {}
    internal_svg: list[str] = []
    net_col_pins: dict[str, list[tuple[int, float, float]]] = defaultdict(list)

    for c_idx, pref in enumerate(prefixes):
        cx = snap_to_grid(start_x + c_idx * col_pitch, g)
        for r_idx, b in enumerate(bits):
            cy = snap_to_grid(start_y + r_idx * row_pitch, g)
            iname = cell_map[(pref, b)]
            inst = module.instances[iname]
            layout = classify_subckt_pins(
                inst.pin_bindings,
                module_name=inst.module_name,
                power_rails=power_rails,
                ground_rails=ground_rails,
                module_ports=module.ports,
            )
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
            for pname, (px, py) in sym.pins.items():
                net = inst.pin_bindings.get(pname, "")
                if net and net not in all_rails:
                    net_col_pins[net].append((c_idx, px, py))

    internally_routed: set[str] = set()
    from ..layer_c.ortho_router import _is_bias_or_control_net
    from .p4_dummy_dock import _emit_stub_pill

    corridor_lanes_used: dict[int, int] = defaultdict(int)
    for net in sorted(net_col_pins):
        entries = net_col_pins[net]
        if len(entries) < 4:
            continue
        if config.signal_stub_span_threshold > 0.0 and _is_bias_or_control_net(net):
            esc_n = escape(net)
            for c_idx, px, py in sorted(entries, key=lambda e: (e[0], e[2], e[1])):
                col_cx = snap_to_grid(start_x + c_idx * col_pitch, g)
                is_right = px > col_cx
                stub_x = px + 6.0 if is_right else px - 6.0
                side = "right" if is_right else "left"
                internal_svg.append(
                    f'    <path d="M {px:.1f} {py:.1f} L {stub_x:.1f} {py:.1f}" data-net="{esc_n}" data-net-class="bus" '
                    f'fill="none" stroke="#0369a1" stroke-width="1.6" stroke-linecap="round"/>'
                )
                internal_svg.extend(_emit_stub_pill(stub_x, py, net, side=side))
            if net in module.ports:
                p_idx = len(internally_routed)
                port_x = snap_to_grid(start_x - max(170.0, max_blk_w / 2.0 + 104.0), g) - p_idx * 4.0
                port_y = snap_to_grid(start_y + p_idx * 40.0, g)
                internal_svg.append(
                    f'    <path d="M {port_x:.1f} {port_y:.1f} L {port_x + 8.0:.1f} {port_y:.1f}" data-net="{esc_n}" data-net-class="bus" '
                    f'fill="none" stroke="#0369a1" stroke-width="1.6" stroke-linecap="round"/>'
                )
                internal_svg.extend(_emit_stub_pill(port_x + 8.0, port_y, net, side="right"))
                local_left[net] = (port_x, port_y)
            internally_routed.add(net)
            continue
        by_col: dict[int, list[tuple[float, float]]] = defaultdict(list)
        for c_idx, px, py in entries:
            by_col[c_idx].append((px, py))

        trunk_xs: list[tuple[float, float, float]] = []
        for c_idx in sorted(by_col):
            pts = sorted(by_col[c_idx], key=lambda p: p[1])
            lane_idx = corridor_lanes_used[c_idx]
            corridor_lanes_used[c_idx] += 1
            col_center_x = snap_to_grid(start_x + c_idx * col_pitch, g)
            if all(px > col_center_x for px, _ in pts):
                trunk_x = max(px for px, _ in pts) + 16.0 + lane_idx * 14.0
            else:
                off = 54.0 if config.signal_stub_span_threshold > 0.0 else 16.0
                trunk_x = min(px for px, _ in pts) - off - lane_idx * 14.0
            min_y = pts[0][1]
            max_y = pts[-1][1]
            internal_svg.append(
                f'    <path d="M {trunk_x:.1f} {min_y:.1f} L {trunk_x:.1f} {max_y:.1f}" data-net="{escape(net)}" data-net-class="bus" '
                f'fill="none" stroke="#0369a1" stroke-width="1.6" stroke-linecap="round"/>'
            )
            for idx_p, (px, py) in enumerate(pts):
                internal_svg.append(
                    f'    <path d="M {trunk_x:.1f} {py:.1f} L {px:.1f} {py:.1f}" data-net="{escape(net)}" data-net-class="bus" '
                    f'fill="none" stroke="#0369a1" stroke-width="1.6" stroke-linecap="round"/>'
                )
                if 0 < idx_p < len(pts) - 1:
                    internal_svg.append(f'    <circle cx="{trunk_x:.1f}" cy="{py:.1f}" r="2.8" fill="#0369a1"/>')
            trunk_xs.append((trunk_x, min_y, max_y))

        if len(trunk_xs) >= 2:
            bottom_lane_y = snap_to_grid(start_y + len(bits) * row_pitch + 20.0 + len(internally_routed) * 16.0, g)
            xs_t = [t[0] for t in trunk_xs]
            internal_svg.append(
                f'    <path d="M {min(xs_t):.1f} {bottom_lane_y:.1f} L {max(xs_t):.1f} {bottom_lane_y:.1f}" data-net="{escape(net)}" data-net-class="bus" '
                f'fill="none" stroke="#0369a1" stroke-width="1.6" stroke-linecap="round"/>'
            )
            for tx, _, max_y in trunk_xs:
                internal_svg.append(
                    f'    <path d="M {tx:.1f} {max_y:.1f} L {tx:.1f} {bottom_lane_y:.1f}" data-net="{escape(net)}" data-net-class="bus" '
                    f'fill="none" stroke="#0369a1" stroke-width="1.6" stroke-linecap="round"/>'
                )

        if net in module.ports:
            tx0, min_y0, _ = trunk_xs[0]
            local_left[net] = (tx0, min_y0)
        internally_routed.add(net)

    for net, entries in sorted(net_col_pins.items()):
        if net in internally_routed or net not in module.ports:
            continue
        if len(entries) == 1 and module.ports[net].direction == "out":
            _, px, py = entries[0]
            local_right[net] = (px, py)

    return placed_insts, local_left, local_right, internal_svg, frozenset(internally_routed)
