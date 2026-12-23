"""Layer B: 7-stage immutable flow construction pipeline (P1 -> P7)."""
from __future__ import annotations

from collections.abc import Mapping
from contextlib import suppress
from typing import Any

from cktir.model import Module
from cktir.schematic import CompiledSchematic

from ..config import FlowConfig
from ..layer_c.affine_kinematics import enforce_affine_invariants
from ..layer_c.congestion_feedback import (
    CongestionHotspot,
    detect_congested_columns,
    widen_congested_columns,
)
from ..layer_c.joint_milp_2d import solve_joint_2d_milp
from ..layer_c.sugiyama_sweep import minimize_column_crossings_barycenter
from ..layer_c.vpsc_legalize import legalize_2d_vpsc
from ..layer_d import audit_page, audit_semantic_readability
from .candidates import choose_candidate
from .p1_topology import run_p1_topology
from .p2_symmetry import run_p2_symmetry
from .p3_boxing import run_p3_boxing
from .p4_orient import _align_vertical_channel_pins
from .p4_parallel_fold import (
    apply_parallel_fold_postprocess,
    build_folded_module,
    detect_parallel_fold_groups,
)
from .p4_placement import run_p4_placement
from .p4_side_dock import (
    attach_dummy_dock,
    attach_tap_dock,
    build_active_core_module,
    build_core_without_taps,
    detect_dummy_devices,
    detect_tap_devices,
)
from .p6_closure import run_p6_closure
from .p7_annotate import run_p7_annotate
from .semantic_plan import (
    SEMANTIC_PLAN_SCHEMA,
    SemanticDeviceSlot,
    SemanticLayoutPlan,
    SemanticPlanError,
    SemanticRails,
    parse_semantic_plan,
)
from .snapshot import FoldedArrayBank, FoldedArrayGroup, ParallelFoldGroup, PassSnapshot, QuotientBox, SymmetryPair


def canonicalize_module(module: Module) -> Module:
    """Return a shallow canonicalized Module with sorted ports/devices/instances to eliminate JSON key drift."""
    canon = Module(
        name=module.name,
        kind=module.kind,
        desc=module.desc,
        params=dict(sorted(module.params.items())),
        imports=dict(sorted(module.imports.items())),
        ports=dict(sorted(module.ports.items())),
        devices=dict(sorted(module.devices.items())),
        instances=dict(sorted(module.instances.items())),
        constraints=module.constraints,
        hints=module.hints,
        sim=module.sim,
        source_path=module.source_path,
    )
    for attr in ("semantics", "port_buses", "device_arrays", "instance_arrays"):
        val = getattr(module, attr, None)
        if val is not None:
            with suppress(AttributeError):
                setattr(canon, attr, val)
    return canon


def _instance_dc_op(nodes: Mapping[str, float] | None, prefix: str) -> Mapping[str, float] | None:
    """Resolve local aliases once so routing and badge placement see the same values."""
    scope = prefix.strip().lower().rstrip(".")
    if not scope or not nodes:
        return nodes

    fallback: dict[str, tuple[str, float]] = {}
    selected: dict[str, tuple[str, float]] = {}
    for key, value in nodes.items():
        head, sep, tail = key.strip().partition("(")
        wrapped = sep and tail.endswith(")") and head.lower() in {"v", "i", "id", "ib", "ic", "ie"}
        path = tail[:-1] if wrapped else key.strip()
        target = fallback
        if path.lower().startswith(scope + "."):
            path = path[len(scope) + 1 :]
            target = selected
        elif "." in path:
            continue
        local = f"{head}({path})" if wrapped else path
        target[local.lower()] = (local, value)
    fallback.update(selected)
    return dict(fallback.values())


