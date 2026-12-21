"""Layer B — P4: Causal DAG longest-path column assignment and placement strategy dispatcher."""
from __future__ import annotations

from collections import defaultdict, deque

from cktir.model import Module

from ..config import FlowConfig
from ..layer_a.primitives import count_overlaps
from ..layer_c import refine_slots_zero_regression, solve_vertical_jog_milp
from ..layer_c.bridge_place import align_passive_bridge_chords
from ..layer_c.corridor_expand import compact_wide_grid_placement
from ..layer_c.grid_placer import GridSlotPlacementSolver
from ..layer_c.pin_orientation import optimize_device_orientations, refine_band_x_order
from ..layer_d.semantic_audit import audit_semantic_readability
from ..solvers import HighsMilpPlacementSolver
from .p1_topology import _build_directed_signal_graph
from .p4_arrays import (
    _classify_instance_ports,
    _detect_bit_slice_instance_matrix,
    _place_bit_slice_instance_array,
    _place_folded_passive_array_module,
)
from .p4_cmos_comb import is_pure_cmos_combinational, place_cmos_combinational_cell
from .p4_digital import _place_cmos_digital_cell
from .p4_hierarchical import place_connectivity_hierarchical
from .p4_orient import _align_horizontal_passives_to_corridors, _align_vertical_channel_pins
from .p4_semantic import place_from_semantic_plan
from .p4_testbench import _place_hierarchical_top_chip, _place_single_dut_testbench
from .plan_complete import complete_partial_semantic_plan
from .plan_overrides import enforce_plan_align_x
from .semantic_plan import SemanticLayoutPlan
from .snapshot import PassSnapshot, SymmetryPair

__all__ = [
    "_classify_instance_ports",
    "run_p4_placement",
]


def _compute_dag_longest_path_columns(module: Module, snap: PassSnapshot) -> dict[str, int]:
    """Compute causal DAG longest-path column ranks after temporarily cutting P1 feedback nets."""
    all_rails = set(snap.power_rails | snap.ground_rails)
    cut_nets = set(snap.feedback_cuts)
    adj_full, edge_nets = _build_directed_signal_graph(module, all_rails)

    nodes = [*snap.device_order, *(f"inst:{i}" for i in snap.instance_order)]
    dag_adj: dict[str, set[str]] = defaultdict(set)
    indeg: dict[str, int] = {n: 0 for n in nodes}

    for u in sorted(nodes):
        for v in sorted(adj_full.get(u, ())):
            nets = edge_nets.get((u, v), set()) - cut_nets
            if not nets:
                continue
            if u in adj_full.get(v, ()) and u > v:
                continue
            dag_adj[u].add(v)
            indeg[v] = indeg.get(v, 0) + 1

    in_ports = {p.name for p in module.ports.values() if p.direction == "in" and p.name not in all_rails}
    col: dict[str, int] = {}
    q: deque[str] = deque()
    for n in sorted(nodes):
        if indeg[n] == 0:
            col[n] = 0
            q.append(n)
    if not q and nodes:
        for n in sorted(nodes):
            if n in module.devices and any(net in in_ports for net in module.devices[n].pins.values()):
                col[n] = 0
                q.append(n)
    if not q and nodes:
        col[nodes[0]] = 0
        q.append(nodes[0])

    while q:
        u = q.popleft()
        for v in sorted(dag_adj.get(u, ())):
            col[v] = max(col.get(v, 0), col[u] + 1)
            indeg[v] -= 1
            if indeg[v] == 0:
                q.append(v)

    for n in sorted(nodes):
        col.setdefault(n, 0)

    for idx, spine_item in enumerate(snap.flow_spine):
        if spine_item in col:
            col[spine_item] = max(col[spine_item], idx)
        elif f"inst:{spine_item}" in col:
            col[f"inst:{spine_item}"] = max(col[f"inst:{spine_item}"], idx)

    return col


