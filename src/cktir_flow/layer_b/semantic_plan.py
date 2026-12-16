"""Layer B — Coordinate-free semantic layout plan schema (`semantic-layout-plan-v1`) and strict validator."""
from __future__ import annotations

import math
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Any

SEMANTIC_PLAN_SCHEMA: str = "semantic-layout-plan-v1"
_SLOT_COLLISION_EPS: float = 0.25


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
    """Coordinate-free logical placement intent for a single leaf device."""

    ref: str
    col: float
    tier: float
    flip_x: bool = False
    horizontal: bool = False


@dataclass(frozen=True)
class SemanticLayoutPlan:
    """Validated coordinate-free semantic layout plan for a flat analog/mixed-signal module."""

    placements: tuple[SemanticDeviceSlot, ...]
    symmetry_pairs: tuple[tuple[str, str], ...] = ()
    circuit_role: str = ""
    schema: str = SEMANTIC_PLAN_SCHEMA

    def ref_set(self) -> frozenset[str]:
        return frozenset(slot.ref for slot in self.placements)


def _resolve_ref(raw_ref: Any, valid_set: set[str], ci_map: dict[str, list[str]]) -> str:
    if not isinstance(raw_ref, str) or not raw_ref.strip():
        raise SemanticPlanError(
            "invalid_ref",
            f"Placement ref must be a non-empty string, got {raw_ref!r}.",
            details={"ref": raw_ref},
        )
    token = raw_ref.strip()
    if token in valid_set:
        return token
    matches = ci_map.get(token.lower(), [])
    if len(matches) == 1:
        return matches[0]
    raise SemanticPlanError(
        "unknown_ref",
        f"Placement ref {token!r} not found in target module devices.",
        details={"ref": token, "available_count": len(valid_set)},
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
) -> SemanticLayoutPlan:
    """Validate and normalize a ``semantic-layout-plan-v1`` payload against ``valid_refs``."""
    valid_set = set(valid_refs)
    ci_map: dict[str, list[str]] = {}
    for r in sorted(valid_set):
        ci_map.setdefault(r.lower(), []).append(r)

    if isinstance(raw, SemanticLayoutPlan):
        raw_dict: Mapping[str, Any] = {
            "schema": raw.schema,
            "circuit_role": raw.circuit_role,
            "symmetry_pairs": [list(p) for p in raw.symmetry_pairs],
            "placements": [
                {
                    "ref": s.ref,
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
    seen_refs: set[str] = set()
    for idx, entry in enumerate(raw_placements):
        if not isinstance(entry, Mapping):
            raise SemanticPlanError(
                "invalid_placement_entry",
                f"Placement entry #{idx} must be an object, got {type(entry).__name__}.",
                details={"index": idx},
            )
        ref = _resolve_ref(entry.get("ref"), valid_set, ci_map)
        if ref in seen_refs:
            raise SemanticPlanError(
                "duplicate_ref",
                f"Duplicate placement for device {ref!r}.",
                details={"ref": ref},
            )
        seen_refs.add(ref)
        col = _require_finite_float(entry.get("col"), "col", ref)
        tier = _require_finite_float(entry.get("tier"), "tier", ref)
        flip_x = bool(entry.get("flip_x", False))
        horizontal = bool(entry.get("horizontal", False))
        slots.append(
            SemanticDeviceSlot(
                ref=ref,
                col=col,
                tier=tier,
                flip_x=flip_x,
                horizontal=horizontal,
            )
        )

    missing = sorted(valid_set - seen_refs)
    if missing:
        raise SemanticPlanError(
            "missing_refs",
            f"Semantic plan is missing {len(missing)} device(s): {', '.join(missing[:8])}.",
            details={"missing_refs": missing},
        )

    # Canonical deterministic ordering by (col, tier, ref) and slot-collision check
    slots.sort(key=lambda s: (s.col, s.tier, s.ref))
    for i in range(len(slots)):
        a = slots[i]
        for j in range(i + 1, len(slots)):
            b = slots[j]
            if b.col - a.col >= _SLOT_COLLISION_EPS:
                break
            if abs(a.tier - b.tier) < _SLOT_COLLISION_EPS:
                raise SemanticPlanError(
                    "slot_collision",
                    f"Devices {a.ref!r} and {b.ref!r} occupy the same logical slot ({a.col}, {a.tier}).",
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
            left = _resolve_ref(pair[0], valid_set, ci_map)
            right = _resolve_ref(pair[1], valid_set, ci_map)
            if left == right:
                continue
            key = frozenset((left, right))
            if key not in seen_pairs:
                seen_pairs.add(key)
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
