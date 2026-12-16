"""Layer C: Extracted placement helpers for GridSlotPlacementSolver (<= 600 LOC headroom split)."""
from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence

from cktir.model import Device, Module
from cktir.motifs import Motif

from ..layer_a.primitives import SymbolRender, draw_subckt_block
from ..layer_b.snapshot import QuotientBox
from .dc_stratify import PlacementResult, _compute_dc_potential_rows
from .general_flow import place_general_flow_backbone
from .ortho_router import _channel_axis_dx

CommitDevFn = Callable[..., SymbolRender]


def other_conducting_net(dev: Device, entry_net: str) -> str:
    """Return the opposite conducting terminal net for a device given one terminal net."""
    if dev.kind in ("nmos", "pmos"):
        d_n, s_n = dev.pins.get("D", ""), dev.pins.get("S", "")
        return s_n if d_n == entry_net else (d_n if s_n == entry_net else "")
    if dev.kind in ("npn", "pnp"):
        c_n, e_n = dev.pins.get("C", ""), dev.pins.get("E", "")
        return c_n if e_n == entry_net else (e_n if c_n == entry_net else "")
    if dev.kind == "diode":
        a_n, k_n = dev.pins.get("A", ""), dev.pins.get("K", "")
        return k_n if a_n == entry_net else (a_n if k_n == entry_net else "")
    p_n, n_n = dev.pins.get("P", ""), dev.pins.get("N", "")
    return n_n if p_n == entry_net else (p_n if n_n == entry_net else "")


def device_touches_conducting(dev: Device, net: str) -> bool:
    """Return True if a device's conducting terminals connect to ``net``."""
    if dev.kind in ("nmos", "pmos"):
        return net in (dev.pins.get("D", ""), dev.pins.get("S", ""))
    if dev.kind in ("npn", "pnp"):
        return net in (dev.pins.get("C", ""), dev.pins.get("E", ""))
    if dev.kind == "diode":
        return net in (dev.pins.get("A", ""), dev.pins.get("K", ""))
    return net in (dev.pins.get("P", ""), dev.pins.get("N", ""))


