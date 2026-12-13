"""Layer B — P4 helper: Connectivity-based hierarchical column placement for medium multi-instance modules."""
from __future__ import annotations

from collections import defaultdict

from cktir.model import Module

from ..config import FlowConfig
from ..layer_a import snap_to_grid
from ..layer_a.bus import split_bus_bit
from ..layer_a.primitives import SymbolRender, draw_subckt_block


def _indexed_bus_nets(module: Module, all_rails: set[str], *, min_bus_width: int = 4) -> set[str]:
    """Identify nets belonging to an indexed bus (stem, syntax) with at least min_bus_width distinct indices."""
    by_group: dict[tuple[str, str], dict[int, list[str]]] = defaultdict(lambda: defaultdict(list))
    seen: set[str] = set()
    for inst in module.instances.values():
        for net in inst.pin_bindings.values():
            if net and net not in all_rails and net not in seen:
                seen.add(net)
                parsed = split_bus_bit(net)
                if parsed is not None:
                    stem, bit_idx, syntax = parsed
                    by_group[(stem, syntax)][bit_idx].append(net)
    out: set[str] = set()
    for idx_map in by_group.values():
        unambiguous = {idx: names[0] for idx, names in idx_map.items() if len(names) == 1}
        if len(unambiguous) >= min_bus_width:
            out.update(unambiguous.values())
    return out


def _order_repetitive_family(
    family: list[str],
    module: Module,
    all_rails: set[str],
) -> list[str]:
    """Order a repetitive instance family by internal daisy-chain / bus-bit locality."""
    fam_set = set(family)
    net_to_fam: dict[str, list[str]] = defaultdict(list)
    for iname in sorted(family):
        for net in module.instances[iname].pin_bindings.values():
            if net and net not in all_rails:
                net_to_fam[net].append(iname)

    # Build adjacency strictly from 2-terminal intra-family daisy-chain nets
    adj: dict[str, set[str]] = {n: set() for n in family}
    for members in net_to_fam.values():
        uniq = sorted(set(members))
        if len(uniq) == 2 and uniq[0] in fam_set and uniq[1] in fam_set:
            adj[uniq[0]].add(uniq[1])
            adj[uniq[1]].add(uniq[0])

    # Sort key for tie-breaking: lowest indexed bus bit attached to this instance, then name
    def _bit_rank(iname: str) -> tuple[int, str]:
        bits: list[int] = []
        for net in module.instances[iname].pin_bindings.values():
            parsed = split_bus_bit(net or "")
            if parsed is not None:
                bits.append(parsed[1])
        return (min(bits) if bits else 10**6, iname)

    # Walk chain components starting from degree-1 endpoints when present
    visited: set[str] = set()
    ordered: list[str] = []
    starts = sorted([n for n in family if len(adj[n]) <= 1], key=_bit_rank) + sorted(family, key=_bit_rank)
    for start in starts:
        if start in visited:
            continue
        cur: str | None = start
        while cur is not None and cur not in visited:
            visited.add(cur)
            ordered.append(cur)
            nxt_cands = sorted((nb for nb in adj[cur] if nb not in visited), key=_bit_rank)
            cur = nxt_cands[0] if nxt_cands else None
    return ordered


