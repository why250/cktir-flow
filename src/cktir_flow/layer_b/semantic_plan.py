"""Layer B — Coordinate-free semantic layout plan schema (`v1` / `v2` / `v3`) and strict validator."""
from __future__ import annotations

import math
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from typing import Any

from .plan_overrides import (
    parse_corridors,
    parse_density,
    parse_must_route_nets,
    parse_net_waypoints,
    parse_placement_overrides,
    parse_port_anchors,
)

SEMANTIC_PLAN_SCHEMA: str = "semantic-layout-plan-v1"
SEMANTIC_PLAN_V2_SCHEMA: str = "semantic-layout-plan-v2"
SEMANTIC_PLAN_V3_SCHEMA: str = "semantic-layout-plan-v3"
SUPPORTED_SEMANTIC_PLAN_SCHEMAS: frozenset[str] = frozenset(
    {SEMANTIC_PLAN_SCHEMA, SEMANTIC_PLAN_V2_SCHEMA, SEMANTIC_PLAN_V3_SCHEMA}
)
_EXTENDED_SCHEMAS: frozenset[str] = frozenset({SEMANTIC_PLAN_V2_SCHEMA, SEMANTIC_PLAN_V3_SCHEMA})
_SLOT_COLLISION_EPS: float = 0.25
_ALLOWED_TOP_KEYS: frozenset[str] = frozenset({"schema", "circuit_role", "symmetry_pairs", "placements"})
_ALLOWED_V2_TOP_KEYS: frozenset[str] = _ALLOWED_TOP_KEYS | frozenset(
    {"groups", "align_x", "net_hints", "port_sides", "port_anchors", "partial", "density"}
)
_ALLOWED_PLACEMENT_KEYS: frozenset[str] = frozenset({"ref", "col", "tier", "flip_x", "horizontal"})
_ALLOWED_V2_PLACEMENT_KEYS: frozenset[str] = _ALLOWED_PLACEMENT_KEYS | frozenset(
    {"grid_dx", "grid_dy", "grid_xy", "lock"}
)
_ALLOWED_GROUP_KEYS: frozenset[str] = frozenset({"id", "refs", "order"})
_ALLOWED_NET_HINT_KEYS: frozenset[str] = frozenset(
    {"stub_nets", "must_route_nets", "diff_pairs", "corridors", "waypoints"}
)
_ALLOWED_PORT_SIDES: frozenset[str] = frozenset({"left", "right", "top", "bottom"})
_BIAS_OR_CTRL_TOKENS: tuple[str, ...] = (
    "BIAS", "VBN", "VBP", "VB", "IB", "CLK", "RST", "EN", "SEL", "CTRL", "SW", "PHI", "VCM", "VREF", "CMFB",
)


class SemanticPlanError(ValueError):
    """Structured error raised when a semantic layout plan fails schema or Layer D hard-gate checks."""

    def __init__(self, reason: str, message: str, *, details: Mapping[str, Any] | None = None) -> None:
        super().__init__(message)
        self.reason = reason
        self.details: dict[str, Any] = dict(details or {})

    def to_dict(self) -> dict[str, Any]:
        return {
            "error": "semantic_plan_error",
            "reason": self.reason,
            "message": str(self),
            "details": self.details,
        }


@dataclass(frozen=True)
class SemanticDeviceSlot:
    """Logical placement intent (plus optional Level 2 grid overrides) for a device or instance."""

    ref: str
    col: float
    tier: float
    flip_x: bool = False
    horizontal: bool = False
    is_instance: bool = False
    grid_dx: int = 0
    grid_dy: int = 0
    grid_xy: tuple[int, int] | None = None
    lock: bool = False

    def is_override_locked(self) -> bool:
        """Return True when this slot carries an explicit lock or geometric grid override."""
        return bool(self.lock or self.grid_xy is not None or self.grid_dx != 0 or self.grid_dy != 0)


