"""Layer D: 8-dimensional non-negative defect vector and zero-floor hard-gate geometric audits."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass

_NUM_RE = re.compile(r"-?\d+(?:\.\d+)?")
_PATH_TOKEN_RE = re.compile(r"[ML]|-?\d+(?:\.\d+)?")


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
        self,
        *,
        w_wire: float = 1.0,
        w_align: float = 1.0,
        w_flow: float = 1.0,
        w_power: float = 1.0,
        w_struct: float = 1.0,
        w_space: float = 1.0,
        w_text: float = 1.0,
        w_conv: float = 1.0,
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


def _tag(el: ET.Element) -> str:
    return el.tag.rsplit("}", 1)[-1]


def _parse_path_segments(d_attr: str) -> list[tuple[float, float, float, float]]:
    tokens = _PATH_TOKEN_RE.findall(d_attr)
    segs: list[tuple[float, float, float, float]] = []
    i = 0
    cur: tuple[float, float] | None = None
    cmd = ""
    while i < len(tokens):
        tok = tokens[i]
        if tok in ("M", "L"):
            cmd = tok
            i += 1
            continue
        if i + 1 >= len(tokens):
            break
        x, y = float(tokens[i]), float(tokens[i + 1])
        i += 2
        if cmd == "M":
            cur = (x, y)
            cmd = "L"
        elif cmd == "L" and cur is not None:
            if abs(cur[0] - x) > 1e-6 or abs(cur[1] - y) > 1e-6:
                segs.append((cur[0], cur[1], x, y))
            cur = (x, y)
    return segs


def _segment_intersects_bbox(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    bbox: tuple[float, float, float, float],
) -> bool:
    bx1, by1, bx2, by2 = bbox
    if max(x1, x2) < bx1 or min(x1, x2) > bx2 or max(y1, y2) < by1 or min(y1, y2) > by2:
        return False
    # Fast orthogonal check + Cohen-Sutherland style parametric clipping for diagonals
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


def audit_svg_viewbox_clipping(svg: str, *, tol: float = 0.5) -> int:
    """Count wire/shape endpoints or anchors falling outside the SVG viewBox."""
    root = ET.fromstring(svg)
    vb_raw = root.attrib.get("viewBox", "")
    nums = [float(n) for n in _NUM_RE.findall(vb_raw)]
    if len(nums) != 4:
        return 0
    vx, vy, vw, vh = nums
    vx2, vy2 = vx + vw, vy + vh

    clipped = 0

    def _check_pt(px: float, py: float) -> None:
        nonlocal clipped
        if px < vx - tol or px > vx2 + tol or py < vy - tol or py > vy2 + tol:
            clipped += 1

    for elem in root.iter():
        t = _tag(elem)
        if t == "path":
            for x1, y1, x2, y2 in _parse_path_segments(elem.attrib.get("d", "")):
                _check_pt(x1, y1)
                _check_pt(x2, y2)
        elif t == "line":
            _check_pt(float(elem.attrib.get("x1", "0")), float(elem.attrib.get("y1", "0")))
            _check_pt(float(elem.attrib.get("x2", "0")), float(elem.attrib.get("y2", "0")))
        elif t == "rect":
            rx = float(elem.attrib.get("x", "0"))
            ry = float(elem.attrib.get("y", "0"))
            rw = float(elem.attrib.get("width", "0"))
            rh = float(elem.attrib.get("height", "0"))
            _check_pt(rx, ry)
            _check_pt(rx + rw, ry + rh)
        elif t == "polygon":
            for pair in elem.attrib.get("points", "").split():
                if "," in pair:
                    px_s, py_s = pair.split(",", 1)
                    _check_pt(float(px_s), float(py_s))
    from .visual_audit import audit_svg_text_clipping

    clipped += audit_svg_text_clipping(svg, tol=tol)
    return clipped


def audit_vdd_label_crossings(svg: str) -> int:
    """Count signal wire segments crossing over any red power-rail label text box (e.g., VDD)."""
    root = ET.fromstring(svg)
    wire_segs: list[tuple[float, float, float, float]] = []
    vdd_text_boxes: list[tuple[float, float, float, float]] = []

    for elem in root:
        t = _tag(elem)
        cls = elem.attrib.get("class", "")
        if t == "g" and cls == "wires":
            for child in elem:
                if _tag(child) == "path":
                    wire_segs.extend(_parse_path_segments(child.attrib.get("d", "")))
        elif t == "text" and (
            elem.attrib.get("data-net-class") == "power"
            or "power" in cls.split()
            or elem.attrib.get("fill") == "#dc2626"
        ):
            lbl = (elem.text or "").strip()
            if lbl:
                tx = float(elem.attrib.get("x", "0"))
                ty = float(elem.attrib.get("y", "0"))
                half_w = max(14.0, len(lbl) * 3.8 + 4.0)
                vdd_text_boxes.append((tx - half_w, ty - 11.0, tx + half_w, ty + 2.0))
        elif t == "g" and cls in ("rail power", "power-flag"):
            for child in elem:
                if _tag(child) == "text":
                    lbl = (child.text or "").strip()
                    if lbl:
                        tx = float(child.attrib.get("x", "0"))
                        ty = float(child.attrib.get("y", "0"))
                        half_w = max(12.0, len(lbl) * 3.5 + 3.0)
                        vdd_text_boxes.append((tx - half_w, ty - 10.0, tx + half_w, ty + 2.0))

    crossings = 0
    for seg in wire_segs:
        for tbox in vdd_text_boxes:
            if _segment_intersects_bbox(*seg, tbox):
                crossings += 1
    return crossings


def audit_devices_above_vdd(
    svg: str,
    device_bboxes: list[tuple[float, float, float, float]],
    *,
    tol: float = 2.0,
) -> int:
    """Count devices positioned above the unified top red power rail bus."""
    if not device_bboxes:
        return 0
    root = ET.fromstring(svg)
    rail_ys: list[float] = []
    for elem in root:
        if _tag(elem) == "path" and (
            elem.attrib.get("data-net-class") == "power"
            or "power" in elem.attrib.get("class", "").split()
            or elem.attrib.get("stroke") == "#dc2626"
        ):
            for x1, y1, x2, y2 in _parse_path_segments(elem.attrib.get("d", "")):
                if abs(y1 - y2) < 0.5 and abs(x2 - x1) >= 20.0:
                    rail_ys.append(y1)
    if not rail_ys:
        return 0
    top_rail_y = min(rail_ys)
    return sum(1 for bbox in device_bboxes if bbox[1] < top_rail_y - tol)


def extract_svg_device_bboxes(svg: str) -> list[tuple[float, float, float, float]]:
    """Extract geometric bounding boxes of rendered device/instance groups from SVG."""
    root = ET.fromstring(svg)
    bboxes: list[tuple[float, float, float, float]] = []
    for elem in root:
        if _tag(elem) != "g":
            continue
        cls = elem.attrib.get("class", "")
        if not (cls.startswith("device") or cls.startswith("instance")):
            continue
        xs: list[float] = []
        ys: list[float] = []
        for child in elem.iter():
            ct = _tag(child)
            if ct == "path":
                for x1, y1, x2, y2 in _parse_path_segments(child.attrib.get("d", "")):
                    xs.extend((x1, x2))
                    ys.extend((y1, y2))
            elif ct == "line":
                xs.extend((float(child.attrib.get("x1", "0")), float(child.attrib.get("x2", "0"))))
                ys.extend((float(child.attrib.get("y1", "0")), float(child.attrib.get("y2", "0"))))
            elif ct == "rect":
                rx = float(child.attrib.get("x", "0"))
                ry = float(child.attrib.get("y", "0"))
                rw = float(child.attrib.get("width", "0"))
                rh = float(child.attrib.get("height", "0"))
                xs.extend((rx, rx + rw))
                ys.extend((ry, ry + rh))
            elif ct == "circle":
                cx = float(child.attrib.get("cx", "0"))
                cy = float(child.attrib.get("cy", "0"))
                r = float(child.attrib.get("r", "0"))
                xs.extend((cx - r, cx + r))
                ys.extend((cy - r, cy + r))
            elif ct == "polygon":
                for pair in child.attrib.get("points", "").split():
                    if "," in pair:
                        px_s, py_s = pair.split(",", 1)
                        xs.append(float(px_s))
                        ys.append(float(py_s))
        if xs and ys:
            bboxes.append((min(xs), min(ys), max(xs), max(ys)))
    return bboxes


def _estimate_text_bbox(el: ET.Element, *, pad_x: float = 2.0, pad_y: float = 1.5) -> tuple[float, float, float, float] | None:
    """Estimate conservative text bounding box from font-size, text-anchor, and text length."""
    txt = "".join(el.itertext()).strip()
    if not txt:
        return None
    tx = float(el.attrib.get("x", "0"))
    ty = float(el.attrib.get("y", "0"))
    fs = float(el.attrib.get("font-size", "10"))
    w = max(fs * 1.2, len(txt) * fs * 0.58)
    anchor = el.attrib.get("text-anchor", "start")
    if anchor == "middle":
        x1, x2 = tx - w * 0.5, tx + w * 0.5
    elif anchor == "end":
        x1, x2 = tx - w, tx
    else:
        x1, x2 = tx, tx + w
    return (x1 - pad_x, ty - fs - pad_y, x2 + pad_x, ty + fs * 0.25 + pad_y)


def extract_symbol_text_obstacles(
    svg_fragments: list[str],
    *,
    include_device_values: bool = False,
    include_device_refs: bool = False,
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


def text_crossing_details(svg: str) -> list[dict[str, object]]:
    """Return detailed signal-wire intersections with header, instance_name, device_value, and dc_op text boxes."""
    root = ET.fromstring(svg)
    wire_segs: list[tuple[float, float, float, float]] = []
    entries: list[tuple[str, str, tuple[float, float, float, float], int]] = []

    elem_idx = 0
    for elem in root:
        t = _tag(elem)
        cls = elem.attrib.get("class", "")
        if t == "g" and cls == "wires":
            for child in elem:
                if _tag(child) == "path":
                    wire_segs.extend(_parse_path_segments(child.attrib.get("d", "")))
        elif t == "text":
            txt = "".join(elem.itertext()).strip()
            cat: str | None = None
            if cls.startswith("schematic-header") or (
                not cls and elem.attrib.get("data-net-class") != "power" and elem.attrib.get("fill") != "#dc2626"
            ):
                cat = "header"
            elif cls == "instance-name":
                cat = "instance_name"
            elif cls == "device-value":
                cat = "device_value"
            elif cls == "dc-op":
                cat = "dc_op"
            if cat is not None:
                tb = _estimate_text_bbox(elem)
                if tb is not None:
                    entries.append((cat, txt, tb, elem_idx))
                    elem_idx += 1
        elif t == "g" and cls.startswith("instance"):
            ref = elem.attrib.get("data-ref", "")
            found_name = False
            for child in elem.iter():
                if _tag(child) == "text":
                    txt = "".join(child.itertext()).strip()
                    c_cls = child.attrib.get("class", "")
                    if c_cls == "instance-name" or (
                        not found_name and ((ref and txt == ref) or child.attrib.get("fill") == "#0f172a")
                    ):
                        tb = _estimate_text_bbox(child)
                        if tb is not None:
                            entries.append(("instance_name", txt, tb, elem_idx))
                            elem_idx += 1
                        found_name = True
        elif t == "g" and cls.startswith("device"):
            for child in elem.iter():
                if _tag(child) == "text":
                    txt = "".join(child.itertext()).strip()
                    c_cls = child.attrib.get("class", "")
                    if c_cls == "device-value" or child.attrib.get("fill") == "#2563eb":
                        tb = _estimate_text_bbox(child)
                        if tb is not None:
                            entries.append(("device_value", txt, tb, elem_idx))
                            elem_idx += 1
        elif t == "g" and cls == "dc-op-annotations":
            for child in elem.iter():
                if _tag(child) == "text":
                    txt = "".join(child.itertext()).strip()
                    tb = _estimate_text_bbox(child)
                    if tb is not None:
                        entries.append(("dc_op", txt, tb, elem_idx))
                        elem_idx += 1

    findings: list[dict[str, object]] = []
    for cat, txt, tb, idx in entries:
        for seg in wire_segs:
            if _segment_intersects_bbox(*seg, tb):
                findings.append(
                    {
                        "category": cat,
                        "text": txt,
                        "bbox": tb,
                        "wire_segment": seg,
                        "element_index": idx,
                    }
                )
    return findings


def audit_text_crossings(svg: str) -> dict[str, int]:
    """Count signal wire intersections with header, instance_name, device_value, and dc_op text boxes."""
    counts: dict[str, int] = {
        "header": 0,
        "instance_name": 0,
        "device_value": 0,
        "dc_op": 0,
    }
    for finding in text_crossing_details(svg):
        cat = str(finding["category"])
        if cat in counts:
            counts[cat] += 1
    return counts
