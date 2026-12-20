"""Layer C: Constrained 2D discrete slot refinement operators (V1 row shift, V2 series swap, V3 flip)."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from cktir.model import Device, Module

from ..config import FlowConfig
from ..layer_a import PinSwapGroup, snap_to_grid
from ..layer_a.primitives import SymbolRender, render_device_symbol

_PASSIVE_KINDS = frozenset({"res", "cap", "ind"})


@dataclass(frozen=True)
class DiscreteActionStats:
    """Breakdown of accepted discrete slot actions during Layer C refinement."""

    v1_row_shifts: int = 0
    v2_series_swaps: int = 0
    v3_polarity_flips: int = 0
    post_route_flips: int = 0


def bboxes_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def infer_flip_x(sym: SymbolRender) -> bool:
    if "G" in sym.pins and "D" in sym.pins:
        return sym.pins["G"][0] > sym.pins["D"][0]
    if "B" in sym.pins and "C" in sym.pins:
        return sym.pins["B"][0] > sym.pins["C"][0]
    return False


def infer_horizontal(sym: SymbolRender) -> bool:
    if "P" in sym.pins and "N" in sym.pins:
        return abs(sym.pins["P"][1] - sym.pins["N"][1]) < 1.0
    if "A" in sym.pins and "K" in sym.pins:
        return abs(sym.pins["A"][1] - sym.pins["K"][1]) < 1.0
    return False


def infer_pn_swapped(sym: SymbolRender) -> bool:
    if "P" not in sym.pins or "N" not in sym.pins:
        return False
    px, py = sym.pins["P"]
    nx, ny = sym.pins["N"]
    if abs(py - ny) < 1.0:
        return px > nx
    return py > ny


def rerender_shifted_symbol(
    dev: Device,
    old_sym: SymbolRender,
    cx: float,
    cy: float,
    *,
    flip_pn: bool = False,
) -> SymbolRender:
    """Re-render a device at (cx, cy) while preserving flip_x, horizontal, and P<->N pin swap."""
    flip_x = infer_flip_x(old_sym)
    horiz = infer_horizontal(old_sym)
    swapped = infer_pn_swapped(old_sym) ^ flip_pn
    sym = render_device_symbol(dev, cx, cy, flip_x=flip_x, horizontal=horiz)
    if swapped and "P" in sym.pins and "N" in sym.pins:
        new_pins = dict(sym.pins)
        new_pins["P"], new_pins["N"] = new_pins["N"], new_pins["P"]
        return SymbolRender(svg=sym.svg, pins=new_pins, bbox=sym.bbox)
    return sym


def flip_passive_symbol_pins(sym: SymbolRender) -> SymbolRender:
    """Apply V3 action: 180-degree electrical P<->N pin swap on a symmetric passive."""
    if "P" not in sym.pins or "N" not in sym.pins:
        return sym
    new_pins = dict(sym.pins)
    new_pins["P"], new_pins["N"] = new_pins["N"], new_pins["P"]
    return SymbolRender(svg=sym.svg, pins=new_pins, bbox=sym.bbox)


def compute_total_hpwl(
    module: Module,
    placed_devs: dict[str, SymbolRender],
    placed_insts: dict[str, SymbolRender],
    all_rails: set[str],
) -> float:
    net_pts: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for ref, sym in placed_devs.items():
        dev = module.devices[ref]
        for pname, pt in sym.pins.items():
            net = dev.pins.get(pname)
            if net and net not in all_rails:
                net_pts[net].append(pt)
    for iname, sym in placed_insts.items():
        inst = module.instances[iname]
        for pname, pt in sym.pins.items():
            net = inst.pin_bindings.get(pname)
            if net and net not in all_rails:
                net_pts[net].append(pt)
    total = 0.0
    for pts in net_pts.values():
        if len(pts) >= 2:
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            total += (max(xs) - min(xs)) + (max(ys) - min(ys))
    return total


def _estimate_vertical_crossings(
    module: Module,
    placed_devs: dict[str, SymbolRender],
    placed_insts: dict[str, SymbolRender],
    all_rails: set[str],
) -> int:
    """Fast deterministic proxy counting crossing 2-pin signal spans (vertical & diagonal X-swaps)."""
    spans: list[tuple[float, float, float, float]] = []
    net_pts: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for ref in sorted(placed_devs):
        dev = module.devices[ref]
        sym = placed_devs[ref]
        for pname in sorted(sym.pins):
            net = dev.pins.get(pname)
            if net and net not in all_rails:
                net_pts[net].append(sym.pins[pname])
    for iname in sorted(placed_insts):
        inst = module.instances[iname]
        sym = placed_insts[iname]
        for pname in sorted(sym.pins):
            net = inst.pin_bindings.get(pname)
            if net and net not in all_rails:
                net_pts[net].append(sym.pins[pname])

    for net in sorted(net_pts):
        pts = net_pts[net]
        if len(pts) == 2:
            (x1, y1), (x2, y2) = pts
            if x1 <= x2:
                spans.append((x1, y1, x2, y2))
            else:
                spans.append((x2, y2, x1, y1))

    crossings = 0
    n = min(len(spans), 64)
    for i in range(n):
        ax1, ay1, ax2, ay2 = spans[i]
        for j in range(i + 1, n):
            bx1, by1, bx2, by2 = spans[j]
            if max(ax1, bx1) >= min(ax2, bx2) - 1.0:
                continue
            # Check opposite vertical ordering at left vs right endpoints
            if (ay1 - by1) * (ay2 - by2) < -1.0:
                crossings += 1
    return crossings


def compute_weighted_slot_cost(
    module: Module,
    placed_devs: dict[str, SymbolRender],
    placed_insts: dict[str, SymbolRender],
    all_rails: set[str],
    *,
    crossing_weight: float = 40.0,
) -> float:
    hpwl = compute_total_hpwl(module, placed_devs, placed_insts, all_rails)
    cross = _estimate_vertical_crossings(module, placed_devs, placed_insts, all_rails)
    return hpwl + crossing_weight * float(cross)


def _overlaps_any(
    cand_bbox: tuple[float, float, float, float],
    exclude_refs: set[str],
    placed_devs: dict[str, SymbolRender],
    placed_insts: dict[str, SymbolRender],
) -> bool:
    for oref, osym in placed_devs.items():
        if oref not in exclude_refs and bboxes_overlap(cand_bbox, osym.bbox):
            return True
    return any(bboxes_overlap(cand_bbox, osym.bbox) for osym in placed_insts.values())


def apply_v1_floating_row_shifts(
    module: Module,
    placed_devs: dict[str, SymbolRender],
    placed_insts: dict[str, SymbolRender],
    all_rails: set[str],
    *,
    locked_refs: frozenset[str],
    grid_unit: int = 20,
    row_step: float = 135.0,
) -> tuple[dict[str, SymbolRender], int]:
    """V1: Shift unlocked floating 2-terminal passives vertically toward connected peer pin rows."""
    cur_devs = dict(placed_devs)
    if not cur_devs:
        return cur_devs, 0
    cur_cost = compute_weighted_slot_cost(module, cur_devs, placed_insts, all_rails)
    min_cy_floor = min((s.bbox[1] + s.bbox[3]) / 2.0 for s in cur_devs.values())
    shifts = 0

    for ref in sorted(cur_devs):
        if ref in locked_refs:
            continue
        dev = module.devices[ref]
        if dev.kind.lower() not in _PASSIVE_KINDS:
            continue
        p_net, n_net = dev.pins.get("P", ""), dev.pins.get("N", "")
        if p_net in all_rails or n_net in all_rails:
            continue

        sym = cur_devs[ref]
        cx = (sym.bbox[0] + sym.bbox[2]) / 2.0
        cy = (sym.bbox[1] + sym.bbox[3]) / 2.0
        sig_nets = {n for n in (p_net, n_net) if n and n not in all_rails}
        peer_ys: list[float] = []
        for oref, osym in cur_devs.items():
            if oref == ref:
                continue
            odev = module.devices[oref]
            for pname, pnet in odev.pins.items():
                if pnet in sig_nets and pname in osym.pins:
                    peer_ys.append(osym.pins[pname][1])
        if not peer_ys:
            continue
        mean_y = sum(peer_ys) / len(peer_ys)
        if abs(mean_y - cy) < 0.45 * row_step:
            continue

        best_trial: dict[str, SymbolRender] | None = None
        best_cost = cur_cost
        for dy in (-row_step, row_step):
            new_cy = snap_to_grid(cy + dy, grid_unit)
            if new_cy < min_cy_floor - 1.0:
                continue
            cand_sym = rerender_shifted_symbol(dev, sym, cx, new_cy)
            if _overlaps_any(cand_sym.bbox, {ref}, cur_devs, placed_insts):
                continue
            trial = dict(cur_devs)
            trial[ref] = cand_sym
            trial_cost = compute_weighted_slot_cost(module, trial, placed_insts, all_rails)
            if trial_cost < best_cost - 1e-3:
                best_cost = trial_cost
                best_trial = trial

        if best_trial is not None:
            cur_devs = best_trial
            cur_cost = best_cost
            shifts += 1

    return cur_devs, shifts


def apply_v2_column_series_swaps(
    module: Module,
    placed_devs: dict[str, SymbolRender],
    placed_insts: dict[str, SymbolRender],
    all_rails: set[str],
    *,
    locked_refs: frozenset[str],
    col_tol: float = 20.0,
) -> tuple[dict[str, SymbolRender], int]:
    """V2: Swap vertically stacked series passives in the same column to untangle crossings."""
    cur_devs = dict(placed_devs)
    cur_cost = compute_weighted_slot_cost(module, cur_devs, placed_insts, all_rails)
    swaps = 0

    net_to_refs: dict[str, set[str]] = defaultdict(set)
    for ref in sorted(cur_devs):
        for net in module.devices[ref].pins.values():
            if net and net not in all_rails:
                net_to_refs[net].add(ref)

    candidates = [
        ref
        for ref in sorted(cur_devs)
        if ref not in locked_refs and module.devices[ref].kind.lower() in _PASSIVE_KINDS
    ]
    used_in_swap: set[str] = set()
    for i, ref_a in enumerate(candidates):
        if ref_a in used_in_swap:
            continue
        dev_a = module.devices[ref_a]
        sym_a = cur_devs[ref_a]
        cxa = (sym_a.bbox[0] + sym_a.bbox[2]) / 2.0
        cya = (sym_a.bbox[1] + sym_a.bbox[3]) / 2.0
        nets_a = {n for n in dev_a.pins.values() if n and n not in all_rails}
        rails_a = {n for n in dev_a.pins.values() if n in all_rails}

        for ref_b in candidates[i + 1 :]:
            if ref_b in used_in_swap:
                continue
            dev_b = module.devices[ref_b]
            sym_b = cur_devs[ref_b]
            cxb = (sym_b.bbox[0] + sym_b.bbox[2]) / 2.0
            cyb = (sym_b.bbox[1] + sym_b.bbox[3]) / 2.0
            if abs(cxa - cxb) > col_tol or abs(cya - cyb) < 40.0:
                continue
            # Do not swap two devices hard-pinned to rails
            rails_b = {n for n in dev_b.pins.values() if n in all_rails}
            if rails_a and rails_b:
                continue
            nets_b = {n for n in dev_b.pins.values() if n and n not in all_rails}
            shared = nets_a & nets_b
            if not any(len(net_to_refs.get(n, ())) == 2 for n in shared):
                continue

            best_trial: dict[str, SymbolRender] | None = None
            best_cost = cur_cost
            for flip_a in (False, True):
                for flip_b in (False, True):
                    new_a = rerender_shifted_symbol(dev_a, sym_a, cxa, cyb, flip_pn=flip_a)
                    new_b = rerender_shifted_symbol(dev_b, sym_b, cxb, cya, flip_pn=flip_b)
                    if bboxes_overlap(new_a.bbox, new_b.bbox):
                        continue
                    if _overlaps_any(new_a.bbox, {ref_a, ref_b}, cur_devs, placed_insts):
                        continue
                    if _overlaps_any(new_b.bbox, {ref_a, ref_b}, cur_devs, placed_insts):
                        continue
                    trial = dict(cur_devs)
                    trial[ref_a] = new_a
                    trial[ref_b] = new_b
                    trial_cost = compute_weighted_slot_cost(module, trial, placed_insts, all_rails)
                    if trial_cost < best_cost - 1e-3:
                        best_cost = trial_cost
                        best_trial = trial

            if best_trial is not None:
                cur_devs = best_trial
                cur_cost = best_cost
                swaps += 1
                used_in_swap.update((ref_a, ref_b))
                break

    return cur_devs, swaps


def apply_v3_polarity_flips(
    module: Module,
    placed_devs: dict[str, SymbolRender],
    placed_insts: dict[str, SymbolRender],
    all_rails: set[str],
    *,
    locked_refs: frozenset[str],
    max_k: int = 8,
) -> tuple[dict[str, SymbolRender], int]:
    """V3: 180-degree electrical P<->N flip on unlocked symmetric passives with crossing-aware guard."""
    if max_k <= 0:
        return dict(placed_devs), 0
    cur_devs = dict(placed_devs)
    cur_cost = compute_weighted_slot_cost(module, cur_devs, placed_insts, all_rails)
    flips = 0

    symmetric_refs = sorted(
        ref
        for ref in cur_devs
        if ref not in locked_refs and PinSwapGroup.allows_swap(module.devices[ref].kind)
    )[: max(max_k, 24)]

    for ref in symmetric_refs:
        sym = cur_devs[ref]
        cand_sym = flip_passive_symbol_pins(sym)
        if cand_sym is sym:
            continue
        trial = dict(cur_devs)
        trial[ref] = cand_sym
        trial_cost = compute_weighted_slot_cost(module, trial, placed_insts, all_rails)
        if trial_cost < cur_cost - 1e-3:
            cur_devs = trial
            cur_cost = trial_cost
            flips += 1

    return cur_devs, flips


@dataclass(frozen=True)
class RefinementResult:
    """Result of constrained V1/V2/V3 discrete slot refinement."""

    placed_devs: dict[str, SymbolRender]
    accepted_moves: int
    initial_hpwl: float
    final_hpwl: float
    action_stats: DiscreteActionStats = DiscreteActionStats()


def refine_slots_zero_regression(
    module: Module,
    placed_devs: dict[str, SymbolRender],
    placed_insts: dict[str, SymbolRender],
    all_rails: set[str],
    *,
    config: FlowConfig | None = None,
    locked_refs: frozenset[str] = frozenset(),
) -> RefinementResult:
    """Run constrained V1/V2/V3 discrete slot refinement with zero-regression guard."""
    cfg = config or FlowConfig()
    cur_devs = dict(placed_devs)
    initial_hpwl = compute_total_hpwl(module, cur_devs, placed_insts, all_rails)

    # Action V1: floating passive vertical row shift toward peer pin rows
    cur_devs, v1_moves = apply_v1_floating_row_shifts(
        module,
        cur_devs,
        placed_insts,
        all_rails,
        locked_refs=locked_refs,
        grid_unit=cfg.grid_unit,
    )

    # Action V2: same-column series passive vertical swap
    cur_devs, v2_moves = apply_v2_column_series_swaps(
        module,
        cur_devs,
        placed_insts,
        all_rails,
        locked_refs=locked_refs,
    )

    # Action V3: 180-degree electrical P<->N flip on unlocked symmetric passives
    cur_devs, v3_moves = apply_v3_polarity_flips(
        module,
        cur_devs,
        placed_insts,
        all_rails,
        locked_refs=locked_refs,
        max_k=cfg.slot_search_max_k,
    )

    final_hpwl = compute_total_hpwl(module, cur_devs, placed_insts, all_rails)

    # Strict HPWL non-regression fallback if weighted crossing trade-off inflated raw HPWL significantly
    if final_hpwl > initial_hpwl + 1e-3 and v1_moves + v2_moves + v3_moves > 0:
        cur_devs, v3_only = apply_v3_polarity_flips(
            module,
            dict(placed_devs),
            placed_insts,
            all_rails,
            locked_refs=locked_refs,
            max_k=cfg.slot_search_max_k,
        )
        final_hpwl = compute_total_hpwl(module, cur_devs, placed_insts, all_rails)
        if final_hpwl > initial_hpwl + 1e-3:
            cur_devs = dict(placed_devs)
            final_hpwl = initial_hpwl
            v3_only = 0
        stats = DiscreteActionStats(v3_polarity_flips=v3_only)
        accepted = v3_only
    else:
        stats = DiscreteActionStats(
            v1_row_shifts=v1_moves,
            v2_series_swaps=v2_moves,
            v3_polarity_flips=v3_moves,
        )
        accepted = v1_moves + v2_moves + v3_moves

    return RefinementResult(
        placed_devs=cur_devs,
        accepted_moves=accepted,
        initial_hpwl=initial_hpwl,
        final_hpwl=final_hpwl,
        action_stats=stats,
    )