def _is_better_repair(base_page: CompiledSchematic, alt_page: CompiledSchematic) -> bool:
    """Return True when a congestion/VPSC repair strictly improves gate status, defects, or score."""
    base_ok = bool(base_page.metrics.hard_gates_passed)
    alt_ok = bool(alt_page.metrics.hard_gates_passed)
    base_defects = (
        int(base_page.metrics.wire_device_crossings)
        + int(base_page.metrics.label_collisions)
        + int(base_page.metrics.device_overlaps)
    )
    alt_defects = (
        int(alt_page.metrics.wire_device_crossings)
        + int(alt_page.metrics.label_collisions)
        + int(alt_page.metrics.device_overlaps)
    )
    return (
        (alt_ok and not base_ok)
        or (alt_defects < base_defects and (alt_ok or not base_ok))
        or (
            alt_defects == base_defects
            and alt_ok
            and alt_page.metrics.layout_score > base_page.metrics.layout_score + 0.5
        )
    )


def _run_p4_to_p7(
    canon: Module,
    s3: PassSnapshot,
    *,
    dc_op: Mapping[str, float] | None,
    solver: str,
    max_stub_span_x: float | None,
    cfg: FlowConfig,
    hierarchical_mode: str | None = None,
    enable_bus_corridors: bool = True,
    semantic_plan: SemanticLayoutPlan | None = None,
    semantic_pitch_step: int = 0,
) -> tuple[PassSnapshot, CompiledSchematic]:
    s4 = run_p4_placement(
        canon,
        s3,
        solver=solver,
        config=cfg,
        hierarchical_mode=hierarchical_mode,
        semantic_plan=semantic_plan,
        semantic_pitch_step=semantic_pitch_step,
    )
    s4_base = s4
    post_p4_applied = False
    has_explicit_slots = semantic_plan is not None and bool(semantic_plan.placements)
    if (
        not has_explicit_slots
        and cfg.enable_sugiyama_sweep
        and s4.placed_devs
        and not canon.instances
        and not s4.box_internal_svg
        and solver != "fast"
    ):
        sweep_res = minimize_column_crossings_barycenter(
            canon,
            dict(s4.placed_devs),
            s4.power_rails,
            s4.ground_rails,
            symmetry_pairs=s4.symmetry_pairs,
        )
        if sweep_res.swaps_applied > 0:
            s4 = s4.evolve("P4", placed_devs=tuple(sorted(sweep_res.placed_devs.items())))
            post_p4_applied = True

    if (
        not has_explicit_slots
        and cfg.enable_joint_milp_2d
        and s4.placed_devs
        and not canon.instances
        and not s4.box_internal_svg
        and solver != "fast"
    ):
        joint_res = solve_joint_2d_milp(
            canon,
            dict(s4.placed_devs),
            set(s4.power_rails | s4.ground_rails),
            symmetry_pairs=s4.symmetry_pairs,
            column_map=dict(s4.column_map),
            solver_mode=solver,
            config=cfg,
        )
        if joint_res.moved_devices > 0:
            s4 = s4.evolve("P4", placed_devs=tuple(sorted(joint_res.placed_devs.items())))
            post_p4_applied = True

    def _run_p5_p7(snap4: PassSnapshot) -> tuple[PassSnapshot, CompiledSchematic]:
        if snap4.placed_devs and not snap4.box_internal_svg and snap4.placement_strategy != "folded_array":
            aligned_devs = dict(snap4.placed_devs)
            _align_vertical_channel_pins(
                canon,
                aligned_devs,
                dict(snap4.placed_insts),
                {},
                set(snap4.power_rails),
                set(snap4.ground_rails),
                locked_refs=frozenset(s.ref for s in semantic_plan.placements if s.is_override_locked()) if semantic_plan is not None else frozenset(),
            )
            aligned_tuple = tuple(sorted(aligned_devs.items()))
            if aligned_tuple != snap4.placed_devs:
                snap4 = snap4.evolve("P4", placed_devs=aligned_tuple)
        s6_loc = run_p6_closure(
            canon,
            snap4,
            dc_op=dc_op,
            max_stub_span_x=max_stub_span_x,
            config=cfg,
            enable_bus_corridors=enable_bus_corridors,
            forced_stub_nets=(semantic_plan.net_hints.stub_nets if semantic_plan is not None else ()),
            net_hints=(semantic_plan.net_hints if semantic_plan is not None else None),
            preferred_port_sides=(
                semantic_plan.port_sides_map() if semantic_plan is not None and semantic_plan.port_sides else None
            ),
            preferred_port_anchors=(
                semantic_plan.port_anchors_map() if semantic_plan is not None and semantic_plan.port_anchors else None
            ),
        )
        return run_p7_annotate(canon, s6_loc, dc_op=dc_op, config=cfg)

    res_snap, res_page = _run_p5_p7(s4)

    # Zero-regression guard: if post-P4 refinement caused a hard-gate failure, roll back to s4_base
    if post_p4_applied and not bool(res_page.metrics.hard_gates_passed):
        rb_snap, rb_page = _run_p5_p7(s4_base)
        if bool(rb_page.metrics.hard_gates_passed) or rb_page.metrics.layout_score > res_page.metrics.layout_score:
            s4, res_snap, res_page = s4_base, rb_snap, rb_page

    # Bounded P6 routing-congestion & 2D VPSC defect repair for flat auto-flow placements
    if (
        not has_explicit_slots
        and cfg.enable_congestion_feedback
        and not canon.instances
        and s4.placed_devs
    ):
        hotspots = tuple(
            CongestionHotspot(
                x=round(gx * float(cfg.grid_unit), 1),
                y=round(gy * float(cfg.grid_unit), 1),
                grid_x=gx,
                grid_y=gy,
                cost=cost,
                occupancy=occ,
            )
            for gx, gy, cost, occ in res_snap.congestion_hotspots
        )
        congested = detect_congested_columns(
            canon, dict(s4.placed_devs), res_page, congestion_hotspots=hotspots
        )
        if congested:
            widened_devs = widen_congested_columns(canon, dict(s4.placed_devs), congested)
            if cfg.enable_affine_kinematics and s4.symmetry_pairs:
                widened_devs, _, _ = enforce_affine_invariants(
                    canon, widened_devs, s4.symmetry_pairs, set(s4.power_rails | s4.ground_rails), grid_unit=cfg.grid_unit
                )
            if widened_devs != dict(s4.placed_devs):
                s4_wide = s4.evolve("P4", placed_devs=tuple(sorted(widened_devs.items())))
                alt_snap, alt_page = _run_p5_p7(s4_wide)
                if _is_better_repair(res_page, alt_page):
                    s4, res_snap, res_page = s4_wide, alt_snap, alt_page

        # Bounded 1-iteration horizontal-band tension loop when stubs or hard-gate failures remain
        if hotspots and not s4.box_internal_svg and (
            int(res_page.metrics.distant_net_stubs) > 0 or not bool(res_page.metrics.hard_gates_passed)
        ):
            from .p6_tension import (
                detect_congested_row_gap,
                is_strictly_better_tension_result,
                widen_congested_row_gap,
            )

            split_y = detect_congested_row_gap(dict(s4.placed_devs), hotspots)
            if split_y is not None:
                row_widened = widen_congested_row_gap(
                    canon, dict(s4.placed_devs), split_y, delta_y=float(cfg.grid_unit)
                )
                if row_widened != dict(s4.placed_devs):
                    s4_row = s4.evolve("P4", placed_devs=tuple(sorted(row_widened.items())))
                    row_snap, row_page = _run_p5_p7(s4_row)
                    if is_strictly_better_tension_result(res_page, row_page):
                        s4, res_snap, res_page = s4_row, row_snap, row_page

        # If hard gates still fail or label/wire-device collisions remain, escalate through 2D VPSC ladder
        cur_defects = (
            int(res_page.metrics.wire_device_crossings)
            + int(res_page.metrics.label_collisions)
            + int(res_page.metrics.device_overlaps)
        )
        if (
            cfg.enable_vpsc_repair
            and not s4.box_internal_svg
            and (not bool(res_page.metrics.hard_gates_passed) or cur_defects > 0)
        ):
            vpsc_anchor = s4_base
            for gap_x, gap_y in ((60.0, 44.0), (80.0, 60.0)):
                vpsc_raw = legalize_2d_vpsc(
                    canon,
                    dict(vpsc_anchor.placed_devs),
                    min_gap_x=gap_x,
                    min_gap_y=gap_y,
                    grid_unit=cfg.grid_unit,
                )
                candidates_vpsc = []
                if cfg.enable_affine_kinematics and vpsc_anchor.symmetry_pairs:
                    vpsc_aff, _, _ = enforce_affine_invariants(
                        canon,
                        vpsc_raw,
                        vpsc_anchor.symmetry_pairs,
                        set(vpsc_anchor.power_rails | vpsc_anchor.ground_rails),
                        grid_unit=cfg.grid_unit,
                    )
                    candidates_vpsc.append(vpsc_aff)
                candidates_vpsc.append(vpsc_raw)
                for cand_devs in candidates_vpsc:
                    if cand_devs != dict(s4.placed_devs):
                        s4_vpsc = vpsc_anchor.evolve("P4", placed_devs=tuple(sorted(cand_devs.items())))
                        vpsc_snap, vpsc_page = _run_p5_p7(s4_vpsc)
                        if _is_better_repair(res_page, vpsc_page):
                            s4, res_snap, res_page = s4_vpsc, vpsc_snap, vpsc_page
                    if bool(res_page.metrics.hard_gates_passed):
                        break
                if bool(res_page.metrics.hard_gates_passed):
                    break
    return res_snap, res_page


