"""Layer C — 2D HPWL-guided visibility-graph compaction for post-placement canyon reduction."""
from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Sequence

from cktir.model import Module

from ..layer_a.primitives import SymbolRender, render_device_symbol


def _infer_flip_x(sym: SymbolRender) -> bool:
    """Infer whether a rendered 3-terminal symbol was horizontally flipped."""
    g_pt = sym.pins.get("G") or sym.pins.get("B")
    d_pt = sym.pins.get("D") or sym.pins.get("C")
    if g_pt is not None and d_pt is not None:
        return g_pt[0] > d_pt[0]
    return False


def _infer_horizontal(sym: SymbolRender) -> bool:
    """Infer whether a 2-terminal passive symbol was rendered horizontally."""
    if len(sym.pins) != 2:
        return False
    pts = list(sym.pins.values())
    return abs(pts[0][0] - pts[1][0]) > abs(pts[0][1] - pts[1][1])


def _has_dev_overlap(devs: dict[str, SymbolRender], pad: float = 4.0) -> bool:
    boxes = list(devs.values())
    for i, a in enumerate(boxes):
        ba = a.bbox
        for b in boxes[i + 1 :]:
            bb = b.bbox
            if ba[0] - pad < bb[2] and ba[2] + pad > bb[0] and ba[1] - pad < bb[3] and ba[3] + pad > bb[1]:
                return True
    return False


