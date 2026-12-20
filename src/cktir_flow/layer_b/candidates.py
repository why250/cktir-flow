"""Layer B: Geometry-audited multi-candidate selection."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

from cktir.model import Module
from cktir.schematic import CompiledSchematic

from ..config import FlowConfig
from ..layer_d import audit_page
from ..layer_d.golden_calibration import score_feature_vector
from ..layer_d.golden_metrics import extract_layout_features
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


@dataclass(frozen=True)
class CandidateResult:
    """Single compiled layout candidate with its combined internal + golden-calibrated score."""

    label: str
    config: FlowConfig
    snapshot: PassSnapshot
    compiled: CompiledSchematic
    combined_score: float


def compute_combined_score(compiled: CompiledSchematic) -> float:
    """Blend internal Layer D layout score and golden-calibrated geometric feature score (50/50)."""
    internal = float(compiled.metrics.layout_score)
    golden = float(score_feature_vector(extract_layout_features(compiled.svg)))
    return round(0.5 * internal + 0.5 * golden, 4)


def build_candidate_configs(base: FlowConfig, k: int) -> list[tuple[str, FlowConfig]]:
    """Build deterministic roster of ``k`` (1..4) candidate ``FlowConfig`` variants."""
    n = max(1, min(4, int(k)))
    single_base = replace(base, candidate_search_k=1)
    roster: list[tuple[str, FlowConfig]] = [
        ("base", single_base),
        ("alt_orientation", replace(single_base, optimize_pin_orientation=not single_base.optimize_pin_orientation)),
        (
            "low_crossing",
            replace(
                single_base,
                crossing_penalty_weight=single_base.crossing_penalty_weight * 1.5,
                local_rail_span_threshold=single_base.local_rail_span_threshold * 1.25,
            ),
        ),
        (
            "compact_stubs",
            replace(
                single_base,
                signal_stub_span_threshold=max(360.0, single_base.signal_stub_span_threshold * 1.25),
            ),
        ),
    ]
    return roster[:n]


def select_best_candidate(candidates: Sequence[CandidateResult]) -> CandidateResult:
    """Select the highest-scoring hard-gate-passing candidate with deterministic index tie-breaking."""
    if not candidates:
        raise ValueError("select_best_candidate requires at least one candidate")
    passing = [(idx, cand) for idx, cand in enumerate(candidates) if cand.compiled.metrics.hard_gates_passed]
    pool = passing if passing else list(enumerate(candidates))
    best_idx, best_cand = max(pool, key=lambda item: (item[1].combined_score, -item[0]))
    del best_idx
    return best_cand


__all__ = [
    "CandidateResult",
    "build_candidate_configs",
    "choose_candidate",
    "compute_combined_score",
    "select_best_candidate",
]
