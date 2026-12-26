"""Layer D: 8-dimensional non-negative defect vector and zero-floor hard-gate geometric audits."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass

from .scene import ParsedSchematicScene, estimate_text_bbox, parse_schematic_svg_once
from .scene import parse_path_segments as _parse_path_segments
from .scene import svg_tag as _tag


@dataclass(frozen=True)
class HardGateViolations:
    """Zero-tolerance schematic defects that trigger an immediate Tier-0 score floor of 0.0."""
    connectivity_opens: int = 0
    connectivity_shorts: int = 0
    floating_ports: int = 0
    device_overlaps: int = 0
    wire_device_crossings: int = 0
    label_collisions: int = 0
    vdd_label_crossings: int = 0
    inverted_above_vdd: int = 0
    viewbox_clipping: int = 0

    @property
    def passed(self) -> bool:
        return (
            self.connectivity_opens == 0
            and self.connectivity_shorts == 0
            and self.floating_ports == 0
            and self.device_overlaps == 0
            and self.wire_device_crossings == 0
            and self.label_collisions == 0
            and self.vdd_label_crossings == 0
            and self.inverted_above_vdd == 0
            and self.viewbox_clipping == 0
        )

    @property
    def total_violations(self) -> int:
        return (
            self.connectivity_opens
            + self.connectivity_shorts
            + self.floating_ports
            + self.device_overlaps
            + self.wire_device_crossings
            + self.label_collisions
            + self.vdd_label_crossings
            + self.inverted_above_vdd
            + self.viewbox_clipping
        )


@dataclass(frozen=True)
class DefectVector:
    """8-dimensional non-negative defect rates (0.0 in every dimension == 100.0 perfect score)."""
    wire: float = 0.0
    align: float = 0.0
    flow: float = 0.0
    power: float = 0.0
    struct: float = 0.0
    space: float = 0.0
    text: float = 0.0
    conv: float = 0.0

    def __post_init__(self) -> None:
        for field_name in ("wire", "align", "flow", "power", "struct", "space", "text", "conv"):
            val = getattr(self, field_name)
            if val < 0.0:
                raise ValueError(f"Defect dimension '{field_name}' must be >= 0.0, got {val}")

    def total_weighted(
        self, *, w_wire: float = 1.0, w_align: float = 1.0, w_flow: float = 1.0, w_power: float = 1.0,
        w_struct: float = 1.0, w_space: float = 1.0, w_text: float = 1.0, w_conv: float = 1.0,
    ) -> float:
        return (
            self.wire * w_wire
            + self.align * w_align
            + self.flow * w_flow
            + self.power * w_power
            + self.struct * w_struct
            + self.space * w_space
            + self.text * w_text
            + self.conv * w_conv
        )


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


def audit_svg_viewbox_clipping(svg: str, *, tol: float = 0.5, scene: ParsedSchematicScene | None = None) -> int:
    """Count wire/shape endpoints or anchors falling outside the SVG viewBox."""
    sc = scene or parse_schematic_svg_once(svg)
    if sc.viewbox is None:
        return 0
    vx, vy, vw, vh = sc.viewbox
    vx2, vy2 = vx + vw, vy + vh
    clipped = sum(
        1
        for px, py in sc.shape_points
        if px < vx - tol or px > vx2 + tol or py < vy - tol or py > vy2 + tol
    )
    from .visual_audit import audit_svg_text_clipping
    clipped += audit_svg_text_clipping(svg, tol=tol, scene=sc)
    return clipped


def audit_vdd_label_crossings(svg: str, *, scene: ParsedSchematicScene | None = None) -> int:
    """Count signal wire segments crossing over any red power-rail label text box (e.g., VDD)."""
    sc = scene or parse_schematic_svg_once(svg)
    crossings = 0
    for seg in sc.signal_wire_segments:
        for tbox in sc.power_text_boxes:
            if _segment_intersects_bbox(*seg, tbox):
                crossings += 1
    return crossings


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


def extract_svg_device_bboxes(
    svg: str, *, scene: ParsedSchematicScene | None = None,
) -> list[tuple[float, float, float, float]]:
    """Extract geometric bounding boxes of rendered device/instance groups from SVG."""
    sc = scene or parse_schematic_svg_once(svg)
    return list(sc.device_bboxes)


def _estimate_text_bbox(
    el: ET.Element, *, pad_x: float = 2.0, pad_y: float = 1.5,
) -> tuple[float, float, float, float] | None:
    """Estimate conservative text bounding box from font-size, text-anchor, and text length."""
    txt = "".join(el.itertext()).strip()
    if not txt:
        return None
    tx = float(el.attrib.get("x", "0"))
    ty = float(el.attrib.get("y", "0"))
    fs = float(el.attrib.get("font-size", "10").replace("px", "").strip())
    anchor = el.attrib.get("text-anchor", "start")
    return estimate_text_bbox(tx, ty, txt, fs, anchor, pad_x=pad_x, pad_y=pad_y)


def extract_symbol_text_obstacles(
    svg_fragments: list[str], *, include_device_values: bool = False, include_device_refs: bool = False,
) -> list[tuple[float, float, float, float]]:
    """Extract conservative text bounding boxes for instance names and optionally device values/refs from symbol SVGs."""
    boxes: list[tuple[float, float, float, float]] = []
    for frag in svg_fragments:
        try:
            el = ET.fromstring(frag.strip())
        except ET.ParseError:
            continue
        cls = el.attrib.get("class", "")
        ref = el.attrib.get("data-ref", "")
        if cls.startswith("instance"):
            for child in el.iter():
                if _tag(child) == "text":
                    txt = "".join(child.itertext()).strip()
                    if (ref and txt == ref) or child.attrib.get("fill") == "#0f172a":
                        tb = _estimate_text_bbox(child, pad_x=3.0, pad_y=2.0)
                        if tb is not None:
                            boxes.append(tb)
                        break
        elif (include_device_values or include_device_refs) and cls.startswith("device"):
            for child in el.iter():
                if _tag(child) != "text":
                    continue
                is_val = include_device_values and child.attrib.get("fill") == "#2563eb"
                is_ref = include_device_refs and child.attrib.get("class") == "device-ref"
                if is_val or is_ref:
                    tb = _estimate_text_bbox(child, pad_x=2.0, pad_y=1.5)
                    if tb is not None:
                        boxes.append(tb)
    return boxes


def text_crossing_details(svg: str, *, scene: ParsedSchematicScene | None = None) -> list[dict[str, object]]:
    """Return detailed signal-wire intersections with header, instance_name, device_value, and dc_op text boxes."""
    sc = scene or parse_schematic_svg_once(svg)
    findings: list[dict[str, object]] = []
    for entry in sc.text_entries:
        if entry.category is None:
            continue
        tb = estimate_text_bbox(entry.x, entry.y, entry.text, entry.font_size, entry.anchor, pad_x=2.0, pad_y=1.5)
        for seg in sc.signal_wire_segments:
            if _segment_intersects_bbox(*seg, tb):
                findings.append(
                    {
                        "category": entry.category,
                        "text": entry.text,
                        "bbox": tb,
                        "wire_segment": seg,
                        "element_index": entry.element_index,
                    }
                )
    return findings


def audit_text_crossings(svg: str, *, scene: ParsedSchematicScene | None = None) -> dict[str, int]:
    """Count signal wire intersections with header, instance_name, device_value, and dc_op text boxes."""
    counts: dict[str, int] = {"header": 0, "instance_name": 0, "device_value": 0, "dc_op": 0}
    for finding in text_crossing_details(svg, scene=scene):
        cat = str(finding["category"])
        if cat in counts:
            counts[cat] += 1
    return counts


__all__ = [
    "DefectVector", "HardGateViolations", "_parse_path_segments", "_tag", "audit_devices_above_vdd",
    "audit_svg_viewbox_clipping", "audit_text_crossings", "audit_vdd_label_crossings", "extract_svg_device_bboxes",
    "extract_symbol_text_obstacles", "text_crossing_details",
]


def audit_page(compiled: object, module: object) -> dict[str, int]:
    """Run a single uniform pure-SVG audit over any CompiledSchematic."""
    from cktir.schematic import audit_svg_connectivity

    svg = getattr(compiled, "svg", "")
    sc = parse_schematic_svg_once(svg)
    audit = audit_svg_connectivity(compiled, module)
    outside_points = audit_svg_viewbox_clipping(svg, scene=sc)
    vdd_cross = audit_vdd_label_crossings(svg, scene=sc)
    svg_dev_bboxes = extract_svg_device_bboxes(svg, scene=sc)
    above_vdd = audit_devices_above_vdd(svg, svg_dev_bboxes, scene=sc)
    return {
        "opens": len(audit.opens),
        "shorts": len(audit.shorts),
        "floating_ports": len(audit.floating_ports),
        "outside_points": outside_points,
        "vdd_label_crossings": vdd_cross,
        "inverted_above_vdd": above_vdd,
    }
