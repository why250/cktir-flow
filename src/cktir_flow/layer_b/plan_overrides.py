"""Layer B — Strict parsers for Level 2 progressive override fields in semantic layout plans."""
from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import Any

_ALLOWED_WAYPOINT_KEYS: frozenset[str] = frozenset({"net", "points"})
_MAX_GRID_COORD: int = 500


def _require_grid_int(value: Any, field_name: str, context: str, err_cls: type[Exception]) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise err_cls(
            "invalid_grid_override",
            f"{context} field {field_name!r} must be an integer, got {value!r}.",
            details={"context": context, "field": field_name, "value": value},
        )
    if abs(value) > _MAX_GRID_COORD:
        raise err_cls(
            "invalid_grid_override",
            f"{context} field {field_name!r} exceeds bound +/-{_MAX_GRID_COORD}: {value}.",
            details={"context": context, "field": field_name, "value": value},
        )
    return int(value)


def parse_placement_overrides(
    entry: Mapping[str, Any],
    ref: str,
    err_cls: type[Exception],
) -> tuple[int, int, tuple[int, int] | None]:
    """Parse optional ``grid_dx``, ``grid_dy``, and ``grid_xy`` fields on a placement slot."""
    raw_dx = entry.get("grid_dx", 0)
    raw_dy = entry.get("grid_dy", 0)
    grid_dx = _require_grid_int(raw_dx, "grid_dx", f"Placement {ref!r}", err_cls) if raw_dx is not None else 0
    grid_dy = _require_grid_int(raw_dy, "grid_dy", f"Placement {ref!r}", err_cls) if raw_dy is not None else 0

    raw_xy = entry.get("grid_xy")
    grid_xy: tuple[int, int] | None = None
    if raw_xy is not None:
        if not isinstance(raw_xy, (list, tuple)) or len(raw_xy) != 2:
            raise err_cls(
                "invalid_grid_override",
                f"Placement {ref!r} field 'grid_xy' must be a 2-element [gx, gy] integer list, got {raw_xy!r}.",
                details={"ref": ref, "value": raw_xy},
            )
        gx = _require_grid_int(raw_xy[0], "grid_xy[0]", f"Placement {ref!r}", err_cls)
        gy = _require_grid_int(raw_xy[1], "grid_xy[1]", f"Placement {ref!r}", err_cls)
        if grid_dx != 0 or grid_dy != 0:
            raise err_cls(
                "conflicting_override",
                f"Placement {ref!r} cannot specify both 'grid_xy' and non-zero 'grid_dx'/'grid_dy'.",
                details={"ref": ref, "grid_xy": [gx, gy], "grid_dx": grid_dx, "grid_dy": grid_dy},
            )
        grid_xy = (gx, gy)
    return grid_dx, grid_dy, grid_xy


def parse_net_waypoints(
    raw_waypoints: Any,
    err_cls: type[Exception],
) -> tuple[tuple[str, tuple[tuple[int, int], ...]], ...]:
    """Parse optional ``net_hints.waypoints`` soft routing guidance entries."""
    if raw_waypoints is None:
        return ()
    if not isinstance(raw_waypoints, (list, tuple)):
        raise err_cls(
            "invalid_net_hints",
            "'net_hints.waypoints' must be a list of {net, points} objects.",
        )
    out: list[tuple[str, tuple[tuple[int, int], ...]]] = []
    seen_nets: set[str] = set()
    for idx, entry in enumerate(raw_waypoints):
        if not isinstance(entry, Mapping):
            raise err_cls("invalid_net_hints", f"Waypoint entry #{idx} must be a JSON object.")
        extra = sorted(set(entry.keys()) - _ALLOWED_WAYPOINT_KEYS)
        if extra:
            raise err_cls(
                "unknown_field",
                f"Unknown waypoint field(s): {', '.join(extra)}.",
                details={"unknown_fields": extra},
            )
        net = str(entry.get("net") or "").strip()
        if not net:
            raise err_cls("invalid_net_hints", f"Waypoint entry #{idx} requires a non-empty 'net'.")
        raw_pts = entry.get("points")
        if not isinstance(raw_pts, (list, tuple)) or not raw_pts:
            raise err_cls(
                "invalid_net_hints",
                f"Waypoint entry for net {net!r} requires a non-empty 'points' list.",
            )
        pts: list[tuple[int, int]] = []
        for p_idx, pt in enumerate(raw_pts):
            if not isinstance(pt, (list, tuple)) or len(pt) != 2:
                raise err_cls(
                    "invalid_net_hints",
                    f"Waypoint point #{p_idx} for net {net!r} must be [gx, gy], got {pt!r}.",
                )
            gx = _require_grid_int(pt[0], f"points[{p_idx}][0]", f"Waypoint net {net!r}", err_cls)
            gy = _require_grid_int(pt[1], f"points[{p_idx}][1]", f"Waypoint net {net!r}", err_cls)
            pts.append((gx, gy))
        if net in seen_nets:
            out = [item for item in out if item[0] != net]
        seen_nets.add(net)
        out.append((net, tuple(pts)))
    return tuple(out)


def parse_port_anchors(
    raw_anchors: Any,
    mod_ports: Collection[str] | None,
    err_cls: type[Exception],
) -> tuple[tuple[str, tuple[int, int]], ...]:
    """Parse optional top-level ``port_anchors`` mapping of port name -> ``[gx, gy]``."""
    if raw_anchors is None:
        return ()
    if not isinstance(raw_anchors, Mapping):
        raise err_cls("invalid_port_anchors", "Field 'port_anchors' must be a JSON object.")
    valid_ports = set(mod_ports) if mod_ports is not None else None
    out: list[tuple[str, tuple[int, int]]] = []
    for raw_name, raw_xy in sorted(raw_anchors.items()):
        if not isinstance(raw_name, str) or not raw_name.strip():
            raise err_cls("invalid_port_anchors", f"Invalid port name in port_anchors: {raw_name!r}.")
        pname = raw_name.strip()
        if valid_ports is not None and pname not in valid_ports:
            raise err_cls(
                "unknown_port",
                f"Unknown port {pname!r} in port_anchors.",
                details={"unknown_ports": [pname]},
            )
        if not isinstance(raw_xy, (list, tuple)) or len(raw_xy) != 2:
            raise err_cls(
                "invalid_port_anchors",
                f"port_anchors[{pname!r}] must be a 2-element [gx, gy] integer list, got {raw_xy!r}.",
            )
        gx = _require_grid_int(raw_xy[0], f"{pname}[0]", "port_anchors", err_cls)
        gy = _require_grid_int(raw_xy[1], f"{pname}[1]", "port_anchors", err_cls)
        out.append((pname, (gx, gy)))
    return tuple(out)


__all__ = [
    "parse_net_waypoints",
    "parse_placement_overrides",
    "parse_port_anchors",
]
