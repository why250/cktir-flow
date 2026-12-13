"""Layer B: Geometry-audited multi-candidate selection."""
from __future__ import annotations

from collections.abc import Sequence

from cktir.model import Module
from cktir.schematic import CompiledSchematic

from ..layer_d import audit_page
from .snapshot import PassSnapshot


def _candidate_rank_key(
    module: Module,
    snap: PassSnapshot,
    page: CompiledSchematic,
) -> tuple[int, int, int, int, int, str, str]:
    """Deterministic rank key: clean final-SVG audit strictly dominates failing candidates."""
    audit = audit_page(page, module)
    total_violations = sum(audit.values())
    conn_violations = audit["opens"] + audit["shorts"] + audit["floating_ports"]
    clean = total_violations == 0 and bool(page.metrics.hard_gates_passed)
    return (
        0 if clean else 1,
        total_violations,
        conn_violations,
        page.metrics.distant_net_stubs,
        page.metrics.wire_bends,
        snap.placement_strategy,
        snap.routing_strategy,
    )


def choose_candidate(
    module: Module,
    pages: Sequence[tuple[PassSnapshot, CompiledSchematic]],
) -> tuple[PassSnapshot, CompiledSchematic]:
    """Select the best candidate page using final SVG audit checks before stub/bend ranking.

    Clean candidates (all seven ``audit_page`` counts == 0 and ``hard_gates_passed`` True)
    strictly outrank any failing candidate regardless of stub count. Among clean candidates,
    fewer stubs, fewer bends, and stable strategy IDs break ties deterministically.
    """
    if not pages:
        raise ValueError("choose_candidate requires at least one candidate page")
    if len(pages) == 1:
        return pages[0]
    ranked = sorted(
        pages,
        key=lambda item: _candidate_rank_key(module, item[0], item[1]),
    )
    return ranked[0]


__all__ = ["choose_candidate"]
