"""Layer C: Adaptive multi-band compaction & corridor headroom for medium/large circuits."""
from __future__ import annotations

import math
from collections import defaultdict

from cktir.model import Module
from cktir.motifs import Motif

from ..layer_a.box import build_instance_box
from ..layer_a.primitives import SymbolRender, render_device_symbol
from ..layer_a.symbols import render_instance_box


def _infer_flip_x(sym: SymbolRender) -> bool:
    if "G" in sym.pins and "D" in sym.pins:
        return sym.pins["G"][0] > sym.pins["D"][0]
    if "B" in sym.pins and "C" in sym.pins:
        return sym.pins["B"][0] > sym.pins["C"][0]
    return False


def _infer_horizontal(sym: SymbolRender) -> bool:
    if "P" in sym.pins and "N" in sym.pins:
        return abs(sym.pins["P"][1] - sym.pins["N"][1]) < 1.0
    if "A" in sym.pins and "K" in sym.pins:
        return abs(sym.pins["A"][1] - sym.pins["K"][1]) < 1.0
    return False


def _snap(val: float, grid_unit: int) -> float:
    return float(round(val / grid_unit) * grid_unit)


def _snap_up(val: float, grid_unit: int) -> float:
    return float(math.ceil(val / grid_unit) * grid_unit)


def _has_symbol_overlap(devs: dict[str, SymbolRender], insts: dict[str, SymbolRender]) -> bool:
    boxes = [s.bbox for s in devs.values()] + [s.bbox for s in insts.values()]
    boxes.sort(key=lambda b: b[0])
    for i, a in enumerate(boxes):
        for b in boxes[i + 1 :]:
            if b[0] >= a[2] - 1.0:
                break
            if min(a[2], b[2]) - max(a[0], b[0]) > 1.0 and min(a[3], b[3]) - max(a[1], b[1]) > 1.0:
                return True
    return False


def _order_clusters_by_connectivity(
    clusters: list[tuple[float, float, list[str]]],
    module: Module,
    rails: set[str],
) -> list[tuple[float, float, list[str]]]:
    """Greedy connectivity ordering so strongly coupled clusters stay adjacent inside each band."""
    if len(clusters) <= 2:
        return clusters
    cl_nets: list[set[str]] = []
    for _, _, mems in clusters:
        nets: set[str] = set()
        for k in mems:
            if k.startswith("d:"):
                dev = module.devices.get(k[2:])
                if dev is not None:
                    nets.update(n for n in dev.pins.values() if n not in rails)
            elif k.startswith("i:"):
                inst = module.instances.get(k[2:])
                if inst is not None:
                    nets.update(n for n in (getattr(inst, 'connections', None) or {}).values() if n not in rails)
        cl_nets.append(nets)

    ordered_idx = [0]
    remaining = set(range(1, len(clusters)))
    while remaining:
        last_nets = cl_nets[ordered_idx[-1]]
        recent_nets = last_nets | (cl_nets[ordered_idx[-2]] if len(ordered_idx) >= 2 else set())
        best = max(
            remaining,
            key=lambda idx: (
                len(cl_nets[idx] & last_nets) * 3 + len(cl_nets[idx] & recent_nets),
                -clusters[idx][0],
            ),
        )
        ordered_idx.append(best)
        remaining.remove(best)
    return [clusters[i] for i in ordered_idx]


