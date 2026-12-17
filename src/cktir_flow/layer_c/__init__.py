"""Layer C exports: general flow backbone, motif ordering, V1/V2/V3 slot refinement, MILP, A*, and bus corridors."""
from __future__ import annotations

from .bus_corridor import BusCorridorResult, route_multi_instance_bus_corridors, route_port_bundles
from .congestion_feedback import CongestionHotspot, extract_congestion_hotspots
from .general_flow import FlowColumnSlot, build_general_flow_columns, place_general_flow_backbone
from .lbfgs_refine import (
    RefinementResult,
    compute_lbfgs_continuous_prior,
    refine_slots_zero_regression,
)
from .milp_align import MilpAlignResult, is_highspy_available, solve_vertical_jog_milp
from .motif_order import order_motifs_by_signal_flow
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

__all__ = [
    "BusCorridorResult",
    "CongestionHotspot",
    "DiscreteActionStats",
    "FlowColumnSlot",
    "MilpAlignResult",
    "RefinementResult",
    "RoutedNetPath",
    "apply_v1_floating_row_shifts",
    "apply_v2_column_series_swaps",
    "apply_v3_polarity_flips",
    "build_general_flow_columns",
    "compute_lbfgs_continuous_prior",
    "extract_congestion_hotspots",
    "is_highspy_available",
    "negotiate_ripup_reroute",
    "order_motifs_by_signal_flow",
    "place_general_flow_backbone",
    "refine_slots_zero_regression",
    "route_multi_instance_bus_corridors",
    "route_port_bundles",
    "route_point_to_point_state_astar",
    "solve_vertical_jog_milp",
    "straighten_u_detours_in_path",
    "try_direct_orthogonal_route",
]
