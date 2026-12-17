"""Layer B — Coordinate-free semantic layout plan schema (`semantic-layout-plan-v1`) and strict validator."""
from __future__ import annotations

import math
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Any

SEMANTIC_PLAN_SCHEMA: str = "semantic-layout-plan-v1"
_SLOT_COLLISION_EPS: float = 0.25
_ALLOWED_TOP_KEYS: frozenset[str] = frozenset({"schema", "circuit_role", "symmetry_pairs", "placements"})
_ALLOWED_PLACEMENT_KEYS: frozenset[str] = frozenset({"ref", "col", "tier", "flip_x", "horizontal"})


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
    """Coordinate-free logical placement intent for a leaf device or hierarchical instance."""

    ref: str
    col: float
    tier: float
    flip_x: bool = False
    horizontal: bool = False
    is_instance: bool = False


@dataclass(frozen=True)
class SemanticLayoutPlan:
    """Validated coordinate-free semantic layout plan for flat, hierarchical, or mixed modules."""

    placements: tuple[SemanticDeviceSlot, ...]
    symmetry_pairs: tuple[tuple[str, str], ...] = ()
    circuit_role: str = ""
    schema: str = SEMANTIC_PLAN_SCHEMA

    def ref_set(self) -> frozenset[str]:
        return frozenset(slot.ref for slot in self.placements)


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


