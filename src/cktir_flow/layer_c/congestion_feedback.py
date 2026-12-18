"""Layer C — Routing-congestion tension feedback loop, hotspot telemetry, and corridor widening."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from cktir.model import Module
from cktir.schematic import CompiledSchematic

from ..config import GRID_UNIT
from ..layer_a.primitives import SymbolRender, count_overlaps, render_device_symbol
from ..layer_b.snapshot import SymmetryPair
from .affine_kinematics import enforce_affine_invariants
from .pathfinder import PathFinderConfig, PathFinderResult, route_nets_pathfinder


@dataclass(frozen=True)
class TensionLoopResult:
    """Outcome of multi-round congestion-to-placement tension feedback."""

    placed_devs: dict[str, SymbolRender]
    rounds_run: int
    initial_overuse: int
    final_overuse: int
    corridors_expanded: int
    pathfinder_result: PathFinderResult


@dataclass(frozen=True)
class CongestionHotspot:
    """Single router grid congestion hotspot with pixel and grid coordinates."""

    x: float
    y: float
    grid_x: int
    grid_y: int
    cost: float
    occupancy: int = 0

    def as_dict(self) -> dict[str, float | int]:
        return {
            "x": round(float(self.x), 1),
            "y": round(float(self.y), 1),
            "grid_x": int(self.grid_x),
            "grid_y": int(self.grid_y),
            "cost": round(float(self.cost), 3),
            "occupancy": int(self.occupancy),
        }


def _unpack_grid_cell(cell: Any) -> tuple[int, int]:
    if hasattr(cell, "gx") and hasattr(cell, "gy"):
        return int(cell.gx), int(cell.gy)
    return int(cell[0]), int(cell[1])


def extract_congestion_hotspots(
    history_cost: Mapping[Any, float] | None,
    occupancy: Mapping[Any, int] | None = None,
    *,
    grid_unit: int = GRID_UNIT,
    top_k: int = 12,
) -> tuple[CongestionHotspot, ...]:
    """Extract top-K router congestion hotspots from accumulated history cost and cell occupancy."""
    if top_k <= 0:
        return ()

    occ_map: dict[tuple[int, int], int] = {}
    for cell, cnt in (occupancy or {}).items():
        if int(cnt) > 0:
            occ_map[_unpack_grid_cell(cell)] = int(cnt)

    scored: dict[tuple[int, int], float] = {}
    for cell, cost in (history_cost or {}).items():
        if float(cost) > 0.0:
            key = _unpack_grid_cell(cell)
            scored[key] = max(scored.get(key, 0.0), float(cost))

    if not scored:
        for key, cnt in occ_map.items():
            if cnt >= 2:
                scored[key] = float(cnt - 1)

    ranked = sorted(
        scored.items(),
        key=lambda item: (-item[1], -occ_map.get(item[0], 0), item[0][0], item[0][1]),
    )
    step = float(grid_unit)
    return tuple(
        CongestionHotspot(
            x=round(gx * step, 1),
            y=round(gy * step, 1),
            grid_x=gx,
            grid_y=gy,
            cost=round(cost, 3),
            occupancy=occ_map.get((gx, gy), 0),
        )
        for (gx, gy), cost in ranked[:top_k]
    )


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
    *,
    congestion_hotspots: Sequence[CongestionHotspot] = (),
) -> tuple[int, ...]:
    """Identify column indices experiencing high routing congestion or crossings.

    When real router ``congestion_hotspots`` are supplied, ranks columns by accumulated
    rip-up history cost mapped to device column buckets; otherwise falls back to the
    incident-net fanout density proxy.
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

    if congestion_hotspots:
        col_keys = sorted(col_buckets.keys())
        hotspot_scores: dict[int, float] = defaultdict(float)
        for hs in congestion_hotspots:
            if hs.cost <= 0.0:
                continue
            raw_col = int(round(hs.x / 80.0))
            nearest_col = min(col_keys, key=lambda c: (abs(c - raw_col), c))
            hotspot_scores[nearest_col] += float(hs.cost)
        if hotspot_scores:
            ranked_cols = sorted(hotspot_scores.items(), key=lambda item: (-item[1], item[0]))
            return tuple(col for col, _ in ranked_cols[:3])

    # Fallback: score each column by internal fanout density (distinct incident signal nets)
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


