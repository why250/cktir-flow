"""Layer C: Base GridSlotPlacementSolver internalized from CktIR core."""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from html import escape

from cktir.model import Device, Module
from cktir.motifs import Motif

from ..layer_a.boxes import SchematicBox
from ..layer_a.primitives import SymbolRender
from ..layer_a.primitives import bboxes_overlap as _bboxes_overlap
from ..layer_a.primitives import render_device_symbol as _render_device_symbol
from ..layer_b.snapshot import QuotientBox
from .dc_stratify import PlacementResult, _compute_dc_potential_rows
from .grid_cost import (
    place_complementary_cs_stages,
    place_shunts_banks_and_remaining,
    place_subckt_instances,
)
from .motif_order import order_motifs_by_signal_flow
from .ortho_router import _channel_axis_dx


class GridSlotPlacementSolver:
    """Zero-dependency P3-P4 placement solver using Box IR, three-lane partitioning, and 2D slot search."""

    def solve(
        self,
        module: Module,
        motifs: list[Motif],
        boxes: list[SchematicBox],
        power_rails: set[str],
        ground_rails: set[str],
        *,
        col_map: Mapping[str, int] | None = None,
        quotient_boxes: Sequence[QuotientBox] = (),
        enable_general_flow_backbone: bool = True,
    ) -> PlacementResult:
        all_rails = power_rails | ground_rails
        res = PlacementResult()
        placed_refs: set[str] = set()
        used_bboxes: list[tuple[float, float, float, float]] = []

        def _commit_dev(
            dev: Device, cx: float, cy: float, *, flip_x: bool = False, horizontal: bool = False
        ) -> SymbolRender:
            sym = _render_device_symbol(dev, cx, cy, flip_x=flip_x, horizontal=horizontal)
            shift = 0
            while any(_bboxes_overlap(sym.bbox, b) for b in used_bboxes) and shift < 12:
                shift += 1
                sym = _render_device_symbol(
                    dev,
                    cx + (shift // 4) * 150.0,
                    cy + (shift % 4) * 120.0,
                    flip_x=flip_x,
                    horizontal=horizontal,
                )
            res.placed_devs[dev.ref] = sym
            placed_refs.add(dev.ref)
            used_bboxes.append(sym.bbox)
            return sym

        x_col_l = 175.0
        x_col_r = 355.0
        x_mid = (x_col_l + x_col_r) / 2.0
        next_free_x = 170.0

        diff_motifs = [m for m in motifs if m.kind == "diff_pair"]
        mirror_motifs = [m for m in motifs if m.kind == "current_mirror"]
        tail_motifs = [m for m in motifs if m.kind == "tail_source"]
        xcoupled_motifs = [m for m in motifs if m.kind == "cross_coupled_pair"]
        cascode_motifs = [m for m in motifs if m.kind == "cascode"]
        ladder_motifs = [m for m in motifs if m.kind == "resistor_ladder"]

        if not module.instances and len(module.devices) >= 16 and len(motifs) >= 4:
            if len(diff_motifs) >= 3:
                diff_motifs = order_motifs_by_signal_flow(module, diff_motifs, col_map=col_map, all_rails=all_rails)
            if len(mirror_motifs) >= 5:
                mirror_motifs = order_motifs_by_signal_flow(module, mirror_motifs, col_map=col_map, all_rails=all_rails)
            if len(cascode_motifs) >= 4:
                cascode_motifs = order_motifs_by_signal_flow(module, cascode_motifs, col_map=col_map, all_rails=all_rails)

        def _emit_xcoupled_pair(d_l: Device, d_r: Device, cx_l: float, cx_r: float, ly: float) -> None:
            sym_l = _commit_dev(d_l, cx_l, ly, flip_x=True)
            sym_r = _commit_dev(d_r, cx_r, ly, flip_x=False)
            dl_x, dl_y = sym_l.pins["D"]
            gl_x, gl_y = sym_l.pins["G"]
            dr_x, dr_y = sym_r.pins["D"]
            gr_x, gr_y = sym_r.pins["G"]
            dl_net = d_l.pins["D"]
            dr_net = d_r.pins["D"]
            res.box_internal_svg.append(
                f'    <path d="M {dl_x:.1f} {dl_y:.1f} L {gr_x:.1f} {gr_y:.1f}" '
                f'data-net="{escape(dl_net)}" data-net-class="signal" '
                f'fill="none" stroke="#0369a1" stroke-width="1.8" stroke-linecap="round"/>'
            )
            res.box_internal_svg.append(
                f'    <path d="M {dr_x:.1f} {dr_y:.1f} L {gl_x:.1f} {gl_y:.1f}" '
                f'data-net="{escape(dr_net)}" data-net-class="signal" '
                f'fill="none" stroke="#0369a1" stroke-width="1.8" stroke-linecap="round"/>'
            )
            res.box_routed_pairs.add((dl_net, d_l.ref, d_r.ref))
            res.box_routed_pairs.add((dr_net, d_r.ref, d_l.ref))

        # P3/P4-1: Differential stages with matched mirror loads, StrongARM vertical latches, and tail sources
        diff_stride = 330.0 if (len(diff_motifs) >= 3 and len(module.devices) >= 20) else 380.0
        for stage_idx, dp in enumerate(diff_motifs):
            x_off = stage_idx * diff_stride
            col_l = x_col_l + x_off
            col_r = x_col_r + x_off
            mid_x = x_mid + x_off
            d_left, d_right = module.devices[dp.devices[0]], module.devices[dp.devices[1]]
            if d_left.ref in placed_refs or d_right.ref in placed_refs:
                continue

            dp_drains = {d_left.pins.get("D", ""), d_right.pins.get("D", "")} - all_rails - {""}
            stacked_nmos_xc: Motif | None = None
            stacked_pmos_xc: Motif | None = None
            for xc in xcoupled_motifs:
                xa, xb = module.devices[xc.devices[0]], module.devices[xc.devices[1]]
                if xa.ref in placed_refs or xb.ref in placed_refs:
                    continue
                if xa.kind == "nmos" and {xa.pins.get("S", ""), xb.pins.get("S", "")} == dp_drains:
                    stacked_nmos_xc = xc
                    break
            if stacked_nmos_xc is not None:
                n_a, n_b = module.devices[stacked_nmos_xc.devices[0]], module.devices[stacked_nmos_xc.devices[1]]
                latch_drains = {n_a.pins.get("D", ""), n_b.pins.get("D", "")} - all_rails - {""}
                for xc in xcoupled_motifs:
                    if xc is stacked_nmos_xc:
                        continue
                    pa, pb = module.devices[xc.devices[0]], module.devices[xc.devices[1]]
                    if pa.ref in placed_refs or pb.ref in placed_refs:
                        continue
                    if pa.kind == "pmos" and {pa.pins.get("D", ""), pb.pins.get("D", "")} == latch_drains:
                        stacked_pmos_xc = xc
                        break

            rst_top_l: Device | None = None
            rst_top_r: Device | None = None
            rst_mid_l: Device | None = None
            rst_mid_r: Device | None = None
            if stacked_nmos_xc is not None:
                n_l_tmp, n_r_tmp = module.devices[stacked_nmos_xc.devices[0]], module.devices[stacked_nmos_xc.devices[1]]
                if n_l_tmp.pins.get("S") != d_left.pins.get("D"):
                    n_l_tmp, n_r_tmp = n_r_tmp, n_l_tmp
                out_l_net = n_l_tmp.pins.get("D", "")
                out_r_net = n_r_tmp.pins.get("D", "")
                mid_l_net = d_left.pins.get("D", "")
                mid_r_net = d_right.pins.get("D", "")
                for dev in module.devices.values():
                    if dev.ref in placed_refs or dev.kind != "pmos" or dev.pins.get("S", "") not in power_rails:
                        continue
                    if stacked_pmos_xc is not None and dev.ref in stacked_pmos_xc.devices:
                        continue
                    dn = dev.pins.get("D", "")
                    if dn == out_l_net and rst_top_l is None:
                        rst_top_l = dev
                    elif dn == out_r_net and rst_top_r is None:
                        rst_top_r = dev
                    elif dn == mid_l_net and rst_mid_l is None:
                        rst_mid_l = dev
                    elif dn == mid_r_net and rst_mid_r is None:
                        rst_mid_r = dev

            has_wing_rst = any(x is not None for x in (rst_top_l, rst_top_r, rst_mid_l, rst_mid_r))
            if has_wing_rst:
                col_l += 126.0
                col_r += 126.0
                mid_x += 126.0

            dp_y = 420.0 if stacked_nmos_xc is not None else 285.0
            tail_y = 535.0 if stacked_nmos_xc is not None else 400.0

            _commit_dev(d_left, col_l - 16.0, dp_y, flip_x=False)
            _commit_dev(d_right, col_r + 16.0, dp_y, flip_x=True)
            next_free_x = max(
                next_free_x, col_r + (260.0 if has_wing_rst else (120.0 if len(module.devices) >= 12 else 165.0))
            )

            gate_r_net = d_right.pins.get("G", "")
            if gate_r_net in module.ports and gate_r_net not in all_rails:
                gx, gy = res.placed_devs[d_right.ref].pins["G"]
                res.local_right_ports[gate_r_net] = (gx, gy)
                next_free_x = max(next_free_x, gx + 148.0)

            if stacked_nmos_xc is not None:
                n_l, n_r = module.devices[stacked_nmos_xc.devices[0]], module.devices[stacked_nmos_xc.devices[1]]
                if n_l.pins.get("S") != d_left.pins.get("D"):
                    n_l, n_r = n_r, n_l
                _emit_xcoupled_pair(n_l, n_r, col_l + 16.0, col_r - 16.0, 300.0)
                if stacked_pmos_xc is not None:
                    p_l, p_r = module.devices[stacked_pmos_xc.devices[0]], module.devices[stacked_pmos_xc.devices[1]]
                    if p_l.pins.get("D") != n_l.pins.get("D"):
                        p_l, p_r = p_r, p_l
                    _emit_xcoupled_pair(p_l, p_r, col_l + 16.0, col_r - 16.0, 150.0)
                wing_l = col_l - 124.0
                wing_r = col_r + 124.0
                if rst_top_l is not None:
                    sym_tl = _commit_dev(rst_top_l, wing_l, 150.0, flip_x=False)
                    out_l_net = n_l.pins.get("D", "")
                    if out_l_net in module.ports and out_l_net not in all_rails:
                        dx, dy = sym_tl.pins["D"]
                        res.local_left_ports[out_l_net] = (dx, dy + 16.0)
                if rst_top_r is not None:
                    sym_tr = _commit_dev(rst_top_r, wing_r, 150.0, flip_x=True)
                    out_r_net = n_r.pins.get("D", "")
                    if out_r_net in module.ports and out_r_net not in all_rails:
                        dx, dy = sym_tr.pins["D"]
                        res.local_right_ports[out_r_net] = (dx, dy + 16.0)
                if rst_mid_l is not None:
                    _commit_dev(rst_mid_l, wing_l, 305.0, flip_x=False)
                if rst_mid_r is not None:
                    _commit_dev(rst_mid_r, wing_r, 305.0, flip_x=True)
            else:
                dp_drains = {d_left.pins.get("D", ""), d_right.pins.get("D", "")} - all_rails - {""}
                matched_load = False
                cand_mirrors = sorted(
                    [
                        cm
                        for cm in mirror_motifs
                        if len(cm.devices) >= 2 and cm.devices[0] not in placed_refs and cm.devices[1] not in placed_refs
                    ],
                    key=lambda cm: (
                        0
                        if {
                            module.devices[cm.devices[0]].pins.get("D", ""),
                            module.devices[cm.devices[1]].pins.get("D", ""),
                        }
                        & dp_drains
                        else 1
                    ),
                )
                for cm in cand_mirrors:
                    cm_drains = {
                        module.devices[cm.devices[0]].pins.get("D", ""),
                        module.devices[cm.devices[1]].pins.get("D", ""),
                    }
                    if len(diff_motifs) >= 2 and dp_drains and not (cm_drains & dp_drains):
                        continue
                    if len(cm.devices) >= 2 and cm.devices[0] not in placed_refs and cm.devices[1] not in placed_refs:
                        m_l, m_r = module.devices[cm.devices[0]], module.devices[cm.devices[1]]
                        matched_load = True
                        sym_ml = _commit_dev(m_l, col_l + 16.0, 170.0, flip_x=True)
                        sym_mr = _commit_dev(m_r, col_r - 16.0, 170.0, flip_x=False)
                        g_net = m_l.pins.get("G", "")
                        if g_net and g_net == m_r.pins.get("G", "") and g_net not in all_rails:
                            gxl, gyl = sym_ml.pins["G"]
                            gxr, gyr = sym_mr.pins["G"]
                            if abs(gyl - gyr) < 1.0:
                                segs = [f"M {gxl:.1f} {gyl:.1f} L {gxr:.1f} {gyr:.1f}"]
                                dots: list[tuple[float, float]] = []
                                diode_sym = None
                                diode_dev = None
                                if m_l.pins.get("D") == g_net:
                                    diode_sym, diode_dev = sym_ml, m_l
                                elif m_r.pins.get("D") == g_net:
                                    diode_sym, diode_dev = sym_mr, m_r
                                if diode_sym is not None and diode_dev is not None:
                                    dx, dy = diode_sym.pins["D"]
                                    tx = diode_sym.pins["G"][0]
                                    segs.append(f"M {tx:.1f} {gyl:.1f} L {tx:.1f} {dy:.1f} L {dx:.1f} {dy:.1f}")
                                    dots.append((tx, gyl))
                                    dots.append((dx, dy))
                                    res.box_internal_svg.append(
                                        f'    <path d="{" ".join(segs)}" data-net="{escape(g_net)}" data-net-class="signal" '
                                        f'fill="none" stroke="#0369a1" '
                                        f'stroke-width="1.8" stroke-linecap="butt" stroke-linejoin="miter"/>'
                                    )
                                    for jx, jy in dots:
                                        res.box_internal_svg.append(
                                            f'    <circle data-net="{escape(g_net)}" data-net-class="signal" '
                                            f'cx="{jx:.1f}" cy="{jy:.1f}" r="3.2" fill="#0369a1"/>'
                                        )
                                    res.box_routed_pairs.add((g_net, diode_dev.ref, m_l.ref))
                                    res.box_routed_pairs.add((g_net, diode_dev.ref, m_r.ref))
                        break
                if not matched_load and dp_drains:
                    load_kind = "pmos" if d_left.kind == "nmos" else "nmos"
                    load_rail = power_rails if load_kind == "pmos" else ground_rails
                    dl_net, dr_net = d_left.pins.get("D", ""), d_right.pins.get("D", "")
                    l_cand = [
                        d
                        for r, d in module.devices.items()
                        if r not in placed_refs
                        and d.kind == load_kind
                        and d.pins.get("S") in load_rail
                        and d.pins.get("D") == dl_net
                    ]
                    r_cand = [
                        d
                        for r, d in module.devices.items()
                        if r not in placed_refs
                        and d.kind == load_kind
                        and d.pins.get("S") in load_rail
                        and d.pins.get("D") == dr_net
                        and (not l_cand or r != l_cand[0].ref)
                    ]
                    if l_cand and r_cand:
                        _commit_dev(l_cand[0], col_l + 16.0, 170.0, flip_x=True)
                        _commit_dev(r_cand[0], col_r - 16.0, 170.0, flip_x=False)

            for tm in tail_motifs:
                t_ref = tm.devices[0]
                if t_ref not in placed_refs and tm.nets.get("tail") == dp.nets.get("tail"):
                    t_dev = module.devices[t_ref]
                    tx = mid_x - 16.0 if t_dev.kind in ("nmos", "pmos") else mid_x
                    _commit_dev(t_dev, tx, tail_y, flip_x=False)
                    break

            if stacked_nmos_xc is not None:
                latch_nodes = {n_l.pins.get("D", ""), n_r.pins.get("D", "")}
                dp_nodes = {d_left.pins.get("D", ""), d_right.pins.get("D", "")}
                rst_upper: list[Device] = []
                rst_lower: list[Device] = []
                for dev in module.devices.values():
                    if dev.ref in placed_refs or dev.kind != "pmos":
                        continue
                    if dev.pins.get("S") not in power_rails:
                        continue
                    dn = dev.pins.get("D", "")
                    if dn in latch_nodes:
                        rst_upper.append(dev)
                    elif dn in dp_nodes:
                        rst_lower.append(dev)
                if rst_upper or rst_lower:
                    rst_x0 = next_free_x
                    for i, rdev in enumerate(rst_upper):
                        _commit_dev(rdev, rst_x0 + i * 145.0, 155.0, flip_x=False)
                    for i, rdev in enumerate(rst_lower):
                        _commit_dev(rdev, rst_x0 + i * 145.0, 335.0, flip_x=False)
                    cols_used = max(len(rst_upper), len(rst_lower))
                    next_free_x = max(next_free_x, rst_x0 + cols_used * 145.0 + 25.0)

        # P3/P4-2: Standalone cross-coupled regenerative latch boxes
        unplaced_xc = [
            xc for xc in xcoupled_motifs if xc.devices[0] not in placed_refs and xc.devices[1] not in placed_refs
        ]
        if unplaced_xc:
            latch_col_l = next_free_x + 40.0
            latch_col_r = latch_col_l + 180.0
            ordered_xc = sorted(unplaced_xc, key=lambda m: 0 if module.devices[m.devices[0]].kind == "pmos" else 1)
            for idx, xc in enumerate(ordered_xc):
                d_l, d_r = module.devices[xc.devices[0]], module.devices[xc.devices[1]]
                ly = 175.0 + idx * 145.0
                _emit_xcoupled_pair(d_l, d_r, latch_col_l, latch_col_r, ly)
            next_free_x = max(next_free_x, latch_col_r + 150.0)

        # P3/P4-3: Standalone current mirrors
        for cm in mirror_motifs:
            unplaced = [module.devices[r] for r in cm.devices if r not in placed_refs]
            if len(unplaced) >= 2:
                base_y = 175.0 if unplaced[0].kind == "pmos" else 315.0
                cm_pitch = 105.0 if 12 <= len(module.devices) <= 32 else (125.0 if len(module.devices) > 32 else 165.0)
                cm_pad = 16.0 if len(module.devices) >= 12 else 40.0
                _commit_dev(unplaced[0], next_free_x + 24.0, base_y, flip_x=True)
                for idx, dev in enumerate(unplaced[1:], start=1):
                    _commit_dev(dev, next_free_x + 24.0 + idx * cm_pitch, base_y, flip_x=False)
                next_free_x += cm_pitch * len(unplaced) + cm_pad

        # P3/P4-4: Vertical cascode stacks
        for cs in cascode_motifs:
            bot_ref, top_ref = cs.devices[0], cs.devices[1]
            if bot_ref not in placed_refs and top_ref not in placed_refs:
                d_src_side, d_mid_side = module.devices[bot_ref], module.devices[top_ref]
                axis_x = next_free_x + 36.0
                if d_src_side.kind == "pmos":
                    _commit_dev(d_src_side, axis_x - _channel_axis_dx(d_src_side, flip_x=False), 170.0, flip_x=False)
                    _commit_dev(d_mid_side, axis_x - _channel_axis_dx(d_mid_side, flip_x=False), 305.0, flip_x=False)
                else:
                    _commit_dev(d_mid_side, axis_x - _channel_axis_dx(d_mid_side, flip_x=False), 265.0, flip_x=False)
                    _commit_dev(d_src_side, axis_x - _channel_axis_dx(d_src_side, flip_x=False), 400.0, flip_x=False)
                next_free_x += 125.0 if len(module.devices) >= 12 else 145.0

        # P3/P4-5: Vertical resistor ladders
        for rl in ladder_motifs:
            r0, r1 = rl.devices[0], rl.devices[1]
            if r0 not in placed_refs and r1 not in placed_refs:
                _commit_dev(module.devices[r0], next_free_x + 10.0, 210.0, horizontal=False)
                _commit_dev(module.devices[r1], next_free_x + 10.0, 345.0, horizontal=False)
                next_free_x += 130.0

        # P3/P4-6: Submodule instances & complementary CS stages
        next_free_x = place_subckt_instances(
            module,
            res,
            used_bboxes,
            power_rails=power_rails,
            ground_rails=ground_rails,
            next_free_x=next_free_x,
        )
        next_free_x = place_complementary_cs_stages(
            module,
            placed_refs,
            power_rails=power_rails,
            ground_rails=ground_rails,
            next_free_x=next_free_x,
            commit_dev=_commit_dev,
        )

        # P3/P4-6c: Pure-passive arrays (>=12 R/C/L, no active devices/instances)
        if (
            not placed_refs
            and not module.instances
            and len(module.devices) >= 12
            and all(d.kind in ("res", "cap", "ind") for d in module.devices.values())
        ):
            dc_rows = _compute_dc_potential_rows(module, motifs, power_rails, ground_rails)
            ordered_rem = sorted(module.devices.values(), key=lambda d: (dc_rows.get(d.ref, 1), d.ref))
            max_cols = max(4, math.ceil(math.sqrt(len(ordered_rem) * 1.4)))
            for idx, dev in enumerate(ordered_rem):
                r_band, c_band = divmod(idx, max_cols)
                cx = next_free_x + c_band * 135.0
                cy = 170.0 + r_band * 125.0
                is_horiz = not any(n in all_rails for n in dev.pins.values())
                _commit_dev(dev, cx, cy, flip_x=False, horizontal=is_horiz)
            return res

        # P3/P4-7..8: Shunt passives, parallel mirror banks, and remaining DC-stratified rows
        place_shunts_banks_and_remaining(
            module,
            motifs,
            res,
            placed_refs,
            used_bboxes,
            power_rails=power_rails,
            ground_rails=ground_rails,
            next_free_x=next_free_x,
            commit_dev=_commit_dev,
            col_map=col_map,
            quotient_boxes=quotient_boxes,
            enable_general_flow_backbone=enable_general_flow_backbone,
        )
        return res
