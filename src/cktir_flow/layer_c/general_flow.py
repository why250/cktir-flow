"""Layer C: Topology-driven general flow backbone (QuotientBox + col_map + DC conduction columns)."""
from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from cktir.model import Device, Module

from ..layer_a.primitives import SymbolRender
from ..layer_b.snapshot import QuotientBox
from .dc_stratify import PlacementResult
from .ortho_router import _channel_axis_dx

CommitDevFn = Callable[..., SymbolRender]


@dataclass(frozen=True)
class FlowColumnSlot:
    """Atomic placement unit aligned to topological column rank and DC potential tier."""

    col_rank: int
    row_tier: int  # 0 = pull-up/VDD, 1 = signal/mid, 2 = sink/VSS
    refs: tuple[str, ...]  # co-axial DC chain or QuotientBox members
    anchor_net: str = ""
    is_horizontal_pair: bool = False


def _other_conducting_net(dev: Device, entry_net: str) -> str:
    kind = dev.kind.lower()
    if kind in ("nmos", "pmos"):
        d_n, s_n = dev.pins.get("D", ""), dev.pins.get("S", "")
        return s_n if d_n == entry_net else (d_n if s_n == entry_net else "")
    if kind in ("npn", "pnp"):
        c_n, e_n = dev.pins.get("C", ""), dev.pins.get("E", "")
        return c_n if e_n == entry_net else (e_n if c_n == entry_net else "")
    if kind == "diode":
        a_n, k_n = dev.pins.get("A", ""), dev.pins.get("K", "")
        return k_n if a_n == entry_net else (a_n if k_n == entry_net else "")
    p_n, n_n = dev.pins.get("P", ""), dev.pins.get("N", "")
    return n_n if p_n == entry_net else (p_n if n_n == entry_net else "")


def _touches_conducting(dev: Device, net: str) -> bool:
    kind = dev.kind.lower()
    if kind in ("nmos", "pmos"):
        return net in (dev.pins.get("D", ""), dev.pins.get("S", ""))
    if kind in ("npn", "pnp"):
        return net in (dev.pins.get("C", ""), dev.pins.get("E", ""))
    if kind == "diode":
        return net in (dev.pins.get("A", ""), dev.pins.get("K", ""))
    return net in (dev.pins.get("P", ""), dev.pins.get("N", ""))


def _downward_exit_net(dev: Device, power_rails: set[str], ground_rails: set[str]) -> str:
    """Return the lower-potential conducting terminal net for tracing a top-down DC stack."""
    kind = dev.kind.lower()
    if kind == "pmos":
        return dev.pins.get("D", "")
    if kind == "nmos":
        return dev.pins.get("S", "")
    if kind == "npn":
        return dev.pins.get("E", "")
    if kind == "pnp":
        return dev.pins.get("C", "")
    if kind == "diode":
        return dev.pins.get("K", "")
    p_n, n_n = dev.pins.get("P", ""), dev.pins.get("N", "")
    if p_n in power_rails and n_n in ground_rails:
        return ""
    if n_n in power_rails and p_n in ground_rails:
        return ""
    if p_n in power_rails:
        return n_n
    if n_n in power_rails:
        return p_n
    if p_n in ground_rails:
        return ""
    return n_n


def _slot_signal_nets(module: Module, refs: Sequence[str], all_rails: set[str]) -> set[str]:
    nets: set[str] = set()
    for ref in refs:
        dev = module.devices.get(ref)
        if dev is not None:
            nets.update(n for n in dev.pins.values() if n and n not in all_rails)
    return nets


def _is_pure_rail_passive(dev: Device, all_rails: set[str]) -> bool:
    return dev.kind.lower() in ("res", "cap", "ind") and all(
        (not n or n in all_rails) for n in dev.pins.values()
    )


