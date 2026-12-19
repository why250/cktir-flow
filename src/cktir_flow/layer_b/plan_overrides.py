"""Layer B — Strict parsers and post-placement enforcers for Level 2 progressive override fields."""
from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from typing import Any

from ..config import GRID_UNIT
from ..layer_a.primitives import SymbolRender, count_overlaps, render_device_symbol

_ALLOWED_WAYPOINT_KEYS: frozenset[str] = frozenset({"net", "points"})
_ALLOWED_CORRIDOR_KEYS: frozenset[str] = frozenset({"net", "side"})
_ALLOWED_CORRIDOR_SIDES: frozenset[str] = frozenset({"top", "bottom", "left", "right"})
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
) -> tuple[int, int, tuple[int, int] | None, bool]:
    """Parse optional ``grid_dx``, ``grid_dy``, ``grid_xy``, and ``lock`` fields on a placement slot."""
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

    raw_lock = entry.get("lock", False)
    if not isinstance(raw_lock, bool):
        raise err_cls(
            "invalid_flag",
            f"Placement {ref!r} field 'lock' must be boolean, got {raw_lock!r}.",
            details={"ref": ref, "field": "lock", "value": raw_lock},
        )
    return grid_dx, grid_dy, grid_xy, raw_lock


def parse_corridors(
    raw_corridors: Any,
    err_cls: type[Exception],
) -> tuple[tuple[str, str], ...]:
    """Parse optional ``net_hints.corridors`` perimeter routing preference entries."""
    if raw_corridors is None:
        return ()
    if not isinstance(raw_corridors, (list, tuple)):
        raise err_cls("invalid_net_hints", "'net_hints.corridors' must be a list of {net, side} objects.")
    out: list[tuple[str, str]] = []
    for entry in raw_corridors:
        if not isinstance(entry, Mapping):
            raise err_cls("invalid_net_hints", f"Invalid corridor entry: {entry!r}.")
        cextra = sorted(set(entry.keys()) - _ALLOWED_CORRIDOR_KEYS)
        if cextra:
            raise err_cls(
                "unknown_field",
                f"Unknown corridor field(s): {', '.join(cextra)}.",
                details={"unknown_fields": cextra},
            )
        cnet = str(entry.get("net") or "").strip()
        cside = str(entry.get("side") or "").strip().lower()
        if not cnet or not cside:
            raise err_cls("invalid_net_hints", f"Corridor entry requires non-empty 'net' and 'side': {entry!r}.")
        if cside not in _ALLOWED_CORRIDOR_SIDES:
            raise err_cls(
                "invalid_net_hints",
                f"Corridor side for net {cnet!r} must be one of {sorted(_ALLOWED_CORRIDOR_SIDES)}, got {cside!r}.",
                details={"net": cnet, "side": cside},
            )
        out.append((cnet, cside))
    return tuple(out)


def parse_must_route_nets(
    raw_must_route: Any,
    stub_nets: Collection[str],
    err_cls: type[Exception],
) -> tuple[str, ...]:
    """Parse optional ``net_hints.must_route_nets`` (nets exempt from automatic long-span stubbing)."""
    if raw_must_route is None:
        return ()
    if not isinstance(raw_must_route, (list, tuple)):
        raise err_cls("invalid_net_hints", "'net_hints.must_route_nets' must be a list of net names.")
    stub_set = set(stub_nets)
    out: list[str] = []
    for net in raw_must_route:
        if not isinstance(net, str) or not net.strip():
            raise err_cls("invalid_net_hints", f"Invalid must_route_nets entry: {net!r}.")
        n_clean = net.strip()
        if n_clean in stub_set:
            raise err_cls(
                "conflicting_net_hint",
                f"Net {n_clean!r} cannot appear in both 'stub_nets' and 'must_route_nets'.",
                details={"net": n_clean},
            )
        if n_clean not in out:
            out.append(n_clean)
    return tuple(out)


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


def _device_channel_x(dev: Any, sym: SymbolRender) -> float:
    """Return the vertical conduction axis X of a placed device symbol."""
    if dev.kind in ("nmos", "pmos") and "D" in sym.pins:
        return float(sym.pins["D"][0])
    if dev.kind in ("npn", "pnp") and "C" in sym.pins:
        return float(sym.pins["C"][0])
    return 0.5 * (sym.bbox[0] + sym.bbox[2])


