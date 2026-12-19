"""Layer C exports: kinematics, 2D MILP, VPSC, Sugiyama, Left-Edge, PathFinder, Hanan Steiner, and A*."""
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
    BundleChannelInterval,
    ChannelTrackAssignment,
    assign_channel_tracks,
    build_channel_preferred_cells,
)
from .congestion_feedback import (
    CongestionHotspot,
    TensionLoopResult,
    compute_corridor_tension,
    detect_congested_columns,
    extract_congestion_hotspots,
    run_congestion_tension_loop,
    widen_congested_columns,
)
from .general_flow import FlowColumnSlot, build_general_flow_columns, place_general_flow_backbone
from .hanan_steiner import SteinerTreeResult, build_hanan_steiner_tree
from .joint_milp_2d import JointMilp2DResult, solve_joint_2d_milp
from .lbfgs_refine import (
    RefinementResult,
    compute_lbfgs_continuous_prior,
    refine_slots_zero_regression,
)
from .left_edge import (
    ChannelInterval,
    LeftEdgeResult,
    TrackAssignment,
    allocate_left_edge_tracks,
    intervals_from_net_pins,
)
from .milp_align import MilpAlignResult, is_highspy_available, solve_vertical_jog_milp
from .motif_order import order_motifs_by_signal_flow
from .pathfinder import (
    PathFinderConfig,
    PathFinderNetRoute,
    PathFinderResult,
    route_nets_pathfinder,
)
from .router import (
    RoutedNetPath,
    negotiate_ripup_reroute,
    route_point_to_point_state_astar,
    straighten_u_detours_in_path,
    try_direct_orthogonal_route,
)
from .slot_actions import (
    DiscreteActionStats,
    apply_v1_floating_row_shifts,
    apply_v2_column_series_swaps,
    apply_v3_polarity_flips,
)
from .sugiyama_sweep import SugiyamaSweepResult, minimize_column_crossings_barycenter
from .trunk_bus import try_orthogonal_trunk_bus_route
from .vpsc_legalize import SeparationConstraint, legalize_2d_vpsc, solve_vpsc_1d

__all__ = [
    "AffineDofSpec",
    "AffineInvariantReport",
    "AffineKinematicSystem",
    "BusCorridorResult",
    "BundleChannelInterval",
    "ChannelTrackAssignment",
    "assign_channel_tracks",
    "build_channel_preferred_cells",
    "ChannelInterval",
    "CongestionHotspot",
    "DiscreteActionStats",
    "FlowColumnSlot",
    "JointMilp2DResult",
    "LeftEdgeResult",
    "MilpAlignResult",
    "PathFinderConfig",
    "PathFinderNetRoute",
    "PathFinderResult",
    "RefinementResult",
    "RoutedNetPath",
    "SeparationConstraint",
    "SteinerTreeResult",
    "SugiyamaSweepResult",
    "TensionLoopResult",
    "TrackAssignment",
    "allocate_left_edge_tracks",
    "apply_v1_floating_row_shifts",
    "apply_v2_column_series_swaps",
    "apply_v3_polarity_flips",
    "build_affine_kinematic_system",
    "build_general_flow_columns",
    "build_hanan_steiner_tree",
    "compute_corridor_tension",
    "compute_lbfgs_continuous_prior",
    "detect_congested_columns",
    "enforce_affine_invariants",
    "extract_congestion_hotspots",
    "intervals_from_net_pins",
    "is_highspy_available",
    "legalize_2d_vpsc",
    "minimize_column_crossings_barycenter",
    "negotiate_ripup_reroute",
    "order_motifs_by_signal_flow",
    "place_general_flow_backbone",
    "refine_slots_zero_regression",
    "route_multi_instance_bus_corridors",
    "route_nets_pathfinder",
    "route_point_to_point_state_astar",
    "route_port_bundles",
    "run_congestion_tension_loop",
    "solve_joint_2d_milp",
    "solve_vertical_jog_milp",
    "solve_vpsc_1d",
    "straighten_u_detours_in_path",
    "try_direct_orthogonal_route",
    "try_orthogonal_trunk_bus_route",
    "widen_congested_columns",
]