def build_general_flow_columns(
    module: Module,
    placed_refs: set[str],
    col_map: Mapping[str, int],
    quotient_boxes: Sequence[QuotientBox],
    dc_rows: Mapping[str, int],
    power_rails: set[str],
    ground_rails: set[str],
    *,
    skip_refs: frozenset[str] = frozenset(),
) -> list[FlowColumnSlot]:
    """Build deterministic topological + DC-conduction column slots for unplaced devices."""
    all_rails = power_rails | ground_rails
    unplaced_set = {
        ref for ref in module.devices if ref not in placed_refs and ref not in skip_refs
    }
    if not unplaced_set:
        return []

    net_to_devs: dict[str, set[str]] = defaultdict(set)
    for ref in sorted(module.devices):
        for net in module.devices[ref].pins.values():
            if net and net not in all_rails:
                net_to_devs[net].add(ref)

    claimed: set[str] = set()
    raw_slots: list[FlowColumnSlot] = []

    # 1. Atomic QuotientBox groups (e.g., series RC compensation pairs)
    for qbox in sorted(quotient_boxes, key=lambda b: (b.box_id, b.member_refs)):
        members = [r for r in qbox.member_refs if r in unplaced_set and r not in claimed]
        if len(members) != len(qbox.member_refs) or len(members) < 2:
            continue
        touches_rail = any(
            n in all_rails for r in members for n in module.devices[r].pins.values()
        )
        if touches_rail:
            ordered = tuple(sorted(members, key=lambda r: (dc_rows.get(r, 1), col_map.get(r, 0), r)))
        else:
            ordered = tuple(sorted(members, key=lambda r: (col_map.get(r, 0), dc_rows.get(r, 1), r)))
        shared = set.intersection(
            *(set(module.devices[r].pins.values()) - all_rails - {""} for r in ordered)
        )
        anchor = min(shared) if shared else ""
        col_rank = min(col_map.get(r, 0) for r in ordered)
        row_tier = min(dc_rows.get(r, 1) for r in ordered)
        raw_slots.append(
            FlowColumnSlot(
                col_rank=col_rank,
                row_tier=row_tier,
                refs=ordered,
                anchor_net=anchor,
                is_horizontal_pair=(not touches_rail),
            )
        )
        claimed.update(ordered)

    # 2. Vertical coaxial DC conduction chains for general non-motif circuits
    seeds = [] if placed_refs else sorted(
        (r for r in unplaced_set if r not in claimed and not _is_pure_rail_passive(module.devices[r], all_rails)),
        key=lambda r: (
            dc_rows.get(r, 1),
            0 if any(n in power_rails for n in module.devices[r].pins.values()) else 1,
            0 if module.devices[r].kind.lower() in ("pmos", "nmos", "npn", "pnp") else 1,
            col_map.get(r, 0),
            r,
        ),
    )
    for seed in seeds:
        if seed in claimed:
            continue
        dev = module.devices[seed]
        if dc_rows.get(seed, 1) == 2 and not any(n in power_rails for n in dev.pins.values()):
            continue
        chain = [seed]
        cur_ref = seed
        cur_net = _downward_exit_net(dev, power_rails, ground_rails)
        anchor_net = ""
        seed_col = col_map.get(seed, 0)
        for _step in range(2):
            if not cur_net or cur_net in all_rails:
                break
            if len(net_to_devs.get(cur_net, ())) > 4:
                break
            cands = [
                r
                for r in sorted(net_to_devs.get(cur_net, ()))
                if r in unplaced_set
                and r not in claimed
                and r not in chain
                and not _is_pure_rail_passive(module.devices[r], all_rails)
                and _touches_conducting(module.devices[r], cur_net)
                and abs(col_map.get(r, 0) - seed_col) <= 1
                and dc_rows.get(r, 1) >= dc_rows.get(cur_ref, 1)
            ]
            if not cands:
                break
            cands.sort(
                key=lambda r: (
                    0 if dc_rows.get(r, 1) > dc_rows.get(cur_ref, 1) else 1,
                    0 if module.devices[r].kind.lower() in ("nmos", "pmos", "npn", "pnp") else 1,
                    abs(col_map.get(r, 0) - seed_col),
                    r,
                )
            )
            nxt = cands[0]
            if not anchor_net:
                anchor_net = cur_net
            chain.append(nxt)
            cur_net = _other_conducting_net(module.devices[nxt], cur_net)
            cur_ref = nxt
        if len(chain) >= 2:
            raw_slots.append(
                FlowColumnSlot(
                    col_rank=min(col_map.get(r, 0) for r in chain),
                    row_tier=dc_rows.get(chain[0], 0),
                    refs=tuple(chain),
                    anchor_net=anchor_net,
                    is_horizontal_pair=False,
                )
            )
            claimed.update(chain)

    # 3. Remaining singletons (signal devices before pure rail-to-rail decoupling caps)
    for ref in sorted(unplaced_set - claimed):
        dev = module.devices[ref]
        tier = dc_rows.get(ref, 1)
        if not placed_refs and dev.kind.lower() in ("res", "cap", "ind"):
            p_n, n_n = dev.pins.get("P", ""), dev.pins.get("N", "")
            if (p_n in ground_rails) != (n_n in ground_rails):
                tier = 2
            elif (p_n in power_rails) != (n_n in power_rails):
                tier = 0
        raw_slots.append(
            FlowColumnSlot(
                col_rank=col_map.get(ref, 0),
                row_tier=tier,
                refs=(ref,),
                anchor_net="",
                is_horizontal_pair=False,
            )
        )

    # 4. Connectivity-aware deterministic ordering respecting col_rank progression
    placed_nets: set[str] = set()
    for r in placed_refs:
        if r in module.devices:
            placed_nets.update(n for n in module.devices[r].pins.values() if n and n not in all_rails)

    slot_nets = [_slot_signal_nets(module, s.refs, all_rails) for s in raw_slots]
    by_col: dict[int, list[int]] = defaultdict(list)
    for idx, slot in enumerate(raw_slots):
        by_col[slot.col_rank].append(idx)

    ordered_slots: list[FlowColumnSlot] = []
    frontier_nets = set(placed_nets)
    recent_nets: list[set[str]] = [set(placed_nets)] if placed_nets else []
    for col_rank in sorted(by_col):
        pending = list(by_col[col_rank])
        while pending:
            last_n = recent_nets[-1] if recent_nets else set()
            prev_n = recent_nets[-2] if len(recent_nets) >= 2 else set()
            scored = [
                (
                    6 * len(slot_nets[idx] & last_n)
                    + 3 * len(slot_nets[idx] & prev_n)
                    + len(slot_nets[idx] & frontier_nets),
                    0 if slot_nets[idx] else 1,
                    raw_slots[idx].row_tier,
                    -len(raw_slots[idx].refs),
                    raw_slots[idx].refs[0],
                    pos,
                )
                for pos, idx in enumerate(pending)
            ]
            best_shared = max(item[0] for item in scored)
            best_item = min(
                (item for item in scored if item[0] == best_shared),
                key=lambda item: (item[1], item[2], item[3], item[4]),
            )
            picked_idx = pending.pop(best_item[5])
            ordered_slots.append(raw_slots[picked_idx])
            frontier_nets |= slot_nets[picked_idx]
            recent_nets.append(slot_nets[picked_idx])

    return ordered_slots


