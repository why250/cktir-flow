"""Layer D: zero-floor hard-gate geometric audits."""
from __future__ import annotations

from .scene import ParsedSchematicScene, parse_schematic_svg_once
from .scene import parse_path_segments as _parse_path_segments
from .scene import svg_tag as _tag


def _segment_intersects_bbox(
    x1: float, y1: float, x2: float, y2: float, bbox: tuple[float, float, float, float],
) -> bool:
    bx1, by1, bx2, by2 = bbox
    if max(x1, x2) < bx1 or min(x1, x2) > bx2 or max(y1, y2) < by1 or min(y1, y2) > by2:
        return False
    if abs(y1 - y2) < 1e-6:
        return by1 <= y1 <= by2 and max(x1, x2) >= bx1 and min(x1, x2) <= bx2
    if abs(x1 - x2) < 1e-6:
        return bx1 <= x1 <= bx2 and max(y1, y2) >= by1 and min(y1, y2) <= by2
    dx, dy = x2 - x1, y2 - y1
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x1 - bx1), (dx, bx2 - x1), (-dy, y1 - by1), (dy, by2 - y1)):
        if abs(p) < 1e-9:
            if q < 0.0:
                return False
        else:
            r = q / p
            if p < 0.0:
                if r > t1:
                    return False
                t0 = max(t0, r)
            else:
                if r < t0:
                    return False
                t1 = min(t1, r)
    return t0 <= t1


def audit_svg_text_clipping(svg: str, *, tol: float = 0.5, scene: ParsedSchematicScene | None = None) -> int:
    """Count ``<text>`` elements whose estimated bounding box extends outside the SVG viewBox."""
    sc = scene or parse_schematic_svg_once(svg)
    if sc.viewbox is None:
        return 0
    vx, vy, vw, vh = sc.viewbox
    vx2, vy2 = vx + vw, vy + vh
    return sum(
        1 for _txt, (x1, y1, x2, y2) in sc.text_boxes
        if x1 < vx - tol or x2 > vx2 + tol or y1 < vy - tol or y2 > vy2 + tol
    )


def audit_svg_viewbox_clipping(svg: str, *, tol: float = 0.5, scene: ParsedSchematicScene | None = None) -> int:
    """Count wire/shape endpoints or anchors falling outside the SVG viewBox."""
    sc = scene or parse_schematic_svg_once(svg)
    if sc.viewbox is None:
        return 0
    vx, vy, vw, vh = sc.viewbox
    vx2, vy2 = vx + vw, vy + vh
    clipped = sum(
        1 for px, py in sc.shape_points
        if px < vx - tol or px > vx2 + tol or py < vy - tol or py > vy2 + tol
    )
    return clipped + audit_svg_text_clipping(svg, tol=tol, scene=sc)


def audit_vdd_label_crossings(svg: str, *, scene: ParsedSchematicScene | None = None) -> int:
    """Count signal wire segments crossing over any red power-rail label text box (e.g., VDD)."""
    sc = scene or parse_schematic_svg_once(svg)
    return sum(
        1 for seg in sc.signal_wire_segments for tbox in sc.power_text_boxes
        if _segment_intersects_bbox(*seg, tbox)
    )


def audit_devices_above_vdd(
    svg: str, device_bboxes: list[tuple[float, float, float, float]], *, tol: float = 2.0,
    scene: ParsedSchematicScene | None = None,
) -> int:
    """Count devices positioned above the unified top red power rail bus."""
    if not device_bboxes:
        return 0
    sc = scene or parse_schematic_svg_once(svg)
    if sc.top_power_rail_y is None:
        return 0
    return sum(1 for bbox in device_bboxes if bbox[1] < sc.top_power_rail_y - tol)


def audit_page(compiled: object, module: object) -> dict[str, int]:
    """Run a single uniform pure-SVG audit over any CompiledSchematic."""
    from cktir.schematic import audit_svg_connectivity

    svg = getattr(compiled, "svg", "")
    sc = parse_schematic_svg_once(svg)
    audit = audit_svg_connectivity(compiled, module)
    return {
        "opens": len(audit.opens),
        "shorts": len(audit.shorts),
        "floating_ports": len(audit.floating_ports),
        "outside_points": audit_svg_viewbox_clipping(svg, scene=sc),
        "vdd_label_crossings": audit_vdd_label_crossings(svg, scene=sc),
        "inverted_above_vdd": audit_devices_above_vdd(svg, list(sc.device_bboxes), scene=sc),
    }


__all__ = [
    "_parse_path_segments", "_tag", "audit_devices_above_vdd", "audit_page",
    "audit_svg_text_clipping", "audit_svg_viewbox_clipping", "audit_vdd_label_crossings",
]
