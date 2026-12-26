"""Global constants and deterministic compiler configuration for cktir-flow."""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

# Single-kernel discrete integer lattice unit: Lambda = 10 * Z^2
GRID_UNIT: int = 10

# Retained constant for compatibility with downstream callers
MILP_NODE_LIMIT: int = 800

SUPPORTED_THEMES: frozenset[str] = frozenset({"classic", "paper", "dark", "xschem"})
SUPPORTED_LABEL_STYLES: frozenset[str] = frozenset({"compact", "verbose"})
SUPPORTED_ENGINES: frozenset[str] = frozenset({"auto", "sketch"})


class CrossingStyle(StrEnum):
    """Visual style for orthogonal non-connecting net crossings."""

    PLAIN = "plain"
    BRIDGE = "bridge"


@dataclass(frozen=True)
class FlowConfig:
    """Immutable configuration controlling the 10*Z^2 schematic compiler."""

    grid_unit: int = GRID_UNIT
    theme: str = "classic"
    minimal_frame: bool = False
    label_style: str = "compact"
    engine: str = "auto"
    sketch_dir: str | Path | None = None
    candidate_search_k: int = 1
    crossing_style: CrossingStyle = CrossingStyle.PLAIN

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

        eng = (self.engine or "auto").strip().lower()
        if eng not in SUPPORTED_ENGINES:
            raise ValueError(f"Unknown engine {self.engine!r}. Supported: {', '.join(sorted(SUPPORTED_ENGINES))}")
        if eng != self.engine:
            object.__setattr__(self, "engine", eng)

        if not (1 <= self.candidate_search_k <= 4):
            raise ValueError(f"candidate_search_k must be in 1..4, got {self.candidate_search_k}")
