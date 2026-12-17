"""Layer D — Universal MOSFET current-mirror / cascode gate-orientation audit."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence

from cktir.model import Module

from ..layer_a.primitives import SymbolRender


def _center_xy(sym: SymbolRender) -> tuple[float, float]:
    x1, y1, x2, y2 = sym.bbox
    return (x1 + x2) * 0.5, (y1 + y2) * 0.5


def audit_mirror_gate_orientation(
    module: Module,
    placed_devs: Mapping[str, SymbolRender],
    power_rails: Collection[str],
    ground_rails: Collection[str],
    sym_pairs: Sequence[tuple[str, str]] = (),
    *,
    band_tol_y: float = 45.0,
) -> tuple[str, ...]:
    """Flag horizontally paired shared-gate MOSFETs whose gates face outward away from each other.

    In ``cktir-flow`` Layer A (``render_device_symbol``), ``flip_x=False`` (R0) places Gate on the
    LEFT (``gx < cx``) and ``flip_x=True`` (MY) places Gate on the RIGHT (``gx > cx``). For a
    shared-gate current mirror or cascode pair placed side-by-side (``cx_left < cx_right``),
    both gates should face inward (``gx_left > cx_left`` and ``gx_right < cx_right``).
    """
    all_rails = {r.upper() for r in (*power_rails, *ground_rails)}
    candidate_pairs: list[tuple[str, str]] = []
    seen_pairs: set[frozenset[str]] = set()

    for a, b in sym_pairs:
        if a != b and a in module.devices and b in module.devices:
            key = frozenset((a, b))
            if key not in seen_pairs:
                seen_pairs.add(key)
                candidate_pairs.append((a, b))

    # Also auto-detect exact 2-device same-polarity shared-gate bands when sym_pairs is omitted
    by_kind_gate: dict[tuple[str, str], list[str]] = defaultdict(list)
    for ref, dev in sorted(module.devices.items()):
        if dev.kind not in ("nmos", "pmos") or ref not in placed_devs:
            continue
        gate = (dev.pins.get("G") or "").strip()
        if not gate or gate.upper() in all_rails:
            continue
        by_kind_gate[(dev.kind, gate)].append(ref)

    for (_kind, _gate), refs in sorted(by_kind_gate.items()):
        if len(refs) == 2:
            key = frozenset(refs)
            if key not in seen_pairs:
                seen_pairs.add(key)
                candidate_pairs.append((refs[0], refs[1]))

    violations: list[str] = []
    for a, b in candidate_pairs:
        if a not in placed_devs or b not in placed_devs:
            continue
        da, db = module.devices[a], module.devices[b]
        if da.kind not in ("nmos", "pmos") or da.kind != db.kind:
            continue
        ga = (da.pins.get("G") or "").strip()
        gb = (db.pins.get("G") or "").strip()
        if not ga or ga != gb or ga.upper() in all_rails:
            continue
        sa, sb = placed_devs[a], placed_devs[b]
        if "G" not in sa.pins or "G" not in sb.pins:
            continue
        cxa, cya = _center_xy(sa)
        cxb, cyb = _center_xy(sb)
        if abs(cya - cyb) > band_tol_y or abs(cxa - cxb) < 10.0:
            continue
        if cxa <= cxb:
            left_ref, right_ref = a, b
            left_sym, right_sym = sa, sb
            left_cx, right_cx = cxa, cxb
        else:
            left_ref, right_ref = b, a
            left_sym, right_sym = sb, sa
            left_cx, right_cx = cxb, cxa
        left_gx = left_sym.pins["G"][0]
        right_gx = right_sym.pins["G"][0]
        if left_gx < left_cx and right_gx > right_cx:
            violations.append(f"{left_ref}/{right_ref}({ga})")

    return tuple(sorted(violations))


__all__ = ["audit_mirror_gate_orientation"]
