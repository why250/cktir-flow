"""Layer B — Parallel Multi-Finger Schematic Folding (×M) for PDK/PEX netlists."""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import replace
from html import escape

from cktir.model import Module
from cktir.schematic import CompiledSchematic

from ..config import FlowConfig
from ..layer_d import apply_score_to_metrics, evaluate_compiled_schematic
from .snapshot import ParallelFoldGroup, PassSnapshot

FOLDABLE_KINDS: frozenset[str] = frozenset({"nmos", "pmos", "npn", "pnp", "res", "cap", "diode"})


def detect_parallel_fold_groups(
    module: Module,
    *,
    min_count: int = 2,
) -> tuple[ParallelFoldGroup, ...]:
    """Detect deterministic groups of parallel devices sharing identical kind and pin-to-net bindings."""
    threshold = max(2, int(min_count))
    buckets: dict[tuple[str, tuple[tuple[str, str], ...]], list[str]] = defaultdict(list)
    for ref in sorted(module.devices):
        dev = module.devices[ref]
        klow = dev.kind.lower()
        if klow not in FOLDABLE_KINDS:
            continue
        sig = (klow, tuple(sorted(dev.pins.items())))
        buckets[sig].append(ref)

    groups: list[ParallelFoldGroup] = []
    for (klow, _pin_sig), refs in buckets.items():
        if len(refs) < threshold:
            continue
        ordered = tuple(sorted(refs))
        leader = ordered[0]
        groups.append(
            ParallelFoldGroup(
                group_id=f"pfold:{leader}",
                leader_ref=leader,
                member_refs=ordered,
                device_kind=klow,
            )
        )
    groups.sort(key=lambda g: g.leader_ref)
    return tuple(groups)


def build_folded_module(
    module: Module,
    groups: tuple[ParallelFoldGroup, ...],
) -> Module:
    """Return a reduced CktIR Module keeping only each parallel fold group's deterministic leader."""
    if not groups:
        return module
    dropped: set[str] = set()
    for grp in groups:
        dropped.update(grp.member_refs[1:])
    kept_devices = {ref: dev for ref, dev in sorted(module.devices.items()) if ref not in dropped}
    return Module(
        name=module.name,
        kind=module.kind,
        desc=module.desc,
        params=dict(module.params),
        imports=dict(module.imports),
        ports=dict(module.ports),
        devices=kept_devices,
        instances=dict(module.instances),
        constraints=module.constraints,
        hints=module.hints,
        sim=module.sim,
        source_path=module.source_path,
    )


def annotate_folded_svg(svg: str, groups: tuple[ParallelFoldGroup, ...]) -> str:
    """Inject ``data-folded-refs`` and ``(×M)`` multiplicity badges onto folded leader symbols."""
    out = svg
    for grp in groups:
        m_count = len(grp.member_refs)
        if m_count < 2:
            continue
        esc_leader = escape(grp.leader_ref)
        refs_csv = escape(",".join(grp.member_refs))
        g_pat = re.compile(rf'(<g\b[^>]*\bdata-ref="{re.escape(esc_leader)}")([^>]*>)')
        out, _ = g_pat.subn(rf'\1 data-folded-refs="{refs_csv}"\2', out, count=1)

        label_pat = re.compile(
            rf'(<text\b[^>]*\bclass="device-ref"[^>]*>){re.escape(esc_leader)}(</text>)'
        )
        out, _ = label_pat.subn(rf"\1{esc_leader} (×{m_count})\2", out, count=1)
    return out


def apply_parallel_fold_postprocess(
    original_module: Module,
    snapshot: PassSnapshot,
    compiled: CompiledSchematic,
    groups: tuple[ParallelFoldGroup, ...],
    *,
    config: FlowConfig | None = None,
) -> tuple[PassSnapshot, CompiledSchematic]:
    """Expand ``pin_coords`` for folded members, annotate SVG badges, and re-audit against original module."""
    if not groups:
        return snapshot, compiled

    cfg = config or FlowConfig()
    annotated_svg = annotate_folded_svg(compiled.svg, groups)

    expanded_pins: dict[tuple[str, str], tuple[float, float]] = dict(compiled.pin_coords)
    placed_dev_map = dict(snapshot.placed_devs)
    for grp in groups:
        leader_sym = placed_dev_map.get(grp.leader_ref)
        if leader_sym is None:
            continue
        for member_ref in grp.member_refs[1:]:
            for pname, coord in leader_sym.pins.items():
                expanded_pins[(member_ref, pname)] = coord

    prelim = replace(compiled, svg=annotated_svg, pin_coords=expanded_pins)
    report = evaluate_compiled_schematic(
        prelim,
        original_module,
        device_bboxes=[s.bbox for _, s in snapshot.placed_devs],
        config=cfg,
        snapshot=snapshot,
    )
    final_metrics = apply_score_to_metrics(prelim.metrics, report)
    final_svg = re.sub(
        r"(score:\s*)-?\d+\.\d+",
        rf"\g<1>{final_metrics.layout_score:.1f}",
        annotated_svg,
        count=1,
    )
    final_compiled = replace(prelim, svg=final_svg, metrics=final_metrics)
    final_snap = replace(
        snapshot,
        parallel_fold_groups=groups,
        svg=final_svg,
        score_report=report,
    )
    return final_snap, final_compiled
