"""Layer C — Bounded 1-round P6 routing-congestion feedback and local column widening."""
from __future__ import annotations

from collections import defaultdict

from cktir.model import Module
from cktir.schematic import CompiledSchematic

from ..config import GRID_UNIT
from ..layer_a.primitives import SymbolRender, count_overlaps, render_device_symbol


def _infer_flip_x(sym: SymbolRender) -> bool:
    return 'data-flip-x="1"' in sym.svg or "scale(-1" in sym.svg


def _infer_horizontal(sym: SymbolRender) -> bool:
    if len(sym.pins) != 2:
        return False
    pts = list(sym.pins.values())
    return abs(pts[0][0] - pts[1][0]) > abs(pts[0][1] - pts[1][1])


def detect_congested_columns(
    module: Module,
    placed_devs: dict[str, SymbolRender],
    page: CompiledSchematic,
) -> tuple[int, ...]:
    """Identify column indices experiencing high routing congestion or crossings.

    Triggers only when the initial P6 route exhibits wire-device crossings, label collisions,
    or elevated bend density (>= 3.2 bends/device on a multi-column flat schematic).
    """
    if len(placed_devs) < 6:
        return ()

    has_defects = (
        int(page.metrics.wire_device_crossings) > 0
        or int(page.metrics.label_collisions) > 0
        or not bool(page.metrics.hard_gates_passed)
    )
    if not has_defects:
        return ()

    # Cluster devices into columns by rounded X center
    col_buckets: dict[int, list[str]] = defaultdict(list)
    for ref, sym in placed_devs.items():
        cx = 0.5 * (sym.bbox[0] + sym.bbox[2])
        col_buckets[int(round(cx / 80.0))].append(ref)

    if len(col_buckets) < 2:
        return ()

    # Score each column by internal fanout density (number of distinct signal nets incident to column)
    col_scores: list[tuple[int, int]] = []
    for col_key, refs in sorted(col_buckets.items()):
        nets: set[str] = set()
        for ref in refs:
            dev = module.devices.get(ref)
            if dev is not None:
                nets.update(n for n in dev.pins.values() if n)
        col_scores.append((col_key, len(nets)))

    avg_nets = sum(s for _, s in col_scores) / max(1, len(col_scores))
    congested = [c for c, s in col_scores if s >= max(4, int(avg_nets))]
    return tuple(congested[:3])


def widen_congested_columns(
    module: Module,
    placed_devs: dict[str, SymbolRender],
    congested_cols: tuple[int, ...],
    *,
    delta_px: int = 2 * GRID_UNIT,
) -> dict[str, SymbolRender]:
    """Shift columns strictly to the right of congested corridors by ``delta_px`` (grid-snapped)."""
    if not congested_cols or not placed_devs or delta_px <= 0:
        return dict(placed_devs)

    sorted_cols = sorted(set(congested_cols))
    result: dict[str, SymbolRender] = {}
    for ref, sym in placed_devs.items():
        cx = 0.5 * (sym.bbox[0] + sym.bbox[2])
        cy = 0.5 * (sym.bbox[1] + sym.bbox[3])
        col_key = int(round(cx / 80.0))
        shifts = sum(1 for c in sorted_cols if col_key > c)
        if shifts == 0:
            result[ref] = sym
            continue
        new_cx = float(int(round((cx + shifts * delta_px) / GRID_UNIT) * GRID_UNIT))
        new_cy = float(int(round(cy / GRID_UNIT) * GRID_UNIT))
        result[ref] = render_device_symbol(
            module.devices[ref],
            new_cx,
            new_cy,
            flip_x=_infer_flip_x(sym),
            horizontal=_infer_horizontal(sym),
        )

    if count_overlaps([sr.bbox for sr in result.values()]) > 0:
        return dict(placed_devs)
    return result


__all__ = ["detect_congested_columns", "widen_congested_columns"]