def place_subckt_instances(
    module: Module,
    res: PlacementResult,
    used_bboxes: list[tuple[float, float, float, float]],
    *,
    power_rails: set[str],
    ground_rails: set[str],
    next_free_x: float,
) -> float:
    """Place submodule instances with directional pins and multi-column wrapping."""
    top_in_nets = {p.name for p in module.ports.values() if p.direction == "in"}
    top_out_nets = {p.name for p in module.ports.values() if p.direction == "out"}
    inst_col_x = next_free_x
    inst_top_y = 140.0
    max_col_right = next_free_x
    for inst in module.instances.values():
        ports_list = list(inst.pin_bindings.keys())
        t_ports = [pn for pn in ports_list if inst.pin_bindings.get(pn) in power_rails]
        b_ports = [pn for pn in ports_list if inst.pin_bindings.get(pn) in ground_rails]
        sig_ports = [pn for pn in ports_list if pn not in t_ports and pn not in b_ports]
        l_fixed = [pn for pn in sig_ports if inst.pin_bindings.get(pn) in top_in_nets]
        r_fixed = [pn for pn in sig_ports if inst.pin_bindings.get(pn) in top_out_nets and pn not in l_fixed]
        rem = [pn for pn in sig_ports if pn not in l_fixed and pn not in r_fixed]
        target_left = max(len(l_fixed), (len(sig_ports) + 1) // 2)
        need_left = max(0, target_left - len(l_fixed))
        l_ports: list[str] | None = l_fixed + rem[:need_left]
        r_ports: list[str] | None = rem[need_left:] + r_fixed

        probe = draw_subckt_block(
            0.0,
            0.0,
            name=inst.name,
            module_name=inst.module_name,
            ports=ports_list,
            left_ports=l_ports,
            right_ports=r_ports,
            top_ports=t_ports,
            bottom_ports=b_ports,
        )
        blk_h = probe.bbox[3] - probe.bbox[1]
        blk_w = probe.bbox[2] - probe.bbox[0]
        if inst_top_y > 140.0 and inst_top_y + blk_h > 760.0:
            inst_col_x = max_col_right + 180.0
            inst_top_y = 140.0
        cy = inst_top_y + blk_h / 2.0
        cx = inst_col_x + blk_w / 2.0
        sym = draw_subckt_block(
            cx,
            cy,
            name=inst.name,
            module_name=inst.module_name,
            ports=ports_list,
            left_ports=l_ports,
            right_ports=r_ports,
            top_ports=t_ports,
            bottom_ports=b_ports,
        )
        res.placed_insts[inst.name] = sym
        used_bboxes.append(sym.bbox)
        max_col_right = max(max_col_right, sym.bbox[2])
        inst_top_y = sym.bbox[3] + (88.0 if (t_ports or b_ports) else 64.0)
    if module.instances:
        return max_col_right + 120.0
    return next_free_x


def place_complementary_cs_stages(
    module: Module,
    placed_refs: set[str],
    *,
    power_rails: set[str],
    ground_rails: set[str],
    next_free_x: float,
    commit_dev: CommitDevFn,
) -> float:
    """Place multi-stage complementary CS gain stages with horizontal Miller compensation bridges."""
    all_rails = power_rails | ground_rails
    known_nets: set[str] = set()
    for r in placed_refs:
        known_nets.update(n for n in module.devices[r].pins.values() if n and n not in all_rails)
    for inst in module.instances.values():
        known_nets.update(n for n in inst.pin_bindings.values() if n and n not in all_rails)

    cs_stages: list[tuple[str, Device, Device]] = []
    pmos_by_drain: dict[str, list[Device]] = defaultdict(list)
    nmos_by_drain: dict[str, list[Device]] = defaultdict(list)
    for dev in module.devices.values():
        if dev.ref in placed_refs:
            continue
        d_net = dev.pins.get("D", "")
        s_net = dev.pins.get("S", "")
        if not d_net or d_net in all_rails:
            continue
        if dev.kind == "pmos" and s_net in power_rails:
            pmos_by_drain[d_net].append(dev)
        elif dev.kind == "nmos" and s_net in ground_rails:
            nmos_by_drain[d_net].append(dev)
    for d_net in pmos_by_drain:
        if d_net in nmos_by_drain and len(pmos_by_drain[d_net]) == 1 and len(nmos_by_drain[d_net]) == 1:
            cs_stages.append((d_net, pmos_by_drain[d_net][0], nmos_by_drain[d_net][0]))

    ordered_stages: list[tuple[str, Device, Device]] = []
    pending_stages = list(cs_stages)
    flow_nets = set(known_nets)
    while pending_stages:
        picked_idx = 0
        for idx, (_out_n, p_d, n_d) in enumerate(pending_stages):
            if p_d.pins.get("G", "") in flow_nets or n_d.pins.get("G", "") in flow_nets:
                picked_idx = idx
                break
        st = pending_stages.pop(picked_idx)
        ordered_stages.append(st)
        flow_nets.add(st[0])

    stage_out_nets = {out_n for out_n, _p, _n in ordered_stages}

    def _find_miller_bridges(out_net: str, src_nets: set[str]) -> list[list[Device]]:
        unplaced_passives = [
            d
            for d in module.devices.values()
            if d.ref not in placed_refs
            and d.kind in ("cap", "res")
            and d.pins.get("P", "") not in all_rails
            and d.pins.get("N", "") not in all_rails
        ]
        bridges: list[list[Device]] = []
        used_p: set[str] = set()
        for d in unplaced_passives:
            p_n, n_n = d.pins.get("P", ""), d.pins.get("N", "")
            if (p_n in src_nets and n_n == out_net) or (n_n in src_nets and p_n == out_net):
                bridges.append([d])
                used_p.add(d.ref)
        rem = [d for d in unplaced_passives if d.ref not in used_p]
        for i, d1 in enumerate(rem):
            if d1.ref in used_p:
                continue
            n1 = {d1.pins.get("P", ""), d1.pins.get("N", "")}
            for d2 in rem[i + 1 :]:
                if d2.ref in used_p:
                    continue
                n2 = {d2.pins.get("P", ""), d2.pins.get("N", "")}
                shared = n1 & n2
                if len(shared) != 1:
                    continue
                mid_node = next(iter(shared))
                if mid_node in stage_out_nets or mid_node in module.ports:
                    continue
                end1 = next(iter(n1 - shared))
                end2 = next(iter(n2 - shared))
                if end1 in src_nets and end2 == out_net:
                    bridges.append([d1, d2])
                    used_p.update((d1.ref, d2.ref))
                    break
                if end2 in src_nets and end1 == out_net:
                    bridges.append([d2, d1])
                    used_p.update((d1.ref, d2.ref))
                    break
        return bridges

    for out_net, p_dev, n_dev in ordered_stages:
        bridges = _find_miller_bridges(out_net, known_nets)
        if bridges:
            max_chain = max(len(ch) for ch in bridges)
            base_my = 285.0 if len(bridges) == 1 else 255.0
            for b_idx, chain in enumerate(bridges):
                my = base_my + b_idx * 70.0
                for c_idx, p_elem in enumerate(chain):
                    commit_dev(p_elem, next_free_x + c_idx * 115.0, my, horizontal=True)
            next_free_x += max_chain * 115.0 + 35.0
        stage_x = next_free_x
        commit_dev(p_dev, stage_x, 170.0, flip_x=False)
        commit_dev(n_dev, stage_x, 400.0, flip_x=False)
        next_free_x = stage_x + 155.0
        known_nets.add(out_net)
    return next_free_x


def place_shunts_banks_and_remaining(
    module: Module,
    motifs: list[Motif],
    res: PlacementResult,
    placed_refs: set[str],
    used_bboxes: list[tuple[float, float, float, float]],
    *,
    power_rails: set[str],
    ground_rails: set[str],
    next_free_x: float,
    commit_dev: CommitDevFn,
    col_map: Mapping[str, int] | None = None,
    quotient_boxes: Sequence[QuotientBox] = (),
    enable_general_flow_backbone: bool = True,
) -> None:
    """Place shunt passives, parallel mirror/bias banks, and remaining DC-stratified devices."""
    all_rails = power_rails | ground_rails

    # P3/P4-7: Shunt-to-ground load passives
    shunt_x = next_free_x - 10.0
    for dev in module.devices.values():
        if dev.ref in placed_refs:
            continue
        if dev.kind in ("cap", "res", "ind"):
            p_net, n_net = dev.pins.get("P", ""), dev.pins.get("N", "")
            if (n_net in ground_rails and p_net not in all_rails) or (
                p_net in ground_rails and n_net not in all_rails
            ):
                sig_net = p_net if n_net in ground_rails else n_net
                sig_ys = [
                    sym.pins[pname][1]
                    for r, sym in res.placed_devs.items()
                    for pname, pnet in module.devices[r].pins.items()
                    if pnet == sig_net and pname in sym.pins
                ]
                if enable_general_flow_backbone and col_map is not None and not sig_ys:
                    continue
                anchor_y = (sum(sig_ys) / len(sig_ys)) if sig_ys else 230.0
                commit_dev(dev, shunt_x, anchor_y + 34.0, horizontal=False)
                shunt_x += 105.0
                next_free_x = max(next_free_x, shunt_x + 40.0)

    # P3/P4-7b: Unfold parallel rail-sourced mirror/bias banks horizontally with vertical downstream load chains
    bank_groups: dict[tuple[str, str, str], list[Device]] = defaultdict(list)
    for ref, dev in module.devices.items():
        if ref in placed_refs or dev.kind not in ("pmos", "nmos"):
            continue
        g_net = dev.pins.get("G", "")
        s_net = dev.pins.get("S", "")
        if g_net and g_net not in all_rails and s_net in all_rails:
            bank_groups[(dev.kind, g_net, s_net)].append(dev)

    for (bkind, _gnet, _snet), bdevs in bank_groups.items():
        unplaced_bank = [d for d in bdevs if d.ref not in placed_refs]
        if len(unplaced_bank) < 2:
            continue
        bank_y = 170.0 if bkind == "pmos" else 400.0
        col_pitch = 128.0 if len(module.devices) >= 12 else 140.0
        for b_idx, mdev in enumerate(unplaced_bank):
            col_x = next_free_x + b_idx * col_pitch
            commit_dev(mdev, col_x, bank_y, flip_x=False)
            if bkind == "pmos":
                cur_net = mdev.pins.get("D", "")
                chain_y = 305.0
                for _depth in range(3):
                    if not cur_net or cur_net in all_rails:
                        break
                    cands = [
                        d
                        for r, d in module.devices.items()
                        if r not in placed_refs
                        and d.kind in ("res", "cap", "diode", "npn", "pnp", "nmos")
                        and device_touches_conducting(d, cur_net)
                    ]
                    if not cands:
                        break
                    cands.sort(key=lambda d: (0 if d.kind in ("res", "cap", "diode") else 1, d.ref))
                    nxt_dev = cands[0]
                    dx_align = _channel_axis_dx(mdev, flip_x=False) - _channel_axis_dx(nxt_dev, flip_x=False)
                    commit_dev(nxt_dev, col_x + dx_align, chain_y, flip_x=False, horizontal=False)
                    cur_net = other_conducting_net(nxt_dev, cur_net)
                    chain_y += 135.0
        next_free_x += len(unplaced_bank) * col_pitch + 20.0

    # P3/P4-8: Remaining devices stratified by DC-potential rows
    dc_rows = _compute_dc_potential_rows(module, motifs, power_rails, ground_rails)
    tap_models = frozenset({"ntap1", "ptap1", "subc", "subtap"})
    unplaced = [d for ref, d in module.devices.items() if ref not in placed_refs]
    sub_taps = [
        d
        for d in unplaced
        if d.kind == "res"
        and (d.params.get("md") or "").lower() in tap_models
        and any(n in all_rails for n in d.pins.values())
    ]
    tap_refs = {d.ref for d in sub_taps}
    remaining = [d for d in unplaced if d.ref not in tap_refs] if len(sub_taps) >= 4 else unplaced
    if len(sub_taps) < 4:
        sub_taps = []
    used_rows = {dc_rows.get(d.ref, 1) for d in remaining}
    row_ys = (170.0, 240.0, 310.0) if not placed_refs and used_rows == {0, 2} else (170.0, 305.0, 440.0)
    col_step = 132.0 if len(module.devices) >= 12 else 145.0
    if enable_general_flow_backbone and col_map is not None and len(placed_refs) * 2 <= len(module.devices):
        place_general_flow_backbone(
            module,
            res,
            placed_refs,
            used_bboxes,
            col_map=col_map,
            quotient_boxes=quotient_boxes,
            dc_rows=dc_rows,
            power_rails=power_rails,
            ground_rails=ground_rails,
            next_free_x=next_free_x,
            commit_dev=commit_dev,
            skip_refs=frozenset(d.ref for d in sub_taps),
        )
    elif not placed_refs and len(remaining) >= 6 and len(used_rows) == 1:
        max_cols = max(4, math.ceil(math.sqrt(len(remaining) * 1.5)))
        base_y = row_ys[1]
        for idx, dev in enumerate(remaining):
            r_band, c_band = divmod(idx, max_cols)
            cx = next_free_x + c_band * col_step
            cy = base_y + r_band * 135.0
            is_horiz = dev.kind in ("res", "cap", "ind") and not any(n in all_rails for n in dev.pins.values())
            commit_dev(dev, cx, cy, flip_x=False, horizontal=is_horiz)
    else:
        row_next_x: dict[int, float] = {0: next_free_x, 1: next_free_x, 2: next_free_x}
        for dev in remaining:
            row_idx = dc_rows.get(dev.ref, 1)
            cx = row_next_x[row_idx]
            cy = row_ys[row_idx]
            is_horiz = dev.kind in ("res", "cap", "ind") and not any(n in all_rails for n in dev.pins.values())
            commit_dev(dev, cx, cy, flip_x=False, horizontal=is_horiz)
            row_next_x[row_idx] = cx + col_step

    if sub_taps:
        sub_taps.sort(key=lambda d: ((d.params.get("md") or "").lower(), tuple(sorted(d.pins.values())), d.ref))
        max_y = max((b[3] for b in used_bboxes), default=row_ys[2])
        min_x = min((b[0] for b in used_bboxes), default=140.0)
        tap_cols = max(4, min(6, math.ceil(math.sqrt(len(sub_taps) * 2.0))))
        tap_base_y = max(row_ys[2] + 135.0, max_y + 95.0)
        for idx, dev in enumerate(sub_taps):
            r_band, c_band = divmod(idx, tap_cols)
            commit_dev(
                dev,
                min_x + 40.0 + c_band * col_step,
                tap_base_y + r_band * 125.0,
                flip_x=False,
                horizontal=False,
            )
