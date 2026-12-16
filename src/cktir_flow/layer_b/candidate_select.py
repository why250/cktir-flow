"""Layer B: Deterministic multi-candidate layout selection driven by golden-calibrated scoring."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

from cktir.schematic.api import CompiledSchematic

from ..config import FlowConfig
from ..layer_d.golden_calibration import score_feature_vector
from ..layer_d.golden_metrics import extract_layout_features
from .snapshot import PassSnapshot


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