def compact_excess_canyons_2d(
    placed_devs: dict[str, SymbolRender],
    module: Module,
    symmetry_pairs: Sequence[object],
    *,
    grid_unit: int = 20,
    max_gap_x: float = 58.0,
    max_gap_y: float = 44.0,
    power_rails: set[str] | None = None,
    ground_rails: set[str] | None = None,
    rails: set[str] | None = None,
) -> tuple[dict[str, SymbolRender], bool]:
    """Compress excess inter-device canyons via 2D HPWL-guided visibility sliding.

    Preserves symmetry pairs as rigid blocks (on X always, and on Y when co-row),
    guarantees zero symbol overlaps, and only commits grid-snapped moves that
    strictly reduce total signal-net half-perimeter wirelength (HPWL).
    """
    if len(placed_devs) < 3:
        return placed_devs, False

    def _build_groups(cur_devs: dict[str, SymbolRender], axis: int) -> list[list[str]]:
        refs = sorted(cur_devs.keys())
        parent = {r: r for r in refs}

        def _find(x: str) -> str:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def _union(a: str, b: str) -> None:
            if a in parent and b in parent:
                ra, rb = _find(a), _find(b)
                if ra != rb:
                    parent[rb] = ra

        for sp in symmetry_pairs:
            l_ref = getattr(sp, "left_ref", None)
            r_ref = getattr(sp, "right_ref", None)
            if l_ref not in cur_devs or r_ref not in cur_devs:
                continue
            if axis == 0 or abs(cur_devs[l_ref].bbox[1] - cur_devs[r_ref].bbox[1]) <= 20.0:
                _union(l_ref, r_ref)

        groups_map: dict[str, list[str]] = defaultdict(list)
        for r in refs:
            groups_map[_find(r)].append(r)
        return [sorted(mems) for mems in groups_map.values()]

    skip_nets = (rails or set()) | (power_rails or set()) | (ground_rails or set())
    p_rails = power_rails or set()
    g_rails = ground_rails or set()

    def _count_rail_blocks(devs: dict[str, SymbolRender]) -> int:
        """Count how many vertical VDD/VSS rail-drop columns are intersected by another device bbox."""
        if not p_rails and not g_rails:
            return 0
        hits = 0
        for ref, sym in devs.items():
            dev = module.devices[ref]
            for pin_name, net in dev.pins.items():
                if not net:
                    continue
                pt = sym.pins.get(pin_name)
                if pt is None:
                    continue
                px, py = pt
                if net in p_rails:
                    for oref, osym in devs.items():
                        if oref != ref and osym.bbox[0] - 4.0 <= px <= osym.bbox[2] + 4.0 and osym.bbox[3] < py + 1.0:
                            hits += 1
                elif net in g_rails:
                    for oref, osym in devs.items():
                        if oref != ref and osym.bbox[0] - 4.0 <= px <= osym.bbox[2] + 4.0 and osym.bbox[1] > py - 1.0:
                            hits += 1
        return hits

    net_devs: dict[str, list[str]] = defaultdict(list)
    for r, dev in module.devices.items():
        if r not in placed_devs:
            continue
        for net in dev.pins.values():
            if net and net not in skip_nets and r not in net_devs[net]:
                net_devs[net].append(r)
    active_nets = [refs for refs in net_devs.values() if len(refs) >= 2]
    dev_to_nets: dict[str, list[int]] = defaultdict(list)
    for ni, nrefs in enumerate(active_nets):
        for r in nrefs:
            dev_to_nets[r].append(ni)

    def _net_hpwl_axis(cur_devs: dict[str, SymbolRender], net_indices: set[int], axis: int) -> float:
        lo_i, hi_i = (0, 2) if axis == 0 else (1, 3)
        tot = 0.0
        for ni in net_indices:
            coords = [(cur_devs[r].bbox[lo_i] + cur_devs[r].bbox[hi_i]) * 0.5 for r in active_nets[ni]]
            tot += max(coords) - min(coords)
        return tot

    def _slide_2d(
        cur_devs: dict[str, SymbolRender], axis: int, min_gap: float, direction: int
    ) -> tuple[dict[str, SymbolRender], bool]:
        lo_i, hi_i = (0, 2) if axis == 0 else (1, 3)
        o_lo, o_hi = (1, 3) if axis == 0 else (0, 2)
        ortho_pad = 14.0 if axis == 0 else 18.0
        groups = _build_groups(cur_devs, axis)
        if len(groups) < 2:
            return cur_devs, False

        def _gbox(devs: dict[str, SymbolRender], mems: list[str]) -> tuple[float, float, float, float]:
            return (
                min(devs[r].bbox[0] for r in mems),
                min(devs[r].bbox[1] for r in mems),
                max(devs[r].bbox[2] for r in mems),
                max(devs[r].bbox[3] for r in mems),
            )

        groups.sort(
            key=lambda m: (
                min(cur_devs[r].bbox[lo_i] for r in m) if direction < 0 else -max(cur_devs[r].bbox[hi_i] for r in m),
                m[0],
            )
        )
        work = dict(cur_devs)
        any_moved = False
        for mems in groups:
            mset = set(mems)
            rel_nets: set[int] = set()
            for r in mems:
                rel_nets.update(dev_to_nets.get(r, ()))
            if not rel_nets:
                continue
            gb = _gbox(work, mems)
            ext_coords: list[float] = []
            for ni in rel_nets:
                for r in active_nets[ni]:
                    if r not in mset:
                        b = work[r].bbox
                        ext_coords.append((b[lo_i] + b[hi_i]) * 0.5)
            if not ext_coords:
                continue
            ext_coords.sort()
            target_c = ext_coords[len(ext_coords) // 2]
            cur_c = (gb[lo_i] + gb[hi_i]) * 0.5
            want_delta = target_c - cur_c
            if (direction < 0 and want_delta >= -grid_unit) or (direction > 0 and want_delta <= grid_unit):
                continue

            if direction < 0:
                limit = -1e9
                for r, sym in work.items():
                    if r in mset:
                        continue
                    ob = sym.bbox
                    if ob[o_hi] + ortho_pad <= gb[o_lo] or ob[o_lo] - ortho_pad >= gb[o_hi]:
                        continue
                    if ob[hi_i] <= gb[lo_i] + 1.0:
                        limit = max(limit, ob[hi_i] + min_gap)
                if limit <= -1e8:
                    limit = min(work[r].bbox[lo_i] for r in work)
                raw_delta = max(want_delta, limit - gb[lo_i])
                delta = math.ceil(raw_delta / grid_unit) * grid_unit
                if delta >= -grid_unit + 0.5:
                    continue
            else:
                limit = 1e9
                for r, sym in work.items():
                    if r in mset:
                        continue
                    ob = sym.bbox
                    if ob[o_hi] + ortho_pad <= gb[o_lo] or ob[o_lo] - ortho_pad >= gb[o_hi]:
                        continue
                    if ob[lo_i] >= gb[hi_i] - 1.0:
                        limit = min(limit, ob[lo_i] - min_gap)
                if limit >= 1e8:
                    limit = max(work[r].bbox[hi_i] for r in work)
                raw_delta = min(want_delta, limit - gb[hi_i])
                delta = math.floor(raw_delta / grid_unit) * grid_unit
                if delta <= grid_unit - 0.5:
                    continue

            before_hpwl = _net_hpwl_axis(work, rel_nets, axis)
            cand_work = dict(work)
            for r in mems:
                sym = work[r]
                cx = (sym.bbox[0] + sym.bbox[2]) * 0.5 + (delta if axis == 0 else 0.0)
                cy = (sym.bbox[1] + sym.bbox[3]) * 0.5 + (delta if axis == 1 else 0.0)
                cand_work[r] = render_device_symbol(
                    module.devices[r], cx, cy, flip_x=_infer_flip_x(sym), horizontal=_infer_horizontal(sym)
                )
            if _has_dev_overlap(cand_work) or _count_rail_blocks(cand_work) > _count_rail_blocks(work):
                continue
            if _net_hpwl_axis(cand_work, rel_nets, axis) <= before_hpwl - 10.0:
                work = cand_work
                any_moved = True
        return work, any_moved

    out_devs = placed_devs
    total_moved = False
    for _pass in range(2):
        for axis, gap in ((0, max_gap_x), (1, max_gap_y)):
            for direction in (-1, 1):
                out_devs, mv = _slide_2d(out_devs, axis, gap, direction)
                total_moved = total_moved or mv
    return out_devs, total_moved


__all__ = ["compact_excess_canyons_2d"]
