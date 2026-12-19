"""Global constants and deterministic compiler configuration for cktir-flow."""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

# Layer A discrete integer lattice unit: Lambda = GRID_UNIT * Z^2
GRID_UNIT: int = 20

# Layer C deterministic MILP search cap (branch-and-bound nodes, never wall-clock time)
MILP_NODE_LIMIT: int = 800

SUPPORTED_THEMES: frozenset[str] = frozenset({"classic", "paper", "dark", "xschem"})
SUPPORTED_LABEL_STYLES: frozenset[str] = frozenset({"compact", "verbose"})


class CrossingStyle(StrEnum):
    """Visual style for orthogonal non-connecting net crossings."""

    PLAIN = "plain"  # Clean dotless orthogonal pass-through (native _audit.py compatibility)
    BRIDGE = "bridge"  # Micro-polyline bridge hop using M/L segments


@dataclass(frozen=True)
class FlowConfig:
    """Immutable configuration controlling all four layers of cktir-flow."""

    grid_unit: int = GRID_UNIT
    milp_node_limit: int = MILP_NODE_LIMIT
    crossing_style: CrossingStyle = CrossingStyle.PLAIN
    max_reroute_passes: int = 3
    slot_search_max_k: int = 8
    viewbox_margin: int = 40
    aspect_ratio_ideal_max: float = 3.5
    aspect_ratio_hard_max: float = 6.0
    theme: str = "classic"
    minimal_frame: bool = False
    fold_parallel_fingers: bool = True
    parallel_fold_min_count: int = 2
    isolate_dummy_devices: bool = True
    isolate_tap_devices: bool = True
    crossing_penalty_weight: float = 12.0
    local_rail_span_threshold: float = 420.0
    max_power_rail_drop: float = 0.0
    signal_stub_span_threshold: float = 520.0
    label_style: str = "compact"
    optimize_pin_orientation: bool = True
    candidate_search_k: int = 1

    enable_general_flow_backbone: bool = True
    enable_post_wrap_milp: bool = True
    enable_cmos_combinational_placer: bool = True
    milp_max_step_k: int = 4
    milp_unlock_isolated_mosfets: bool = True
    enable_semantic_plan: bool = True
    semantic_plan_col_pitch: int = 140
    semantic_plan_row_pitch: int = 140
    semantic_plan_max_pitch_steps: int = 4
    enable_semantic_plan_milp: bool = True
    enable_bridge_chord_placement: bool = True
    enable_congestion_feedback: bool = True

    # Algorithm deepening controls (1-WL, 3-pole SPQR, affine kinematics, 2D MILP, P&R)
    enable_wl_symmetry: bool = True
    enable_spqr_decomp: bool = True
    enable_affine_kinematics: bool = True
    enable_joint_milp_2d: bool = True
    enable_left_edge_packing: bool = True
    enable_pathfinder_routing: bool = False
    enable_hanan_steiner: bool = True
    enable_sugiyama_sweep: bool = True
    enable_vpsc_repair: bool = True
    enable_trunk_bus_routing: bool = True
    flat_stub_span_threshold: float = 960.0
    tension_loop_max_rounds: int = 2

    # MILP hierarchical objective weights: W_jog >> W_tee >> W_rail >> W_center >> W_stay
    w_jog: float = 1000.0
    w_tee: float = 100.0
    w_rail: float = 20.0
    w_center: float = 5.0
    w_stay: float = 1.0

    def __post_init__(self) -> None:
        key = (self.theme or "classic").strip().lower()
        if key not in SUPPORTED_THEMES:
            supported = ", ".join(sorted(SUPPORTED_THEMES))
            raise ValueError(f"Unknown schematic theme {self.theme!r}. Supported themes: {supported}")
        if key != self.theme:
            object.__setattr__(self, "theme", key)

        lstyle = (self.label_style or "compact").strip().lower()
        if lstyle not in SUPPORTED_LABEL_STYLES:
            supported_l = ", ".join(sorted(SUPPORTED_LABEL_STYLES))
            raise ValueError(f"Unknown label_style {self.label_style!r}. Supported: {supported_l}")
        if lstyle != self.label_style:
            object.__setattr__(self, "label_style", lstyle)

        if self.signal_stub_span_threshold < 0.0:
            raise ValueError(f"signal_stub_span_threshold must be >= 0.0, got {self.signal_stub_span_threshold}")
        if not (1 <= self.candidate_search_k <= 4):
            raise ValueError(f"candidate_search_k must be in 1..4, got {self.candidate_search_k}")
        if self.semantic_plan_col_pitch < 80:
            raise ValueError(f"semantic_plan_col_pitch must be >= 80, got {self.semantic_plan_col_pitch}")
        if self.semantic_plan_row_pitch < 80:
            raise ValueError(f"semantic_plan_row_pitch must be >= 80, got {self.semantic_plan_row_pitch}")
        if self.semantic_plan_max_pitch_steps < 0:
            raise ValueError(
                f"semantic_plan_max_pitch_steps must be >= 0, got {self.semantic_plan_max_pitch_steps}"
            )
        if self.tension_loop_max_rounds < 0:
            raise ValueError(f"tension_loop_max_rounds must be >= 0, got {self.tension_loop_max_rounds}")
