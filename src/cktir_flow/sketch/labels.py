"""Mathematical <tspan> identifier typesetting and unified obstacle-aware label solver."""
from __future__ import annotations

import math
import re
from collections.abc import Collection, Mapping
from typing import Literal

from .style import TEXTBOOK_STYLE, measure_math_label, measure_text_width
from .style import format_math_text_svg as _style_format_math_text_svg
from .types import BBox, LabelPlacement, PlacedSketchElement, Segment, SketchGeometryLock

LabelRole = Literal["device", "net", "power", "port"]
Anchor = Literal["start", "middle", "end"]
_DEV_SPLIT_RE = re.compile(r"^([A-Za-z]+)([0-9].*)$")
_DEV_CLASS_PREFIXES = frozenset("MQRCLDVI")
_SIG_QTY_PREFIXES = frozenset("vViI")
_FALLBACK_NUDGES: tuple[tuple[int, int], ...] = (
    (0, -10), (0, 10), (-10, 0), (10, 0),
    (-10, -10), (10, -10), (-10, 10), (10, 10),
    (0, -18), (0, 18), (-18, 0), (18, 0),
    (0, -24), (0, 24), (-24, 0), (24, 0),
    (-24, -14), (24, -14), (-24, 14), (24, 14),
    (0, -28), (0, 28), (-36, 0), (36, 0), (0, -36), (0, 36), (-48, 0), (48, 0),
)


def split_math_identifier(raw: str, role: LabelRole) -> tuple[str, str]:
    """Split ``raw`` into ``(stem, subscript)`` while preserving non-device characters verbatim.

    Character-Preservation Invariant: for ``net``, ``power``, and ``port`` roles,
    ``raw.replace('_', '') == (stem + subscript).replace('_', '')`` always holds.
    """
    text = raw.strip()
    if not text:
        return ("", "")
    if role == "device":
        if len(text) >= 3 and text[0] in ("X", "x") and text[1] in _DEV_CLASS_PREFIXES and (text[1] == "M" or text[2].isdigit()):
            text = text[1:]
        if "_" in text:
            stem, sub = text.split("_", 1)
            return (stem, sub.replace("_", ""))
        if len(text) >= 2 and (text[0].upper() in _DEV_CLASS_PREFIXES or text[0] in ("X", "x")):
            return (text[0], text[1:])
        m = _DEV_SPLIT_RE.match(text)
        if m:
            return (m.group(1), m.group(2))
        return (text, "")

    if "_" in text:
        stem, sub = text.split("_", 1)
        return (stem, sub.replace("_", ""))
    if len(text) >= 2 and text[0] in _SIG_QTY_PREFIXES:
        return (text[0], text[1:])
    m = _DEV_SPLIT_RE.match(text)
    if m:
        return (m.group(1), m.group(2))
    return (text, "")


def format_math_text_svg(
    raw: str,
    role: LabelRole,
    *,
    x: int,
    y: int,
    anchor: Anchor = "start",
    data_attr: str = "",
) -> str:
    """Render ``raw`` as renderer-invariant bold italic stem + bold upright subscript SVG ``<text>``."""
    stem, sub = split_math_identifier(raw, role)
    return _style_format_math_text_svg(raw, stem, sub, x=x, y=y, anchor=anchor, data_attr=data_attr, style=TEXTBOOK_STYLE)


