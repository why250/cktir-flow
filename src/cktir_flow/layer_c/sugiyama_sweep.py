"""Layer C: ELK/OGDF-style bi-directional Sugiyama barycenter & adjacent-sifting crossing minimizer."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from cktir.model import Module

from ..layer_a.primitives import SymbolRender, count_overlaps
from ..layer_b.snapshot import SymmetryPair
from .slot_actions import rerender_shifted_symbol


@dataclass(frozen=True)
class SugiyamaSweepResult:
    """Outcome of intra-column barycenter & crossing-minimization sweep."""

    placed_devs: dict[str, SymbolRender]
    crossings_before: int
    crossings_after: int
    swaps_applied: int


def _center_xy(sym: SymbolRender) -> tuple[float, float]:
    return (0.5 * (sym.bbox[0] + sym.bbox[2]), 0.5 * (sym.bbox[1] + sym.bbox[3]))


def _dc_tier(module: Module, ref: str, power_rails: set[str], ground_rails: set[str]) -> int:
    """Assign coarse DC vertical tier so swaps NEVER invert PMOS/VDD above NMOS/VSS."""
    dev = module.devices[ref]
    kind = dev.kind.lower()
    nets = set(dev.pins.values())
    if kind == "pmos" or (nets & power_rails and not (nets & ground_rails)):
        return 0
    if kind == "nmos" or (nets & ground_rails and not (nets & power_rails)):
        return 2
    return 1


def _bipartite_crossings(
    left_order: Sequence[str],
    right_order: Sequence[str],
    edges: Sequence[tuple[str, str]],
) -> int:
    """Count exact edge crossings between two columns in O(|E|^2)."""
    pos_l = {r: i for i, r in enumerate(left_order)}
    pos_r = {r: i for i, r in enumerate(right_order)}
    indexed = [
        (pos_l[u], pos_r[v])
        for u, v in edges
        if u in pos_l and v in pos_r
    ]
    crossings = 0
    m = len(indexed)
    for i in range(m):
        u1, v1 = indexed[i]
        for j in range(i + 1, m):
            u2, v2 = indexed[j]
            if (u1 - u2) * (v1 - v2) < 0:
                crossings += 1
    return crossings


def minimize_column_crossings_barycenter(
    module: Module,
    placed_devs: Mapping[str, SymbolRender],
    power_rails: Collection[str],
    ground_rails: Collection[str],
    *,
    symmetry_pairs: Sequence[SymmetryPair] = (),
    max_sweeps: int = 4,
) -> SugiyamaSweepResult:
    """Reduce inter-column wire crossings via ELK/OGDF bi-directional barycenter & adjacent sifting.

    Invariants:
    - Devices participating in symmetry pairs or multi-fanout common-gate bias rows are LOCKED
      to their initial vertical slot so mirror/bias-row invariants are never broken.
    - Swaps are ONLY permitted between two unlocked devices in the same column AND same DC tier
      (``PMOS/VDD``, ``passive/mid``, ``NMOS/VSS``), preserving strict DC monotonicity.
    - Commits a swap ONLY when it strictly reduces total inter-column bipartite crossings
      with zero symbol bounding-box overlaps.
    """
    if len(placed_devs) < 4:
        return SugiyamaSweepResult(dict(placed_devs), 0, 0, 0)

    p_rails = set(power_rails)
    g_rails = set(ground_rails)
    all_rails = p_rails | g_rails

    # Lock symmetry-pair members and multi-fanout common-gate MOSFETs
    locked: set[str] = set()
    for sp in symmetry_pairs:
        locked.add(sp.left_ref)
        locked.add(sp.right_ref)
    gate_fanout: dict[str, list[str]] = defaultdict(list)
    for ref in sorted(placed_devs):
        dev = module.devices.get(ref)
        if dev is not None and dev.kind.lower() in ("nmos", "pmos"):
            g_net = dev.pins.get("G", "")
            if g_net and g_net not in all_rails:
                gate_fanout[g_net].append(ref)
    for refs in gate_fanout.values():
        if len(refs) >= 2:
            locked.update(refs)

    # Group devices into columns by quantized X center
    centers = {r: _center_xy(s) for r, s in placed_devs.items()}
    col_buckets: dict[int, list[str]] = defaultdict(list)
    for ref in sorted(placed_devs):
        col_key = int(round(centers[ref][0] / 80.0))
        col_buckets[col_key].append(ref)

    col_keys = sorted(col_buckets.keys())
    if len(col_keys) < 2:
        return SugiyamaSweepResult(dict(placed_devs), 0, 0, 0)

    # Initial vertical order per column (sorted top-to-bottom by Y)
    col_orders: dict[int, list[str]] = {}
    col_slots_xy: dict[int, list[tuple[float, float]]] = {}
    ref_to_col: dict[str, int] = {}
    for ck in col_keys:
        ordered = sorted(col_buckets[ck], key=lambda r: (centers[r][1], centers[r][0], r))
        col_orders[ck] = ordered
        col_slots_xy[ck] = [centers[r] for r in ordered]
        for r in ordered:
            ref_to_col[r] = ck

    # Build inter-column undirected signal connectivity
    net_to_refs: dict[str, list[str]] = defaultdict(list)
    for ref in sorted(placed_devs):
        dev = module.devices.get(ref)
        if dev is None:
            continue
        for net in set(dev.pins.values()):
            if net and net not in all_rails:
                net_to_refs[net].append(ref)

    adj_edges: dict[tuple[int, int], list[tuple[str, str]]] = defaultdict(list)
    for _net, refs in sorted(net_to_refs.items()):
        if len(refs) < 2 or len(refs) > 8:
            continue
        for i, ra in enumerate(refs):
            ca = ref_to_col[ra]
            for rb in refs[i + 1 :]:
                cb = ref_to_col[rb]
                if ca == cb:
                    continue
                if ca < cb:
                    adj_edges[(ca, cb)].append((ra, rb))
                else:
                    adj_edges[(cb, ca)].append((rb, ra))

    tiers = {r: _dc_tier(module, r, p_rails, g_rails) for r in placed_devs}

    def _total_crossings() -> int:
        total = 0
        for (c1, c2), edges in adj_edges.items():
            total += _bipartite_crossings(col_orders[c1], col_orders[c2], edges)
        return total

    crossings_before = _total_crossings()
    if crossings_before == 0:
        return SugiyamaSweepResult(dict(placed_devs), 0, 0, 0)

    swaps_applied = 0
    cur_crossings = crossings_before

    # Bi-directional adjacent-sifting sweeps (forward left->right, backward right->left)
    for sweep in range(max(1, max_sweeps)):
        sweep_cols = col_keys if sweep % 2 == 0 else list(reversed(col_keys))
        improved_sweep = False
        for ck in sweep_cols:
            order = col_orders[ck]
            if len(order) < 2:
                continue
            for i in range(len(order) - 1):
                a, b = order[i], order[i + 1]
                if a in locked or b in locked or tiers[a] != tiers[b]:
                    continue
                order[i], order[i + 1] = b, a
                new_x = _total_crossings()
                if new_x < cur_crossings:
                    cur_crossings = new_x
                    swaps_applied += 1
                    improved_sweep = True
                else:
                    order[i], order[i + 1] = a, b
        if not improved_sweep:
            break

    if swaps_applied == 0:
        return SugiyamaSweepResult(dict(placed_devs), crossings_before, crossings_before, 0)

    # Re-render swapped symbols onto exact existing column Y-slots
    updated: dict[str, SymbolRender] = {}
    for ck in col_keys:
        order = col_orders[ck]
        slots = col_slots_xy[ck]
        for ref, (sx, sy) in zip(order, slots, strict=True):
            old_sym = placed_devs[ref]
            ox, oy = centers[ref]
            if abs(sx - ox) > 0.5 or abs(sy - oy) > 0.5:
                updated[ref] = rerender_shifted_symbol(module.devices[ref], old_sym, sx, sy)
            else:
                updated[ref] = old_sym

    if count_overlaps([s.bbox for s in updated.values()]) > 0:
        return SugiyamaSweepResult(dict(placed_devs), crossings_before, crossings_before, 0)

    return SugiyamaSweepResult(
        placed_devs=updated,
        crossings_before=crossings_before,
        crossings_after=cur_crossings,
        swaps_applied=swaps_applied,
    )


__all__ = [
    "SugiyamaSweepResult",
    "minimize_column_crossings_barycenter",
]