def run_layer_b_pipeline(
    module: Module,
    *,
    dc_op: Mapping[str, float] | None = None,
    solver: str = "default",
    instance_prefix: str = "",
    max_stub_span_x: float | None = None,
    config: FlowConfig | None = None,
    semantic_plan: Mapping[str, Any] | SemanticLayoutPlan | None = None,
    strict_semantic_plan: bool = False,
) -> tuple[PassSnapshot, CompiledSchematic]:
    """Execute the full immutable P1 -> P7 Layer B compilation pipeline."""
    cfg = config or FlowConfig()
    from ..layer_a.bus import fold_module_arrays

    canon = fold_module_arrays(canonicalize_module(module))
    resolved_dc = _instance_dc_op(dc_op, instance_prefix)

    raw_plan = semantic_plan if semantic_plan is not None else canon.hints.get("semantic_plan")
    if raw_plan is not None and cfg.enable_semantic_plan and (canon.devices or canon.instances):
        parsed_plan: SemanticLayoutPlan | None = None
        try:
            parsed_plan = parse_semantic_plan(
                raw_plan,
                canon.devices.keys(),
                valid_instance_refs=canon.instances.keys(),
                module=canon,
            )
        except SemanticPlanError:
            if strict_semantic_plan:
                raise
            parsed_plan = None

        if parsed_plan is not None:
            is_anchor_free = parsed_plan.partial and not parsed_plan.placements
            if is_anchor_free:
                from .semantics_bridge import project_plan_to_core_module

                af_folds = detect_parallel_fold_groups(canon, min_count=cfg.parallel_fold_min_count) if cfg.fold_parallel_fingers else ()
                af_work = build_folded_module(canon, af_folds) if af_folds else canon
                af_dummies = detect_dummy_devices(af_work) if cfg.isolate_dummy_devices else frozenset()
                af_nodum = build_active_core_module(af_work, af_dummies) if af_dummies else af_work
                af_taps, af_tap_ports = detect_tap_devices(af_nodum) if cfg.isolate_tap_devices else (frozenset(), frozenset())
                target_mod = build_core_without_taps(af_nodum, af_taps, af_tap_ports)
                eff_sem_plan = project_plan_to_core_module(parsed_plan, target_mod)
            else:
                af_folds, af_work, af_dummies, af_taps, af_tap_ports = (), canon, frozenset(), frozenset(), frozenset()
                target_mod, eff_sem_plan = canon, parsed_plan

            s1_raw = run_p1_topology(target_mod)
            if not eff_sem_plan.rails.is_empty:
                p_add = frozenset(eff_sem_plan.rails.power)
                g_add = frozenset(eff_sem_plan.rails.ground)
                m_exc = frozenset(eff_sem_plan.rails.mid)
                s1_raw = s1_raw.evolve(
                    "P1",
                    power_rails=(p_add if p_add else s1_raw.power_rails) - g_add - m_exc,
                    ground_rails=(g_add if g_add else s1_raw.ground_rails) - p_add - m_exc,
                )
            if eff_sem_plan.net_hints.feedback_nets:
                all_s1_rails = s1_raw.power_rails | s1_raw.ground_rails
                fb_add = frozenset(n for n in eff_sem_plan.net_hints.feedback_nets if n not in all_s1_rails)
                if fb_add:
                    s1_raw = s1_raw.evolve("P1", feedback_cuts=s1_raw.feedback_cuts | fb_add)
            s2_raw = run_p2_symmetry(target_mod, s1_raw)
            if eff_sem_plan.symmetry_pairs:
                merged_p2 = list(s2_raw.symmetry_pairs)
                seen_p2 = {frozenset((sp.left_ref, sp.right_ref)) for sp in merged_p2}
                for left_ref, right_ref in eff_sem_plan.symmetry_pairs:
                    key = frozenset((left_ref, right_ref))
                    if key not in seen_p2:
                        seen_p2.add(key)
                        merged_p2.append(SymmetryPair(left_ref=left_ref, right_ref=right_ref, kind="semantic"))
                if len(merged_p2) != len(s2_raw.symmetry_pairs):
                    s2_raw = s2_raw.evolve("P2", symmetry_pairs=tuple(merged_p2))
            s3_raw = run_p3_boxing(target_mod, s2_raw)
            last_audit: dict[str, int] = {}
            for retry_step in (0, 2):
                cand = _run_p4_to_p7(
                    target_mod,
                    s3_raw,
                    dc_op=resolved_dc,
                    solver=solver,
                    max_stub_span_x=max_stub_span_x,
                    cfg=cfg,
                    semantic_plan=eff_sem_plan,
                    semantic_pitch_step=retry_step,
                )
                if af_dummies:
                    cand = attach_dummy_dock(build_core_without_taps(af_work, af_taps, af_tap_ports), af_dummies, cand[0], cand[1], config=cfg)
                if af_taps:
                    cand = attach_tap_dock(af_work, af_taps, af_tap_ports, cand[0], cand[1], config=cfg)
                if af_folds:
                    cand = apply_parallel_fold_postprocess(canon, cand[0], cand[1], af_folds, config=cfg)
                last_audit = audit_page(cand[1], canon)
                last_audit["device_overlaps"] = int(cand[1].metrics.device_overlaps)
                last_audit["wire_device_crossings"] = int(cand[1].metrics.wire_device_crossings)
                last_audit["label_collisions"] = int(cand[1].metrics.label_collisions)
                if bool(cand[1].metrics.hard_gates_passed) and all(v == 0 for v in last_audit.values()):
                    if strict_semantic_plan and (cand[0].placed_devs or eff_sem_plan.signal_paths):
                        sem_rep = audit_semantic_readability(
                            canon,
                            dict(cand[0].placed_devs),
                            set(cand[0].power_rails),
                            set(cand[0].ground_rails),
                            placed_insts=dict(cand[0].placed_insts),
                            sym_pairs=eff_sem_plan.symmetry_pairs,
                            signal_paths=eff_sem_plan.signal_paths,
                        )
                        if not sem_rep.passed:
                            raise SemanticPlanError(
                                "semantic_readability_failed",
                                f"Semantic plan failed readability audit: {sem_rep.to_dict()}",
                                details=sem_rep.to_dict(),
                            )
                    return cand
            if strict_semantic_plan:
                raise SemanticPlanError(
                    "hard_gate_failed",
                    f"Semantic plan failed Layer D hard gates after pitch retry: {last_audit}",
                    details={"audit": last_audit},
                )

    fold_groups = (
        detect_parallel_fold_groups(canon, min_count=cfg.parallel_fold_min_count)
        if cfg.fold_parallel_fingers
        else ()
    )
    work_mod = build_folded_module(canon, fold_groups) if fold_groups else canon
    dummy_refs = detect_dummy_devices(work_mod) if cfg.isolate_dummy_devices else frozenset()
    core_sans_dummies = build_active_core_module(work_mod, dummy_refs) if dummy_refs else work_mod
    tap_refs, tap_only_ports = (
        detect_tap_devices(core_sans_dummies) if cfg.isolate_tap_devices else (frozenset(), frozenset())
    )
    core_mod = build_core_without_taps(core_sans_dummies, tap_refs, tap_only_ports)
    s1 = run_p1_topology(core_mod)
    s2 = run_p2_symmetry(core_mod, s1)
    s3 = run_p3_boxing(core_mod, s2)

    primary = _run_p4_to_p7(
        core_mod,
        s3,
        dc_op=resolved_dc,
        solver=solver,
        max_stub_span_x=max_stub_span_x,
        cfg=cfg,
    )
    if dummy_refs:
        dummy_target = build_core_without_taps(work_mod, tap_refs, tap_only_ports)
        primary = attach_dummy_dock(
            dummy_target, dummy_refs, primary[0], primary[1], config=cfg
        )
    if tap_refs:
        primary = attach_tap_dock(
            work_mod, tap_refs, tap_only_ports, primary[0], primary[1], config=cfg
        )
    if fold_groups:
        primary = apply_parallel_fold_postprocess(
            canon, primary[0], primary[1], fold_groups, config=cfg
        )
    primary_snap, primary_page = primary

    # Fast path for simple or already-clean low-stub pages
    if not (len(canon.instances) >= 8 and not canon.devices):
        return primary
    if primary_snap.placement_strategy not in {"hierarchical_top", "connectivity_hierarchical"}:
        return primary

    primary_audit = audit_page(primary_page, canon)
    primary_clean = all(v == 0 for v in primary_audit.values()) and bool(primary_page.metrics.hard_gates_passed)
    if primary_clean and primary_page.metrics.distant_net_stubs <= 10:
        return primary

    alt_mode = (
        "connectivity_hierarchical"
        if primary_snap.placement_strategy == "hierarchical_top"
        else "hierarchical_top"
    )
    candidates: list[tuple[PassSnapshot, CompiledSchematic]] = [primary]
    for mode, corridors in (
        (alt_mode, True),
        (primary_snap.placement_strategy, False),
        (alt_mode, False),
    ):
        candidates.append(
            _run_p4_to_p7(
                canon,
                s3,
                dc_op=resolved_dc,
                solver=solver,
                max_stub_span_x=max_stub_span_x,
                cfg=cfg,
                hierarchical_mode=mode,
                enable_bus_corridors=corridors,
            )
        )
    return choose_candidate(canon, candidates)


__all__ = [
    "FoldedArrayBank",
    "FoldedArrayGroup",
    "ParallelFoldGroup",
    "PassSnapshot",
    "QuotientBox",
    "SEMANTIC_PLAN_SCHEMA",
    "SemanticDeviceSlot",
    "SemanticLayoutPlan",
    "SemanticPlanError",
    "SemanticRails",
    "SymmetryPair",
    "canonicalize_module",
    "choose_candidate",
    "parse_semantic_plan",
    "run_layer_b_pipeline",
    "run_p1_topology",
    "run_p2_symmetry",
    "run_p3_boxing",
    "run_p4_placement",
    "run_p6_closure",
    "run_p7_annotate",
]