def compact_wide_grid_placement(
    module: Module,
    placed_devs: dict[str, SymbolRender],
    placed_insts: dict[str, SymbolRender],
    *,
    motifs: tuple[Motif, ...],
    symmetry_pairs: tuple[object, ...],
    power_rails: set[str],
    ground_rails: set[str],
    grid_unit: int = 20,
    has_box_wires: bool = False,
) -> tuple[dict[str, SymbolRender], dict[str, SymbolRender], bool]:
    """Wrap wide placements (N >= 10, AR > 1.85) into balanced vertical bands and compact gaps."""
    n_total = len(placed_devs) + len(placed_insts)
    if n_total < 10 or not placed_devs:
        return placed_devs, placed_insts, False
    if has_box_wires and placed_insts:
        return placed_devs, placed_insts, False

    all_syms: dict[str, SymbolRender] = {
        **{f"d:{k}": v for k, v in placed_devs.items()},
        **{f"i:{k}": v for k, v in placed_insts.items()},
    }
    min_x = min(s.bbox[0] for s in all_syms.values())
    max_x = max(s.bbox[2] for s in all_syms.values())
    min_y = min(s.bbox[1] for s in all_syms.values())
    max_y = max(s.bbox[3] for s in all_syms.values())
    env_w, env_h = max(1.0, max_x - min_x), max(1.0, max_y - min_y)
    ar = env_w / env_h
    if ar <= 1.85:
        return placed_devs, placed_insts, False
    if has_box_wires and (n_total < 14 and ar <= 3.0):
        return placed_devs, placed_insts, False

    compress_only = ar <= 2.4 or (n_total < 14 and ar <= 3.0)

    parent: dict[str, str] = {k: k for k in all_syms}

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
        _union(f"d:{sp.left_ref}", f"d:{sp.right_ref}")
    if not compress_only:
        for m in motifs:
            refs = [f"d:{r}" for r in m.devices if f"d:{r}" in parent]
            for r in refs[1:]:
                if abs(all_syms[refs[0]].bbox[0] - all_syms[r].bbox[0]) <= 360.0:
                    _union(refs[0], r)

    keys_sorted = sorted(all_syms.keys(), key=lambda k: (all_syms[k].bbox[0], k))
    for i, ka in enumerate(keys_sorted):
        ba = all_syms[ka].bbox
        for kb in keys_sorted[i + 1 :]:
            bb = all_syms[kb].bbox
            if bb[0] > ba[2] + 4.0:
                break
            if min(ba[2], bb[2]) - max(ba[0], bb[0]) > 4.0:
                _union(ka, kb)

    clusters_map: dict[str, list[str]] = defaultdict(list)
    for k in all_syms:
        clusters_map[_find(k)].append(k)

    clusters: list[tuple[float, float, list[str]]] = []
    for members in clusters_map.values():
        c_min_x = min(all_syms[k].bbox[0] for k in members)
        c_max_x = max(all_syms[k].bbox[2] for k in members)
        clusters.append((c_min_x, c_max_x, sorted(members)))
    clusters.sort(key=lambda item: (item[0], item[2][0]))

    if len(clusters) < 2:
        return placed_devs, placed_insts, False

    if compress_only or len(clusters) < 3:
        if has_box_wires:
            return placed_devs, placed_insts, False
        cur_x = min_x
        prev_max_x: float | None = None
        cluster_dx: dict[str, float] = {}
        moved = False
        for c_min, c_max, mems in clusters:
            if prev_max_x is None:
                c_dx = 0.0
            else:
                raw_gap = c_min - prev_max_x
                eff_gap = min(raw_gap, 40.0) if raw_gap > 40.0 else raw_gap
                c_dx = _snap_up(cur_x + eff_gap - c_min, grid_unit)
                if abs(c_dx) >= grid_unit:
                    moved = True
            for k in mems:
                cluster_dx[k] = c_dx
            cur_x = c_max + c_dx
            prev_max_x = c_max
        if not moved:
            return placed_devs, placed_insts, False
        comp_devs: dict[str, SymbolRender] = {}
        comp_insts: dict[str, SymbolRender] = {}
        for k, sym in all_syms.items():
            dx_k = cluster_dx.get(k, 0.0)
            cx = (sym.bbox[0] + sym.bbox[2]) * 0.5 + dx_k
            cy = (sym.bbox[1] + sym.bbox[3]) * 0.5
            if k.startswith("d:"):
                ref = k[2:]
                comp_devs[ref] = render_device_symbol(module.devices[ref], cx, cy, flip_x=_infer_flip_x(sym), horizontal=_infer_horizontal(sym))
            else:
                iname = k[2:]
                inst = module.instances[iname]
                comp_insts[iname] = render_instance_box(build_instance_box(inst, power_rails=power_rails, ground_rails=ground_rails), inst, cx, cy)
        if _has_symbol_overlap(comp_devs, comp_insts):
            return placed_devs, placed_insts, False
        return comp_devs, comp_insts, True

    ordered_clusters = _order_clusters_by_connectivity(clusters, module, power_rails | ground_rails)
    total_cluster_w = sum((c_max - c_min) + 50.0 for c_min, c_max, _ in ordered_clusters)
    num_bands = max(2, min(4, round(math.sqrt(max(1.0, total_cluster_w / max(1.0, env_h)) / 1.45))))
    num_bands = min(num_bands, len(ordered_clusters))
    target_w = total_cluster_w / num_bands

    bands: list[list[tuple[float, float, list[str]]]] = [[] for _ in range(num_bands)]
    b_idx = 0
    band_w = 0.0
    for cl in ordered_clusters:
        cl_w = (cl[1] - cl[0]) + 50.0
        if b_idx < num_bands - 1 and bands[b_idx] and (band_w + cl_w) > target_w * 1.08:
            b_idx += 1
            band_w = 0.0
        bands[b_idx].append(cl)
        band_w += cl_w

    channel_gap = _snap(100.0 if placed_insts else 60.0, grid_unit)
    new_devs: dict[str, SymbolRender] = {}
    new_insts: dict[str, SymbolRender] = {}

    cur_band_top = min_y
    for band in bands:
        if not band:
            continue
        band_keys = [k for _, _, mems in band for k in mems]
        b_min_y = min(all_syms[k].bbox[1] for k in band_keys)
        b_max_y = max(all_syms[k].bbox[3] for k in band_keys)
        dy = _snap(cur_band_top - b_min_y, grid_unit)
        cluster_dx = {}
        cur_x = min_x
        for idx, (c_min, c_max, mems) in enumerate(band):
            if idx == 0:
                c_dx = _snap(min_x - c_min, grid_unit)
            else:
                c_dx = _snap_up(cur_x + (48.0 if placed_insts else 40.0) - c_min, grid_unit)
            for k in mems:
                cluster_dx[k] = c_dx
            cur_x = c_max + c_dx

        for k in band_keys:
            sym = all_syms[k]
            cx = (sym.bbox[0] + sym.bbox[2]) * 0.5 + cluster_dx[k]
            cy = (sym.bbox[1] + sym.bbox[3]) * 0.5 + dy
            if k.startswith("d:"):
                ref = k[2:]
                new_devs[ref] = render_device_symbol(module.devices[ref], cx, cy, flip_x=_infer_flip_x(sym), horizontal=_infer_horizontal(sym))
            else:
                iname = k[2:]
                inst = module.instances[iname]
                new_insts[iname] = render_instance_box(build_instance_box(inst, power_rails=power_rails, ground_rails=ground_rails), inst, cx, cy)

        cur_band_top = b_max_y + dy + channel_gap

    if _has_symbol_overlap(new_devs, new_insts):
        return placed_devs, placed_insts, False
    return new_devs, new_insts, True