@dataclass(frozen=True)
class SemanticGroup:
    """Logical circuit stage or functional block grouping (`semantic-layout-plan-v2/v3`)."""

    id: str
    refs: tuple[str, ...]
    order: int = 0


@dataclass(frozen=True)
class SemanticNetHints:
    """Declarative net-level routing intent (`semantic-layout-plan-v2/v3`)."""

    stub_nets: tuple[str, ...] = ()
    must_route_nets: tuple[str, ...] = ()
    diff_pairs: tuple[tuple[str, str], ...] = ()
    corridors: tuple[tuple[str, str], ...] = ()
    waypoints: tuple[tuple[str, tuple[tuple[int, int], ...]], ...] = ()

    def waypoints_map(self) -> dict[str, tuple[tuple[int, int], ...]]:
        return dict(self.waypoints)


@dataclass(frozen=True)
class SemanticLayoutPlan:
    """Validated semantic layout plan with optional Level 2 progressive override hooks."""

    placements: tuple[SemanticDeviceSlot, ...]
    symmetry_pairs: tuple[tuple[str, str], ...] = ()
    circuit_role: str = ""
    schema: str = SEMANTIC_PLAN_SCHEMA
    groups: tuple[SemanticGroup, ...] = ()
    align_x: tuple[tuple[str, ...], ...] = ()
    net_hints: SemanticNetHints = field(default_factory=SemanticNetHints)
    port_sides: tuple[tuple[str, tuple[str, ...]], ...] = ()
    port_anchors: tuple[tuple[str, tuple[int, int]], ...] = ()
    partial: bool = False
    density: str = "normal"

    def ref_set(self) -> frozenset[str]:
        return frozenset(slot.ref for slot in self.placements)

    def port_sides_map(self) -> dict[str, tuple[str, ...]]:
        return dict(self.port_sides)

    def port_anchors_map(self) -> dict[str, tuple[int, int]]:
        return dict(self.port_anchors)


def _resolve_ref(
    raw_ref: Any,
    dev_set: set[str],
    dev_ci: dict[str, list[str]],
    inst_set: set[str],
    inst_ci: dict[str, list[str]],
) -> tuple[str, bool]:
    """Resolve raw placement ref against devices first, then instances (accepting ``<name>`` or ``inst:<name>``)."""
    if not isinstance(raw_ref, str) or not raw_ref.strip():
        raise SemanticPlanError(
            "invalid_ref",
            f"Placement ref must be a non-empty string, got {raw_ref!r}.",
            details={"ref": raw_ref},
        )
    token = raw_ref.strip()
    explicit_inst = token.lower().startswith("inst:")
    inst_token = token[5:].strip() if explicit_inst else token

    if not explicit_inst:
        if token in dev_set:
            return token, False
        d_matches = dev_ci.get(token.lower(), [])
        if len(d_matches) == 1:
            return d_matches[0], False

    if inst_token in inst_set:
        return inst_token, True
    i_matches = inst_ci.get(inst_token.lower(), [])
    if len(i_matches) == 1:
        return i_matches[0], True

    raise SemanticPlanError(
        "unknown_ref",
        f"Placement ref {token!r} not found in target module devices or instances.",
        details={"ref": token, "available_count": len(dev_set) + len(inst_set)},
    )


