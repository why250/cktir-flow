"""Layer D: Clean-room visual honesty audits (text clipping and text overlap)."""
from __future__ import annotations

from .scene import ParsedSchematicScene, estimate_text_bbox, parse_schematic_svg_once


def audit_svg_text_clipping(svg: str, *, tol: float = 0.5, scene: ParsedSchematicScene | None = None) -> int:
    """Count ``<text>`` elements whose estimated bounding box extends outside the SVG viewBox."""
    sc = scene or parse_schematic_svg_once(svg)
    if sc.viewbox is None:
        return 0
    vx, vy, vw, vh = sc.viewbox
    vx2, vy2 = vx + vw, vy + vh

    clipped = 0
    for _txt, (x1, y1, x2, y2) in sc.text_boxes:
        if x1 < vx - tol or x2 > vx2 + tol or y1 < vy - tol or y2 > vy2 + tol:
            clipped += 1
    return clipped


def audit_svg_text_overlaps(svg: str, *, pad: float = 0.5, scene: ParsedSchematicScene | None = None) -> int:
    """Count pairwise overlapping ``<text>`` bounding boxes in an SVG (excluding empty/title text)."""
    boxes = (scene or parse_schematic_svg_once(svg)).text_boxes
    overlaps = 0
    n = len(boxes)
    for i in range(n):
        ax1, ay1, ax2, ay2 = boxes[i][1]
        for j in range(i + 1, n):
            bx1, by1, bx2, by2 = boxes[j][1]
            if (ax1 + pad < bx2 and bx1 + pad < ax2) and (ay1 + pad < by2 and by1 + pad < ay2):
                overlaps += 1
    return overlaps


__all__ = [
    "audit_svg_text_clipping",
    "audit_svg_text_overlaps",
    "estimate_text_bbox",
]
