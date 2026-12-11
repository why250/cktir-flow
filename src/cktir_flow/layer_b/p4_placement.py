"""Layer B — P4: Causal DAG longest-path column assignment, folded-array & bit-slice placement, and 45° X-crossings."""
from __future__ import annotations

import re
from collections import defaultdict, deque

from cktir.model import Module
from cktir.schematic._placement import GridSlotPlacementSolver, HighsMilpPlacementSolver
from cktir.symbols import SymbolRender, draw_subckt_block

from ..config import FlowConfig
from ..layer_a import D4_IDENTITY, build_device_box, render_device_box, snap_to_grid
from ..layer_c import refine_slots_zero_regression, solve_vertical_jog_milp
from .p1_topology import _build_directed_signal_graph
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

    # Order columns by causal DAG rank (then prefix name)
    def _prefix_rank(pref: str) -> tuple[float, str]:
        ranks = [col_map.get(f"inst:{iname}", 0) for iname in by_prefix[pref].values()]
        return (sum(ranks) / max(1, len(ranks)), pref)

    prefixes = sorted(by_prefix, key=_prefix_rank)
    # MSB at top (7..0) for textbook SAR/digital bit-slice readability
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
                any(tok in up for tok in ("OUT", "Q_OUT", "CLK_BIT", "CTRL_P", "CTRL_N", "BOT"))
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

    # Track per-net pin coordinates grouped by (net, col_idx)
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

    # Route high-fanout vertical column buses (>= 4 pins in the array) in clean left-of-column corridors
    internally_routed: set[str] = set()
    corridor_lanes_used: dict[int, int] = defaultdict(int)
    for net in sorted(net_col_pins):
        entries = net_col_pins[net]
        if len(entries) < 4:
            continue
        # Group taps by column and draw vertical bus trunk(s) connected cleanly at the bottom corridor
        by_col: dict[int, list[tuple[float, float]]] = defaultdict(list)
        for c_idx, px, py in entries:
            by_col[c_idx].append((px, py))

        trunk_xs: list[tuple[float, float, float]] = []  # (trunk_x, min_y, max_y)
        for c_idx in sorted(by_col):
            pts = sorted(by_col[c_idx], key=lambda p: p[1])
            lane_idx = corridor_lanes_used[c_idx]
            corridor_lanes_used[c_idx] += 1
            col_center_x = snap_to_grid(start_x + c_idx * col_pitch, g)
            # Left corridor sits cleanly outside the block's left pins (col_center_x - 90)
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

        # Join multi-column trunks (e.g. RST or VREFP/VREFN across 2 columns) via bottom corridor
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

        # Attach input/inout port badge cleanly to the first trunk
        if net in module.ports:
            tx0, min_y0, _ = trunk_xs[0]
            local_left[net] = (tx0, min_y0)
        internally_routed.add(net)

    # Local right port badges for single-pin output ports (D0..7, B_P0..7, B_N0..7, EOC)
    for net, entries in sorted(net_col_pins.items()):
        if net in internally_routed or net not in module.ports:
            continue
        if len(entries) == 1 and module.ports[net].direction == "out":
            _, px, py = entries[0]
            local_right[net] = (px, py)

    return placed_insts, local_left, local_right, internal_svg, frozenset(internally_routed)


def run_p4_placement(
    module: Module,
    snap: PassSnapshot,
    *,
    solver: str = "default",
    config: FlowConfig | None = None,
) -> PassSnapshot:
    """Execute P4: causal DAG column assignment and structured motif/array/bit-slice placement."""
    cfg = config or FlowConfig()
    col_map = _compute_dag_longest_path_columns(module, snap)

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
            set(snap.power_rails),
            set(snap.ground_rails),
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
            box_routed_pairs=frozenset(),
            internally_routed_nets=internal_nets,
        )

    # 3. General analog & hierarchical placement + Layer C (L-BFGS-B slot refinement + deterministic MILP)
    all_rails = set(snap.power_rails | snap.ground_rails)
    active_solver = HighsMilpPlacementSolver() if solver == "milp" else GridSlotPlacementSolver()
    placement = active_solver.solve(
        module,
        list(snap.motifs),
        list(snap.cktir_boxes),
        set(snap.power_rails),
        set(snap.ground_rails),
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
