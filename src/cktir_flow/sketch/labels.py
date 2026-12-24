"""Mathematical <tspan> identifier typesetting and frozen-topology cohort label solver."""
from __future__ import annotations

import re
from typing import Literal
from xml.sax.saxutils import escape

from .types import BBox, LabelPlacement, PlacedSketchElement, Segment, SketchGeometryLock

LabelRole = Literal["device", "net", "power", "port"]
_DEV_SPLIT_RE = re.compile(r"^([A-Za-z]+)([0-9].*)$")


def split_math_identifier(raw: str, role: LabelRole) -> tuple[str, str]:
    """Split ``raw`` into ``(stem, subscript)`` while preserving non-device characters verbatim.

    Character-Preservation Invariant: for ``net``, ``power``, and ``port`` roles,
    ``raw.replace('_', '') == (stem + subscript).replace('_', '')`` always holds.
    """
    text = raw.strip()
    if not text:
        return ("", "")
    if role == "device":
        if len(text) >= 2 and text[0] in ("X", "x") and text[1].isalpha():
            text = text[1:]
        m = _DEV_SPLIT_RE.match(text)
        if m:
            return (m.group(1), m.group(2))
        if "_" in text:
            stem, sub = text.split("_", 1)
            return (stem, sub.replace("_", ""))
        return (text, "")

    if "_" in text:
        stem, sub = text.split("_", 1)
        return (stem, sub.replace("_", ""))
    if len(text) >= 2 and text[0].isalpha():
        return (text[0], text[1:])
    return (text, "")


def format_math_text_svg(
    raw: str,
    role: LabelRole,
    *,
    x: int,
    y: int,
    anchor: Literal["start", "middle", "end"] = "start",
    data_attr: str = "",
) -> str:
    """Render ``raw`` as italic stem + upright 0.75em <tspan> subscript SVG <text>."""
    stem, sub = split_math_identifier(raw, role)
    attr_s = f' {data_attr}="{escape(raw)}"' if data_attr else ""
    body = f'<tspan font-style="italic">{escape(stem)}</tspan>'
    if sub:
        body += f'<tspan dy="2.5" font-size="0.75em" font-style="normal">{escape(sub)}</tspan>'
    return (
        f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-family="serif" '
        f'font-size="11" fill="#000000"{attr_s}>{body}</text>'
    )


def _est_bbox(raw: str, role: LabelRole, x: int, y: int, anchor: str) -> BBox:
    stem, sub = split_math_identifier(raw, role)
    w = max(12, int(len(stem) * 7 + len(sub) * 5))
    h = 13
    x1 = x if anchor == "start" else (x - w // 2 if anchor == "middle" else x - w)
    return (x1, y - h + 2, x1 + w, y + 3)


def _boxes_overlap(a: BBox, b: BBox) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _seg_hits_box(seg: Segment, box: BBox) -> bool:
    sx1, sy1, sx2, sy2 = min(seg[0], seg[2]), min(seg[1], seg[3]), max(seg[0], seg[2]), max(seg[1], seg[3])
    return sx1 <= box[2] and box[0] <= sx2 and sy1 <= box[3] and box[1] <= sy2


def _candidate_slots(el: PlacedSketchElement) -> list[tuple[str, int, int, Literal["start", "middle", "end"]]]:
    kx1, ky1, kx2, ky2 = el.keepout
    cy = (ky1 + ky2) // 2 + 4
    cx = (kx1 + kx2) // 2
    if el.orient == "MY":
        return [
            ("outer", kx1 - 4, cy, "end"),
            ("inner", kx2 + 4, cy, "start"),
            ("top", cx, ky1 - 5, "middle"),
            ("bottom", cx, ky2 + 13, "middle"),
        ]
    return [
        ("outer", kx2 + 4, cy, "start"),
        ("inner", kx1 - 4, cy, "end"),
        ("top", cx, ky1 - 5, "middle"),
        ("bottom", cx, ky2 + 13, "middle"),
    ]


def solve_cohort_labels(lock: SketchGeometryLock) -> tuple[LabelPlacement, ...]:
    """Place device labels symmetrically across cohorts without mutating lock geometry."""
    all_segs: list[Segment] = [s for _, segs in lock.wires for s in segs]
    for _, a, b in lock.stubs:
        all_segs.append((a[0], a[1], b[0], b[1]))
    keepouts = [e.keepout for e in lock.elements]
    junc_boxes = [(px - 4, py - 4, px + 4, py + 4) for _, (px, py) in lock.junctions]

    devices = [e for e in lock.elements if e.kind.lower() not in ("port", "power", "ground", "vdd", "vss", "gnd")]
    cohorts: dict[str, list[PlacedSketchElement]] = {}
    for el in devices:
        cohorts.setdefault(el.cohort or f"solo:{el.ref}", []).append(el)

    placed_boxes: list[BBox] = []
    out: list[LabelPlacement] = []

    def _score(box: BBox, owner_box: BBox) -> int:
        cost = sum(10 for s in all_segs if _seg_hits_box(s, box))
        cost += sum(15 for jb in junc_boxes if _boxes_overlap(jb, box))
        cost += sum(20 for pb in placed_boxes if _boxes_overlap(pb, box))
        cost += sum(12 for kb in keepouts if kb != owner_box and _boxes_overlap(kb, box))
        return cost

    for members in cohorts.values():
        slot_names = ("outer", "inner", "top", "bottom")
        best_choice: list[LabelPlacement] = []
        best_cost = 10**9
        for sname in slot_names:
            trial: list[LabelPlacement] = []
            cost = 0
            for el in members:
                slot = next(s for s in _candidate_slots(el) if s[0] == sname)
                _, lx, ly, anc = slot
                box = _est_bbox(el.ref, "device", lx, ly, anc)
                cost += _score(box, el.keepout)
                trial.append(LabelPlacement(el.ref, el.ref, "device", lx, ly, anc, box))
            if cost < best_cost:
                best_cost = cost
                best_choice = trial
        out.extend(best_choice)
        placed_boxes.extend(lp.bbox for lp in best_choice)
    return tuple(out)
