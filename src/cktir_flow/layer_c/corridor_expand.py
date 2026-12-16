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
) -> tuple[dict[str, SymbolRender], dict[str, SymbolRender]]:
    """Wrap ultra-wide medium-scale placements (N >= 16, AR > 4.0) into balanced vertical bands."""
    n_total = len(placed_devs) + len(placed_insts)
    if n_total < 12 or not placed_devs or has_box_wires:
        return placed_devs, placed_insts

    all_syms: dict[str, SymbolRender] = {
        **{f"d:{k}": v for k, v in placed_devs.items()},
        **{f"i:{k}": v for k, v in placed_insts.items()},
    }
    min_x = min(s.bbox[0] for s in all_syms.values())
    max_x = max(s.bbox[2] for s in all_syms.values())
    min_y = min(s.bbox[1] for s in all_syms.values())
    max_y = max(s.bbox[3] for s in all_syms.values())
    env_w = max(1.0, max_x - min_x)
    env_h = max(1.0, max_y - min_y)
    ar = env_w / env_h
    if ar <= 2.2:
        return placed_devs, placed_insts
    # For moderately wide circuits (12 <= N < 16 or 3.2 < AR <= 4.0), compress excess horizontal gaps in-place
    compress_only = n_total <= 20 or ar <= 3.8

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
                if abs(all_syms[refs[0]].bbox[0] - all_syms[r].bbox[0]) <= 600.0:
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
        return placed_devs, placed_insts

    if compress_only:
        cur_x = min_x
        prev_max_x: float | None = None
        cluster_dx: dict[str, float] = {}
        moved = False
        for c_min, c_max, mems in clusters:
            if prev_max_x is None:
                c_dx = 0.0
            else:
                raw_gap = c_min - prev_max_x
                eff_gap = min(raw_gap, 24.0) if raw_gap > 24.0 else raw_gap
                c_dx = _snap_up(cur_x + eff_gap - c_min, grid_unit)
                if abs(c_dx) >= grid_unit:
                    moved = True
            for k in mems:
                cluster_dx[k] = c_dx
            cur_x = c_max + c_dx
            prev_max_x = c_max
        if not moved:
            return placed_devs, placed_insts
        comp_devs: dict[str, SymbolRender] = {}
        comp_insts: dict[str, SymbolRender] = {}
        for k, sym in all_syms.items():
            dx_k = cluster_dx.get(k, 0.0)
            cx = (sym.bbox[0] + sym.bbox[2]) * 0.5 + dx_k
            cy = (sym.bbox[1] + sym.bbox[3]) * 0.5
            if k.startswith("d:"):
                ref = k[2:]
                dev = module.devices[ref]
                comp_devs[ref] = render_device_symbol(dev, cx, cy, flip_x=_infer_flip_x(sym), horizontal=_infer_horizontal(sym))
            else:
                iname = k[2:]
                inst = module.instances[iname]
                ibox = build_instance_box(inst, power_rails=power_rails, ground_rails=ground_rails)
                comp_insts[iname] = render_instance_box(ibox, inst, cx, cy)
        return comp_devs, comp_insts

    num_bands = 3 if ar > 8.5 else 2
    target_w = env_w / num_bands
    bands: list[list[tuple[float, float, list[str]]]] = [[] for _ in range(num_bands)]
    b_idx = 0
    cur_start = clusters[0][0]
    for cl in clusters:
        c_min, c_max, _ = cl
        if b_idx < num_bands - 1 and bands[b_idx] and (c_max - cur_start) > target_w * 1.05:
            b_idx += 1
            cur_start = c_min
        bands[b_idx].append(cl)

    channel_gap = _snap(100.0, grid_unit)
    new_devs: dict[str, SymbolRender] = {}
    new_insts: dict[str, SymbolRender] = {}

    cur_band_top = min_y
    for band in bands:
        if not band:
            continue
        band_keys = [k for _, _, mems in band for k in mems]
        b_min_x = min(all_syms[k].bbox[0] for k in band_keys)
        b_min_y = min(all_syms[k].bbox[1] for k in band_keys)
        b_max_y = max(all_syms[k].bbox[3] for k in band_keys)
        dy = _snap(cur_band_top - b_min_y, grid_unit)
        cluster_dx: dict[str, float] = {}
        if num_bands >= 3:
            cur_x = min_x
            prev_max_x: float | None = None
            for c_min, c_max, mems in band:
                if prev_max_x is None:
                    c_dx = _snap(min_x - c_min, grid_unit)
                else:
                    eff_gap = max(80.0, min(c_min - prev_max_x, 180.0))
                    c_dx = _snap(cur_x + eff_gap - c_min, grid_unit)
                for k in mems:
                    cluster_dx[k] = c_dx
                cur_x = c_max + c_dx
                prev_max_x = c_max
        else:
            dx = _snap(min_x - b_min_x, grid_unit)
            for k in band_keys:
                cluster_dx[k] = dx

        for k in band_keys:
            sym = all_syms[k]
            cx = (sym.bbox[0] + sym.bbox[2]) * 0.5 + cluster_dx[k]
            cy = (sym.bbox[1] + sym.bbox[3]) * 0.5 + dy
            if k.startswith("d:"):
                ref = k[2:]
                dev = module.devices[ref]
                new_devs[ref] = render_device_symbol(
                    dev,
                    cx,
                    cy,
                    flip_x=_infer_flip_x(sym),
                    horizontal=_infer_horizontal(sym),
                )
            else:
                iname = k[2:]
                inst = module.instances[iname]
                ibox = build_instance_box(inst, power_rails=power_rails, ground_rails=ground_rails)
                new_insts[iname] = render_instance_box(ibox, inst, cx, cy)

        cur_band_top = b_max_y + dy + channel_gap

    return new_devs, new_insts
