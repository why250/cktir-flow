"""Layer B (P6 -> P4): Bounded 1-iteration congestion-to-placement tension loop (PR-4).

Detects congested horizontal inter-row routing bands from P6 hotspots, widens the
tightest congested row gap by one ``GRID_UNIT`` deterministically, and accepts the
re-routed candidate strictly monotonically only when hard gates are preserved and
``(stub_count, parallel_double_lines, total_wire_length)`` strictly improves.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from cktir.model import Module

from ..config import GRID_UNIT
from ..layer_a.primitives import SymbolRender, render_device_symbol
from ..layer_c.congestion_feedback import CongestionHotspot
from ..layer_d.routing_aesthetics import audit_routing_aesthetics
from .p4_orient import _infer_symbol_orientation

MAX_TENSION_PASSES = 1


@dataclass(frozen=True)
class TensionAcceptanceKey:
    """Lexicographic monotonic acceptance key (lower is strictly better)."""

    hard_gate_fail: int
    stub_count: int
    parallel_double_lines: int
    total_wire_length: float


def compute_tension_key(page: object) -> TensionAcceptanceKey:
    """Compute the monotonic acceptance tuple for a compiled schematic page."""
    metrics = getattr(page, "metrics", None)
    svg = getattr(page, "svg", "")
    hard_ok = bool(getattr(metrics, "hard_gates_passed", False))
    stubs = int(getattr(metrics, "distant_net_stubs", 0))
    wire_len = round(float(getattr(metrics, "total_wire_length", 0.0)), 1)
    aes = audit_routing_aesthetics(svg) if svg else None
    par_dbl = len(aes.parallel_double_lines) if aes is not None else 0
    return TensionAcceptanceKey(
        hard_gate_fail=0 if hard_ok else 1,
        stub_count=stubs,
        parallel_double_lines=par_dbl,
        total_wire_length=wire_len,
    )


def is_strictly_better_tension_result(base_page: object, cand_page: object) -> bool:
    """Return True iff ``cand_page`` strictly improves over ``base_page`` without regressing hard gates."""
    base_key = compute_tension_key(base_page)
    cand_key = compute_tension_key(cand_page)
    if cand_key.hard_gate_fail > base_key.hard_gate_fail:
        return False
    if cand_key.stub_count > base_key.stub_count:
        return False
    base_score = float(getattr(getattr(base_page, "metrics", None), "layout_score", 0.0))
    cand_score = float(getattr(getattr(cand_page, "metrics", None), "layout_score", 0.0))
    if cand_key.hard_gate_fail == base_key.hard_gate_fail and cand_score < base_score - 0.5:
        return False
    return (
        cand_key.hard_gate_fail,
        cand_key.stub_count,
        cand_key.parallel_double_lines,
        cand_key.total_wire_length,
    ) < (
        base_key.hard_gate_fail,
        base_key.stub_count,
        base_key.parallel_double_lines,
        base_key.total_wire_length,
    )


def detect_congested_row_gap(
    placed_devs: Mapping[str, SymbolRender],
    hotspots: Sequence[CongestionHotspot],
    *,
    min_row_sep: float = 35.0,
) -> float | None:
    """Identify the horizontal inter-row split Y with the highest congestion density."""
    if len(placed_devs) < 2 or not hotspots:
        return None
    centers_y = sorted((sym.bbox[1] + sym.bbox[3]) * 0.5 for sym in placed_devs.values())
    # Cluster device Y centers into distinct horizontal rows
    rows: list[list[float]] = [[centers_y[0]]]
    for cy in centers_y[1:]:
        if cy - rows[-1][-1] < min_row_sep:
            rows[-1].append(cy)
        else:
            rows.append([cy])
    if len(rows) < 2:
        return None

    row_means = [sum(r) / len(r) for r in rows]
    best_split: float | None = None
    best_weight = 0.0
    for idx in range(len(row_means) - 1):
        y_lo = row_means[idx]
        y_hi = row_means[idx + 1]
        split_y = 0.5 * (y_lo + y_hi)
        weight = sum(
            float(hs.cost) + float(hs.occupancy)
            for hs in hotspots
            if y_lo - 10.0 <= hs.y <= y_hi + 10.0
        )
        if weight > best_weight:
            best_weight = weight
            best_split = split_y
    return best_split if best_weight > 0.0 else None


def widen_congested_row_gap(
    module: Module,
    placed_devs: Mapping[str, SymbolRender],
    split_y: float,
    *,
    delta_y: float = float(GRID_UNIT),
) -> dict[str, SymbolRender]:
    """Deterministically shift all devices below ``split_y`` down by ``delta_y``."""
    step = float(delta_y)
    if step <= 0.0:
        return dict(placed_devs)
    updated: dict[str, SymbolRender] = {}
    for name, sym in placed_devs.items():
        cy = 0.5 * (sym.bbox[1] + sym.bbox[3])
        if cy < split_y:
            updated[name] = sym
            continue
        dev = module.devices.get(name)
        if dev is None:
            updated[name] = sym
            continue
        cx = 0.5 * (sym.bbox[0] + sym.bbox[2])
        flip_x, horizontal, swap_pn = _infer_symbol_orientation(dev, sym)
        updated[name] = render_device_symbol(
            dev,
            cx,
            cy + step,
            flip_x=flip_x,
            horizontal=horizontal,
            swap_pn=swap_pn,
        )
    return updated


__all__ = [
    "MAX_TENSION_PASSES",
    "TensionAcceptanceKey",
    "compute_tension_key",
    "detect_congested_row_gap",
    "is_strictly_better_tension_result",
    "widen_congested_row_gap",
]