def place_connectivity_hierarchical(
    module: Module,
    power_rails: set[str],
    ground_rails: set[str],
    config: FlowConfig,
    classify_ports_fn,
) -> tuple[dict[str, SymbolRender], dict[str, tuple[float, float]], dict[str, tuple[float, float]]]:
    """Place a medium multi-instance pure-hierarchical module (13..24 instances) using connectivity columns."""
    g = config.grid_unit
    all_rails = power_rails | ground_rails
    non_rail_ports = {p.name for p in module.ports.values() if p.name not in all_rails}
    bus_nets = _indexed_bus_nets(module, all_rails, min_bus_width=4)
    scalar_ports = non_rail_ports - bus_nets
    bus_ports = non_rail_ports & bus_nets

    # Group instances by subcircuit module_name to find any dominant repetitive family (>= 4 instances)
    by_mod: dict[str, list[str]] = defaultdict(list)
    for iname in sorted(module.instances):
        by_mod[module.instances[iname].module_name].append(iname)
    dominant_family: list[str] = []
    for members in sorted(by_mod.values(), key=lambda m: (-len(m), m[0])):
        if len(members) >= 4:
            dominant_family = members
            break
    fam_set = set(dominant_family)

    # Identify hub instances connected to >= 4 distinct members of the dominant family
    net_to_insts: dict[str, set[str]] = defaultdict(set)
    for iname, inst in module.instances.items():
        for net in inst.pin_bindings.values():
            if net and net not in all_rails:
                net_to_insts[net].add(iname)

    hub_insts: set[str] = set()
    if fam_set:
        for iname, inst in module.instances.items():
            if iname in fam_set:
                continue
            fam_neighbors: set[str] = set()
            for net in inst.pin_bindings.values():
                if net and net not in all_rails:
                    fam_neighbors |= net_to_insts[net] & fam_set
            if len(fam_neighbors) >= 4:
                hub_insts.add(iname)

    # Assign columns strictly by connectivity (0 = scalar/entry, 1 = hubs/core, 2 = repetitive family/output)
    col_buckets: dict[int, list[str]] = {0: [], 1: [], 2: []}
    if fam_set:
        ordered_fam = _order_repetitive_family(dominant_family, module, all_rails)
        # Split large repetitive family across 2 sub-columns if > 6 instances? No, keep 1 aligned column
        # so bit-slice daisy chains and bus corridors stay crisp and vertical.
        col_buckets[2].extend(ordered_fam)
        for iname in sorted(module.instances):
            if iname in fam_set:
                continue
            if iname in hub_insts:
                col_buckets[1].append(iname)
            else:
                col_buckets[0].append(iname)
    else:
        for iname in sorted(module.instances):
            nets = set(module.instances[iname].pin_bindings.values()) - all_rails
            has_scalar = bool(nets & scalar_ports)
            has_bus_port = bool(nets & bus_ports)
            if has_bus_port and not has_scalar:
                col_buckets[2].append(iname)
            elif has_scalar:
                col_buckets[0].append(iname)
            else:
                col_buckets[1].append(iname)

    non_empty_cols: list[list[str]] = []
    for c in (0, 1, 2):
        if not col_buckets[c]:
            continue
        if fam_set and c == 2:
            non_empty_cols.append(col_buckets[c])
        else:
            non_empty_cols.append(
                sorted(col_buckets[c], key=lambda n: (-len(module.instances[n].pin_bindings), n))
            )

    inst_col: dict[str, int] = {
        iname: c_idx for c_idx, names in enumerate(non_empty_cols) for iname in names
    }
    net_cols: dict[str, set[int]] = defaultdict(set)
    for iname, c_idx in inst_col.items():
        for net in module.instances[iname].pin_bindings.values():
            if net and net not in all_rails:
                net_cols[net].add(c_idx)

    placed_insts: dict[str, SymbolRender] = {}
    local_left: dict[str, tuple[float, float]] = {}
    local_right: dict[str, tuple[float, float]] = {}

    col_pitch = 420.0
    non_rail_ports = [pn for pn in module.ports if pn not in all_rails]
    max_lbl_w = max((max(28.0, len(pn) * 6.0 + 8.0) for pn in non_rail_ports), default=0.0)
    # Reserve clear left corridor between left port badges (x=82) and col-0 left pins (cx-79)
    # so facing port & instance stub pills cannot collide when many left ports exist.
    min_start_x = 209.0 + 2.0 * max_lbl_w if len(non_rail_ports) >= 8 else 260.0
    start_x = snap_to_grid(max(260.0, min_start_x), g)

    for c_idx, names in enumerate(non_empty_cols):
        cx = snap_to_grid(start_x + c_idx * col_pitch, g)
        cur_y = 140.0
        for iname in names:
            inst = module.instances[iname]
            l_p, r_p, t_p, b_p = classify_ports_fn(
                inst.pin_bindings, power_rails, ground_rails, module.ports
            )
            new_l: list[str] = []
            new_r: list[str] = []
            for pname in (*l_p, *r_p):
                net = inst.pin_bindings.get(pname, "")
                other_cols = net_cols.get(net, set()) - {c_idx}
                if net in scalar_ports and c_idx == 0:
                    new_l.append(pname)
                elif (net in bus_ports and c_idx == len(non_empty_cols) - 1) or (
                    other_cols and all(oc > c_idx for oc in other_cols)
                ):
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
            cur_y = snap_to_grid(sym.bbox[3] + (88.0 if rows >= 12 else 64.0), g)

    return placed_insts, local_left, local_right
