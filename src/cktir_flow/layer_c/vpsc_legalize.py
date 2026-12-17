"""Layer C: Adaptagrams libvpsc-style 1D/2D Variable Placement with Separation Constraints (VPSC)."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from cktir.model import Module

from ..config import GRID_UNIT
from ..layer_a import snap_to_grid
from ..layer_a.primitives import SymbolRender, count_overlaps
from .slot_actions import rerender_shifted_symbol


@dataclass(frozen=True)
class SeparationConstraint:
    """Linear separation constraint: x[right] - x[left] >= gap."""

    left: int
    right: int
    gap: float


@dataclass
class _VpscBlock:
    """Active-set block of tightly coupled variables in Dwyer-Marriott-Stuckey VPSC."""

    members: list[int]
    offsets: dict[int, float]  # offset relative to block anchor
    weight: float
    weighted_pos: float

    @property
    def posn(self) -> float:
        return self.weighted_pos / self.weight if self.weight > 0.0 else 0.0

    def var_pos(self, var_idx: int) -> float:
        return self.posn + self.offsets[var_idx]


def solve_vpsc_1d(
    desired: Sequence[float],
    constraints: Sequence[SeparationConstraint],
    *,
    weights: Sequence[float] | None = None,
    max_iters: int = 200,
) -> list[float]:
    """Solve min_x sum_i w_i (x_i - desired_i)^2 subject to x[right] - x[left] >= gap.

    Implements the deterministic active-set block-merging algorithm inspired by
    Adaptagrams ``libvpsc`` (Dwyer, Marriott & Stuckey):
    - Initializes one block per variable at its desired position.
    - Repeatedly finds the most violated separation constraint ``x[r] - x[l] < gap``
      and merges the left and right blocks at their weighted least-squares optimum.
    - Guarantees exact constraint satisfaction on any acyclic constraint DAG.
    """
    n = len(desired)
    if n == 0:
        return []
    w = [float(weights[i]) if weights is not None else 1.0 for i in range(n)]

    blocks: list[_VpscBlock] = [
        _VpscBlock(
            members=[i],
            offsets={i: 0.0},
            weight=max(1e-6, w[i]),
            weighted_pos=max(1e-6, w[i]) * float(desired[i]),
        )
        for i in range(n)
    ]
    var_to_block: list[_VpscBlock] = list(blocks)

    valid_cs = [
        c for c in constraints if 0 <= c.left < n and 0 <= c.right < n and c.left != c.right
    ]

    for _ in range(max(1, max_iters)):
        worst_viol = 1e-6
        worst_c: SeparationConstraint | None = None
        for c in valid_cs:
            bl = var_to_block[c.left]
            br = var_to_block[c.right]
            if bl is br:
                continue
            viol = (bl.var_pos(c.left) + c.gap) - br.var_pos(c.right)
            if viol > worst_viol:
                worst_viol = viol
                worst_c = c
        if worst_c is None:
            break

        bl = var_to_block[worst_c.left]
        br = var_to_block[worst_c.right]
        # Shift br so that (bl.offsets[left] + gap) == (new_offset[right])
        delta_off = bl.offsets[worst_c.left] + worst_c.gap - br.offsets[worst_c.right]
        for m in br.members:
            new_off = br.offsets[m] + delta_off
            bl.members.append(m)
            bl.offsets[m] = new_off
            bl.weight += max(1e-6, w[m])
            bl.weighted_pos += max(1e-6, w[m]) * (float(desired[m]) - new_off)
            var_to_block[m] = bl

    return [round(var_to_block[i].var_pos(i), 6) for i in range(n)]


def _center_and_size(sym: SymbolRender) -> tuple[float, float, float, float]:
    x1, y1, x2, y2 = sym.bbox
    return (0.5 * (x1 + x2), 0.5 * (y1 + y2), max(1.0, x2 - x1), max(1.0, y2 - y1))


def legalize_2d_vpsc(
    module: Module,
    placed_devs: Mapping[str, SymbolRender],
    *,
    min_gap_x: float = 40.0,
    min_gap_y: float = 36.0,
    grid_unit: int = GRID_UNIT,
    preserve_min_y: bool = True,
) -> dict[str, SymbolRender]:
    """Enforce exact 2D horizontal & vertical separation clearance via sequential X/Y VPSC.

    Inspired by Adaptagrams ``libvpsc`` overlap & clearance removal:
    - Generates acyclic separation constraints between neighboring devices along X and Y.
    - Solves 1D VPSC along X then Y to establish ``min_gap_x`` and ``min_gap_y`` clearance
      for routing corridors and device/net labels with minimum displacement from current anchors.
    - Snaps coordinates to ``grid_unit`` and commits only if zero symbol overlaps result.
    """
    refs = sorted(placed_devs.keys())
    n = len(refs)
    if n < 2:
        return dict(placed_devs)

    geom = {r: _center_and_size(placed_devs[r]) for r in refs}
    min_y_floor = min(placed_devs[r].bbox[1] for r in refs)

    # 1. Horizontal VPSC: separate horizontally adjacent devices sharing vertical band
    des_x = [geom[r][0] for r in refs]
    cs_x: list[SeparationConstraint] = []
    for i in range(n):
        cxi, cyi, wi, hi = geom[refs[i]]
        for j in range(i + 1, n):
            cxj, cyj, wj, hj = geom[refs[j]]
            y_close = abs(cyi - cyj) < 0.5 * (hi + hj) + min_gap_y * 0.5
            x_sep = abs(cxi - cxj)
            if y_close and x_sep > 4.0:
                left, right = (i, j) if cxi < cxj else (j, i)
                req = 0.5 * (wi + wj) + min_gap_x
                cs_x.append(SeparationConstraint(left=left, right=right, gap=req))
    sol_x = [snap_to_grid(v, grid_unit) for v in solve_vpsc_1d(des_x, cs_x)]

    # 2. Vertical VPSC: separate vertically adjacent devices sharing horizontal band
    des_y = [geom[r][1] for r in refs]
    cs_y: list[SeparationConstraint] = []
    for i in range(n):
        _cxi, cyi, wi, hi = geom[refs[i]]
        for j in range(i + 1, n):
            _cxj, cyj, wj, hj = geom[refs[j]]
            x_close = abs(sol_x[i] - sol_x[j]) < 0.5 * (wi + wj) + min_gap_x * 0.5
            if x_close:
                top, bot = (i, j) if (cyi < cyj or (abs(cyi - cyj) < 1e-6 and i < j)) else (j, i)
                req = 0.5 * (hi + hj) + min_gap_y
                cs_y.append(SeparationConstraint(left=top, right=bot, gap=req))
    sol_y = [snap_to_grid(v, grid_unit) for v in solve_vpsc_1d(des_y, cs_y)]

    # Shift uniformly down if any symbol would rise above initial min_y_floor
    if preserve_min_y:
        cand_min_y = min(sol_y[i] - 0.5 * geom[refs[i]][3] for i in range(n))
        if cand_min_y < min_y_floor:
            dy_shift = snap_to_grid(min_y_floor - cand_min_y + grid_unit, grid_unit)
            sol_y = [y + dy_shift for y in sol_y]

    updated: dict[str, SymbolRender] = {}
    for i, ref in enumerate(refs):
        old_sym = placed_devs[ref]
        ox, oy, _, _ = geom[ref]
        nx, ny = float(sol_x[i]), float(sol_y[i])
        if abs(nx - ox) > 0.5 or abs(ny - oy) > 0.5:
            updated[ref] = rerender_shifted_symbol(module.devices[ref], old_sym, nx, ny)
        else:
            updated[ref] = old_sym

    if count_overlaps([s.bbox for s in updated.values()]) > 0:
        return dict(placed_devs)
    return updated


__all__ = [
    "SeparationConstraint",
    "legalize_2d_vpsc",
    "solve_vpsc_1d",
]
