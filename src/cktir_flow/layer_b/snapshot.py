"""Layer B: Immutable PassSnapshot for monotonic P1 -> P7 pipeline evolution."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

from cktir.motifs import Motif

from ..layer_a.boxes import SchematicBox
from ..layer_a.primitives import SymbolRender

if TYPE_CHECKING:
    from ..layer_d.scorer import TieredScoreReport
    from .spqr_decomp import SPQRComponent
    from .wl_symmetry import WLMirrorOrbit


@dataclass(frozen=True)
class SymmetryPair:
    """Reflection-axis symmetry binding between two matched devices."""

    left_ref: str
    right_ref: str
    kind: str  # "diff_pair" | "current_mirror" | "cross_coupled" | "match" | "wl_mirror"


@dataclass(frozen=True)
class QuotientBox:
    """Rigid quotient box encapsulating a series/parallel passive ladder or RC compensation branch."""

    box_id: str
    kind: str  # "rc_series" | "passive_ladder" | "parallel_bank"
    member_refs: tuple[str, ...]
    terminal_nets: tuple[str, ...]


@dataclass(frozen=True)
class FoldedArrayBank:
    """Single bank of a folded multi-row passive array sharing a common bus net."""

    bank_id: str
    common_net: str
    member_refs: tuple[str, ...]
    rows: int
    cols: int
    mirrored: bool = False


@dataclass(frozen=True)
class FoldedArrayGroup:
    """One or two symmetric folded passive banks (e.g., differential CDAC array)."""

    group_id: str
    device_kind: str
    banks: tuple[FoldedArrayBank, ...]


@dataclass(frozen=True)
class ParallelFoldGroup:
    """Collapsed parallel multi-finger device group sharing identical kind and pin-to-net bindings."""

    group_id: str
    leader_ref: str
    member_refs: tuple[str, ...]
    device_kind: str


@dataclass(frozen=True)
class PassSnapshot:
    """Immutable pipeline state snapshot passed monotonically from P1 through P7."""

    stage: str
    module_name: str
    history: tuple[str, ...] = ()

    # P1: Canonical ordering, rails, islands, symmetry-safe SCC feedback cuts
    device_order: tuple[str, ...] = ()
    instance_order: tuple[str, ...] = ()
    power_rails: frozenset[str] = field(default_factory=frozenset)
    ground_rails: frozenset[str] = field(default_factory=frozenset)
    signal_islands: tuple[frozenset[str], ...] = ()
    feedback_cuts: frozenset[str] = field(default_factory=frozenset)

    # P2: Symmetry axes, bipartite 1-WL mirror orbits & explicit flow spine
    motifs: tuple[Motif, ...] = ()
    cktir_boxes: tuple[SchematicBox, ...] = ()
    symmetry_pairs: tuple[SymmetryPair, ...] = ()
    wl_mirror_orbits: tuple[WLMirrorOrbit, ...] = ()
    flow_spine: tuple[str, ...] = ()

    # P3: Quotient boxes, 3-pole SPQR components & folded multi-row passive arrays
    quotient_boxes: tuple[QuotientBox, ...] = ()
    spqr_components: tuple[SPQRComponent, ...] = ()
    folded_arrays: tuple[FoldedArrayGroup, ...] = ()
    parallel_fold_groups: tuple[ParallelFoldGroup, ...] = ()

    # P4: Causal DAG columns & placed symbols
    column_map: tuple[tuple[str, int], ...] = ()
    placed_devs: tuple[tuple[str, SymbolRender], ...] = ()
    placed_insts: tuple[tuple[str, SymbolRender], ...] = ()
    local_left_ports: tuple[tuple[str, tuple[float, float]], ...] = ()
    local_right_ports: tuple[tuple[str, tuple[float, float]], ...] = ()
    box_internal_svg: tuple[str, ...] = ()
    box_routed_pairs: frozenset[tuple[str, str, str]] = field(default_factory=frozenset)
    internally_routed_nets: frozenset[str] = field(default_factory=frozenset)
    placement_strategy: str = ""
    fallback_reason: str = ""

    # P5: Shunt/bypass corridor attachments & local substrate ties
    shunt_attachments: tuple[tuple[str, str], ...] = ()
    substrate_ties: tuple[tuple[str, str], ...] = ()

    # P6: Routed wires, trimmed rails, port badges, and full-extrema viewBox
    wires_svg: tuple[str, ...] = ()
    rail_flags_svg: tuple[str, ...] = ()
    port_badges_svg: tuple[str, ...] = ()
    wire_segments: tuple[tuple[float, float, float, float], ...] = ()
    total_wire_length: float = 0.0
    wire_bends: int = 0
    stubbed_nets: tuple[str, ...] = ()
    declared_stub_nets: tuple[str, ...] = ()
    routing_strategy: str = "default"
    used_labels: tuple[tuple[float, float, float, float], ...] = ()
    aux_obstacles: tuple[tuple[float, float, float, float], ...] = ()
    congestion_hotspots: tuple[tuple[int, int, float, int], ...] = ()
    viewbox: tuple[float, float, float, float] = (0.0, 0.0, 720.0, 340.0)

    # P7: Three-tier annotations & final SVG
    annotations_svg: tuple[str, ...] = ()
    svg: str = ""
    score_report: TieredScoreReport | None = None

    def evolve(self, next_stage: str, **updates: Any) -> PassSnapshot:
        """Return a new immutable PassSnapshot advancing stage and appending to history."""
        return replace(self, stage=next_stage, history=(*self.history, next_stage), **updates)