def compute_corridor_tension(
    congestion_map: Mapping[tuple[int, int], float],
    placed_devs: Mapping[str, SymbolRender],
    *,
    grid_unit: int = GRID_UNIT,
) -> dict[int, float]:
    """Aggregate cell-level routing congestion into per-column corridor tension forces.

    Returns a mapping ``col_key -> tension_score`` where ``col_key = round(world_x / 80.0)``
    matches the column bucketing used by ``widen_congested_columns``.
    """
    if not congestion_map or not placed_devs:
        return {}
    col_keys = sorted(
        {int(round((0.5 * (s.bbox[0] + s.bbox[2])) / 80.0)) for s in placed_devs.values()}
    )
    if len(col_keys) < 2:
        return {}

    tensions: dict[int, float] = defaultdict(float)
    for (gx, _gy), score in congestion_map.items():
        if score <= 0.0:
            continue
        wx = float(gx * grid_unit)
        # Attribute cell congestion to the nearest column boundary at or left of wx
        cell_col = int(round(wx / 80.0))
        nearest = min(col_keys, key=lambda c: (abs(c - cell_col), c))
        tensions[nearest] += float(score)
    return {k: round(v, 4) for k, v in sorted(tensions.items()) if v > 0.0}


def _collect_signal_net_pins(
    module: Module,
    placed_devs: Mapping[str, SymbolRender],
    all_rails: set[str],
) -> dict[str, list[tuple[float, float]]]:
    net_pins: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for ref in sorted(placed_devs):
        dev = module.devices.get(ref)
        if dev is None:
            continue
        for pname, (px, py) in placed_devs[ref].pins.items():
            net = dev.pins.get(pname)
            if net and net not in all_rails:
                net_pins[net].append((px, py))
    return {n: pts for n, pts in net_pins.items() if len(pts) >= 2}


def run_congestion_tension_loop(
    module: Module,
    placed_devs: Mapping[str, SymbolRender],
    all_rails: Collection[str],
    *,
    symmetry_pairs: Sequence[SymmetryPair] = (),
    max_rounds: int = 2,
    delta_px: int = 2 * GRID_UNIT,
    grid_unit: int = GRID_UNIT,
    pathfinder_config: PathFinderConfig | None = None,
) -> TensionLoopResult:
    """Run bounded congestion-to-placement tension feedback loop using PathFinder heatmaps.

    Each round:
    1. Routes signal nets via ``route_nets_pathfinder`` to obtain a congestion heatmap.
    2. If ``remaining_overuse == 0``, stops early.
    3. Otherwise computes per-corridor tension forces, widens the highest-tension corridors,
       re-projects onto affine symmetry/bias-row invariants via ``enforce_affine_invariants``,
       and commits the expanded placement only if overuse or total congestion strictly drops
       with zero overlaps.
    """
    rails_set = set(all_rails)
    current = dict(placed_devs)
    obstacles = [s.bbox for s in current.values()]
    net_pins = _collect_signal_net_pins(module, current, rails_set)
    best_pf = route_nets_pathfinder(
        net_pins, obstacles, grid_unit=grid_unit, config=pathfinder_config
    )
    initial_overuse = best_pf.remaining_overuse
    corridors_expanded = 0
    rounds_run = 0

    for _ in range(max(0, max_rounds)):
        if best_pf.remaining_overuse == 0 and not best_pf.congestion_map:
            break
        rounds_run += 1
        tensions = compute_corridor_tension(best_pf.congestion_map, current, grid_unit=grid_unit)
        if not tensions:
            break
        # Expand top-2 highest-tension corridors
        top_cols = tuple(
            col for col, _ in sorted(tensions.items(), key=lambda item: (-item[1], item[0]))[:2]
        )
        widened = widen_congested_columns(module, current, top_cols, delta_px=delta_px)
        if widened == current:
            break
        if symmetry_pairs:
            widened, _, _ = enforce_affine_invariants(
                module, widened, symmetry_pairs, rails_set, grid_unit=grid_unit
            )
        if count_overlaps([s.bbox for s in widened.values()]) > 0:
            break

        cand_pf = route_nets_pathfinder(
            _collect_signal_net_pins(module, widened, rails_set),
            [s.bbox for s in widened.values()],
            grid_unit=grid_unit,
            config=pathfinder_config,
        )
        prev_score = sum(best_pf.congestion_map.values())
        cand_score = sum(cand_pf.congestion_map.values())
        if (cand_pf.remaining_overuse < best_pf.remaining_overuse) or (
            cand_pf.remaining_overuse == best_pf.remaining_overuse and cand_score < prev_score - 1e-6
        ):
            current = widened
            best_pf = cand_pf
            corridors_expanded += len(top_cols)
        else:
            break

    return TensionLoopResult(
        placed_devs=current,
        rounds_run=rounds_run,
        initial_overuse=initial_overuse,
        final_overuse=best_pf.remaining_overuse,
        corridors_expanded=corridors_expanded,
        pathfinder_result=best_pf,
    )


__all__ = [
    "CongestionHotspot",
    "TensionLoopResult",
    "compute_corridor_tension",
    "detect_congested_columns",
    "extract_congestion_hotspots",
    "run_congestion_tension_loop",
    "widen_congested_columns",
]
