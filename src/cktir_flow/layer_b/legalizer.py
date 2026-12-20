"""Layer B — Level 2 deterministic placement legalizer for progressive grid overrides (G1)."""
from __future__ import annotations

from collections.abc import Mapping

from cktir.model import Module

from ..config import GRID_UNIT
from ..layer_a.primitives import SymbolRender, bboxes_overlap, rerender_symbol, symbol_center
from .semantic_plan import SemanticDeviceSlot

_MIN_COORD_FLOOR: float = 60.0
_MAX_SEARCH_RADIUS: int = 40


def _bbox_center(bbox: tuple[float, float, float, float]) -> tuple[float, float]:
    return ((bbox[0] + bbox[2]) / 2.0, (bbox[1] + bbox[3]) / 2.0)


def _pad_bbox(
    bbox: tuple[float, float, float, float],
    pad: float,
) -> tuple[float, float, float, float]:
    return (bbox[0] - pad, bbox[1] - pad, bbox[2] + pad, bbox[3] + pad)


def _shift_bbox(
    bbox: tuple[float, float, float, float],
    dx: float,
    dy: float,
) -> tuple[float, float, float, float]:
    return (bbox[0] + dx, bbox[1] + dy, bbox[2] + dx, bbox[3] + dy)


def _translate_symbol(
    sym: SymbolRender,
    dx: float,
    dy: float,
    *,
    ref: str,
    module: Module | None,
    slot_map: Mapping[str, SemanticDeviceSlot] | None,
) -> SymbolRender:
    """Shift a SymbolRender by (dx, dy), re-rendering natively when Module context is available."""
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return sym
    if module is not None and ref in module.devices:
        dev = module.devices[ref]
        cx0, cy0 = symbol_center(sym)
        slot = slot_map.get(ref) if slot_map is not None else None
        flip_x = slot.flip_x if slot is not None else sym.flip_x
        horizontal = slot.horizontal if slot is not None else sym.horizontal
        return rerender_symbol(
            dev,
            sym,
            cx=cx0 + dx,
            cy=cy0 + dy,
            flip_x=flip_x,
            horizontal=horizontal,
        )
    new_pins = {pname: (px + dx, py + dy) for pname, (px, py) in sym.pins.items()}
    new_bbox = _shift_bbox(sym.bbox, dx, dy)
    new_svg = f'  <g transform="translate({dx:.1f},{dy:.1f})">\n{sym.svg}\n  </g>'
    cx0, cy0 = symbol_center(sym)
    return SymbolRender(
        svg=new_svg,
        pins=new_pins,
        bbox=new_bbox,
        cx=cx0 + dx,
        cy=cy0 + dy,
        flip_x=sym.flip_x,
        horizontal=sym.horizontal,
        swap_pn=sym.swap_pn,
    )


def _iter_l1_diamond(max_radius: int) -> list[tuple[int, int]]:
    """Deterministic L1-ordered integer offset grid (ddx, ddy) starting at (0, 0)."""
    offsets: list[tuple[int, int]] = [(0, 0)]
    for r in range(1, max_radius + 1):
        ring: list[tuple[int, int]] = []
        for ddx in range(-r, r + 1):
            rem = r - abs(ddx)
            if rem == 0:
                ring.append((ddx, 0))
            else:
                ring.append((ddx, rem))
                ring.append((ddx, -rem))
        ring.sort(key=lambda item: (abs(item[1]), abs(item[0]), item[0], item[1]))
        offsets.extend(ring)
    return offsets


def legalize_override_placements(
    placed_devs: Mapping[str, SymbolRender],
    *,
    module: Module | None = None,
    slot_map: Mapping[str, SemanticDeviceSlot] | None = None,
    grid_unit: int = GRID_UNIT,
    min_clearance: int = 20,
) -> tuple[dict[str, SymbolRender], int]:
    """Resolve overlaps from Level 2 overrides with minimal L1 grid displacement.

    Guarantees ``count_overlaps(...) == 0`` and preserves ``grid_unit`` alignment
    relative to each device's starting position. Returns ``(legalized_devs, total_l1_steps)``
    where ``total_l1_steps`` is the sum of ``(|dx| + |dy|) // grid_unit`` across moved devices.
    """
    if not placed_devs:
        return {}, 0

    step = max(1, int(grid_unit))
    half_clear = max(0.0, float(min_clearance) / 2.0)

    ordered_refs = sorted(
        placed_devs.keys(),
        key=lambda r: (_bbox_center(placed_devs[r].bbox)[0], _bbox_center(placed_devs[r].bbox)[1], r),
    )

    legalized: dict[str, SymbolRender] = {}
    accepted_bboxes: list[tuple[float, float, float, float]] = []
    total_l1_steps = 0
    diamond = _iter_l1_diamond(_MAX_SEARCH_RADIUS)

    for ref in ordered_refs:
        sym = placed_devs[ref]
        chosen_offset: tuple[int, int] | None = None
        for clearance_try in (half_clear, 0.0):
            for ddx, ddy in diamond:
                cand_dx = float(ddx * step)
                cand_dy = float(ddy * step)
                cand_bb = _shift_bbox(sym.bbox, cand_dx, cand_dy)
                if cand_bb[0] < _MIN_COORD_FLOOR or cand_bb[1] < _MIN_COORD_FLOOR:
                    continue
                padded_cand = _pad_bbox(cand_bb, clearance_try) if clearance_try > 0.0 else cand_bb
                if not any(
                    bboxes_overlap(padded_cand, _pad_bbox(ab, clearance_try) if clearance_try > 0.0 else ab)
                    for ab in accepted_bboxes
                ):
                    chosen_offset = (ddx, ddy)
                    break
            if chosen_offset is not None:
                break

        if chosen_offset is None:
            max_x2 = max((b[2] for b in accepted_bboxes), default=_MIN_COORD_FLOOR)
            need_dx = max(0.0, max_x2 + max(float(min_clearance), float(step)) - sym.bbox[0])
            ddx_fb = int((need_dx + step - 1) // step)
            chosen_offset = (ddx_fb, 0)

        ddx, ddy = chosen_offset
        moved = _translate_symbol(
            sym,
            float(ddx * step),
            float(ddy * step),
            ref=ref,
            module=module,
            slot_map=slot_map,
        )
        legalized[ref] = moved
        accepted_bboxes.append(moved.bbox)
        total_l1_steps += abs(ddx) + abs(ddy)

    return legalized, total_l1_steps


__all__ = ["legalize_override_placements"]
