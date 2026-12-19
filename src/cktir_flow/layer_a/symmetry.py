"""Layer A: Strict separation of geometric orientation group D4 and electrical pin-swap group."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from .grid import Direction

# Only ideal symmetric two-terminal passive devices permit electrical pin swapping (P <-> N).
SYMMETRIC_TWO_TERMINAL_KINDS: frozenset[str] = frozenset({"res", "cap", "ind"})


@dataclass(frozen=True)
class D4Transform:
    """Element of the dihedral symmetry group D4 acting purely on geometry.

    Action on local SVG coordinates (+x right, +y down):
    1. If ``mirror_x`` is True, reflect horizontally: (x, y) -> (-x, y).
    2. Rotate clockwise by ``90 * (rot90 % 4)`` degrees:
       each 90° CW step maps (x, y) -> (-y, x).

    Electrical invariant: D4Transform NEVER alters pin-name-to-net bindings.
    """

    rot90: int = 0
    mirror_x: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "rot90", self.rot90 % 4)

    def apply_vec(self, x: float, y: float) -> tuple[float, float]:
        """Transform a 2D local vector (x, y) under this D4 element."""
        rx = -x if self.mirror_x else x
        ry = y
        r = self.rot90
        if r == 0:
            return (rx, ry)
        if r == 1:
            return (-ry, rx)
        if r == 2:
            return (-rx, -ry)
        return (ry, -rx)

    def apply_normal(self, direction: Direction) -> Direction:
        """Transform an orthogonal outward pin normal under this D4 element."""
        nx, ny = self.apply_vec(float(direction.dx), float(direction.dy))
        key = (int(round(nx)), int(round(ny)))
        for d in Direction:
            if d.value == key:
                return d
        raise RuntimeError(f"Unexpected transformed normal: {key}")

    def compose(self, other: D4Transform) -> D4Transform:
        """Return self ∘ other (apply ``other`` first, then ``self``)."""
        # Test action on basis vectors e1=(1,0), e2=(0,1) to get exact canonical D4 element.
        e1 = self.apply_vec(*other.apply_vec(1.0, 0.0))
        e2 = self.apply_vec(*other.apply_vec(0.0, 1.0))
        for candidate in ALL_D4:
            if candidate.apply_vec(1.0, 0.0) == e1 and candidate.apply_vec(0.0, 1.0) == e2:
                return candidate
        raise RuntimeError("D4 closure violated")  # pragma: no cover

    def inverse(self) -> D4Transform:
        """Return the group inverse g^{-1} such that g ∘ g^{-1} == D4_IDENTITY."""
        if not self.mirror_x:
            return D4Transform(rot90=(-self.rot90) % 4, mirror_x=False)
        # Every reflection in D4 is an involution (order 2): (R^k M)^2 = I
        return self


D4_IDENTITY = D4Transform(rot90=0, mirror_x=False)
D4_ROT90 = D4Transform(rot90=1, mirror_x=False)
D4_ROT180 = D4Transform(rot90=2, mirror_x=False)
D4_ROT270 = D4Transform(rot90=3, mirror_x=False)
D4_FLIP_X = D4Transform(rot90=0, mirror_x=True)
D4_FLIP_X_ROT90 = D4Transform(rot90=1, mirror_x=True)
D4_FLIP_Y = D4Transform(rot90=2, mirror_x=True)
D4_FLIP_X_ROT270 = D4Transform(rot90=3, mirror_x=True)

ALL_D4: tuple[D4Transform, ...] = (
    D4_IDENTITY,
    D4_ROT90,
    D4_ROT180,
    D4_ROT270,
    D4_FLIP_X,
    D4_FLIP_X_ROT90,
    D4_FLIP_Y,
    D4_FLIP_X_ROT270,
)


class PinSwapGroup:
    """Electrical pin-permutation policy strictly separated from geometric D4."""

    @staticmethod
    def allows_swap(device_kind: str) -> bool:
        """Return True iff ``device_kind`` is an ideal symmetric 2-terminal passive."""
        return device_kind.lower() in SYMMETRIC_TWO_TERMINAL_KINDS

    @staticmethod
    def allowed_swaps(device_kind: str) -> tuple[dict[str, str], ...]:
        """Return all electrically valid pin permutations for ``device_kind``."""
        if PinSwapGroup.allows_swap(device_kind):
            return ({"P": "P", "N": "N"}, {"P": "N", "N": "P"})
        return ({},)

    @staticmethod
    def validate_swap(device_kind: str, swapped: bool) -> None:
        """Raise ValueError if a non-symmetric device requests electrical pin swapping."""
        if swapped and not PinSwapGroup.allows_swap(device_kind):
            raise ValueError(
                f"Electrical pin swap is forbidden for non-symmetric device kind '{device_kind}'. "
                f"Allowed kinds: {sorted(SYMMETRIC_TWO_TERMINAL_KINDS)}."
            )


def transform_pin_normals_d4(
    pin_normals: Mapping[str, Direction],
    transform: D4Transform,
) -> dict[str, Direction]:
    """Transform a pin-to-normal mapping under ``D4Transform`` while keeping pin names invariant."""
    return {pin: transform.apply_normal(direction) for pin, direction in pin_normals.items()}