def enforce_plan_align_x(
    placed_devs: dict[str, SymbolRender],
    placed_insts: Mapping[str, SymbolRender],
    align_groups: Sequence[tuple[str, ...]],
    module: Any,
    *,
    slot_map: Mapping[str, Any] = (),
    grid_unit: int = GRID_UNIT,
) -> int:
    """Coaxially align each declared ``align_x`` device group while preserving zero overlaps.

    Shifts non-locked devices in each group horizontally so their conduction channel X matches
    the group anchor (preferring locked/override-pinned members, then the median channel X),
    snapped to ``grid_unit``. Any group alignment that would introduce an overlap is reverted.
    """
    if not align_groups or not placed_devs:
        return 0
    step = max(1, int(grid_unit))
    slot_lookup = dict(slot_map) if slot_map else {}
    moved_total = 0

    for group in align_groups:
        dev_refs = [r for r in group if r in placed_devs and r in module.devices]
        if len(dev_refs) < 2:
            continue
        locked_refs = [
            r for r in dev_refs
            if (slot := slot_lookup.get(r)) is not None and slot.is_override_locked()
        ]
        if locked_refs:
            target_x = _device_channel_x(module.devices[locked_refs[0]], placed_devs[locked_refs[0]])
        else:
            xs = sorted(_device_channel_x(module.devices[r], placed_devs[r]) for r in dev_refs)
            target_x = xs[len(xs) // 2]

        saved: dict[str, SymbolRender] = {}
        group_moves = 0
        for ref in dev_refs:
            slot = slot_lookup.get(ref)
            if slot is not None and slot.is_override_locked():
                continue
            dev = module.devices[ref]
            sym = placed_devs[ref]
            cur_x = _device_channel_x(dev, sym)
            dx = round((target_x - cur_x) / step) * step
            if abs(dx) < 1e-6:
                continue
            saved[ref] = sym
            cx = 0.5 * (sym.bbox[0] + sym.bbox[2])
            cy = 0.5 * (sym.bbox[1] + sym.bbox[3])
            flip_x = bool(slot.flip_x) if slot is not None else (
                dev.kind in ("nmos", "pmos") and "G" in sym.pins and "D" in sym.pins and sym.pins["G"][0] > sym.pins["D"][0]
            )
            horiz = bool(slot.horizontal) if slot is not None else (
                len(sym.pins) == 2 and abs(next(iter(sym.pins.values()))[1] - list(sym.pins.values())[1][1]) < 1.0
            )
            placed_devs[ref] = render_device_symbol(
                dev,
                cx + dx,
                cy,
                flip_x=flip_x,
                horizontal=horiz,
            )
            group_moves += 1

        if group_moves > 0:
            all_bboxes = [sr.bbox for sr in placed_devs.values()] + [sr.bbox for sr in placed_insts.values()]
            if count_overlaps(all_bboxes) > 0:
                for ref, old_sym in saved.items():
                    placed_devs[ref] = old_sym
            else:
                moved_total += group_moves
    return moved_total


DENSITY_PITCH_PRESETS: dict[str, tuple[int, int]] = {
    "compact": (100, 100),
    "normal": (140, 140),
    "spacious": (160, 160),
}


def parse_density(raw_val: Any, error_cls: type[Exception]) -> str:
    """Validate optional top-level ``density`` spacing preset (``compact`` | ``normal`` | ``spacious``)."""
    if raw_val is None:
        return "normal"
    if not isinstance(raw_val, str) or raw_val.strip().lower() not in DENSITY_PITCH_PRESETS:
        allowed = ", ".join(sorted(DENSITY_PITCH_PRESETS))
        raise error_cls(
            "invalid_density",
            f"Field 'density' must be one of ({allowed}), got {raw_val!r}.",
            details={"density": raw_val, "allowed": sorted(DENSITY_PITCH_PRESETS)},
        )
    return raw_val.strip().lower()


def resolve_density_pitches(
    density: str,
    default_col_pitch: int,
    default_row_pitch: int,
) -> tuple[int, int]:
    """Resolve base (col_pitch, row_pitch) honoring declarative plan ``density``."""
    key = (density or "normal").strip().lower()
    if key == "normal" or key not in DENSITY_PITCH_PRESETS:
        return default_col_pitch, default_row_pitch
    return DENSITY_PITCH_PRESETS[key]


__all__ = [
    "DENSITY_PITCH_PRESETS",
    "enforce_plan_align_x",
    "parse_density",
    "parse_corridors",
    "parse_must_route_nets",
    "parse_net_waypoints",
    "parse_placement_overrides",
    "parse_port_anchors",
    "resolve_density_pitches",
]
