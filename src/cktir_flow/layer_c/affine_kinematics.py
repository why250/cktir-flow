"""Layer C: Parametric affine kinematic coupling p(q) = A*q + b for mirror & bias-row invariants."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from cktir.model import Module

from ..config import GRID_UNIT
from ..layer_a import snap_to_grid
from ..layer_a.primitives import SymbolRender
from ..layer_b.snapshot import SymmetryPair
from .slot_actions import bboxes_overlap, rerender_shifted_symbol


@dataclass(frozen=True)
class AffineDofSpec:
    """Descriptor for a single independent kinematic degree of freedom in vector q."""

    dof_index: int
    name: str
    kind: str  # "x_free" | "x_axis" | "x_half_sep" | "y_free" | "y_row"
    initial_value: float
    lower_bound: float
    upper_bound: float
    coupled_refs: tuple[str, ...]


@dataclass(frozen=True)
class AffineInvariantReport:
    """Verification report checking exact algebraic invariants on a placement."""

    passed: bool
    max_mirror_y_skew: float
    max_mirror_axis_skew: float
    max_bias_row_y_skew: float
    mirror_pairs_checked: int
    bias_rows_checked: int


@dataclass(frozen=True)
class AffineKinematicSystem:
    """Linear-algebraic manifold p(q) = A @ q + b over 2D device center coordinates.

    For N ordered devices, coordinate vector p has length 2*N ordered as
    ``[x_0, y_0, x_1, y_1, ..., x_{N-1}, y_{N-1}]``.
    Every valid reduced-DOF vector ``q`` of length M <= 2*N maps onto ``p = A @ q + b``,
    strictly preserving:
    - Mirror pair reflection: ``x_L = x_axis - d``, ``x_R = x_axis + d``, ``y_L = y_R``.
    - Common-gate bias rows: ``y_i = y_row`` for all MOSFETs sharing a non-rail gate net.
    """

    device_order: tuple[str, ...]
    A: np.ndarray  # shape (2*N, M)
    b: np.ndarray  # shape (2*N,)
    q0: np.ndarray  # shape (M,)
    dofs: tuple[AffineDofSpec, ...]
    mirror_pairs: tuple[tuple[str, str], ...]
    bias_rows: tuple[tuple[str, ...], ...]

    @property
    def num_devices(self) -> int:
        return len(self.device_order)

    @property
    def num_dofs(self) -> int:
        return int(self.A.shape[1])

    def evaluate(self, q: np.ndarray | Sequence[float]) -> dict[str, tuple[float, float]]:
        """Evaluate exact device center positions p(q) = A @ q + b."""
        q_vec = np.asarray(q, dtype=float)
        if q_vec.shape != (self.num_dofs,):
            raise ValueError(f"Expected q shape ({self.num_dofs},), got {q_vec.shape}")
        p = self.A @ q_vec + self.b
        return {
            ref: (float(p[2 * i]), float(p[2 * i + 1]))
            for i, ref in enumerate(self.device_order)
        }

    def project_positions(
        self,
        target_positions: Mapping[str, tuple[float, float]],
        *,
        grid_unit: int = GRID_UNIT,
        snap_q: bool = True,
    ) -> tuple[np.ndarray, dict[str, tuple[float, float]]]:
        """Project arbitrary 2D target positions onto the exact affine invariant manifold.

        Solves ``min_q ||A q + b - p_target||_2^2`` via deterministic least squares, clamps
        each DOF to its kinematic bounds (e.g., ``d >= d_min`` for mirror half-separation),
        and optionally snaps ``q`` to the discrete integer grid lattice.
        """
        p_target = np.zeros(2 * self.num_devices, dtype=float)
        base_pos = self.evaluate(self.q0)
        for i, ref in enumerate(self.device_order):
            tx, ty = target_positions.get(ref, base_pos[ref])
            p_target[2 * i] = float(tx)
            p_target[2 * i + 1] = float(ty)

        rhs = p_target - self.b
        q_ls, *_ = np.linalg.lstsq(self.A, rhs, rcond=None)
        q_out = q_ls.copy()
        for spec in self.dofs:
            val = float(q_out[spec.dof_index])
            if snap_q and grid_unit > 0:
                val = snap_to_grid(val, grid_unit)
            val = max(spec.lower_bound, min(spec.upper_bound, val))
            q_out[spec.dof_index] = val

        return q_out, self.evaluate(q_out)

    def verify_invariants(
        self,
        positions: Mapping[str, tuple[float, float]],
        *,
        tol: float = 1e-3,
    ) -> AffineInvariantReport:
        """Verify that mirror Y-equality, mirror axis symmetry, and bias-row Y-equality hold."""
        max_my = 0.0
        max_axis = 0.0
        axis_centers: list[float] = []
        for left_ref, right_ref in self.mirror_pairs:
            if left_ref not in positions or right_ref not in positions:
                continue
            lx, ly = positions[left_ref]
            rx, ry = positions[right_ref]
            max_my = max(max_my, abs(ly - ry))
            axis_centers.append(0.5 * (lx + rx))
            if rx < lx - tol:
                max_axis = max(max_axis, lx - rx)

        max_by = 0.0
        for row in self.bias_rows:
            ys = [positions[r][1] for r in row if r in positions]
            if len(ys) >= 2:
                max_by = max(max_by, max(ys) - min(ys))

        passed = max_my <= tol and max_axis <= tol and max_by <= tol
        return AffineInvariantReport(
            passed=passed,
            max_mirror_y_skew=round(max_my, 6),
            max_mirror_axis_skew=round(max_axis, 6),
            max_bias_row_y_skew=round(max_by, 6),
            mirror_pairs_checked=len(self.mirror_pairs),
            bias_rows_checked=len(self.bias_rows),
        )


def _center_xy(sym: SymbolRender) -> tuple[float, float]:
    return (0.5 * (sym.bbox[0] + sym.bbox[2]), 0.5 * (sym.bbox[1] + sym.bbox[3]))


def _detect_common_gate_bias_rows(
    module: Module,
    active_refs: set[str],
    all_rails: set[str],
) -> list[tuple[str, ...]]:
    """Find groups of >= 2 MOSFETs of the same channel polarity sharing a non-rail gate net."""
    buckets: dict[tuple[str, str], list[str]] = defaultdict(list)
    for ref in sorted(active_refs):
        dev = module.devices.get(ref)
        if dev is None:
            continue
        kind = dev.kind.lower()
        if kind not in ("nmos", "pmos"):
            continue
        g_net = dev.pins.get("G", "")
        if g_net and g_net not in all_rails:
            buckets[(kind, g_net)].append(ref)
    return [tuple(sorted(refs)) for _, refs in sorted(buckets.items()) if len(refs) >= 2]


def build_affine_kinematic_system(
    module: Module,
    placed_devs: Mapping[str, SymbolRender],
    symmetry_pairs: Sequence[SymmetryPair] = (),
    all_rails: Collection[str] = (),
    *,
    min_pair_half_sep: float = 2.0 * GRID_UNIT,
    include_bias_rows: bool = True,
) -> AffineKinematicSystem:
    """Build exact parametric affine manifold p(q) = A*q + b for placed devices.

    Coupling rules:
    1. Disjoint horizontal mirror pairs ``(L, R)`` share an axis DOF ``x_axis`` and
       half-separation DOF ``d >= min_pair_half_sep``:
       ``x_L = x_axis - d``, ``x_R = x_axis + d``, and share a common Y-row.
    2. Common-gate MOSFET bias groups share a single Y-row DOF ``y_row``.
    3. Overlapping Y-equality constraints are merged via deterministic Union-Find so
       ``A`` always has full column rank and zero conflicting equations.
    """
    device_order = tuple(sorted(placed_devs.keys()))
    n = len(device_order)
    ref_to_idx = {ref: i for i, ref in enumerate(device_order)}
    centers = {ref: _center_xy(placed_devs[ref]) for ref in device_order}
    rails_set = set(all_rails)

    # 1. Select disjoint mirror pairs (ordered left-to-right by current X)
    claimed_x: set[str] = set()
    mirror_pairs: list[tuple[str, str]] = []
    for sp in symmetry_pairs:
        a, b = sp.left_ref, sp.right_ref
        if a not in ref_to_idx or b not in ref_to_idx or a == b:
            continue
        if a in claimed_x or b in claimed_x:
            continue
        xa, xb = centers[a][0], centers[b][0]
        left_r, right_r = (a, b) if (xa < xb or (abs(xa - xb) < 1e-6 and a < b)) else (b, a)
        claimed_x.add(left_r)
        claimed_x.add(right_r)
        mirror_pairs.append((left_r, right_r))

    # 2. Detect common-gate bias rows
    bias_rows: list[tuple[str, ...]] = (
        _detect_common_gate_bias_rows(module, set(device_order), rails_set)
        if include_bias_rows
        else []
    )

    # 3. Merge Y-equality classes via Union-Find (mirror pairs + common-gate bias rows)
    y_parent: dict[str, str] = {ref: ref for ref in device_order}

    def _find(r: str) -> str:
        while y_parent[r] != r:
            y_parent[r] = y_parent[y_parent[r]]
            r = y_parent[r]
        return r

    def _union(r1: str, r2: str) -> None:
        p1, p2 = _find(r1), _find(r2)
        if p1 != p2:
            if p1 < p2:
                y_parent[p2] = p1
            else:
                y_parent[p1] = p2

    for left_r, right_r in mirror_pairs:
        _union(left_r, right_r)
    for row in bias_rows:
        for r in row[1:]:
            _union(row[0], r)

    y_groups: dict[str, list[str]] = defaultdict(list)
    for ref in device_order:
        y_groups[_find(ref)].append(ref)

    # 4. Assemble columns of A, offset b, initial q0, and DOF metadata
    cols: list[np.ndarray] = []
    q0_list: list[float] = []
    dofs: list[AffineDofSpec] = []
    b = np.zeros(2 * n, dtype=float)
    big_bound = 1e5

    def _add_dof(
        col: np.ndarray,
        name: str,
        kind: str,
        init_val: float,
        lb: float,
        ub: float,
        refs: tuple[str, ...],
    ) -> None:
        idx = len(cols)
        cols.append(col)
        q0_list.append(float(init_val))
        dofs.append(
            AffineDofSpec(
                dof_index=idx,
                name=name,
                kind=kind,
                initial_value=float(init_val),
                lower_bound=float(lb),
                upper_bound=float(ub),
                coupled_refs=refs,
            )
        )

    # X DOFs for mirror pairs: x_L = x_axis - d, x_R = x_axis + d
    for left_r, right_r in mirror_pairs:
        il, ir = ref_to_idx[left_r], ref_to_idx[right_r]
        xl, xr = centers[left_r][0], centers[right_r][0]
        x_axis = 0.5 * (xl + xr)
        half_sep = max(min_pair_half_sep, 0.5 * abs(xr - xl))

        col_axis = np.zeros(2 * n, dtype=float)
        col_axis[2 * il] = 1.0
        col_axis[2 * ir] = 1.0
        _add_dof(col_axis, f"x_axis:{left_r}_{right_r}", "x_axis", x_axis, -big_bound, big_bound, (left_r, right_r))

        col_sep = np.zeros(2 * n, dtype=float)
        col_sep[2 * il] = -1.0
        col_sep[2 * ir] = 1.0
        _add_dof(col_sep, f"x_sep:{left_r}_{right_r}", "x_half_sep", half_sep, min_pair_half_sep, big_bound, (left_r, right_r))

    # Free X DOFs for unpaired devices
    for ref in device_order:
        if ref in claimed_x:
            continue
        i = ref_to_idx[ref]
        col = np.zeros(2 * n, dtype=float)
        col[2 * i] = 1.0
        _add_dof(col, f"x:{ref}", "x_free", centers[ref][0], -big_bound, big_bound, (ref,))

    # Y DOFs for merged Y-equality groups
    for root in sorted(y_groups):
        members = tuple(sorted(y_groups[root]))
        avg_y = sum(centers[r][1] for r in members) / len(members)
        col = np.zeros(2 * n, dtype=float)
        for r in members:
            col[2 * ref_to_idx[r] + 1] = 1.0
        kind = "y_row" if len(members) >= 2 else "y_free"
        name = f"y_row:{'_'.join(members)}" if len(members) >= 2 else f"y:{members[0]}"
        _add_dof(col, name, kind, avg_y, -big_bound, big_bound, members)

    A = np.column_stack(cols) if cols else np.zeros((2 * n, 0), dtype=float)
    q0 = np.asarray(q0_list, dtype=float)
    return AffineKinematicSystem(
        device_order=device_order,
        A=A,
        b=b,
        q0=q0,
        dofs=tuple(dofs),
        mirror_pairs=tuple(mirror_pairs),
        bias_rows=tuple(bias_rows),
    )


def enforce_affine_invariants(
    module: Module,
    placed_devs: Mapping[str, SymbolRender],
    symmetry_pairs: Sequence[SymmetryPair] = (),
    all_rails: Collection[str] = (),
    *,
    grid_unit: int = GRID_UNIT,
) -> tuple[dict[str, SymbolRender], AffineKinematicSystem, AffineInvariantReport]:
    """Project an existing placement onto the affine mirror/bias-row manifold safely.

    Commits the projected coordinates only if zero symbol bounding-box overlaps are created;
    otherwise returns the original placement unchanged alongside the diagnostic report.
    """
    system = build_affine_kinematic_system(
        module, placed_devs, symmetry_pairs, all_rails
    )
    if not placed_devs or (not system.mirror_pairs and not system.bias_rows):
        centers = {r: _center_xy(s) for r, s in placed_devs.items()}
        return dict(placed_devs), system, system.verify_invariants(centers)

    target = {r: _center_xy(s) for r, s in placed_devs.items()}
    _, projected = system.project_positions(target, grid_unit=grid_unit, snap_q=True)

    cand: dict[str, SymbolRender] = {}
    for ref, old_sym in placed_devs.items():
        nx, ny = projected[ref]
        cand[ref] = rerender_shifted_symbol(module.devices[ref], old_sym, nx, ny)

    refs = sorted(cand)
    has_overlap = any(
        bboxes_overlap(cand[refs[i]].bbox, cand[refs[j]].bbox)
        for i in range(len(refs))
        for j in range(i + 1, len(refs))
    )
    if has_overlap:
        return dict(placed_devs), system, system.verify_invariants(target)

    final_centers = {r: _center_xy(s) for r, s in cand.items()}
    return cand, system, system.verify_invariants(final_centers)


__all__ = [
    "AffineDofSpec",
    "AffineInvariantReport",
    "AffineKinematicSystem",
    "build_affine_kinematic_system",
    "enforce_affine_invariants",
]
