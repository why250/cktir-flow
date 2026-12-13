"""Layer B — P4: Causal DAG longest-path column assignment, folded-array, bit-slice, testbench & top-chip placement."""
from __future__ import annotations

import math
import re
from collections import defaultdict, deque

from cktir.model import Module

from ..config import FlowConfig
from ..layer_a import D4_FLIP_X, D4_IDENTITY, D4_ROT90, build_device_box, render_device_box, snap_to_grid
from ..layer_a.primitives import SymbolRender, draw_subckt_block
from ..layer_c import refine_slots_zero_regression, solve_vertical_jog_milp
from ..layer_c.grid_placer import GridSlotPlacementSolver
from ..solvers import HighsMilpPlacementSolver
from .p1_topology import _build_directed_signal_graph
from .p4_hierarchical import place_connectivity_hierarchical
from .snapshot import FoldedArrayGroup, PassSnapshot

_BIT_SUFFIX_RE = re.compile(r"^([A-Za-z_]+?)(\d+)$")


def _compute_dag_longest_path_columns(module: Module, snap: PassSnapshot) -> dict[str, int]:
    """Compute causal DAG longest-path column ranks after temporarily cutting P1 feedback nets."""
    all_rails = set(snap.power_rails | snap.ground_rails)
    cut_nets = set(snap.feedback_cuts)
    adj_full, edge_nets = _build_directed_signal_graph(module, all_rails)

    nodes = [*snap.device_order, *(f"inst:{i}" for i in snap.instance_order)]
    dag_adj: dict[str, set[str]] = defaultdict(set)
    indeg: dict[str, int] = {n: 0 for n in nodes}

    for u in sorted(nodes):
        for v in sorted(adj_full.get(u, ())):
            nets = edge_nets.get((u, v), set()) - cut_nets
            if not nets:
                continue
            if u in adj_full.get(v, ()) and u > v:
                continue
            dag_adj[u].add(v)
            indeg[v] = indeg.get(v, 0) + 1

    in_ports = {p.name for p in module.ports.values() if p.direction == "in" and p.name not in all_rails}
    col: dict[str, int] = {}
    q: deque[str] = deque()
    for n in sorted(nodes):
        if indeg[n] == 0:
            col[n] = 0
            q.append(n)
    if not q and nodes:
        for n in sorted(nodes):
            if n in module.devices and any(net in in_ports for net in module.devices[n].pins.values()):
                col[n] = 0
                q.append(n)
    if not q and nodes:
        col[nodes[0]] = 0
        q.append(nodes[0])

    while q:
        u = q.popleft()
        for v in sorted(dag_adj.get(u, ())):
            col[v] = max(col.get(v, 0), col[u] + 1)
            indeg[v] -= 1
            if indeg[v] == 0:
                q.append(v)

    for n in sorted(nodes):
        col.setdefault(n, 0)

    for idx, spine_item in enumerate(snap.flow_spine):
        if spine_item in col:
            col[spine_item] = max(col[spine_item], idx)
        elif f"inst:{spine_item}" in col:
            col[f"inst:{spine_item}"] = max(col[f"inst:{spine_item}"], idx)

    return col