def parse_semantic_plan(
    raw: Mapping[str, Any] | SemanticLayoutPlan,
    valid_refs: Collection[str],
    valid_instance_refs: Collection[str] = (),
) -> SemanticLayoutPlan:
    """Validate and normalize a ``semantic-layout-plan-v1`` payload against devices and instances."""
    dev_set = set(valid_refs)
    inst_set = set(valid_instance_refs)
    dev_ci: dict[str, list[str]] = {}
    for r in sorted(dev_set):
        dev_ci.setdefault(r.lower(), []).append(r)
    inst_ci: dict[str, list[str]] = {}
    for r in sorted(inst_set):
        inst_ci.setdefault(r.lower(), []).append(r)

    if isinstance(raw, SemanticLayoutPlan):
        raw_dict: Mapping[str, Any] = {
            "schema": raw.schema,
            "circuit_role": raw.circuit_role,
            "symmetry_pairs": [list(p) for p in raw.symmetry_pairs],
            "placements": [
                {
                    "ref": f"inst:{s.ref}" if s.is_instance and s.ref in dev_set else s.ref,
                    "col": s.col,
                    "tier": s.tier,
                    "flip_x": s.flip_x,
                    "horizontal": s.horizontal,
                }
                for s in raw.placements
            ],
        }
    elif isinstance(raw, Mapping):
        raw_dict = raw
    else:
        raise SemanticPlanError(
            "invalid_payload",
            f"Semantic plan must be a JSON object/mapping, got {type(raw).__name__}.",
        )

    unknown_top = sorted(str(k) for k in raw_dict if str(k) not in _ALLOWED_TOP_KEYS)
    if unknown_top:
        raise SemanticPlanError(
            "unknown_field",
            f"Unknown top-level field(s) in semantic plan: {', '.join(unknown_top)}.",
            details={"unknown_fields": unknown_top, "allowed_fields": sorted(_ALLOWED_TOP_KEYS)},
        )

    schema = raw_dict.get("schema")
    if schema != SEMANTIC_PLAN_SCHEMA:
        raise SemanticPlanError(
            "invalid_schema",
            f"Expected schema {SEMANTIC_PLAN_SCHEMA!r}, got {schema!r}.",
            details={"expected": SEMANTIC_PLAN_SCHEMA, "got": schema},
        )

    raw_placements = raw_dict.get("placements")
    if not isinstance(raw_placements, (list, tuple)) or not raw_placements:
        raise SemanticPlanError(
            "empty_placements",
            "Semantic plan 'placements' must be a non-empty list.",
        )

    slots: list[SemanticDeviceSlot] = []
    seen_keys: set[tuple[bool, str]] = set()
    for idx, entry in enumerate(raw_placements):
        if not isinstance(entry, Mapping):
            raise SemanticPlanError(
                "invalid_placement_entry",
                f"Placement entry #{idx} must be an object, got {type(entry).__name__}.",
                details={"index": idx},
            )
        unknown_entry = sorted(str(k) for k in entry if str(k) not in _ALLOWED_PLACEMENT_KEYS)
        if unknown_entry:
            hint = (
                "Use boolean 'flip_x' instead of 'orient'/'mirror'."
                if any(k in {"orient", "mirror", "rotation"} for k in unknown_entry)
                else f"Allowed placement fields: {', '.join(sorted(_ALLOWED_PLACEMENT_KEYS))}."
            )
            raise SemanticPlanError(
                "unknown_field",
                f"Placement entry #{idx} has unknown field(s): {', '.join(unknown_entry)}. {hint}",
                details={
                    "index": idx,
                    "ref": entry.get("ref"),
                    "unknown_fields": unknown_entry,
                    "allowed_fields": sorted(_ALLOWED_PLACEMENT_KEYS),
                    "hint": hint,
                },
            )
        ref, is_inst = _resolve_ref(entry.get("ref"), dev_set, dev_ci, inst_set, inst_ci)
        key = (is_inst, ref)
        if key in seen_keys:
            raise SemanticPlanError(
                "duplicate_ref",
                f"Duplicate placement for {'instance' if is_inst else 'device'} {ref!r}.",
                details={"ref": ref, "is_instance": is_inst},
            )
        seen_keys.add(key)
        col = _require_finite_float(entry.get("col"), "col", ref)
        tier = _require_finite_float(entry.get("tier"), "tier", ref)
        raw_flip = entry.get("flip_x", False)
        if not isinstance(raw_flip, bool):
            raise SemanticPlanError(
                "invalid_flag",
                f"Placement {ref!r} field 'flip_x' must be a boolean, got {raw_flip!r}.",
                details={"ref": ref, "field": "flip_x", "value": raw_flip},
            )
        raw_horiz = entry.get("horizontal", False)
        if not isinstance(raw_horiz, bool):
            raise SemanticPlanError(
                "invalid_flag",
                f"Placement {ref!r} field 'horizontal' must be a boolean, got {raw_horiz!r}.",
                details={"ref": ref, "field": "horizontal", "value": raw_horiz},
            )
        flip_x = raw_flip
        horizontal = raw_horiz
        slots.append(
            SemanticDeviceSlot(
                ref=ref,
                col=col,
                tier=tier,
                flip_x=flip_x,
                horizontal=horizontal,
                is_instance=is_inst,
            )
        )

    expected_keys = {(False, r) for r in dev_set} | {(True, r) for r in inst_set}
    missing_keys = sorted(expected_keys - seen_keys, key=lambda item: (item[0], item[1]))
    if missing_keys:
        missing_labels = [f"inst:{r}" if is_i and r in dev_set else r for is_i, r in missing_keys]
        raise SemanticPlanError(
            "missing_refs",
            f"Semantic plan is missing {len(missing_labels)} element(s): {', '.join(missing_labels[:8])}.",
            details={"missing_refs": missing_labels},
        )

    # Canonical deterministic ordering by (col, tier, is_instance, ref) and slot-collision check
    slots.sort(key=lambda s: (s.col, s.tier, s.is_instance, s.ref))
    for i in range(len(slots)):
        a = slots[i]
        for j in range(i + 1, len(slots)):
            b = slots[j]
            if b.col - a.col >= _SLOT_COLLISION_EPS:
                break
            if abs(a.tier - b.tier) < _SLOT_COLLISION_EPS:
                raise SemanticPlanError(
                    "slot_collision",
                    f"Elements {a.ref!r} and {b.ref!r} occupy the same logical slot ({a.col}, {a.tier}).",
                    details={"refs": [a.ref, b.ref], "col": a.col, "tier": a.tier},
                )

    raw_sym = raw_dict.get("symmetry_pairs", ())
    sym_pairs: list[tuple[str, str]] = []
    if raw_sym is not None:
        if not isinstance(raw_sym, (list, tuple)):
            raise SemanticPlanError(
                "invalid_symmetry_pairs",
                "Field 'symmetry_pairs' must be a list of [left_ref, right_ref] pairs.",
            )
        seen_pairs: set[frozenset[str]] = set()
        for pair in raw_sym:
            if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                raise SemanticPlanError(
                    "invalid_symmetry_pairs",
                    f"Each symmetry pair must have length 2, got {pair!r}.",
                )
            left, _ = _resolve_ref(pair[0], dev_set, dev_ci, inst_set, inst_ci)
            right, _ = _resolve_ref(pair[1], dev_set, dev_ci, inst_set, inst_ci)
            if left == right:
                continue
            pkey = frozenset((left, right))
            if pkey not in seen_pairs:
                seen_pairs.add(pkey)
                sym_pairs.append((left, right))

    circuit_role = str(raw_dict.get("circuit_role") or "").strip()
    return SemanticLayoutPlan(
        placements=tuple(slots),
        symmetry_pairs=tuple(sym_pairs),
        circuit_role=circuit_role,
        schema=SEMANTIC_PLAN_SCHEMA,
    )


__all__ = [
    "SEMANTIC_PLAN_SCHEMA",
    "SemanticDeviceSlot",
    "SemanticLayoutPlan",
    "SemanticPlanError",
    "parse_semantic_plan",
]