def run_p4_placement(
    module: Module,
    snap: PassSnapshot,
    *,
    solver: str = "default",
    config: FlowConfig | None = None,
    hierarchical_mode: str | None = None,
    semantic_plan: SemanticLayoutPlan | None = None,
    semantic_pitch_step: int = 0,
) -> PassSnapshot:
    """Execute P4: causal DAG column assignment and structured motif/array/bit-slice/testbench/top-chip placement."""
    cfg = config or FlowConfig()
    col_map = _compute_dag_longest_path_columns(module, snap)
    power_rails = set(snap.power_rails)
    ground_rails = set(snap.ground_rails)

    # 0. Explicit coordinate-free semantic layout plan (flat, hierarchical, or mixed placement)
    if (
        cfg.enable_semantic_plan
        and semantic_plan is not None
        and (module.devices or module.instances)
    ):
        eff_plan = semantic_plan
        if semantic_plan.partial:
            base_snap = run_p4_placement(
                module,
                snap,
                solver=solver,
                config=cfg,
                hierarchical_mode=hierarchical_mode,
                semantic_plan=None,
            )
            merged_base_sym = list(base_snap.symmetry_pairs)
            seen_base_sym = {frozenset((sp.left_ref, sp.right_ref)) for sp in merged_base_sym}
            for left_ref, right_ref in semantic_plan.symmetry_pairs:
                key = frozenset((left_ref, right_ref))
                if key not in seen_base_sym:
                    seen_base_sym.add(key)
                    merged_base_sym.append(SymmetryPair(left_ref=left_ref, right_ref=right_ref, kind="semantic"))
            if not semantic_plan.placements and (
                bool(base_snap.box_internal_svg)
                or (
                    semantic_plan.density == "normal"
                    and not semantic_plan.groups
                    and semantic_pitch_step == 0
                )
            ):
                placed_devs = dict(base_snap.placed_devs)
                placed_insts = dict(base_snap.placed_insts)
                if semantic_plan.align_x and not base_snap.box_internal_svg:
                    enforce_plan_align_x(
                        placed_devs,
                        placed_insts,
                        semantic_plan.align_x,
                        module,
                        slot_map={},
                        grid_unit=int(cfg.grid_unit),
                    )
                return base_snap.evolve(
                    "P4",
                    placed_devs=tuple(sorted(placed_devs.items())),
                    symmetry_pairs=tuple(merged_base_sym),
                )
            eff_plan = complete_partial_semantic_plan(
                module,
                semantic_plan,
                dict(base_snap.placed_devs),
                dict(base_snap.placed_insts),
                col_pitch=int(cfg.semantic_plan_col_pitch),
                row_pitch=int(cfg.semantic_plan_row_pitch),
                grid_unit=int(cfg.grid_unit),
            )
        sem_res = place_from_semantic_plan(
            module,
            eff_plan,
            cfg,
            start_step=semantic_pitch_step,
            power_rails=power_rails,
            ground_rails=ground_rails,
        )
        merged_sym = list(snap.symmetry_pairs)
        seen_sym = {frozenset((sp.left_ref, sp.right_ref)) for sp in merged_sym}
        for left_ref, right_ref in semantic_plan.symmetry_pairs:
            key = frozenset((left_ref, right_ref))
            if key not in seen_sym:
                seen_sym.add(key)
                merged_sym.append(SymmetryPair(left_ref=left_ref, right_ref=right_ref, kind="semantic"))
        sem_devs = dict(sem_res.placed_devs)
        if cfg.enable_semantic_plan_milp and sem_devs and not module.instances:
            all_rails = power_rails | ground_rails
            slot_lookup = {s.ref: s for s in eff_plan.placements}
            override_locked = {
                s.ref for s in eff_plan.placements if s.is_override_locked() and s.ref in sem_devs
            }
            locked_snap = {ref: sem_devs[ref] for ref in override_locked}
            sym_locked = frozenset(
                {sp.left_ref for sp in merged_sym}
                | {sp.right_ref for sp in merged_sym}
                | override_locked
                | {
                    ref
                    for ref, dev in module.devices.items()
                    if any(net in module.ports and net not in all_rails for net in dev.pins.values())
                }
            )
            pre_read = audit_semantic_readability(module, sem_devs, power_rails, ground_rails)
            milp_sem = solve_vertical_jog_milp(
                module,
                sem_devs,
                all_rails,
                solver_mode=solver,
                config=cfg,
                bias_locked_refs=sym_locked,
            )
            if count_overlaps([sr.bbox for sr in milp_sem.placed_devs.values()]) == 0:
                post_read = audit_semantic_readability(
                    module, milp_sem.placed_devs, power_rails, ground_rails
                )
                if post_read.passed or not pre_read.passed:
                    sem_devs = dict(milp_sem.placed_devs)
            _align_vertical_channel_pins(
                module,
                sem_devs,
                dict(sem_res.placed_insts),
                slot_lookup,
                power_rails,
                ground_rails,
            )
            _align_horizontal_passives_to_corridors(
                module,
                sem_devs,
                dict(sem_res.placed_insts),
                slot_lookup,
                power_rails,
                ground_rails,
            )
            for ref, locked_sym in locked_snap.items():
                sem_devs[ref] = locked_sym
            if eff_plan.align_x:
                enforce_plan_align_x(
                    sem_devs,
                    dict(sem_res.placed_insts),
                    eff_plan.align_x,
                    module,
                    slot_map=slot_lookup,
                    grid_unit=int(cfg.grid_unit),
                )
        return snap.evolve(
            "P4",
            column_map=tuple(sorted(sem_res.col_map.items())),
            placed_devs=tuple(sorted(sem_devs.items())),
            placed_insts=tuple(sorted(sem_res.placed_insts.items())),
            symmetry_pairs=tuple(merged_sym),
            local_left_ports=(),
            local_right_ports=(),
            placement_strategy="semantic_plan_v1",
            box_internal_svg=(),
            box_routed_pairs=frozenset(),
            internally_routed_nets=frozenset(),
        )

    # 1. Differential / multi-row folded passive array (e.g., CDAC_ARRAY_8B)
    folded_refs = {
        ref for grp in snap.folded_arrays for bank in grp.banks for ref in bank.member_refs
    }
    if (
        snap.folded_arrays
        and not module.instances
        and len(folded_refs) == len(module.devices)
        and len(snap.folded_arrays) == 1
    ):
        placed_devs, local_left, local_right, box_svg, box_pairs = _place_folded_passive_array_module(
            module, snap.folded_arrays[0], cfg
        )
        return snap.evolve(
            "P4",
            column_map=tuple(sorted(col_map.items())),
            placed_devs=tuple(sorted(placed_devs.items())),
            placed_insts=(),
            placement_strategy="folded_array",
            local_left_ports=tuple(sorted(local_left.items())),
            local_right_ports=tuple(sorted(local_right.items())),
            box_internal_svg=tuple(box_svg),
            box_routed_pairs=frozenset(box_pairs),
            internally_routed_nets=frozenset(b.common_net for b in snap.folded_arrays[0].banks),
        )

    # 2. Structured multi-stage bit-slice hierarchical array (e.g., SAR_LOGIC_8B)
    bit_slice = _detect_bit_slice_instance_matrix(module, col_map)
    if bit_slice is not None:
        prefixes, bits, cell_map = bit_slice
        placed_insts, local_left, local_right, bus_svg, internal_nets = _place_bit_slice_instance_array(
            module,
            prefixes,
            bits,
            cell_map,
            power_rails,
            ground_rails,
            cfg,
        )
        return snap.evolve(
            "P4",
            column_map=tuple(sorted(col_map.items())),
            placed_devs=(),
            placed_insts=tuple(sorted(placed_insts.items())),
            local_left_ports=tuple(sorted(local_left.items())),
            local_right_ports=tuple(sorted(local_right.items())),
            box_internal_svg=tuple(bus_svg),
            placement_strategy="bit_slice_matrix",
            box_routed_pairs=frozenset(),
            internally_routed_nets=internal_nets,
        )

    # 3. Single-DUT testbench (e.g., SAR_ADC_8B_TB, OTA_CMFB_TB)
    is_testbench_like = (not module.ports) or any(
        d.kind in ("vsrc", "isrc") for d in module.devices.values()
    )
    if len(module.instances) == 1 and len(module.devices) >= 6 and is_testbench_like:
        placed_devs, placed_insts = _place_single_dut_testbench(module, power_rails, ground_rails, cfg)
        return snap.evolve(
            "P4",
            column_map=tuple(sorted(col_map.items())),
            placed_devs=tuple(sorted(placed_devs.items())),
            placed_insts=tuple(sorted(placed_insts.items())),
            local_left_ports=(),
            placement_strategy="single_dut_tb",
            local_right_ports=(),
            box_internal_svg=(),
            box_routed_pairs=frozenset(),
            internally_routed_nets=frozenset(),
        )

    # 4. Small hierarchical top-level chip (2..12 instances, e.g., SAR_ADC_8B_TOP)
    if (
        not module.devices
        and (
            hierarchical_mode == "hierarchical_top"
            or (hierarchical_mode is None and 2 <= len(module.instances) <= 12)
        )
    ):
        placed_insts, local_left, local_right = _place_hierarchical_top_chip(
            module, power_rails, ground_rails, cfg
        )
        return snap.evolve(
            "P4",
            placement_strategy="hierarchical_top",
            column_map=tuple(sorted(col_map.items())),
            placed_devs=(),
            placed_insts=tuple(sorted(placed_insts.items())),
            local_left_ports=tuple(sorted(local_left.items())),
            local_right_ports=tuple(sorted(local_right.items())),
            box_internal_svg=(),
            box_routed_pairs=frozenset(),
            internally_routed_nets=frozenset(),
        )

    # 4a. Medium pure-hierarchical module (13..24 instances) via connectivity columns
    if (
        not module.devices
        and (
            hierarchical_mode == "connectivity_hierarchical"
            or (hierarchical_mode is None and 13 <= len(module.instances) <= 24)
        )
    ):
        placed_insts, local_left, local_right = place_connectivity_hierarchical(
            module, power_rails, ground_rails, cfg, _classify_instance_ports
        )
        return snap.evolve(
            "P4",
            placement_strategy="connectivity_hierarchical",
            column_map=tuple(sorted(col_map.items())),
            placed_devs=(),
            placed_insts=tuple(sorted(placed_insts.items())),
            local_left_ports=tuple(sorted(local_left.items())),
            local_right_ports=tuple(sorted(local_right.items())),
            box_internal_svg=(),
            box_routed_pairs=frozenset(),
            internally_routed_nets=frozenset(),
        )

    # 4b. Multi-latch CMOS digital cell (e.g., SAR_SEQ_STAGE)
    cc_count = sum(1 for mt in snap.motifs if mt.kind == "cross_coupled_pair")
    if (
        not module.instances
        and len(module.devices) >= 24
        and cc_count >= 2
        and all(d.kind.lower() in {"nmos", "pmos"} for d in module.devices.values())
    ):
        placed_devs, box_svg, box_pairs = _place_cmos_digital_cell(module, snap, power_rails, ground_rails, cfg)
        return snap.evolve(
            "P4",
            column_map=tuple(sorted(col_map.items())),
            placed_devs=tuple(sorted(placed_devs.items())),
            placed_insts=(),
            local_left_ports=(),
            local_right_ports=(),
            box_internal_svg=tuple(box_svg),
            placement_strategy="cmos_digital",
            box_routed_pairs=frozenset(box_pairs),
            internally_routed_nets=frozenset(),
        )

    # 4c. Pure CMOS combinational gate cell (e.g., 26T Full Adder, Approx Sum)
    if cfg.enable_cmos_combinational_placer and is_pure_cmos_combinational(module, snap.motifs):
        placed_devs, box_svg, box_pairs = place_cmos_combinational_cell(
            module, snap, power_rails, ground_rails, cfg, col_map=col_map
        )
        return snap.evolve(
            "P4",
            column_map=tuple(sorted(col_map.items())),
            placed_devs=tuple(sorted(placed_devs.items())),
            placed_insts=(),
            local_left_ports=(),
            local_right_ports=(),
            box_internal_svg=tuple(box_svg),
            placement_strategy="cmos_combinational",
            box_routed_pairs=frozenset(box_pairs),
            internally_routed_nets=frozenset(),
        )

    # 5. General analog & hierarchical placement + Layer C (L-BFGS-B slot refinement + deterministic MILP)
    all_rails = power_rails | ground_rails
    active_solver = HighsMilpPlacementSolver() if solver == "milp" else GridSlotPlacementSolver()
    placement = active_solver.solve(
        module,
        list(snap.motifs),
        list(snap.cktir_boxes),
        power_rails,
        ground_rails,
        col_map=col_map,
        quotient_boxes=snap.quotient_boxes,
        enable_general_flow_backbone=cfg.enable_general_flow_backbone,
    )
    motif_locked: set[str] = {ref for mt in snap.motifs for ref in mt.devices}
    for sp in snap.symmetry_pairs:
        motif_locked.update((sp.left_ref, sp.right_ref))
    for _net, ref_a, ref_b in placement.box_routed_pairs:
        motif_locked.add(ref_a.split(":", 1)[0])
        motif_locked.add(ref_b.split(":", 1)[0])
    locked_refs = frozenset(motif_locked)

    refined = refine_slots_zero_regression(
        module,
        placement.placed_devs,
        placement.placed_insts,
        all_rails,
        config=cfg,
        locked_refs=locked_refs,
    )
    pre_milp_devs = refined.placed_devs
    if cfg.enable_bridge_chord_placement and pre_milp_devs and not module.instances:
        pre_milp_devs, _ = align_passive_bridge_chords(
            module,
            pre_milp_devs,
            power_rails,
            ground_rails,
            grid_unit=cfg.grid_unit,
        )
    milp_res = solve_vertical_jog_milp(
        module,
        pre_milp_devs,
        all_rails,
        solver_mode=solver,
        config=cfg,
        bias_locked_refs=locked_refs,
    )
    final_devs, final_insts, compacted = compact_wide_grid_placement(
        module,
        milp_res.placed_devs,
        placement.placed_insts,
        motifs=snap.motifs,
        symmetry_pairs=snap.symmetry_pairs,
        power_rails=power_rails,
        ground_rails=ground_rails,
        grid_unit=cfg.grid_unit,
        has_box_wires=bool(placement.box_internal_svg),
    )
    oriented_changed = False
    if cfg.optimize_pin_orientation and len(final_devs) >= 6:
        locked = frozenset(
            {r for m in snap.motifs for r in m.devices}
            | {sp.left_ref for sp in snap.symmetry_pairs}
            | {sp.right_ref for sp in snap.symmetry_pairs}
        )
        oriented_devs = optimize_device_orientations(
            module,
            final_devs,
            final_insts,
            locked_refs=locked,
            rails=all_rails,
            grid_unit=cfg.grid_unit,
        )
        swapped_devs = refine_band_x_order(
            module,
            oriented_devs,
            final_insts,
            locked_refs=locked,
            rails=all_rails,
            grid_unit=cfg.grid_unit,
        )
        if any(
            swapped_devs[k].bbox != final_devs[k].bbox or swapped_devs[k].pins != final_devs[k].pins
            for k in final_devs
        ):
            final_devs = swapped_devs
            oriented_changed = True
    if cfg.enable_post_wrap_milp and (compacted or oriented_changed):
        post_milp = solve_vertical_jog_milp(
            module,
            final_devs,
            all_rails,
            solver_mode=solver,
            config=cfg,
            bias_locked_refs=locked_refs,
        )
        final_devs = post_milp.placed_devs
    box_svg = () if compacted else tuple(placement.box_internal_svg)
    box_pairs = frozenset() if compacted else frozenset(placement.box_routed_pairs)
    final_devs = dict(final_devs)
    box_locked = (
        frozenset(
            ref.split(":", 1)[0]
            for _net, a, b in box_pairs
            for ref in (a, b)
        )
        if box_svg
        else frozenset()
    )
    _align_vertical_channel_pins(
        module,
        final_devs,
        final_insts,
        {},
        power_rails,
        ground_rails,
        locked_refs=box_locked,
    )
    _align_horizontal_passives_to_corridors(
        module,
        final_devs,
        final_insts,
        {},
        power_rails,
        ground_rails,
        locked_refs=box_locked,
    )
    return snap.evolve(
        "P4",
        column_map=tuple(sorted(col_map.items())),
        placed_devs=tuple(sorted(final_devs.items())),
        placed_insts=tuple(sorted(final_insts.items())),
        local_left_ports=tuple(sorted(placement.local_left_ports.items())),
        local_right_ports=tuple(sorted(placement.local_right_ports.items())),
        box_internal_svg=box_svg,
        box_routed_pairs=box_pairs,
        internally_routed_nets=frozenset(),
    )
