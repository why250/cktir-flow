"""Layer A: Discrete integer lattice Lambda = g * Z^2 and orthogonal geometry primitives."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from ..config import GRID_UNIT


class Direction(Enum):
    """Unit orthogonal outward normal or wire traversal direction in SVG screen space (+x right, +y down)."""

    LEFT = (-1, 0)
    RIGHT = (1, 0)
    UP = (0, -1)
    DOWN = (0, 1)

    @property
    def dx(self) -> int:
        return self.value[0]

    @property
    def dy(self) -> int:
        return self.value[1]

    def opposite(self) -> Direction:
        if self is Direction.LEFT:
            return Direction.RIGHT
        if self is Direction.RIGHT:
            return Direction.LEFT
        if self is Direction.UP:
            return Direction.DOWN
        return Direction.UP


@dataclass(frozen=True, order=True)
class GridPoint:
    """Exact integer lattice coordinate (gx, gy) on Lambda = g * Z^2."""

    gx: int
    gy: int

    def to_world(self, grid_unit: int = GRID_UNIT) -> tuple[float, float]:
        """Convert discrete grid point to world SVG coordinates."""
        return (float(self.gx * grid_unit), float(self.gy * grid_unit))

    @classmethod
    def from_world(cls, x: float, y: float, grid_unit: int = GRID_UNIT) -> GridPoint:
        """Snap arbitrary world coordinates to the nearest integer lattice point."""
        return cls(round(x / grid_unit), round(y / grid_unit))

    def translate(self, dgx: int, dgy: int) -> GridPoint:
        return GridPoint(self.gx + dgx, self.gy + dgy)

    def manhattan(self, other: GridPoint) -> int:
        return abs(self.gx - other.gx) + abs(self.gy - other.gy)


@dataclass(frozen=True)
class GridBBox:
    """Axis-aligned bounding box in integer lattice coordinates (inclusive-exclusive or closed keepout)."""

    gx1: int
    gy1: int
    gx2: int
    gy2: int

    def __post_init__(self) -> None:
        if self.gx1 > self.gx2 or self.gy1 > self.gy2:
            raise ValueError(f"Invalid GridBBox: ({self.gx1}, {self.gy1}, {self.gx2}, {self.gy2})")

    @property
    def width(self) -> int:
        return self.gx2 - self.gx1

    @property
    def height(self) -> int:
        return self.gy2 - self.gy1

    def overlaps(self, other: GridBBox) -> bool:
        """Return True iff two boxes have strictly positive area intersection."""
        return not (
            self.gx2 <= other.gx1
            or other.gx2 <= self.gx1
            or self.gy2 <= other.gy1
            or other.gy2 <= self.gy1
        )

    def expanded(self, margin: int) -> GridBBox:
        return GridBBox(self.gx1 - margin, self.gy1 - margin, self.gx2 + margin, self.gy2 + margin)

    def union(self, other: GridBBox) -> GridBBox:
        return GridBBox(
            min(self.gx1, other.gx1),
            min(self.gy1, other.gy1),
            max(self.gx2, other.gx2),
            max(self.gy2, other.gy2),
        )

    def to_world_bbox(self, grid_unit: int = GRID_UNIT) -> tuple[float, float, float, float]:
        return (
            float(self.gx1 * grid_unit),
            float(self.gy1 * grid_unit),
            float(self.gx2 * grid_unit),
            float(self.gy2 * grid_unit),
        )


def snap_to_grid(value: float, grid_unit: int = GRID_UNIT) -> float:
    """Snap a scalar world coordinate to the nearest integer multiple of grid_unit."""
    return float(round(value / grid_unit) * grid_unit)


def is_on_grid(value: float, grid_unit: int = GRID_UNIT, tol: float = 1e-6) -> bool:
    """Return True if value lies on the discrete integer lattice g * Z."""
    return abs(value - snap_to_grid(value, grid_unit)) <= tol
