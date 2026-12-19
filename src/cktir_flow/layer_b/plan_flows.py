"""Layer B — Declarative v3 power/signal flow parsers (`rails`, `signal_paths`, `feedback_nets`)."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

_ALLOWED_RAIL_KEYS: frozenset[str] = frozenset({"power", "ground", "mid"})


@dataclass(frozen=True)
class SemanticRails:
    """Explicit power, ground, and mid-rail declarations (`semantic-layout-plan-v3`)."""

    power: tuple[str, ...] = ()
    ground: tuple[str, ...] = ()
    mid: tuple[str, ...] = ()

    @property
    def is_empty(self) -> bool:
        return not (self.power or self.ground or self.mid)

    def to_dict(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        if self.power:
            out["power"] = list(self.power)
        if self.ground:
            out["ground"] = list(self.ground)
        if self.mid:
            out["mid"] = list(self.mid)
        return out


def _clean_net_list(raw_val: Any, field_name: str, err_cls: type[Exception], reason: str) -> tuple[str, ...]:
    if raw_val is None:
        return ()
    if not isinstance(raw_val, (list, tuple)):
        raise err_cls(reason, f"Field {field_name!r} must be a list of non-empty net names.")
    seen: list[str] = []
    for item in raw_val:
        if not isinstance(item, str) or not item.strip():
            raise err_cls(reason, f"Invalid net name in {field_name!r}: {item!r}.")
        cleaned = item.strip()
        if cleaned not in seen:
            seen.append(cleaned)
    return tuple(seen)


def parse_semantic_rails(raw_rails: Any, err_cls: type[Exception]) -> SemanticRails:
    """Parse and validate top-level ``rails`` declarations for `semantic-layout-plan-v3`."""
    if raw_rails is None:
        return SemanticRails()
    if not isinstance(raw_rails, Mapping):
        raise err_cls("invalid_rails", "Field 'rails' must be a JSON object with optional power/ground/mid lists.")
    extra = sorted(set(raw_rails.keys()) - _ALLOWED_RAIL_KEYS)
    if extra:
        raise err_cls(
            "unknown_field",
            f"Unknown rails field(s): {', '.join(extra)}.",
            details={"unknown_fields": extra},
        )
    power = _clean_net_list(raw_rails.get("power"), "rails.power", err_cls, "invalid_rails")
    ground = _clean_net_list(raw_rails.get("ground"), "rails.ground", err_cls, "invalid_rails")
    mid = _clean_net_list(raw_rails.get("mid"), "rails.mid", err_cls, "invalid_rails")

    overlap = sorted(
        (set(power) & set(ground)) | (set(power) & set(mid)) | (set(ground) & set(mid))
    )
    if overlap:
        raise err_cls(
            "conflicting_rails",
            f"Rail net(s) declared in multiple categories: {', '.join(overlap)}.",
            details={"conflicting_nets": overlap},
        )
    return SemanticRails(power=power, ground=ground, mid=mid)


def parse_feedback_nets(raw_feedback: Any, err_cls: type[Exception]) -> tuple[str, ...]:
    """Parse and validate optional ``net_hints.feedback_nets`` list (`semantic-layout-plan-v3`)."""
    return _clean_net_list(raw_feedback, "net_hints.feedback_nets", err_cls, "invalid_net_hints")


def parse_signal_paths(
    raw_paths: Any,
    resolve_ref: Callable[[Any], tuple[str, bool]],
    err_cls: type[Exception],
) -> tuple[tuple[str, ...], ...]:
    """Parse and validate ordered left-to-right ``signal_paths`` (`semantic-layout-plan-v3`)."""
    if raw_paths is None:
        return ()
    if not isinstance(raw_paths, (list, tuple)):
        raise err_cls("invalid_signal_paths", "Field 'signal_paths' must be a list of ref lists.")
    out: list[tuple[str, ...]] = []
    for idx, raw_chain in enumerate(raw_paths):
        if not isinstance(raw_chain, (list, tuple)) or len(raw_chain) < 2:
            raise err_cls(
                "invalid_signal_paths",
                f"signal_paths[{idx}] must contain at least 2 refs in signal propagation order.",
            )
        resolved = tuple(resolve_ref(r)[0] for r in raw_chain)
        out.append(resolved)
    return tuple(out)


__all__ = [
    "SemanticRails",
    "parse_feedback_nets",
    "parse_semantic_rails",
    "parse_signal_paths",
]