def build_cross_coupled_x_svg(
    left_sym: SymbolRender,
    right_sym: SymbolRender,
    *,
    stroke: str = "#0284c7",
) -> list[str]:
    """Emit symmetric 45-degree X-crossing diagonals for a cross-coupled pair (endpoint-only audit safe)."""
    ld_x, ld_y = left_sym.pins["D"]
    lg_x, lg_y = left_sym.pins["G"]
    rd_x, rd_y = right_sym.pins["D"]
    rg_x, rg_y = right_sym.pins["G"]
    mid_x = (ld_x + rd_x) / 2.0
    d1 = f"M {ld_x:.1f} {ld_y:.1f} L {mid_x - 16:.1f} {ld_y:.1f} L {mid_x + 16:.1f} {rg_y:.1f} L {rg_x:.1f} {rg_y:.1f}"
    d2 = f"M {rd_x:.1f} {rd_y:.1f} L {mid_x + 16:.1f} {rd_y:.1f} L {mid_x - 16:.1f} {lg_y:.1f} L {lg_x:.1f} {lg_y:.1f}"
    return [
        f'    <path d="{d1}" fill="none" stroke="{stroke}" stroke-width="1.8" stroke-linejoin="round"/>',
        f'    <path d="{d2}" fill="none" stroke="{stroke}" stroke-width="1.8" stroke-linejoin="round"/>',
    ]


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
                f'    <path d="M {x_min:.1f} {bus_y:.1f} L {x_max:.1f} {bus_y:.1f}" '
                f'fill="none" stroke="#0284c7" stroke-width="1.8" stroke-linecap="round"/>'
            )
            for ref, px, py in pts:
                all_bank_refs.append(ref)
                internal_svg.append(
                    f'    <path d="M {px:.1f} {py:.1f} L {px:.1f} {bus_y:.1f}" '
                    f'fill="none" stroke="#0284c7" stroke-width="1.8" stroke-linecap="round"/>'
                )
                if x_min + 1.0 < px < x_max - 1.0:
                    internal_svg.append(f'    <circle cx="{px:.1f}" cy="{bus_y:.1f}" r="3.0" fill="#0284c7"/>')

        if len(bus_ys) >= 2:
            internal_svg.append(
                f'    <path d="M {spine_x:.1f} {min(bus_ys):.1f} L {spine_x:.1f} {max(bus_ys):.1f}" '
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
) -> tuple[list[str], list[str], list[str], list[str]]:
    """Split instance pins into left (inputs/controls), right (outputs/drives), top (power), bottom (ground)."""
    left_p: list[str] = []
    right_p: list[str] = []
    top_p: list[str] = []
    bot_p: list[str] = []
    for pname, net in pin_bindings.items():
        if net in power_rails:
            top_p.append(pname)
        elif net in ground_rails:
            bot_p.append(pname)
        else:
            up = pname.upper()
            is_out = (
                any(tok in up for tok in ("OUT", "Q_OUT", "CLK_BIT", "CTRL_P", "CTRL_N", "BOT", "VOP", "VON", "RDY", "EOC"))
                or (net in module_ports and getattr(module_ports[net], "direction", "") == "out")
            )
            if is_out and not any(tok in up for tok in ("D_IN",)):
                right_p.append(pname)
            else:
                left_p.append(pname)
    return left_p, right_p, top_p, bot_p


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
    col_pitch = 340.0
    row_pitch = 200.0
    start_x = snap_to_grid(260.0, g)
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
            l_p, r_p, t_p, b_p = _classify_instance_ports(
                inst.pin_bindings, power_rails, ground_rails, module.ports
            )
            sym = draw_subckt_block(
                cx,
                cy,
                name=iname,
                module_name=inst.module_name,
                ports=list(inst.pin_bindings.keys()),
                left_ports=l_p,
                right_ports=r_p,
                top_ports=t_p,
                bottom_ports=b_p,
            )
            placed_insts[iname] = sym
            for pname, (px, py) in sym.pins.items():
                net = inst.pin_bindings.get(pname, "")
                if net and net not in all_rails:
                    net_col_pins[net].append((c_idx, px, py))

    internally_routed: set[str] = set()
    corridor_lanes_used: dict[int, int] = defaultdict(int)
    for net in sorted(net_col_pins):
        entries = net_col_pins[net]
        if len(entries) < 4:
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
            trunk_x = col_center_x - 104.0 - lane_idx * 14.0
            min_y = pts[0][1]
            max_y = pts[-1][1]
            internal_svg.append(
                f'    <path d="M {trunk_x:.1f} {min_y:.1f} L {trunk_x:.1f} {max_y:.1f}" '
                f'fill="none" stroke="#0369a1" stroke-width="1.6" stroke-linecap="round"/>'
            )
            for idx_p, (px, py) in enumerate(pts):
                internal_svg.append(
                    f'    <path d="M {trunk_x:.1f} {py:.1f} L {px:.1f} {py:.1f}" '
                    f'fill="none" stroke="#0369a1" stroke-width="1.6" stroke-linecap="round"/>'
                )
                if 0 < idx_p < len(pts) - 1:
                    internal_svg.append(f'    <circle cx="{trunk_x:.1f}" cy="{py:.1f}" r="2.8" fill="#0369a1"/>')
            trunk_xs.append((trunk_x, min_y, max_y))

        if len(trunk_xs) >= 2:
            bottom_lane_y = snap_to_grid(start_y + len(bits) * row_pitch + 20.0 + len(internally_routed) * 16.0, g)
            xs_t = [t[0] for t in trunk_xs]
            internal_svg.append(
                f'    <path d="M {min(xs_t):.1f} {bottom_lane_y:.1f} L {max(xs_t):.1f} {bottom_lane_y:.1f}" '
                f'fill="none" stroke="#0369a1" stroke-width="1.6" stroke-linecap="round"/>'
            )
            for tx, _, max_y in trunk_xs:
                internal_svg.append(
                    f'    <path d="M {tx:.1f} {max_y:.1f} L {tx:.1f} {bottom_lane_y:.1f}" '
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

    left_p: list[str] = []
    right_p: list[str] = []
    top_p: list[str] = []
    bot_p: list[str] = []
    for pname, net in dut_inst.pin_bindings.items():
        if net in power_rails:
            top_p.append(pname)
        elif net in ground_rails:
            bot_p.append(pname)
        elif net in src_nets:
            left_p.append(pname)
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
        left_ports=left_p,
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

    col_pitch = 380.0
    start_x = snap_to_grid(260.0, g)

    for c_idx, names in enumerate(non_empty_cols):
        cx = snap_to_grid(start_x + c_idx * col_pitch, g)
        cur_y = 140.0
        for iname in names:
            inst = module.instances[iname]
            l_p, r_p, t_p, b_p = _classify_instance_ports(
                inst.pin_bindings, power_rails, ground_rails, module.ports
            )
            # Orient inter-column pins directly toward the column they connect to
            new_l: list[str] = []
            new_r: list[str] = []
            for pname in (*l_p, *r_p):
                net = inst.pin_bindings.get(pname, "")
                other_cols = net_cols.get(net, set()) - {c_idx}
                if net in in_ports:
                    new_l.append(pname)
                elif net in out_ports or other_cols and all(oc > c_idx for oc in other_cols):
                    new_r.append(pname)
                elif other_cols and all(oc < c_idx for oc in other_cols):
                    new_l.append(pname)
                elif pname in r_p:
                    new_r.append(pname)
                else:
                    new_l.append(pname)
            l_p, r_p = new_l, new_r
            rows = max(len(l_p), len(r_p), 1)
            block_h = max(86.0, 26.0 + rows * 22.0)
            cy = snap_to_grid(cur_y + block_h / 2.0, g)
            sym = draw_subckt_block(
                cx,
                cy,
                name=iname,
                module_name=inst.module_name,
                ports=list(inst.pin_bindings.keys()),
                left_ports=l_p,
                right_ports=r_p,
                top_ports=t_p,
                bottom_ports=b_p,
            )
            placed_insts[iname] = sym
            cur_y = snap_to_grid(sym.bbox[3] + 80.0, g)

    return placed_insts, local_left, local_right



def _place_cmos_digital_cell(
    module: Module,
    snap: PassSnapshot,
    power_rails: set[str],
    ground_rails: set[str],
    config: FlowConfig,
) -> tuple[dict[str, SymbolRender], list[str], set[tuple[str, str, str]]]:
    """Place a multi-latch CMOS digital cell into 2 compact PMOS-over-NMOS functional rows."""
    g = config.grid_unit
    all_rails = power_rails | ground_rails
    used: set[str] = set()

    # Cluster format: (kind, pmos_refs, nmos_refs, signal_nets)
    clusters: list[tuple[str, list[str], list[str], set[str]]] = []

    # 1) Pair PMOS & NMOS cross-coupled pairs sharing the same two latch nodes
    cc_pmos: list[tuple[frozenset[str], tuple[str, ...]]] = []
    cc_nmos: list[tuple[frozenset[str], tuple[str, ...]]] = []
    for mt in snap.motifs:
        if mt.kind == "cross_coupled_pair":
            devs = tuple(mt.devices)
            nodes = frozenset({mt.nets.get("node_l", ""), mt.nets.get("node_r", "")} - {""} - all_rails)
            if all(module.devices[r].kind.lower() == "pmos" for r in devs):
                cc_pmos.append((nodes, devs))
            elif all(module.devices[r].kind.lower() == "nmos" for r in devs):
                cc_nmos.append((nodes, devs))

    matched_n: set[int] = set()
    for p_nodes, p_devs in cc_pmos:
        n_devs_list: list[str] = []
        for idx, (n_nodes, n_devs) in enumerate(cc_nmos):
            if idx not in matched_n and n_nodes == p_nodes:
                n_devs_list.extend(n_devs)
                matched_n.add(idx)
                break
        p_devs_list = list(p_devs)
        used.update(p_devs_list)
        used.update(n_devs_list)
        # Pull in single reset/set rail-sourced MOSFETs tied directly to these latch nodes
        for ref, dev in sorted(module.devices.items()):
            if ref in used:
                continue
            d_net = dev.pins.get("D", "")
            s_net = dev.pins.get("S", "")
            if d_net in p_nodes and s_net in all_rails:
                if dev.kind.lower() == "pmos":
                    p_devs_list.append(ref)
                else:
                    n_devs_list.append(ref)
                used.add(ref)
        sig_nets = {
            net
            for r in (*p_devs_list, *n_devs_list)
            for net in module.devices[r].pins.values()
            if net not in all_rails
        }
        clusters.append(("latch", p_devs_list, n_devs_list, sig_nets))

    # 2) Transmission gates (complementary NMOS + PMOS sharing D & S)
    for mt in snap.motifs:
        if mt.kind == "transmission_gate":
            devs = [r for r in mt.devices if r not in used]
            if len(devs) == 2:
                p_list = [r for r in devs if module.devices[r].kind.lower() == "pmos"]
                n_list = [r for r in devs if module.devices[r].kind.lower() == "nmos"]
                used.update(devs)
                sig_nets = {
                    net
                    for r in devs
                    for net in module.devices[r].pins.values()
                    if net not in all_rails
                }
                clusters.append(("tg", p_list, n_list, sig_nets))

    # 3) Remaining complementary CMOS inverters (shared G and D, rail-sourced)
    rem_p = [r for r in sorted(module.devices) if r not in used and module.devices[r].kind.lower() == "pmos"]
    rem_n = [r for r in sorted(module.devices) if r not in used and module.devices[r].kind.lower() == "nmos"]
    for pr in list(rem_p):
        if pr in used:
            continue
        pd = module.devices[pr]
        if pd.pins.get("S", "") not in power_rails:
            continue
        pg, pdr = pd.pins.get("G", ""), pd.pins.get("D", "")
        for nr in list(rem_n):
            if nr in used:
                continue
            nd = module.devices[nr]
            if nd.pins.get("S", "") in ground_rails and nd.pins.get("G", "") == pg and nd.pins.get("D", "") == pdr:
                used.add(pr)
                used.add(nr)
                sig_nets = {n for n in (pg, pdr) if n and n not in all_rails}
                clusters.append(("inv", [pr], [nr], sig_nets))
                break

    # 4) Remaining multi-input CMOS gates (parallel PMOS sharing drain + connected NMOS stack)
    by_p_drain: dict[str, list[str]] = defaultdict(list)
    for r in sorted(module.devices):
        if r not in used and module.devices[r].kind.lower() == "pmos":
            by_p_drain[module.devices[r].pins.get("D", "")].append(r)

    for out_net, p_list in sorted(by_p_drain.items()):
        if not out_net or out_net in all_rails:
            continue
        # Follow connected unused NMOS chain starting from out_net
        n_list: list[str] = []
        frontier = {out_net}
        changed = True
        while changed:
            changed = False
            for r in sorted(module.devices):
                if r in used or r in n_list or module.devices[r].kind.lower() != "nmos":
                    continue
                d_net = module.devices[r].pins.get("D", "")
                s_net = module.devices[r].pins.get("S", "")
                if d_net in frontier or s_net in frontier:
                    n_list.append(r)
                    if d_net not in all_rails:
                        frontier.add(d_net)
                    if s_net not in all_rails:
                        frontier.add(s_net)
                    changed = True
        used.update(p_list)
        used.update(n_list)
        sig_nets = {
            net
            for r in (*p_list, *n_list)
            for net in module.devices[r].pins.values()
            if net not in all_rails
        }
        clusters.append(("gate", p_list, n_list, sig_nets))

    # 5) Any leftover devices as singletons
    for r in sorted(module.devices):
        if r not in used:
            dev = module.devices[r]
            sig_nets = {net for net in dev.pins.values() if net not in all_rails}
            if dev.kind.lower() == "pmos":
                clusters.append(("single", [r], [], sig_nets))
            else:
                clusters.append(("single", [], [r], sig_nets))
            used.add(r)

    # Partition into Row 0 (sequential latch/TG + clock inverters) and Row 1 (combinational gates + output buffers)
    out_ports = {p.name for p in module.ports.values() if p.direction == "out" and p.name not in all_rails}
    in_ports = {p.name for p in module.ports.values() if p.direction == "in" and p.name not in all_rails}

    gate_nets = {n for k, _, _, sn in clusters if k == "gate" for n in sn}
    row0: list[tuple[str, list[str], list[str], set[str]]] = []
    row1: list[tuple[str, list[str], list[str], set[str]]] = []
    for cl in clusters:
        kind, _p, _n, sn = cl
        if kind == "gate" or kind == "inv" and (sn & gate_nets) and (sn & out_ports):
            row1.append(cl)
        else:
            row0.append(cl)

    # Identify high-fanout global nets (e.g. CLK, CLKB, RST) so local data-path edges drive ordering
    net_cluster_deg: dict[str, int] = defaultdict(int)
    for _k, _p, _n, sn in clusters:
        for net in sn:
            net_cluster_deg[net] += 1
    global_nets = {net for net, deg in net_cluster_deg.items() if deg >= 4}

    def _order_row(row_cls: list[tuple[str, list[str], list[str], set[str]]]) -> list[tuple[str, list[str], list[str], set[str]]]:
        if len(row_cls) <= 1:
            return row_cls
        remaining = list(range(len(row_cls)))
        start_idx = min(
            remaining,
            key=lambda i: (
                0 if (row_cls[i][3] & in_ports) else 1,
                0 if row_cls[i][0] == "inv" else (1 if row_cls[i][0] == "tg" else 2),
                i,
            ),
        )
        ordered = [row_cls[start_idx]]
        remaining.remove(start_idx)
        while remaining:
            prev_local = ordered[-1][3] - global_nets
            best = max(
                remaining,
                key=lambda i: (
                    len((row_cls[i][3] - global_nets) & prev_local),
                    len(row_cls[i][3] & ordered[-1][3]),
                    -(1 if row_cls[i][3] & out_ports else 0),
                    -i,
                ),
            )
            ordered.append(row_cls[best])
            remaining.remove(best)
        return ordered

    row0 = _order_row(row0)
    row1 = _order_row(row1)

    placed_devs: dict[str, SymbolRender] = {}
    box_svg: list[str] = []
    box_pairs: set[tuple[str, str, str]] = set()
    x_pitch = 120.0
    cluster_gap = 40.0
    rows = [r for r in (row0, row1) if r]

    for row_idx, r_clusters in enumerate(rows):
        pmos_y = snap_to_grid(160.0 + row_idx * 300.0, g)
        nmos_y = snap_to_grid(pmos_y + 140.0, g)
        cur_x = snap_to_grid(180.0, g)
        for kind, p_list, n_list, _sn in r_clusters:
            cols = max(len(p_list), len(n_list), 1)
            for ci in range(cols):
                cx = snap_to_grid(cur_x + ci * x_pitch, g)
                if ci < len(p_list):
                    pr = p_list[ci]
                    t = D4_FLIP_X if (kind == "latch" and ci == 0) else D4_IDENTITY
                    placed_devs[pr] = render_device_box(
                        build_device_box(module.devices[pr], transform=t),
                        module.devices[pr],
                        cx,
                        pmos_y,
                    )
                if ci < len(n_list):
                    nr = n_list[ci]
                    t = D4_FLIP_X if (kind == "latch" and ci == 0) else D4_IDENTITY
                    placed_devs[nr] = render_device_box(
                        build_device_box(module.devices[nr], transform=t),
                        module.devices[nr],
                        cx,
                        nmos_y,
                    )
                # Emit crisp 0-bend vertical links when stacked PMOS & NMOS share G or D at identical X
                if ci < len(p_list) and ci < len(n_list):
                    pr, nr = p_list[ci], n_list[ci]
                    psym, nsym = placed_devs[pr], placed_devs[nr]
                    for pin_name in ("G", "D"):
                        pnet = module.devices[pr].pins.get(pin_name, "")
                        nnet = module.devices[nr].pins.get(pin_name, "")
                        if (
                            pnet
                            and pnet == nnet
                            and pnet not in all_rails
                            and pin_name in psym.pins
                            and pin_name in nsym.pins
                        ):
                            pt1, pt2 = psym.pins[pin_name], nsym.pins[pin_name]
                            if abs(pt1[0] - pt2[0]) <= 1.0:
                                box_svg.append(
                                    f'    <path d="M {pt1[0]:.1f} {pt1[1]:.1f} L {pt2[0]:.1f} {pt2[1]:.1f}" '
                                    f'fill="none" stroke="#0369a1" stroke-width="1.6" stroke-linecap="butt"/>'
                                )
                                box_pairs.add((pnet, pr, f"{nr}:{pin_name}"))
            # Emit crisp 0-bend horizontal common-drain bus for parallel PMOS in multi-input gates
            if kind == "gate" and len(p_list) >= 2:
                d_net = module.devices[p_list[0]].pins.get("D", "")
                if d_net and d_net not in all_rails and all(module.devices[r].pins.get("D", "") == d_net for r in p_list):
                    d_items = sorted(((placed_devs[r].pins["D"], r) for r in p_list), key=lambda it: it[0][0])
                    if all(abs(pt[1] - d_items[0][0][1]) <= 1.0 for pt, _ in d_items):
                        for k in range(len(d_items) - 1):
                            (p0, r0), (p1, r1) = d_items[k], d_items[k + 1]
                            box_svg.append(
                                f'    <path d="M {p0[0]:.1f} {p0[1]:.1f} L {p1[0]:.1f} {p1[1]:.1f}" '
                                f'fill="none" stroke="#0369a1" stroke-width="1.6" stroke-linecap="butt"/>'
                            )
                            box_pairs.add((d_net, r0, f"{r1}:D"))
            # Emit crisp 2-bend staircases for 2-pin series NMOS chains inside multi-input gates
            if kind == "gate" and len(n_list) >= 2:
                for k in range(len(n_list) - 1):
                    r0, r1 = n_list[k], n_list[k + 1]
                    s_net = module.devices[r0].pins.get("S", "")
                    d_net_next = module.devices[r1].pins.get("D", "")
                    if s_net and s_net == d_net_next and s_net not in all_rails and s_net not in module.ports:
                        p_s = placed_devs[r0].pins["S"]
                        p_d = placed_devs[r1].pins["D"]
                        mid_x = snap_to_grid((placed_devs[r0].bbox[2] + placed_devs[r1].bbox[0]) / 2.0, g)
                        box_svg.append(
                            f'    <path d="M {p_s[0]:.1f} {p_s[1]:.1f} L {mid_x:.1f} {p_s[1]:.1f} '
                            f'L {mid_x:.1f} {p_d[1]:.1f} L {p_d[0]:.1f} {p_d[1]:.1f}" '
                            f'fill="none" stroke="#0369a1" stroke-width="1.6" stroke-linecap="butt"/>'
                        )
                        box_pairs.add((s_net, r0, f"{r1}:D"))
            # Emit crisp 45-degree internal X-crossings for cross-coupled pairs inside latches
            if kind == "latch":
                for pair_list in (p_list[:2], n_list[:2]):
                    if len(pair_list) == 2:
                        r0, r1 = pair_list
                        s0, s1 = placed_devs[r0], placed_devs[r1]
                        d0_net = module.devices[r0].pins.get("D", "")
                        d1_net = module.devices[r1].pins.get("D", "")
                        g0_net = module.devices[r0].pins.get("G", "")
                        g1_net = module.devices[r1].pins.get("G", "")
                        if d0_net and d0_net == g1_net and d1_net and d1_net == g0_net:
                            p_d0, p_g1 = s0.pins["D"], s1.pins["G"]
                            p_d1, p_g0 = s1.pins["D"], s0.pins["G"]
                            box_svg.append(
                                f'    <path d="M {p_d0[0]:.1f} {p_d0[1]:.1f} L {p_g1[0]:.1f} {p_g1[1]:.1f}" '
                                f'fill="none" stroke="#0369a1" stroke-width="1.6" stroke-linecap="round"/>'
                            )
                            box_svg.append(
                                f'    <path d="M {p_d1[0]:.1f} {p_d1[1]:.1f} L {p_g0[0]:.1f} {p_g0[1]:.1f}" '
                                f'fill="none" stroke="#0369a1" stroke-width="1.6" stroke-linecap="round"/>'
                            )
                            box_pairs.add((d0_net, r0, r1))
                            box_pairs.add((d1_net, r1, r0))
            cur_x = snap_to_grid(cur_x + cols * x_pitch + cluster_gap, g)

    return placed_devs, box_svg, box_pairs

def run_p4_placement(
    module: Module,
    snap: PassSnapshot,
    *,
    solver: str = "default",
    config: FlowConfig | None = None,
    hierarchical_mode: str | None = None,
) -> PassSnapshot:
    """Execute P4: causal DAG column assignment and structured motif/array/bit-slice/testbench/top-chip placement."""
    cfg = config or FlowConfig()
    col_map = _compute_dag_longest_path_columns(module, snap)
    power_rails = set(snap.power_rails)
    ground_rails = set(snap.ground_rails)

    # 1. Differential / multi-row folded passive array (e.g., CDAC_ARRAY_8B)
    folded_refs = {
        ref for grp in snap.folded_arrays for bank in grp.banks for ref in bank.member_refs
    }
    if (
        snap.folded_arrays
        and not module.instances
        and len(folded_refs) == len(module.devices)
        and len(snap.folded_arrays) == 1
    ):
        placed_devs, local_left, local_right, box_svg, box_pairs = _place_folded_passive_array_module(
            module, snap.folded_arrays[0], cfg
        )
        return snap.evolve(
            "P4",
            column_map=tuple(sorted(col_map.items())),
            placed_devs=tuple(sorted(placed_devs.items())),
            placed_insts=(),
            placement_strategy="folded_array",
            local_left_ports=tuple(sorted(local_left.items())),
            local_right_ports=tuple(sorted(local_right.items())),
            box_internal_svg=tuple(box_svg),
            box_routed_pairs=frozenset(box_pairs),
            internally_routed_nets=frozenset(b.common_net for b in snap.folded_arrays[0].banks),
        )

    # 2. Structured multi-stage bit-slice hierarchical array (e.g., SAR_LOGIC_8B)
    bit_slice = _detect_bit_slice_instance_matrix(module, col_map)
    if bit_slice is not None:
        prefixes, bits, cell_map = bit_slice
        placed_insts, local_left, local_right, bus_svg, internal_nets = _place_bit_slice_instance_array(
            module,
            prefixes,
            bits,
            cell_map,
            power_rails,
            ground_rails,
            cfg,
        )
        return snap.evolve(
            "P4",
            column_map=tuple(sorted(col_map.items())),
            placed_devs=(),
            placed_insts=tuple(sorted(placed_insts.items())),
            local_left_ports=tuple(sorted(local_left.items())),
            local_right_ports=tuple(sorted(local_right.items())),
            box_internal_svg=tuple(bus_svg),
            placement_strategy="bit_slice_matrix",
            box_routed_pairs=frozenset(),
            internally_routed_nets=internal_nets,
        )

    # 3. Single-DUT testbench (e.g., SAR_ADC_8B_TB)
    if len(module.instances) == 1 and len(module.devices) >= 6:
        placed_devs, placed_insts = _place_single_dut_testbench(module, power_rails, ground_rails, cfg)
        return snap.evolve(
            "P4",
            column_map=tuple(sorted(col_map.items())),
            placed_devs=tuple(sorted(placed_devs.items())),
            placed_insts=tuple(sorted(placed_insts.items())),
            local_left_ports=(),
            placement_strategy="single_dut_tb",
            local_right_ports=(),
            box_internal_svg=(),
            box_routed_pairs=frozenset(),
            internally_routed_nets=frozenset(),
        )

    # 4. Small hierarchical top-level chip (2..12 instances, e.g., SAR_ADC_8B_TOP)
    if (
        not module.devices
        and (
            hierarchical_mode == "hierarchical_top"
            or (hierarchical_mode is None and 2 <= len(module.instances) <= 12)
        )
    ):
        placed_insts, local_left, local_right = _place_hierarchical_top_chip(
            module, power_rails, ground_rails, cfg
        )
        return snap.evolve(
            "P4",
            placement_strategy="hierarchical_top",
            column_map=tuple(sorted(col_map.items())),
            placed_devs=(),
            placed_insts=tuple(sorted(placed_insts.items())),
            local_left_ports=tuple(sorted(local_left.items())),
            local_right_ports=tuple(sorted(local_right.items())),
            box_internal_svg=(),
            box_routed_pairs=frozenset(),
            internally_routed_nets=frozenset(),
        )

    # 4a. Medium pure-hierarchical module (13..24 instances) via connectivity columns
    if (
        not module.devices
        and (
            hierarchical_mode == "connectivity_hierarchical"
            or (hierarchical_mode is None and 13 <= len(module.instances) <= 24)
        )
    ):
        placed_insts, local_left, local_right = place_connectivity_hierarchical(
            module, power_rails, ground_rails, cfg, _classify_instance_ports
        )
        return snap.evolve(
            "P4",
            placement_strategy="connectivity_hierarchical",
            column_map=tuple(sorted(col_map.items())),
            placed_devs=(),
            placed_insts=tuple(sorted(placed_insts.items())),
            local_left_ports=tuple(sorted(local_left.items())),
            local_right_ports=tuple(sorted(local_right.items())),
            box_internal_svg=(),
            box_routed_pairs=frozenset(),
            internally_routed_nets=frozenset(),
        )

    # 4b. Multi-latch CMOS digital cell (e.g., SAR_SEQ_STAGE)
    cc_count = sum(1 for mt in snap.motifs if mt.kind == "cross_coupled_pair")
    if (
        not module.instances
        and len(module.devices) >= 24
        and cc_count >= 2
        and all(d.kind.lower() in {"nmos", "pmos"} for d in module.devices.values())
    ):
        placed_devs, box_svg, box_pairs = _place_cmos_digital_cell(module, snap, power_rails, ground_rails, cfg)
        return snap.evolve(
            "P4",
            column_map=tuple(sorted(col_map.items())),
            placed_devs=tuple(sorted(placed_devs.items())),
            placed_insts=(),
            local_left_ports=(),
            local_right_ports=(),
            box_internal_svg=tuple(box_svg),
            placement_strategy="cmos_digital",
            box_routed_pairs=frozenset(box_pairs),
            internally_routed_nets=frozenset(),
        )

    # 5. General analog & hierarchical placement + Layer C (L-BFGS-B slot refinement + deterministic MILP)
    all_rails = power_rails | ground_rails
    active_solver = HighsMilpPlacementSolver() if solver == "milp" else GridSlotPlacementSolver()
    placement = active_solver.solve(
        module,
        list(snap.motifs),
        list(snap.cktir_boxes),
        power_rails,
        ground_rails,
    )
    refined = refine_slots_zero_regression(
        module,
        placement.placed_devs,
        placement.placed_insts,
        all_rails,
        config=cfg,
    )
    milp_res = solve_vertical_jog_milp(
        module,
        refined.placed_devs,
        all_rails,
        solver_mode=solver,
        config=cfg,
    )
    return snap.evolve(
        "P4",
        column_map=tuple(sorted(col_map.items())),
        placed_devs=tuple(sorted(milp_res.placed_devs.items())),
        placed_insts=tuple(sorted(placement.placed_insts.items())),
        local_left_ports=tuple(sorted(placement.local_left_ports.items())),
        local_right_ports=tuple(sorted(placement.local_right_ports.items())),
        box_internal_svg=tuple(placement.box_internal_svg),
        box_routed_pairs=frozenset(placement.box_routed_pairs),
        internally_routed_nets=frozenset(),
    )
