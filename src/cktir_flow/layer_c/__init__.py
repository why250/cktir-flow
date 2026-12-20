"""Layer C exports: kinematics, 2D MILP, VPSC, Sugiyama, Left-Edge, Hanan Steiner, and orthogonal routing."""
from __future__ import annotations

from .affine_kinematics import (
    AffineDofSpec,
    AffineInvariantReport,
    AffineKinematicSystem,
    build_affine_kinematic_system,
    enforce_affine_invariants,
)
from .bus_corridor import BusCorridorResult, route_multi_instance_bus_corridors, route_port_bundles
from .channel_tracks import (
    count_parallel_double_line_conflicts,
    suggest_clear_parallel_tracks,
)
from .congestion_feedback import (
    CongestionHotspot,
    compute_corridor_tension,
    detect_congested_columns,
    extract_congestion_hotspots,
    widen_congested_columns,
)
from .general_flow import FlowColumnSlot, build_general_flow_columns, place_general_flow_backbone
from .hanan_steiner import SteinerTreeResult, build_hanan_steiner_tree
from .joint_milp_2d import JointMilp2DResult, solve_joint_2d_milp
from .left_edge import (
    ChannelInterval,
    LeftEdgeResult,
    TrackAssignment,
    allocate_left_edge_tracks,
)
from .milp_align import MilpAlignResult, is_highspy_available, solve_vertical_jog_milp
from .motif_order import order_motifs_by_signal_flow
from .router import (
    straighten_u_detours_in_path,
    try_direct_orthogonal_route,
)
from .slot_actions import (
    DiscreteActionStats,
    RefinementResult,
    apply_v1_floating_row_shifts,
    apply_v2_column_series_swaps,
    apply_v3_polarity_flips,
    refine_slots_zero_regression,
)
from .sugiyama_sweep import SugiyamaSweepResult, minimize_column_crossings_barycenter
from .trunk_bus import try_orthogonal_trunk_bus_route
from .vpsc_legalize import SeparationConstraint, legalize_2d_vpsc, solve_vpsc_1d

__all__ = [
    "AffineDofSpec",
    "AffineInvariantReport",
    "AffineKinematicSystem",
    "BusCorridorResult",
    "ChannelInterval",
    "CongestionHotspot",
    "DiscreteActionStats",
    "FlowColumnSlot",
    "JointMilp2DResult",
    "LeftEdgeResult",
    "MilpAlignResult",
    "RefinementResult",
    "SeparationConstraint",
    "SteinerTreeResult",
    "SugiyamaSweepResult",
    "TrackAssignment",
    "allocate_left_edge_tracks",
    "apply_v1_floating_row_shifts",
    "apply_v2_column_series_swaps",
    "apply_v3_polarity_flips",
    "build_affine_kinematic_system",
    "build_general_flow_columns",
    "build_hanan_steiner_tree",
    "compute_corridor_tension",
    "count_parallel_double_line_conflicts",
    "detect_congested_columns",
    "enforce_affine_invariants",
    "extract_congestion_hotspots",
    "is_highspy_available",
    "legalize_2d_vpsc",
    "minimize_column_crossings_barycenter",
    "order_motifs_by_signal_flow",
    "place_general_flow_backbone",
    "refine_slots_zero_regression",
    "route_multi_instance_bus_corridors",
    "route_port_bundles",
    "solve_joint_2d_milp",
    "solve_vertical_jog_milp",
    "solve_vpsc_1d",
    "straighten_u_detours_in_path",
    "suggest_clear_parallel_tracks",
    "try_direct_orthogonal_route",
    "try_orthogonal_trunk_bus_route",
    "widen_congested_columns",
]