def _connected_placed_coords(
    module: Module,
    res: PlacementResult,
    refs: Sequence[str],
    all_rails: set[str],
) -> tuple[list[float], list[float]]:
    nets = _slot_signal_nets(module, refs, all_rails)
    xs: list[float] = []
    ys: list[float] = []
    for net in nets:
        for r, sym in res.placed_devs.items():
            for pname, pnet in module.devices[r].pins.items():
                if pnet == net and pname in sym.pins:
                    xs.append(sym.pins[pname][0])
                    ys.append(sym.pins[pname][1])
    return xs, ys


def _should_place_horizontal(dev: Device, all_rails: set[str]) -> bool:
    if dev.kind.lower() not in ("res", "cap", "ind"):
        return False
    p_net, n_net = dev.pins.get("P", ""), dev.pins.get("N", "")
    return p_net not in all_rails and n_net not in all_rails


def place_general_flow_backbone(
    module: Module,
    res: PlacementResult,
    placed_refs: set[str],
    used_bboxes: list[tuple[float, float, float, float]],
    *,
    col_map: Mapping[str, int],
    quotient_boxes: Sequence[QuotientBox],
    dc_rows: Mapping[str, int],
    power_rails: set[str],
    ground_rails: set[str],
    next_free_x: float,
    commit_dev: CommitDevFn,
    skip_refs: frozenset[str] = frozenset(),
) -> float:
    """Place remaining non-motif devices along topological columns and coaxial DC stacks."""
    all_rails = power_rails | ground_rails
    slots = build_general_flow_columns(
        module,
        placed_refs,
        col_map,
        quotient_boxes,
        dc_rows,
        power_rails,
        ground_rails,
        skip_refs=skip_refs,
    )
    if not slots:
        return next_free_x

    used_tiers = {s.row_tier for s in slots}
    row_ys = (170.0, 240.0, 310.0) if (not placed_refs and used_tiers == {0, 2}) else (170.0, 305.0, 440.0)
    col_step = 132.0 if len(module.devices) >= 12 else 145.0

    # If all unplaced slots collapse into a single DC tier (e.g., no VDD rail), wrap into balanced 2D bands
    if not placed_refs and len(used_tiers) == 1 and sum(len(s.refs) for s in slots) >= 6:
        flat_refs = [r for s in slots for r in s.refs if r not in placed_refs]
        max_cols = max(4, math.ceil(math.sqrt(len(flat_refs) * 1.5)))
        base_y = row_ys[1]
        max_x = next_free_x
        for idx, ref in enumerate(flat_refs):
            r_band, c_band = divmod(idx, max_cols)
            cx = next_free_x + c_band * col_step
            cy = base_y + r_band * 135.0
            dev = module.devices[ref]
            is_horiz = _should_place_horizontal(dev, all_rails)
            commit_dev(dev, cx, cy, flip_x=False, horizontal=is_horiz)
            max_x = max(max_x, cx + col_step)
        return max_x

    row_next_x: dict[int, float] = {0: next_free_x, 1: next_free_x, 2: next_free_x}
    max_x = next_free_x

    for slot in slots:
        unplaced = [r for r in slot.refs if r not in placed_refs]
        if not unplaced:
            continue

        if slot.is_horizontal_pair and len(unplaced) >= 2:
            tier = min(2, max(0, slot.row_tier))
            _cxs, conn_ys = _connected_placed_coords(module, res, unplaced, all_rails)
            base_x = row_next_x[tier]
            base_y = row_ys[tier]
            if conn_ys:
                avg_y = sum(conn_ys) / len(conn_ys)
                best_tier = min((0, 1, 2), key=lambda t: abs(row_ys[t] - avg_y))
                if row_next_x[best_tier] <= base_x + col_step:
                    tier = best_tier
                    base_x = row_next_x[tier]
                    base_y = row_ys[tier]
            for idx, ref in enumerate(unplaced):
                cx = base_x + idx * 115.0
                commit_dev(module.devices[ref], cx, base_y, flip_x=False, horizontal=True)
                max_x = max(max_x, cx + col_step)
            row_next_x[tier] = base_x + len(unplaced) * 115.0 + 30.0
            continue

        if len(unplaced) >= 2:
            start_tier = min(max(0, slot.row_tier), max(0, 3 - len(unplaced)))
            span_tiers = range(start_tier, min(3, start_tier + len(unplaced)))
            stack_x = max(row_next_x[t] for t in span_tiers)
            first_dev = module.devices[unplaced[0]]
            base_dx = _channel_axis_dx(first_dev, flip_x=False)
            for idx, ref in enumerate(unplaced):
                dev = module.devices[ref]
                dx_align = base_dx - _channel_axis_dx(dev, flip_x=False)
                if abs(dx_align) > 24.0:
                    dx_align = 0.0
                tier_idx = start_tier + idx
                cy = row_ys[tier_idx] if tier_idx < 3 else row_ys[2] + (tier_idx - 2) * 135.0
                commit_dev(dev, stack_x + dx_align, cy, flip_x=False, horizontal=False)
                if tier_idx < 3:
                    row_next_x[tier_idx] = max(row_next_x[tier_idx], stack_x + col_step)
            max_x = max(max_x, stack_x + col_step)
            continue

        ref = unplaced[0]
        dev = module.devices[ref]
        tier = min(2, max(0, slot.row_tier))
        is_horiz = _should_place_horizontal(dev, all_rails)
        if is_horiz and not placed_refs:
            conn_xs, conn_ys = _connected_placed_coords(module, res, (ref,), all_rails)
            if conn_ys:
                avg_y = sum(conn_ys) / len(conn_ys)
                cand_tiers = (1, 2) if power_rails else (0, 1, 2)
                cand_tier = min(cand_tiers, key=lambda t: (abs(row_ys[t] - avg_y), row_next_x[t]))
                if row_next_x[cand_tier] <= row_next_x[tier] + col_step * 0.5:
                    tier = cand_tier
            cx = row_next_x[tier]
        else:
            cx = row_next_x[tier]
        cy = row_ys[tier]
        commit_dev(dev, cx, cy, flip_x=False, horizontal=is_horiz)
        row_next_x[tier] = max(row_next_x[tier], cx + col_step)
        max_x = max(max_x, cx + col_step)

    return max(max_x, max(row_next_x.values()))
