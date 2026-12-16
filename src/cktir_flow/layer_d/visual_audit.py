"""Layer D: Clean-room visual honesty audits (wire-wire crossings, text clipping, terminal departures)."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from .defects import _parse_path_segments, _tag

_NUM_RE = re.compile(r"-?\d+(?:\.\d+)?")
_TEXT_TAG_RE = re.compile(r"<text\b([^>]*)>([^<]*)</text>")
_ATTR_KV_RE = re.compile(r'\b([\w-]+)="([^"]*)"')


def estimate_text_bbox(
    x: float,
    y: float,
    text: str,
    font_size: float = 10.0,
    anchor: str = "start",
) -> tuple[float, float, float, float]:
    """Estimate an SVG ``<text>`` bounding box from anchor, font-size, and character count."""
    content = text.strip()
    if not content:
        return (x, y, x, y)
    w = max(font_size * 0.6, len(content) * font_size * 0.56)
    h = max(8.0, font_size * 1.05)
    a = anchor.strip().lower()
    if a == "middle":
        x1, x2 = x - w * 0.5, x + w * 0.5
    elif a == "end":
        x1, x2 = x - w, x
    else:
        x1, x2 = x, x + w
    return (x1, y - h * 0.82, x2, y + h * 0.22)


def extract_svg_text_boxes(svg: str) -> list[tuple[str, tuple[float, float, float, float]]]:
    """Extract estimated bounding boxes for all non-empty ``<text>`` elements in an SVG."""
    try:
        root = ET.fromstring(svg)
    except ET.ParseError:
        return []
    boxes: list[tuple[str, tuple[float, float, float, float]]] = []
    for elem in root.iter():
        if _tag(elem) != "text":
            continue
        txt = "".join(elem.itertext()).strip()
        if not txt:
            continue
        x_s = elem.attrib.get("x")
        y_s = elem.attrib.get("y")
        if x_s is None or y_s is None:
            continue
        try:
            x = float(x_s)
            y = float(y_s)
        except ValueError:
            continue
        fs_raw = elem.attrib.get("font-size", "10").replace("px", "").strip()
        try:
            fs = float(fs_raw)
        except ValueError:
            fs = 10.0
        anchor = elem.attrib.get("text-anchor", "start")
        boxes.append((txt, estimate_text_bbox(x, y, txt, fs, anchor)))
    return boxes


def audit_svg_text_clipping(svg: str, *, tol: float = 0.5) -> int:
    """Count ``<text>`` elements whose estimated bounding box extends outside the SVG viewBox."""
    try:
        root = ET.fromstring(svg)
    except ET.ParseError:
        return 0
    vb_raw = root.attrib.get("viewBox", "")
    nums = [float(n) for n in _NUM_RE.findall(vb_raw)]
    if len(nums) != 4:
        return 0
    vx, vy, vw, vh = nums
    vx2, vy2 = vx + vw, vy + vh

    clipped = 0
    for _txt, (x1, y1, x2, y2) in extract_svg_text_boxes(svg):
        if x1 < vx - tol or x2 > vx2 + tol or y1 < vy - tol or y2 > vy2 + tol:
            clipped += 1
    return clipped


def audit_svg_text_overlaps(svg: str, *, pad: float = 0.5) -> int:
    """Count pairwise overlapping ``<text>`` bounding boxes in an SVG (excluding empty/title text)."""
    boxes = extract_svg_text_boxes(svg)
    overlaps = 0
    n = len(boxes)
    for i in range(n):
        ax1, ay1, ax2, ay2 = boxes[i][1]
        for j in range(i + 1, n):
            bx1, by1, bx2, by2 = boxes[j][1]
            if (ax1 + pad < bx2 and bx1 + pad < ax2) and (ay1 + pad < by2 and by1 + pad < ay2):
                overlaps += 1
    return overlaps


def _extract_tagged_wire_segments(svg: str) -> list[tuple[str, float, float, float, float]]:
    """Extract orthogonal wire segments tagged with their ``data-net`` attribute."""
    try:
        root = ET.fromstring(svg)
    except ET.ParseError:
        return []
    segs: list[tuple[str, float, float, float, float]] = []
    anon_idx = 0
    for g in root.iter():
        if _tag(g) != "g":
            continue
        cls = set(g.attrib.get("class", "").split())
        if not (cls & {"wires", "rails"}):
            continue
        for child in g.iter():
            if _tag(child) != "path":
                continue
            d = child.attrib.get("d", "")
            if not d:
                continue
            net = child.attrib.get("data-net")
            if not net:
                anon_idx += 1
                net = f"__anon_{anon_idx}"
            for x1, y1, x2, y2 in _parse_path_segments(d):
                segs.append((net, x1, y1, x2, y2))
    return segs


def audit_wire_wire_crossings(svg: str, *, tol: float = 1.0) -> int:
    """Count strict interior perpendicular crossings between orthogonal segments of distinct nets."""
    segs = _extract_tagged_wire_segments(svg)
    horz: list[tuple[str, float, float, float]] = []
    vert: list[tuple[str, float, float, float]] = []
    for net, x1, y1, x2, y2 in segs:
        if abs(y1 - y2) <= 0.5 and abs(x2 - x1) > 2.0 * tol:
            lo, hi = (x1, x2) if x1 <= x2 else (x2, x1)
            horz.append((net, y1, lo, hi))
        elif abs(x1 - x2) <= 0.5 and abs(y2 - y1) > 2.0 * tol:
            lo, hi = (y1, y2) if y1 <= y2 else (y2, y1)
            vert.append((net, x1, lo, hi))

    crossings = 0
    for h_net, hy, hx1, hx2 in horz:
        for v_net, vx, vy1, vy2 in vert:
            if h_net == v_net:
                continue
            if (hx1 + tol < vx < hx2 - tol) and (vy1 + tol < hy < vy2 - tol):
                crossings += 1
    return crossings


def audit_terminal_departures(
    svg: str,
    pin_coords: dict[tuple[str, str], tuple[float, float]],
    device_bboxes: list[tuple[float, float, float, float]],
    *,
    pin_tol: float = 2.0,
) -> int:
    """Count wire segments departing a device pin directly back across its own symbol interior."""
    if not pin_coords or not device_bboxes:
        return 0
    segs = _extract_tagged_wire_segments(svg)
    if not segs:
        return 0
    pin_pts = list(pin_coords.values())
    defects = 0
    for _net, x1, y1, x2, y2 in segs:
        for sx, sy, ex, ey in ((x1, y1, x2, y2), (x2, y2, x1, y1)):
            if not any(abs(sx - px) <= pin_tol and abs(sy - py) <= pin_tol for px, py in pin_pts):
                continue
            dx, dy = ex - sx, ey - sy
            length = (dx * dx + dy * dy) ** 0.5
            if length < 4.0:
                continue
            step = min(4.0, length * 0.35)
            probe_x = sx + (dx / length) * step
            probe_y = sy + (dy / length) * step
            for bx1, by1, bx2, by2 in device_bboxes:
                if (bx1 + 2.0 < probe_x < bx2 - 2.0) and (by1 + 2.0 < probe_y < by2 - 2.0) and (
                    (bx1 - 14.0 <= sx <= bx2 + 14.0) and (by1 - 14.0 <= sy <= by2 + 14.0)
                ):
                        defects += 1
                        break
    return defects


def text_fragment_extents(frag: str) -> list[tuple[float, float, float, float]]:
    """Estimate bounding boxes for any ``<text>`` elements inside an SVG fragment string."""
    out: list[tuple[float, float, float, float]] = []
    for attr_str, content in _TEXT_TAG_RE.findall(frag):
        txt = content.strip()
        if not txt:
            continue
        attrs = dict(_ATTR_KV_RE.findall(attr_str))
        if "x" not in attrs or "y" not in attrs:
            continue
        try:
            x = float(attrs["x"])
            y = float(attrs["y"])
        except ValueError:
            continue
        fs_raw = attrs.get("font-size", "10").replace("px", "").strip()
        try:
            fs = float(fs_raw)
        except ValueError:
            fs = 10.0
        anchor = attrs.get("text-anchor", "start")
        out.append(estimate_text_bbox(x, y, txt, fs, anchor))
    return out
