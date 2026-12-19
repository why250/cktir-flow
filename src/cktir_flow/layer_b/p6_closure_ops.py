"""Layer B (P6): Multi-pass rip-up/reroute and crossing-driven bias-stub promotion helpers."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..layer_c.ortho_geom import _count_perp_crossings, _index_prior_hv
from .p6_svg_emit import select_crossing_stub_candidates


def run_ripup_and_bias_promotion(
    *,
    ordered_nets: list[str],
    net_points: dict[str, list[tuple[float, float]]],
    net_hpwl: Callable[[str], float],
    run_pass: Callable[..., tuple[Any, ...]],
    count_wire_crossings: Callable[..., int],
    all_bboxes: list[tuple[float, float, float, float]],
    aux_obstacles: list[tuple[float, float, float, float]],
    forced_stub_set: frozenset[str],
    must_route_set: frozenset[str],
    max_rr_passes: int,
    max_bias_stubs: int,
    signal_stub_span_threshold: float,
    routing_strategy: str,
    initial_result: tuple[Any, ...],
) -> tuple[tuple[Any, ...], str, dict[tuple[int, int], float]]:
    """Execute bounded rip-up/reroute passes and optional bias-stub promotion."""
    wires_svg, total_wire_len, total_bends, stubbed_nets, all_segments, occupancy, used_labels = initial_result
    history_cost: dict[tuple[int, int], float] = {}
    for rr_idx in range(max_rr_passes):
        if not (stubbed_nets and len(ordered_nets) <= 80):
            break
        for cell, cnt in occupancy.items():
            if cnt >= 1:
                history_cost[cell] = history_cost.get(cell, 0.0) + 3.0 * cnt
        stub_set = set(stubbed_nets)
        pass_order = sorted(stubbed_nets, key=lambda n: (-len(net_points[n]), net_hpwl(n), n)) + [
            n for n in ordered_nets if n not in stub_set
        ]
        p_next = run_pass(pass_order, hist_cost=history_cost, force_stubs=forced_stub_set)
        cur_cross = count_wire_crossings(all_segments, all_bboxes, aux_obstacles=aux_obstacles)
        nxt_cross = count_wire_crossings(p_next[4], all_bboxes, aux_obstacles=aux_obstacles)
        if (nxt_cross, len(p_next[3]), p_next[1]) < (cur_cross, len(stubbed_nets), total_wire_len):
            wires_svg, total_wire_len, total_bends, stubbed_nets, all_segments, occupancy, used_labels = p_next
            routing_strategy = f"{routing_strategy}+ripup_pass{rr_idx + 2}"
        else:
            break

    if max_bias_stubs > len(stubbed_nets):
        promote_set = select_crossing_stub_candidates(
            wires_svg,
            net_points,
            stubbed_nets,
            span_threshold=signal_stub_span_threshold,
            budget=max_bias_stubs - len(stubbed_nets),
        )
        promote_set = frozenset(promote_set - must_route_set)
        if promote_set:
            p_prom = run_pass(ordered_nets, force_stubs=forced_stub_set | promote_set)
            ph_old, pv_old = _index_prior_hv(all_segments)
            ph_new, pv_new = _index_prior_hv(p_prom[4])
            if _count_perp_crossings(p_prom[4], ph_new, pv_new) < _count_perp_crossings(all_segments, ph_old, pv_old):
                wires_svg, total_wire_len, total_bends, stubbed_nets, all_segments, occupancy, used_labels = p_prom
                routing_strategy = f"{routing_strategy}+bias_stubs"

    return (wires_svg, total_wire_len, total_bends, stubbed_nets, all_segments, occupancy, used_labels), routing_strategy, history_cost