def _require_finite_float(value: Any, field_name: str, ref: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SemanticPlanError(
            "invalid_coordinate",
            f"Placement {ref!r} field {field_name!r} must be a finite number, got {value!r}.",
            details={"ref": ref, "field": field_name, "value": value},
        )
    out = float(value)
    if not math.isfinite(out):
        raise SemanticPlanError(
            "invalid_coordinate",
            f"Placement {ref!r} field {field_name!r} must be finite, got {value!r}.",
            details={"ref": ref, "field": field_name, "value": value},
        )
    return out


def _is_eligible_stub_net(net: str, module: Any | None) -> bool:
    """Allow bias/clock/control nets or high-fanout (>=3 pins) nets as declared stubs; block 2-pin signal nets."""
    if module is None:
        return True
    up = net.upper()
    port = module.ports.get(net)
    if port is not None and getattr(port, "category", "") in ("bias", "clock", "control"):
        return True
    if any(tok in up for tok in _BIAS_OR_CTRL_TOKENS):
        return True
    fanout = 0
    for dev in module.devices.values():
        fanout += sum(1 for n in dev.pins.values() if n == net)
    for inst in module.instances.values():
        fanout += sum(1 for n in inst.pin_bindings.values() if n == net)
    return fanout >= 3


def _parse_v2_extensions(
    raw_dict: Mapping[str, Any],
    *,
    dev_set: set[str],
    dev_ci: dict[str, list[str]],
    inst_set: set[str],
    inst_ci: dict[str, list[str]],
    slot_cols: dict[str, float],
    module: Any | None = None,
) -> tuple[
    tuple[SemanticGroup, ...],
    tuple[tuple[str, ...], ...],
    SemanticNetHints,
    tuple[tuple[str, tuple[str, ...]], ...],
    tuple[tuple[str, tuple[int, int]], ...],
]:
    groups_out: list[SemanticGroup] = []
    raw_groups = raw_dict.get("groups")
    if raw_groups is not None:
        if not isinstance(raw_groups, (list, tuple)):
            raise SemanticPlanError("invalid_groups", "Field 'groups' must be a list of group objects.")
        for idx, item in enumerate(raw_groups):
            if not isinstance(item, Mapping):
                raise SemanticPlanError("invalid_groups", f"Group entry #{idx} must be a JSON object.")
            extra = sorted(set(item.keys()) - _ALLOWED_GROUP_KEYS)
            if extra:
                raise SemanticPlanError("unknown_field", f"Unknown group field(s): {', '.join(extra)}.", details={"unknown_fields": extra})
            gid = str(item.get("id") or "").strip()
            if not gid:
                raise SemanticPlanError("invalid_groups", f"Group entry #{idx} requires a non-empty 'id'.")
            raw_refs = item.get("refs")
            if not isinstance(raw_refs, (list, tuple)) or not raw_refs:
                raise SemanticPlanError("invalid_groups", f"Group {gid!r} requires a non-empty 'refs' list.")
            resolved_refs = tuple(_resolve_ref(r, dev_set, dev_ci, inst_set, inst_ci)[0] for r in raw_refs)
            raw_order = item.get("order", idx)
            if isinstance(raw_order, bool) or not isinstance(raw_order, int):
                raise SemanticPlanError("invalid_groups", f"Group {gid!r} 'order' must be an integer.")
            groups_out.append(SemanticGroup(id=gid, refs=resolved_refs, order=raw_order))

    align_out: list[tuple[str, ...]] = []
    raw_align = raw_dict.get("align_x")
    if raw_align is not None:
        if not isinstance(raw_align, (list, tuple)):
            raise SemanticPlanError("invalid_align_x", "Field 'align_x' must be a list of ref lists.")
        for idx, grp in enumerate(raw_align):
            if not isinstance(grp, (list, tuple)) or len(grp) < 2:
                raise SemanticPlanError("invalid_align_x", f"align_x[{idx}] must contain at least 2 refs.")
            resolved = tuple(_resolve_ref(r, dev_set, dev_ci, inst_set, inst_ci)[0] for r in grp)
            present_cols = {round(slot_cols[r], 4) for r in resolved if r in slot_cols}
            if len(present_cols) > 1:
                raise SemanticPlanError(
                    "align_x_mismatch",
                    f"align_x[{idx}] refs {list(resolved)} must share the same 'col', got {sorted(present_cols)}.",
                    details={"refs": list(resolved), "cols": sorted(present_cols)},
                )
            align_out.append(resolved)

    stub_nets: list[str] = []
    must_route_t: tuple[str, ...] = ()
    diff_pairs: list[tuple[str, str]] = []
    corridors_t: tuple[tuple[str, str], ...] = ()
    waypoints_t: tuple[tuple[str, tuple[tuple[int, int], ...]], ...] = ()
    raw_hints = raw_dict.get("net_hints")
    if raw_hints is not None:
        if not isinstance(raw_hints, Mapping):
            raise SemanticPlanError("invalid_net_hints", "Field 'net_hints' must be a JSON object.")
        extra = sorted(set(raw_hints.keys()) - _ALLOWED_NET_HINT_KEYS)
        if extra:
            raise SemanticPlanError("unknown_field", f"Unknown net_hints field(s): {', '.join(extra)}.", details={"unknown_fields": extra})
        if raw_hints.get("stub_nets") is not None:
            raw_stubs = raw_hints["stub_nets"]
            if not isinstance(raw_stubs, (list, tuple)):
                raise SemanticPlanError("invalid_net_hints", "'net_hints.stub_nets' must be a list of net names.")
            for net in raw_stubs:
                if not isinstance(net, str) or not net.strip():
                    raise SemanticPlanError("invalid_net_hints", f"Invalid stub net name: {net!r}.")
                n_clean = net.strip()
                if not _is_eligible_stub_net(n_clean, module):
                    raise SemanticPlanError(
                        "ineligible_stub_net",
                        f"Net {n_clean!r} is not eligible for stub_nets (must be bias/clock/control or fanout >= 3).",
                        details={"net": n_clean},
                    )
                if n_clean not in stub_nets:
                    stub_nets.append(n_clean)
        must_route_t = parse_must_route_nets(raw_hints.get("must_route_nets"), stub_nets, SemanticPlanError)
        if raw_hints.get("diff_pairs") is not None:
            raw_dp = raw_hints["diff_pairs"]
            if not isinstance(raw_dp, (list, tuple)):
                raise SemanticPlanError("invalid_net_hints", "'net_hints.diff_pairs' must be a list of [net_a, net_b].")
            for pair in raw_dp:
                if not isinstance(pair, (list, tuple)) or len(pair) != 2 or not all(isinstance(x, str) and x.strip() for x in pair):
                    raise SemanticPlanError("invalid_net_hints", f"Invalid diff_pairs entry: {pair!r}.")
                diff_pairs.append((pair[0].strip(), pair[1].strip()))
        corridors_t = parse_corridors(raw_hints.get("corridors"), SemanticPlanError)
        waypoints_t = parse_net_waypoints(raw_hints.get("waypoints"), SemanticPlanError)

    port_sides_out: list[tuple[str, tuple[str, ...]]] = []
    mod_ports = set(module.ports.keys()) if module is not None else None
    raw_ports = raw_dict.get("port_sides")
    if raw_ports is not None:
        if not isinstance(raw_ports, Mapping):
            raise SemanticPlanError("invalid_port_sides", "Field 'port_sides' must be a JSON object.")
        extra = sorted(set(raw_ports.keys()) - _ALLOWED_PORT_SIDES)
        if extra:
            raise SemanticPlanError("unknown_field", f"Unknown port_sides key(s): {', '.join(extra)}.", details={"unknown_fields": extra})
        for side in ("left", "right", "top", "bottom"):
            if side not in raw_ports or raw_ports[side] is None:
                continue
            plist = raw_ports[side]
            if not isinstance(plist, (list, tuple)) or not all(isinstance(p, str) and p.strip() for p in plist):
                raise SemanticPlanError("invalid_port_sides", f"port_sides.{side} must be a list of port names.")
            cleaned = tuple(p.strip() for p in plist)
            if mod_ports is not None:
                unknown_p = [p for p in cleaned if p not in mod_ports]
                if unknown_p:
                    raise SemanticPlanError("unknown_port", f"Unknown port(s) in port_sides.{side}: {', '.join(unknown_p)}.", details={"unknown_ports": unknown_p})
            port_sides_out.append((side, cleaned))

    port_anchors_t = parse_port_anchors(raw_dict.get("port_anchors"), mod_ports, SemanticPlanError)
    return (
        tuple(groups_out),
        tuple(align_out),
        SemanticNetHints(
            stub_nets=tuple(stub_nets),
            must_route_nets=must_route_t,
            diff_pairs=tuple(diff_pairs),
            corridors=corridors_t,
            waypoints=waypoints_t,
        ),
        tuple(port_sides_out),
        port_anchors_t,
    )


def _plan_to_raw_dict(raw: SemanticLayoutPlan, dev_set: set[str]) -> dict[str, Any]:
    placements: list[dict[str, Any]] = []
    for s in raw.placements:
        item: dict[str, Any] = {
            "ref": f"inst:{s.ref}" if s.is_instance and s.ref in dev_set else s.ref,
            "col": s.col,
            "tier": s.tier,
            "flip_x": s.flip_x,
            "horizontal": s.horizontal,
        }
        if s.grid_xy is not None:
            item["grid_xy"] = [s.grid_xy[0], s.grid_xy[1]]
        elif s.grid_dx or s.grid_dy:
            item["grid_dx"] = s.grid_dx
            item["grid_dy"] = s.grid_dy
        if s.lock:
            item["lock"] = True
        placements.append(item)
    out: dict[str, Any] = {
        "schema": raw.schema,
        "circuit_role": raw.circuit_role,
        "symmetry_pairs": [list(p) for p in raw.symmetry_pairs],
        "placements": placements,
    }
    if raw.schema in _EXTENDED_SCHEMAS:
        if raw.partial:
            out["partial"] = True
        if raw.groups:
            out["groups"] = [{"id": g.id, "refs": list(g.refs), "order": g.order} for g in raw.groups]
        if raw.align_x:
            out["align_x"] = [list(a) for a in raw.align_x]
        nh = raw.net_hints
        if nh.stub_nets or nh.must_route_nets or nh.diff_pairs or nh.corridors or nh.waypoints:
            hints: dict[str, Any] = {
                "stub_nets": list(nh.stub_nets),
                "diff_pairs": [list(p) for p in nh.diff_pairs],
                "corridors": [{"net": n, "side": s} for n, s in nh.corridors],
            }
            if nh.must_route_nets:
                hints["must_route_nets"] = list(nh.must_route_nets)
            if nh.waypoints:
                hints["waypoints"] = [
                    {"net": n, "points": [[gx, gy] for gx, gy in pts]} for n, pts in nh.waypoints
                ]
            out["net_hints"] = hints
        if raw.port_sides:
            out["port_sides"] = {side: list(ports) for side, ports in raw.port_sides}
        if raw.port_anchors:
            out["port_anchors"] = {p: [xy[0], xy[1]] for p, xy in raw.port_anchors}
    return out


def parse_semantic_plan(
    raw: Mapping[str, Any] | SemanticLayoutPlan,
    valid_refs: Collection[str],
    valid_instance_refs: Collection[str] = (),
    *,
    module: Any | None = None,
) -> SemanticLayoutPlan:
    """Validate and normalize a ``semantic-layout-plan-v1/v2/v3`` payload against devices and instances."""
    dev_set = set(valid_refs)
    inst_set = set(valid_instance_refs)
    dev_ci: dict[str, list[str]] = {}
    for r in sorted(dev_set):
        dev_ci.setdefault(r.lower(), []).append(r)
    inst_ci: dict[str, list[str]] = {}
    for r in sorted(inst_set):
        inst_ci.setdefault(r.lower(), []).append(r)

    if isinstance(raw, SemanticLayoutPlan):
        raw_dict = _plan_to_raw_dict(raw, dev_set)
    elif isinstance(raw, Mapping):
        raw_dict = dict(raw)
    else:
        raise SemanticPlanError("invalid_type", f"Semantic plan must be a JSON object, got {type(raw).__name__}.")

    schema = raw_dict.get("schema", SEMANTIC_PLAN_SCHEMA)
    if schema not in SUPPORTED_SEMANTIC_PLAN_SCHEMAS:
        raise SemanticPlanError(
            "invalid_schema",
            f"Unsupported semantic plan schema {schema!r}; expected one of {sorted(SUPPORTED_SEMANTIC_PLAN_SCHEMAS)}.",
            details={"schema": schema, "expected": sorted(SUPPORTED_SEMANTIC_PLAN_SCHEMAS)},
        )

    is_ext = schema in _EXTENDED_SCHEMAS
    allowed_top = _ALLOWED_V2_TOP_KEYS if is_ext else _ALLOWED_TOP_KEYS
    unknown_top = sorted(set(raw_dict.keys()) - allowed_top)
    if unknown_top:
        raise SemanticPlanError(
            "unknown_field",
            f"Unknown top-level field(s) in semantic plan: {', '.join(unknown_top)}.",
            details={"unknown_fields": unknown_top},
        )

    partial = raw_dict.get("partial", False) if is_ext else False
    if not isinstance(partial, bool):
        raise SemanticPlanError("invalid_flag", f"Field 'partial' must be boolean, got {partial!r}.")
    density = parse_density(raw_dict.get("density"), SemanticPlanError) if is_ext else "normal"

    raw_placements = raw_dict.get("placements")
    if not isinstance(raw_placements, (list, tuple)) or not raw_placements:
        raise SemanticPlanError("missing_placements", "Semantic plan must contain a non-empty 'placements' list.")

    allowed_pl_keys = _ALLOWED_V2_PLACEMENT_KEYS if is_ext else _ALLOWED_PLACEMENT_KEYS
    slots: list[SemanticDeviceSlot] = []
    seen_keys: set[tuple[bool, str]] = set()
    for idx, entry in enumerate(raw_placements):
        if not isinstance(entry, Mapping):
            raise SemanticPlanError("invalid_placement_entry", f"Placement entry #{idx} must be a JSON object.")
        unknown_keys = sorted(str(k) for k in entry if str(k) not in allowed_pl_keys)
        if unknown_keys:
            hint = (
                "Use boolean 'flip_x' instead of 'orient'/'mirror'."
                if any(k in {"orient", "mirror", "rotation"} for k in unknown_keys)
                else f"Allowed placement fields: {', '.join(sorted(allowed_pl_keys))}."
            )
            raise SemanticPlanError(
                "unknown_field",
                f"Placement entry #{idx} has unknown field(s): {', '.join(unknown_keys)}. {hint}",
                details={"index": idx, "ref": entry.get("ref"), "unknown_fields": unknown_keys, "allowed_fields": sorted(allowed_pl_keys), "hint": hint},
            )
        ref, is_inst = _resolve_ref(entry.get("ref"), dev_set, dev_ci, inst_set, inst_ci)
        key = (is_inst, ref)
        if key in seen_keys:
            raise SemanticPlanError("duplicate_ref", f"Duplicate placement for element {ref!r}.", details={"ref": ref})
        seen_keys.add(key)

        grid_dx, grid_dy, grid_xy, lock = (
            parse_placement_overrides(entry, ref, SemanticPlanError) if is_ext else (0, 0, None, False)
        )
        col = float(grid_xy[0]) if (grid_xy is not None and entry.get("col") is None) else _require_finite_float(entry.get("col"), "col", ref)
        tier = float(grid_xy[1]) if (grid_xy is not None and entry.get("tier") is None) else _require_finite_float(entry.get("tier"), "tier", ref)
        flip_x = entry.get("flip_x", False)
        if not isinstance(flip_x, bool):
            raise SemanticPlanError("invalid_flag", f"Placement {ref!r} field 'flip_x' must be boolean, got {flip_x!r}.")
        horizontal = entry.get("horizontal", False)
        if not isinstance(horizontal, bool):
            raise SemanticPlanError("invalid_flag", f"Placement {ref!r} field 'horizontal' must be boolean, got {horizontal!r}.")
        slots.append(
            SemanticDeviceSlot(
                ref=ref, col=col, tier=tier, flip_x=flip_x, horizontal=horizontal,
                is_instance=is_inst, grid_dx=grid_dx, grid_dy=grid_dy, grid_xy=grid_xy, lock=lock,
            )
        )

    expected_keys = {(False, r) for r in dev_set} | {(True, r) for r in inst_set}
    missing_keys = sorted(expected_keys - seen_keys, key=lambda item: (item[0], item[1]))
    if missing_keys and not partial:
        missing_labels = [f"inst:{r}" if is_i and r in dev_set else r for is_i, r in missing_keys]
        raise SemanticPlanError(
            "missing_refs",
            f"Semantic plan is missing {len(missing_labels)} element(s): {', '.join(missing_labels[:8])}.",
            details={"missing_refs": missing_labels},
        )

    slots.sort(key=lambda s: (s.col, s.tier, s.is_instance, s.ref))
    for i in range(len(slots)):
        a = slots[i]
        for j in range(i + 1, len(slots)):
            b = slots[j]
            if b.col - a.col >= _SLOT_COLLISION_EPS:
                break
            if abs(a.tier - b.tier) < _SLOT_COLLISION_EPS:
                if a.grid_xy is not None or b.grid_xy is not None or (a.grid_dx, a.grid_dy) != (b.grid_dx, b.grid_dy):
                    continue
                raise SemanticPlanError(
                    "slot_collision",
                    f"Elements {a.ref!r} and {b.ref!r} occupy the same logical slot ({a.col}, {a.tier}).",
                    details={"refs": [a.ref, b.ref], "col": a.col, "tier": a.tier},
                )

    raw_sym = raw_dict.get("symmetry_pairs", ())
    sym_pairs: list[tuple[str, str]] = []
    if raw_sym is not None:
        if not isinstance(raw_sym, (list, tuple)):
            raise SemanticPlanError("invalid_symmetry_pairs", "Field 'symmetry_pairs' must be a list of [left_ref, right_ref] pairs.")
        seen_pairs: set[frozenset[str]] = set()
        for pair in raw_sym:
            if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                raise SemanticPlanError("invalid_symmetry_pairs", f"Each symmetry pair must have length 2, got {pair!r}.")
            left, _ = _resolve_ref(pair[0], dev_set, dev_ci, inst_set, inst_ci)
            right, _ = _resolve_ref(pair[1], dev_set, dev_ci, inst_set, inst_ci)
            if left == right:
                continue
            pkey = frozenset((left, right))
            if pkey not in seen_pairs:
                seen_pairs.add(pkey)
                sym_pairs.append((left, right))

    groups_t: tuple[SemanticGroup, ...] = ()
    align_t: tuple[tuple[str, ...], ...] = ()
    net_hints_t = SemanticNetHints()
    port_sides_t: tuple[tuple[str, tuple[str, ...]], ...] = ()
    port_anchors_t: tuple[tuple[str, tuple[int, int]], ...] = ()
    if is_ext:
        slot_cols = {s.ref: s.col for s in slots}
        groups_t, align_t, net_hints_t, port_sides_t, port_anchors_t = _parse_v2_extensions(
            raw_dict, dev_set=dev_set, dev_ci=dev_ci, inst_set=inst_set, inst_ci=inst_ci, slot_cols=slot_cols, module=module,
        )

    circuit_role = str(raw_dict.get("circuit_role") or "").strip()
    return SemanticLayoutPlan(
        placements=tuple(slots), symmetry_pairs=tuple(sym_pairs), circuit_role=circuit_role,
        schema=schema, groups=groups_t, align_x=align_t, net_hints=net_hints_t,
        port_sides=port_sides_t, port_anchors=port_anchors_t, partial=partial, density=density,
    )


__all__ = [
    "SEMANTIC_PLAN_SCHEMA",
    "SEMANTIC_PLAN_V2_SCHEMA",
    "SEMANTIC_PLAN_V3_SCHEMA",
    "SUPPORTED_SEMANTIC_PLAN_SCHEMAS",
    "SemanticDeviceSlot",
    "SemanticGroup",
    "SemanticLayoutPlan",
    "SemanticNetHints",
    "SemanticPlanError",
    "parse_semantic_plan",
]