def _est_bbox(raw: str, role: LabelRole, x: int, y: int, anchor: Anchor, *, value_text: str = "") -> BBox:
    stem, sub = split_math_identifier(raw, role)
    _, _, total_w = measure_math_label(stem, sub, style=TEXTBOOK_STYLE)
    if value_text:
        total_w = max(total_w, measure_text_width(value_text, TEXTBOOK_STYLE.value_font_size))
    w = max(8, int(math.ceil(total_w)))
    ascent = int(math.ceil(TEXTBOOK_STYLE.font_size * 0.9))
    descent = int(math.ceil(TEXTBOOK_STYLE.font_size * 0.38)) + (14 if value_text else 0)
    x1 = x if anchor == "start" else (x - w // 2 if anchor == "middle" else x - w)
    return (x1, y - ascent, x1 + w, y + descent)


def _boxes_overlap(a: BBox, b: BBox, *, pad: int = 0) -> bool:
    return a[0] - pad < b[2] and b[0] < a[2] + pad and a[1] - pad < b[3] and b[1] < a[3] + pad


def _seg_hits_box(seg: Segment, box: BBox, *, pad: int = 0) -> bool:
    sx1, sy1, sx2, sy2 = min(seg[0], seg[2]), min(seg[1], seg[3]), max(seg[0], seg[2]), max(seg[1], seg[3])
    return sx1 <= box[2] + pad and box[0] - pad <= sx2 and sy1 <= box[3] + pad and box[1] - pad <= sy2


def _collect_obstacles(
    lock: SketchGeometryLock, pnets: frozenset[str],
) -> tuple[list[Segment], list[BBox], list[BBox]]:
    all_segs: list[Segment] = [s for _, segs in lock.wires for s in segs]
    all_segs.extend((a[0], a[1], b[0], b[1]) for _, a, b in lock.stubs)
    all_segs.extend((m.anchor[0], m.anchor[1], m.tip[0], m.tip[1]) for m in lock.markers if m.role != "no_connect")
    all_segs.extend((r.x_span[0], r.y, r.x_span[1], r.y) for r in lock.rails)
    keepouts: list[BBox] = [e.keepout for e in lock.elements]
    for r in lock.rails:
        keepouts.append((r.marker_x - 9, r.y - 2, r.marker_x + 9, r.y + 14 if r.role == "ground" else r.y + 2))
    for m in lock.markers:
        tx, ty = m.tip
        if m.role == "no_connect":
            keepouts.append((tx - 4, ty - 4, tx + 4, ty + 4))
        else:
            keepouts.append((tx - 9, ty - 2, tx + 9, ty + (12 if m.role == "ground" else 2)))
    for net, _, (tx, ty) in lock.stubs:
        if net in pnets:
            keepouts.append((tx - 4, ty - 4, tx + 4, ty + 4))
    junc_boxes = [(px - 4, py - 4, px + 4, py + 4) for _, (px, py) in lock.junctions]
    return all_segs, keepouts, junc_boxes


def count_label_collisions(
    lock: SketchGeometryLock,
    labels: tuple[LabelPlacement, ...],
    *,
    port_nets: Collection[str] | None = None,
    min_gap: int = 0,
) -> tuple[int, int]:
    """Return ``(label_label_overlaps, label_wire_or_keepout_hits)`` strictly read-only."""
    all_segs, keepouts, _ = _collect_obstacles(lock, frozenset(port_nets) if port_nets else frozenset())
    ll_overlaps = sum(
        1 for i, a in enumerate(labels) for b in labels[i + 1 :] if _boxes_overlap(a.bbox, b.bbox, pad=min_gap)
    )
    lw_hits = sum(
        1 for lb in labels
        if any(_seg_hits_box(s, lb.bbox) for s in all_segs) or any(_boxes_overlap(kb, lb.bbox) for kb in keepouts)
    )
    return (ll_overlaps, lw_hits)


def _device_slots(el: PlacedSketchElement, *, has_value: bool = False) -> list[tuple[str, int, int, Anchor]]:
    kx1, ky1, kx2, ky2 = el.keepout
    cy = (ky1 + ky2) // 2 + (0 if has_value else 4)
    cx = (kx1 + kx2) // 2
    top_y = ky1 - (20 if has_value else 6)
    bot_y = ky2 + 14
    if el.orient in ("R90", "R270"):
        return [("bottom", cx, bot_y, "middle"), ("top", cx, top_y, "middle"), ("outer", kx2 + 5, cy, "start"), ("inner", kx1 - 5, cy, "end")]
    if el.orient == "MY":
        return [("outer", kx1 - 5, cy, "end"), ("inner", kx2 + 5, cy, "start"), ("top", cx, top_y, "middle"), ("bottom", cx, bot_y, "middle")]
    return [("outer", kx2 + 5, cy, "start"), ("inner", kx1 - 5, cy, "end"), ("top", cx, top_y, "middle"), ("bottom", cx, bot_y, "middle")]


def _port_candidates(el: PlacedSketchElement) -> list[tuple[int, int, Anchor]]:
    if el.orient == "R0":
        return [(el.x - 7, el.y + 4, "end"), (el.x, el.y - 9, "middle"), (el.x, el.y + 16, "middle"), (el.x + 7, el.y + 4, "start")]
    return [(el.x + 7, el.y + 4, "start"), (el.x, el.y - 9, "middle"), (el.x, el.y + 16, "middle"), (el.x - 7, el.y + 4, "end")]


def _stub_candidates(ax: int, ay: int, tx: int, ty: int, *, is_port: bool = False) -> list[tuple[int, int, Anchor]]:
    hp, up, dn = (8, 9, 17) if is_port else (5, 6, 14)
    if tx < ax:
        return [(tx - hp, ty + 4, "end"), (tx, ty - up, "middle"), (tx, ty + dn, "middle"), (tx - hp, ty - up, "end")]
    if tx > ax:
        return [(tx + hp, ty + 4, "start"), (tx, ty - up, "middle"), (tx, ty + dn, "middle"), (tx + hp, ty - up, "start")]
    if ty < ay:
        return [(tx, ty - up, "middle"), (tx + hp, ty + 4, "start"), (tx - hp, ty + 4, "end")]
    return [(tx, ty + dn, "middle"), (tx + hp, ty + 4, "start"), (tx - hp, ty + 4, "end")]


def _marker_candidates(role: Literal["power", "ground"], tx: int, ty: int) -> list[tuple[int, int, Anchor]]:
    if role == "power":
        return [(tx, ty - 6, "middle"), (tx + 10, ty + 4, "start"), (tx - 10, ty + 4, "end"), (tx, ty - 14, "middle")]
    return [(tx + 10, ty + 8, "start"), (tx - 10, ty + 8, "end"), (tx, ty + 21, "middle"), (tx + 10, ty + 16, "start")]


def _route_candidates(mx: int, my: int) -> list[tuple[int, int, Anchor]]:
    return [(mx, my - 6, "middle"), (mx, my + 14, "middle"), (mx + 5, my + 4, "start"), (mx - 5, my + 4, "end"), (mx, my - 14, "middle")]


def _expand_candidates(cands: list[tuple[int, int, Anchor]]) -> list[tuple[int, int, Anchor]]:
    seen = set(cands)
    out: list[tuple[int, int, Anchor]] = []
    for dx, dy in _FALLBACK_NUDGES:
        for lx, ly, anc in cands:
            pt = (lx + dx, ly + dy, anc)
            if pt not in seen:
                seen.add(pt)
                out.append(pt)
    return out


def solve_cohort_labels(
    lock: SketchGeometryLock,
    *,
    device_values: Mapping[str, str] | None = None,
    port_nets: Collection[str] | None = None,
) -> tuple[LabelPlacement, ...]:
    """Place device, port, stub, route, rail, and marker labels without mutating lock geometry."""
    vals = device_values or {}
    pnets = frozenset(port_nets) if port_nets else frozenset()
    all_segs, keepouts, junc_boxes = _collect_obstacles(lock, pnets)
    stub_tip_boxes = [
        _est_bbox(net, "net", *(_stub_candidates(ax, ay, tx, ty, is_port=(net in pnets))[0]))
        for net, (ax, ay), (tx, ty) in lock.stubs
    ]

    placed_boxes: list[BBox] = []
    out: list[LabelPlacement] = []

    def _score(
        box: BBox, bias: int = 0, *, avoid_stub_tips: bool = False, extra_boxes: Collection[BBox] = (),
    ) -> int:
        cost = bias + sum(40 if _seg_hits_box(s, box) else 10 for s in all_segs if _seg_hits_box(s, box, pad=2))
        cost += sum(15 for jb in junc_boxes if _boxes_overlap(jb, box))
        cost += sum(50 if _boxes_overlap(pb, box) else 12 for pb in placed_boxes if _boxes_overlap(pb, box, pad=3))
        cost += sum(50 if _boxes_overlap(eb, box) else 12 for eb in extra_boxes if _boxes_overlap(eb, box, pad=3))
        cost += sum(45 if _boxes_overlap(kb, box) else 10 for kb in keepouts if _boxes_overlap(kb, box, pad=1))
        if avoid_stub_tips:
            cost += sum(16 for sb in stub_tip_boxes if _boxes_overlap(sb, box))
        return cost

    def _pick(
        owner: str, text: str, role: LabelRole, cands: list[tuple[int, int, Anchor]],
        *, value_text: str = "", avoid_stub_tips: bool = False, extra_boxes: Collection[BBox] = (),
    ) -> LabelPlacement | None:
        best_lp: LabelPlacement | None = None
        best_cost = 10**9
        for idx, (lx, ly, anc) in enumerate(cands):
            box = _est_bbox(text, role, lx, ly, anc, value_text=value_text)
            cost = _score(box, bias=idx, avoid_stub_tips=avoid_stub_tips, extra_boxes=extra_boxes)
            if cost < best_cost:
                best_cost = cost
                best_lp = LabelPlacement(owner, text, role, lx, ly, anc, box)
        if best_cost >= 10:
            for idx, (lx, ly, anc) in enumerate(_expand_candidates(cands)):
                box = _est_bbox(text, role, lx, ly, anc, value_text=value_text)
                cost = _score(box, bias=min(9, 4 + idx // max(1, len(cands) * 4)), avoid_stub_tips=avoid_stub_tips, extra_boxes=extra_boxes)
                if cost < best_cost:
                    best_cost = cost
                    best_lp = LabelPlacement(owner, text, role, lx, ly, anc, box)
        return best_lp

    devices = [e for e in lock.elements if e.kind.lower() not in ("port", "power", "ground", "vdd", "vss", "gnd")]
    cohorts: dict[str, list[PlacedSketchElement]] = {}
    for el in devices:
        cohorts.setdefault(el.cohort or f"solo:{el.ref}", []).append(el)

    for members in cohorts.values():
        slot_order = tuple(s[0] for s in _device_slots(members[0], has_value=members[0].ref in vals))
        best_choice: list[LabelPlacement] = []
        best_cost = 10**9
        for idx, sname in enumerate(slot_order):
            trial: list[LabelPlacement] = []
            trial_boxes: list[BBox] = []
            cost = idx
            for el in members:
                vtxt = vals.get(el.ref, "")
                _, lx, ly, anc = next(s for s in _device_slots(el, has_value=bool(vtxt)) if s[0] == sname)
                box = _est_bbox(el.ref, "device", lx, ly, anc, value_text=vtxt)
                cost += _score(box, avoid_stub_tips=True, extra_boxes=trial_boxes)
                trial.append(LabelPlacement(el.ref, el.ref, "device", lx, ly, anc, box))
                trial_boxes.append(box)
            if cost < best_cost:
                best_cost = cost
                best_choice = trial
        for i, (el, lp) in enumerate(zip(members, best_choice, strict=False)):
            peers = [other.bbox for j, other in enumerate(best_choice) if j != i]
            if _score(lp.bbox, avoid_stub_tips=True, extra_boxes=peers) >= 10:
                vtxt = vals.get(el.ref, "")
                cands = [(lx, ly, anc) for _, lx, ly, anc in _device_slots(el, has_value=bool(vtxt))]
                better = _pick(el.ref, el.ref, "device", cands, value_text=vtxt, avoid_stub_tips=True, extra_boxes=peers)
                if better is not None:
                    best_choice[i] = better
        out.extend(best_choice)
        placed_boxes.extend(lp.bbox for lp in best_choice)

    def _commit(owner: str, text: str, role: LabelRole, cands: list[tuple[int, int, Anchor]]) -> None:
        if (lp := _pick(owner, text, role, cands)) is not None:
            out.append(lp)
            placed_boxes.append(lp.bbox)

    for el in lock.elements:
        if el.kind.lower() == "port":
            _commit(f"port:{el.ref}", el.ref, "port", _port_candidates(el))

    for idx, (net, (ax, ay), (tx, ty)) in enumerate(lock.stubs):
        _commit(f"stub:{idx}", net, "net", _stub_candidates(ax, ay, tx, ty, is_port=(net in pnets)))

    for idx, (net, (mx, my)) in enumerate(lock.route_labels):
        _commit(f"route:{idx}", net, "net", _route_candidates(mx, my))

    ground_nets = {r.net for r in lock.rails if r.role == "ground"} | {m.net for m in lock.markers if m.role == "ground"}
    for idx, r in enumerate(lock.rails):
        if r.role == "ground" and len(ground_nets) == 1:
            continue
        cands = (
            [(r.x_span[1] + 8, r.y + 4, "start"), (r.marker_x, r.y - 8, "middle"), (r.marker_x + 12, r.y - 6, "start"), (r.marker_x - 12, r.y - 6, "end")]
            if r.role == "power"
            else [(r.marker_x, r.y + 24, "middle"), (r.x_span[1] + 8, r.y + 4, "start"), (r.marker_x + 12, r.y + 12, "start")]
        )
        _commit(f"rail:{idx}", r.net, "power", cands)

    for idx, m in enumerate(lock.markers):
        if m.role == "no_connect" or (m.role == "ground" and len(ground_nets) == 1):
            continue
        _commit(f"marker:{idx}", m.net, "power", _marker_candidates(m.role, m.tip[0], m.tip[1]))

    return tuple(out)
