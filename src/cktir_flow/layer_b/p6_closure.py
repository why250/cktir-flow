"""Layer B — P6: Feedback corridor closure, VDD-safe rail trimming, routing, and full-extrema viewBox."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Collection, Mapping
from typing import Any

from cktir.model import Module
from cktir.schematic.api import parse_svg_path_segments as _parse_svg_path_segments

from ..config import CrossingStyle, FlowConfig
from ..layer_c import (
    extract_congestion_hotspots,
    route_multi_instance_bus_corridors,
    route_port_bundles,
    straighten_u_detours_in_path,
    try_direct_orthogonal_route,
)
from ..layer_c.corridor_guide import build_waypoint_bonus_map, compute_net_hint_bonus, order_nets_with_diff_pairs
from ..layer_c.ortho_geom import _count_perp_crossings, _index_prior_hv
from ..layer_c.ortho_router import (
    ASTAR_MAX_EXPANSIONS as _ASTAR_MAX_EXPANSIONS,
)
from ..layer_c.ortho_router import (
    count_wire_crossings as _count_wire_crossings,
)
from ..layer_c.ortho_router import (
    route_net_orthogonal as _route_net_orthogonal,
)
from ..layer_c.route_polish import try_hanan_steiner_route
from ..layer_d import extract_symbol_text_obstacles
from .p6_ports import place_port_badges
from .p6_svg_emit import (
    apply_bridge_hops_to_wires,
    classify_net_role,
    compute_full_extrema_viewbox,
    render_safe_ground_flags,
    render_vdd_safe_power_rails,
    select_crossing_stub_candidates,
    tag_wire_svg_lines,
)
from .semantic_plan import SemanticNetHints
from .snapshot import PassSnapshot


def _classify_visual_net_tiers(module: Module) -> tuple[frozenset[str], tuple[tuple[str, str, str], ...], frozenset[str]] | None:
    """Safely invoke cktir.schematic.classify_visual_nets when available on the host cktir version."""
    import importlib

    fn = getattr(importlib.import_module("cktir.schematic"), "classify_visual_nets", None)
    if fn is None:
        return None
    tiers = fn(module)
    return (
        frozenset(getattr(tiers, "tier1_signal_nets", ())),
        tuple(getattr(tiers, "tier2_micro_ties", ())),
        frozenset(getattr(tiers, "tier3_stub_nets", ())),
    )


def _select_tier3_auto_stubs(
    module: Module,
    net_points: Mapping[str, list[tuple[float, float]]],
    tier3_nets: frozenset[str],
    all_rails: set[str],
) -> frozenset[str]:
    """Select non-rail Tier-3 nets (substrate/well, wide clock/digital, high-fanout) for local stub emission."""
    if not tier3_nets:
        return frozenset()
    sub_pins = {"B", "SUB", "DNW", "ISO"}
    non_sub_nets = {
        net for dev in module.devices.values() for pn, net in dev.pins.items()
        if net and pn.upper() not in sub_pins
    } | {net for inst in module.instances.values() for net in inst.pin_bindings.values() if net}
    selected: set[str] = set()
    for net in tier3_nets - all_rails:
        pts = net_points.get(net)
        if not pts or len(pts) < 2:
            continue
        xs = [p[0] for p in pts]
        if net not in non_sub_nets or len(pts) >= 6 or (len(pts) >= 3 and (max(xs) - min(xs)) >= 240.0):
            selected.add(net)
    return frozenset(selected)


def _stub_budget(module: Module, snap: PassSnapshot, cfg: FlowConfig) -> int:
    total_elems = len(module.devices) + len(module.instances)
    if snap.folded_arrays or snap.placement_strategy in ("cmos_digital", "single_dut_tb") or cfg.signal_stub_span_threshold <= 0.0 or (total_elems < 14 and len(module.instances) <= 2):
        return 0
    if module.instances and len(module.instances) <= 10:
        return 2
    return 3 if total_elems <= 45 else 5


def run_ripup_and_bias_promotion(
    *,
    ordered_nets: list[str], net_points: dict[str, list[tuple[float, float]]], net_hpwl: Callable[[str], float],
    run_pass: Callable[..., tuple[Any, ...]], count_wire_crossings: Callable[..., int],
    all_bboxes: list[tuple[float, float, float, float]], aux_obstacles: list[tuple[float, float, float, float]],
    forced_stub_set: frozenset[str], must_route_set: frozenset[str], max_rr_passes: int, max_bias_stubs: int,
    signal_stub_span_threshold: float, routing_strategy: str, initial_result: tuple[Any, ...],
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
        pass_order = sorted(stubbed_nets, key=lambda n: (-len(net_points[n]), net_hpwl(n), n)) + [n for n in ordered_nets if n not in stub_set]
        p_next = run_pass(pass_order, hist_cost=history_cost, force_stubs=forced_stub_set)
        cur_cross = count_wire_crossings(all_segments, all_bboxes, aux_obstacles=aux_obstacles)
        nxt_cross = count_wire_crossings(p_next[4], all_bboxes, aux_obstacles=aux_obstacles)
        if (nxt_cross, len(p_next[3]), p_next[1]) < (cur_cross, len(stubbed_nets), total_wire_len):
            wires_svg, total_wire_len, total_bends, stubbed_nets, all_segments, occupancy, used_labels = p_next
            routing_strategy = f"{routing_strategy}+ripup_pass{rr_idx + 2}"
        else:
            break

    if max_bias_stubs > len(stubbed_nets):
        promote_set = frozenset(
            select_crossing_stub_candidates(
                wires_svg, net_points, stubbed_nets,
                span_threshold=signal_stub_span_threshold, budget=max_bias_stubs - len(stubbed_nets),
            ) - must_route_set
        )
        if promote_set:
            p_prom = run_pass(ordered_nets, force_stubs=forced_stub_set | promote_set)
            ph_old, pv_old = _index_prior_hv(all_segments)
            ph_new, pv_new = _index_prior_hv(p_prom[4])
            if _count_perp_crossings(p_prom[4], ph_new, pv_new) < _count_perp_crossings(all_segments, ph_old, pv_old):
                wires_svg, total_wire_len, total_bends, stubbed_nets, all_segments, occupancy, used_labels = p_prom
                routing_strategy = f"{routing_strategy}+bias_stubs"

    return (wires_svg, total_wire_len, total_bends, stubbed_nets, all_segments, occupancy, used_labels), routing_strategy, history_cost


def run_p6_closure(
    module: Module, snap: PassSnapshot, *,
    dc_op: Mapping[str, float] | None = None, instance_prefix: str = "", max_stub_span_x: float | None = None,
    config: FlowConfig | None = None, enable_bus_corridors: bool = True, forced_stub_nets: Collection[str] = (),
    net_hints: SemanticNetHints | None = None, preferred_port_sides: Mapping[str, tuple[str, ...]] | None = None,
    preferred_port_anchors: Mapping[str, tuple[int, int]] | None = None,
) -> PassSnapshot:
    """Execute P6: close feedback corridors, route nets avoiding VDD labels, and compute full-extrema viewBox."""
    cfg = config or FlowConfig()
    placed_devs, placed_insts = dict(snap.placed_devs), dict(snap.placed_insts)
    power_rails, ground_rails = set(snap.power_rails), set(snap.ground_rails)
    all_rails = power_rails | ground_rails
    folded_common_nets = set(snap.internally_routed_nets)

    bus_res = (
        route_multi_instance_bus_corridors(module, placed_insts, all_rails, use_left_edge=cfg.enable_left_edge_packing)
        if enable_bus_corridors and placed_insts and not folded_common_nets else None
    )
    bus_nets: set[str] = set(bus_res.routed_nets) if (bus_res is not None and bus_res.routed_nets) else set()
    folded_common_nets |= bus_nets

    net_points: dict[str, list[tuple[float, float]]] = defaultdict(list)
    power_pins: dict[str, list[tuple[float, float]]] = defaultdict(list)
    ground_pins: list[tuple[float, float, str]] = []
    rail_flags_svg: list[str] = []
    flag_bboxes: list[tuple[float, float, float, float]] = []
    vdd_label_boxes: list[tuple[float, float, float, float]] = []

    internal_box_pins = {
        (net, *ref_b.split(":", 1)) if ":" in ref_b else (net, ref_b, "G")
        for net, _ref_a, ref_b in snap.box_routed_pairs
    }
    pin_sources = [
        *((ref, sym, module.devices[ref].pins, True) for ref, sym in placed_devs.items()),
        *((iname, sym, module.instances[iname].pin_bindings, False) for iname, sym in placed_insts.items()),
    ]
    for obj_ref, sym, binding_map, is_dev in pin_sources:
        for pin_name, (px, py) in sym.pins.items():
            net = binding_map.get(pin_name)
            if not net:
                continue
            if net in power_rails:
                power_pins[net].append((px, py))
            elif net in ground_rails:
                ground_pins.append((px, py, net))
            elif net not in folded_common_nets and not (is_dev and (net, obj_ref, pin_name) in internal_box_pins):
                net_points[net].append((px, py))

    from ..layer_a.symbols_rf import resolve_coupled_mutual_refs
    coupled_mutuals = resolve_coupled_mutual_refs(module, placed_devs)
    active_dev_syms = [s for r, s in placed_devs.items() if r not in coupled_mutuals]
    all_bboxes = [s.bbox for s in active_dev_syms] + [s.bbox for s in placed_insts.values()]
    all_pin_pts = [pt for sym in (*active_dev_syms, *placed_insts.values()) for pt in sym.pins.values()]
    min_active_y = min((b[1] for b in all_bboxes), default=None)

    inst_name_boxes = extract_symbol_text_obstacles([s.svg for s in placed_insts.values()])
    raw_dev_text_boxes = extract_symbol_text_obstacles([s.svg for s in active_dev_syms], include_device_values=True, include_device_refs=True)
    dev_text_boxes = [
        b for b in raw_dev_text_boxes
        if not any(b[0] - 2.0 <= px <= b[2] + 2.0 and b[1] - 2.0 <= py <= b[3] + 2.0 for px, py in all_pin_pts)
    ]

    rail_flags_svg.extend(render_safe_ground_flags(ground_pins, all_bboxes=all_bboxes, all_pin_pts=all_pin_pts, flag_bboxes=flag_bboxes))
    max_pwr_drop = cfg.max_power_rail_drop or (
        float(cfg.semantic_plan_row_pitch) * 1.25 if snap.placement_strategy.startswith("semantic_plan") else (
            375.0 if snap.placement_strategy in {"cmos_digital", "cmos_combinational"} and all_bboxes and (max(b[3] for b in all_bboxes) - min(b[1] for b in all_bboxes)) > 360.0 else 0.0
        )
    )
    rail_flags_svg.extend(render_vdd_safe_power_rails(
        power_pins, obstacles=all_bboxes, other_pins=all_pin_pts, flag_bboxes=flag_bboxes,
        vdd_label_boxes=vdd_label_boxes, min_active_y=min_active_y, local_rail_span_threshold=cfg.local_rail_span_threshold,
        max_power_rail_drop=max_pwr_drop, text_obstacles=inst_name_boxes + dev_text_boxes,
    ))

    port_res = place_port_badges(
        module, snap, all_bboxes=all_bboxes, all_pin_pts=all_pin_pts, net_points=net_points,
        power_rails=power_rails, ground_rails=ground_rails, folded_common_nets=folded_common_nets,
        bus_nets=bus_nets, bus_res=bus_res, preferred_port_sides=preferred_port_sides,
        preferred_port_anchors=preferred_port_anchors,
        aux_obstacles=flag_bboxes + vdd_label_boxes + inst_name_boxes + dev_text_boxes,
    )
    port_badges_svg, port_badge_boxes = port_res.port_badges_svg, port_res.port_badge_boxes
    extra_direct_wires, extra_wire_segs, extra_wire_len, port_anchors = (
        port_res.extra_direct_wires, port_res.extra_wire_segs, port_res.extra_wire_len, port_res.port_anchors
    )
    aux_obstacles = flag_bboxes + port_badge_boxes + vdd_label_boxes + inst_name_boxes + dev_text_boxes

    routing_strategy = "corridor_bus" if bus_nets else "default"
    port_bus_res = (
        route_port_bundles(module, placed_insts, port_anchors, min_bus_width=4, prior_segments=extra_wire_segs, aux_obstacles=aux_obstacles)
        if enable_bus_corridors and placed_insts and not module.devices and port_anchors else None
    )

    dc_map: dict[str, float] = {}
    pref = instance_prefix.strip().lower().rstrip(".")
    pref_dot = f"{pref}." if pref else ""
    for k, v in (dc_op or {}).items():
        lk = k.lower()
        dc_map[lk] = v
        if pref_dot and lk.startswith(pref_dot):
            dc_map[lk[len(pref_dot) :]] = v

    base_prior_segs: list[tuple[float, float, float, float]] = list(extra_wire_segs)
    for rline in rail_flags_svg:
        if ('data-net-class="power"' in rline or 'stroke="#dc2626"' in rline) and 'd="' in rline:
            base_prior_segs.extend(_parse_svg_path_segments(rline.split('d="', 1)[1].split('"', 1)[0]))

    is_single_page_analog = len(module.devices) <= 45 and len(module.instances) <= 2
    if max_stub_span_x is not None:
        allow_stubs, eff_stub_span = True, max_stub_span_x
    elif is_single_page_analog:
        allow_stubs, eff_stub_span = False, 900.0
    elif len(module.devices) + len(module.instances) > 25:
        allow_stubs, eff_stub_span = True, (cfg.flat_stub_span_threshold if len(module.instances) <= 2 else 520.0)
    else:
        allow_stubs, eff_stub_span = True, 1200.0

    def _net_hpwl(net_name: str) -> float:
        pts_n = net_points[net_name]
        if len(pts_n) < 2:
            return 0.0
        xs_n, ys_n = [p[0] for p in pts_n], [p[1] for p in pts_n]
        return (max(xs_n) - min(xs_n)) + (max(ys_n) - min(ys_n))

    ordered_nets = sorted(net_points, key=lambda n: (_net_hpwl(n), n))
    if net_hints is not None and net_hints.diff_pairs:
        ordered_nets = order_nets_with_diff_pairs(ordered_nets, net_hints.diff_pairs)
    waypoint_bonuses = {n: build_waypoint_bonus_map(pts, grid_unit=int(cfg.grid_unit)) for n, pts in (net_hints.waypoints if net_hints else ())}
    corridor_sides = dict(net_hints.corridors) if net_hints else {}
    must_route_set = frozenset(net_hints.must_route_nets) if net_hints else frozenset()
    diff_partner_prev = {b: a for a, b in (net_hints.diff_pairs if net_hints else ())}
    stub_budget = _stub_budget(module, snap, cfg)

    def _run_routing_pass(
        net_order: list[str], hist_cost: Mapping[tuple[int, int], float] | None = None, force_stubs: frozenset[str] = frozenset(),
    ) -> tuple[list[str], float, int, list[str], list[tuple[float, float, float, float]], dict[tuple[int, int], int], list[tuple[float, float, float, float]]]:
        p_wires: list[str] = ['  <g class="wires">', *snap.box_internal_svg, *extra_direct_wires]
        p_len, p_bends = extra_wire_len, 0
        p_stubbed: list[str] = []
        p_segs: list[tuple[float, float, float, float]] = list(extra_wire_segs)
        p_occ: dict[tuple[int, int], int] = {}
        p_labels: list[tuple[float, float, float, float]] = list(port_badge_boxes)
        p_prior: list[tuple[float, float, float, float]] = list(base_prior_segs)
        routed_segs_by_net: dict[str, list[tuple[float, float, float, float]]] = {}
        routed_records: list[tuple[str, list[str], float, int, bool, list[tuple[float, float, float, float]]]] = []
        for net in net_order:
            dc_val, net_pts_cur = dc_map.get(net.lower()), net_points[net]
            other_pin_pts = [pt for pt in all_pin_pts if not any(abs(pt[0] - p[0]) < 1.0 and abs(pt[1] - p[1]) < 1.0 for p in net_pts_cur)]
            pref_cells = compute_net_hint_bonus(
                net, waypoint_bonuses=waypoint_bonuses, corridor_sides=corridor_sides, diff_partner_prev=diff_partner_prev,
                routed_segs_by_net=routed_segs_by_net, net_points=net_points, all_bboxes=all_bboxes, grid_unit=int(cfg.grid_unit),
            )
            is_declared_fb = bool(net_hints is not None and net in net_hints.feedback_nets)
            direct = (
                try_direct_orthogonal_route(net_pts_cur, obstacles=all_bboxes, aux_obstacles=aux_obstacles, other_pins=other_pin_pts, prior_segs=p_prior)
                if dc_val is None and net not in force_stubs and not pref_cells and not is_declared_fb else None
            )
            if direct is None and cfg.enable_hanan_steiner and dc_val is None and net not in force_stubs and net_hints is None and 3 <= len(net_pts_cur) <= 18:
                direct = try_hanan_steiner_route(
                    net_pts_cur, all_bboxes, _index_prior_hv(p_prior), other_pin_pts,
                    crossing_penalty=cfg.crossing_penalty_weight, aux_obstacles=aux_obstacles, prior_segs=p_prior,
                )
            if direct is not None:
                w_lines, w_len, w_bends, segs = direct
                is_stub = False
            else:
                w_lines, w_len, w_bends, is_stub, segs = _route_net_orthogonal(
                    net, net_pts_cur, dc_val=dc_val, obstacles=all_bboxes, occupancy=p_occ, used_labels=p_labels,
                    prefer_outer_lane=((net in snap.feedback_cuts and len(net_pts_cur) >= 3) or is_declared_fb),
                    other_pins=other_pin_pts, prior_segs=p_prior, aux_obstacles=aux_obstacles,
                    allow_distant_stubs=(allow_stubs and net not in must_route_set), min_stub_span_x=eff_stub_span,
                    history_cost=hist_cost, crossing_penalty_weight=cfg.crossing_penalty_weight,
                    signal_stub_span_threshold=(cfg.signal_stub_span_threshold if len(p_stubbed) < stub_budget and net not in must_route_set else 0.0),
                    force_local_stub=(net in force_stubs), preferred_cells=pref_cells or None,
                    max_expansions=(3000 if len(module.instances) > 10 else (10000 if len(module.instances) >= 2 else _ASTAR_MAX_EXPANSIONS)),
                )
                if not is_stub and w_bends >= 2:
                    simplified = straighten_u_detours_in_path(w_lines, obstacles=all_bboxes, aux_obstacles=aux_obstacles, other_pins=other_pin_pts, prior_segs=p_prior)
                    if simplified is not None and simplified[2] < w_bends:
                        w_lines, w_len, w_bends, segs = simplified
            p_prior.extend(segs)
            routed_segs_by_net[net] = list(segs)
            routed_records.append((net, list(w_lines), w_len, w_bends, is_stub, list(segs)))
        from ..layer_c.trunk_deconflict import deconflict_parallel_trunks
        deconflict_parallel_trunks(
            routed_records, net_points=net_points, base_prior_segs=base_prior_segs, obstacles=all_bboxes,
            aux_obstacles=aux_obstacles, all_pin_pts=all_pin_pts, crossing_penalty=cfg.crossing_penalty_weight, grid_unit=int(cfg.grid_unit),
        )
        for net, w_lines, w_len, w_bends, is_stub, segs in routed_records:
            net_cls = classify_net_role(net, power_rails=power_rails, ground_rails=ground_rails, bus_nets=bus_nets)
            p_wires.extend(tag_wire_svg_lines(w_lines, net, net_cls))
            p_len, p_bends = p_len + w_len, p_bends + w_bends
            p_segs.extend(segs)
            if is_stub:
                p_stubbed.append(net)
        p_wires.append("  </g>")
        return p_wires, p_len, p_bends, p_stubbed, p_segs, p_occ, p_labels

    visual_tiers = _classify_visual_net_tiers(module)
    tier1_nets, tier2_ties, tier3_nets = visual_tiers if visual_tiers is not None else (frozenset(), (), frozenset())
    tier3_auto_stubs = frozenset() if (snap.folded_arrays or snap.placement_strategy in ("cmos_digital", "single_dut_tb")) else _select_tier3_auto_stubs(module, net_points, tier3_nets, all_rails)
    forced_stub_set = frozenset(n for n in (*forced_stub_nets, *tier3_auto_stubs) if n in net_points)
    if is_single_page_analog and tier1_nets:
        must_route_set = must_route_set | (tier1_nets - forced_stub_set)
    init_res = _run_routing_pass(ordered_nets, force_stubs=forced_stub_set)
    max_rr_passes = max(1, cfg.max_reroute_passes) if (len(module.devices) + len(module.instances)) >= 25 else 1
    (wires_svg, total_wire_len, total_bends, stubbed_nets, all_segments, occupancy, used_labels), routing_strategy, history_cost = (
        run_ripup_and_bias_promotion(
            ordered_nets=ordered_nets, net_points=net_points, net_hpwl=_net_hpwl, run_pass=_run_routing_pass,
            count_wire_crossings=_count_wire_crossings, all_bboxes=all_bboxes, aux_obstacles=aux_obstacles,
            forced_stub_set=forced_stub_set, must_route_set=must_route_set, max_rr_passes=max_rr_passes,
            max_bias_stubs=stub_budget, signal_stub_span_threshold=cfg.signal_stub_span_threshold,
            routing_strategy=routing_strategy, initial_result=init_res,
        )
    )

    if port_bus_res is not None and port_bus_res.routed_nets and (set(stubbed_nets) & set(port_bus_res.routed_nets)):
        saved = (list(extra_direct_wires), list(extra_wire_segs), extra_wire_len, list(base_prior_segs))
        extra_direct_wires.extend(port_bus_res.svg_paths)
        extra_wire_segs.extend(port_bus_res.segments)
        extra_wire_len += port_bus_res.total_length
        base_prior_segs.extend(port_bus_res.segments)
        pb_pass = _run_routing_pass([n for n in ordered_nets if n not in port_bus_res.routed_nets])
        cur_cross = _count_wire_crossings(all_segments, all_bboxes, aux_obstacles=aux_obstacles)
        pb_cross = _count_wire_crossings(pb_pass[4], all_bboxes, aux_obstacles=aux_obstacles)
        if (pb_cross, len(pb_pass[3]), pb_pass[1]) < (cur_cross, len(stubbed_nets), total_wire_len):
            wires_svg, total_wire_len, total_bends, stubbed_nets, all_segments, occupancy, used_labels = pb_pass
            total_bends += port_bus_res.total_bends
            routing_strategy = "corridor_port_bundle"
        else:
            extra_direct_wires[:], extra_wire_segs[:], extra_wire_len, base_prior_segs[:] = saved

    if cfg.crossing_style == CrossingStyle.BRIDGE:
        wires_svg = apply_bridge_hops_to_wires(wires_svg, obstacles=all_bboxes)

    all_fragments = [*wires_svg, *rail_flags_svg, *port_badges_svg, *(s.svg for s in placed_devs.values()), *(s.svg for s in placed_insts.values())]
    viewbox = compute_full_extrema_viewbox(all_fragments, all_bboxes, margin=float(cfg.viewbox_margin))
    hotspots = extract_congestion_hotspots(history_cost, occupancy, grid_unit=cfg.grid_unit)

    return snap.evolve(
        "P6", wires_svg=tuple(wires_svg), rail_flags_svg=tuple(rail_flags_svg), port_badges_svg=tuple(port_badges_svg),
        wire_segments=tuple(all_segments), total_wire_length=round(total_wire_len, 1), wire_bends=total_bends,
        stubbed_nets=tuple(stubbed_nets), declared_stub_nets=tuple(sorted(forced_stub_set)),
        tier1_signal_nets=tier1_nets, tier2_micro_ties=tier2_ties, tier3_stub_nets=tier3_nets,
        routing_strategy=routing_strategy, used_labels=tuple(used_labels), aux_obstacles=tuple(aux_obstacles),
        congestion_hotspots=tuple((h.grid_x, h.grid_y, h.cost, h.occupancy) for h in hotspots), viewbox=viewbox,
    )
