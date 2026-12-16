"""Layer D: Style-agnostic SVG geometry feature extractor for golden-corpus calibration."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass

from .defects import _parse_path_segments, _tag
from .visual_audit import (
    audit_svg_text_clipping,
    audit_svg_text_overlaps,
    audit_wire_wire_crossings,
)


@dataclass(frozen=True)
class LayoutFeatureVector:
    """Style-agnostic geometric feature vector extracted identically from Golden and Flow SVGs."""

    area_utilization: float
    aspect_ratio: float
    wire_bends_per_net: float
    wire_len_per_net: float
    wire_crossings_per_net: float
    local_stub_ratio: float
    text_overlaps: int
    text_clipping: int
    terminal_departures: int
    symmetry_alignment: float

    def as_dict(self) -> dict[str, float]:
        return {
            "area_utilization": self.area_utilization,
            "aspect_ratio": self.aspect_ratio,
            "wire_bends_per_net": self.wire_bends_per_net,
            "wire_len_per_net": self.wire_len_per_net,
            "wire_crossings_per_net": self.wire_crossings_per_net,
            "local_stub_ratio": self.local_stub_ratio,
            "text_overlaps": float(self.text_overlaps),
            "text_clipping": float(self.text_clipping),
            "terminal_departures": float(self.terminal_departures),
            "symmetry_alignment": self.symmetry_alignment,
        }


def _is_symbol_group(elem: ET.Element) -> bool:
    if _tag(elem) != "g":
        return False
    cls = set(elem.attrib.get("class", "").split())
    return bool(cls & {"symbol", "component", "device", "instance"}) or ("data-ref" in elem.attrib)


def _collect_group_bboxes(root: ET.Element) -> list[tuple[float, float, float, float]]:
    """Extract symbol/component bounding boxes from standard SVG <g> primitives."""
    boxes: list[tuple[float, float, float, float]] = []
    for elem in root.iter():
        if not _is_symbol_group(elem):
            continue
        xs: list[float] = []
        ys: list[float] = []
        for child in elem.iter():
            ct = _tag(child)
            if ct == "rect":
                try:
                    rx, ry = float(child.attrib.get("x", "0")), float(child.attrib.get("y", "0"))
                    rw, rh = float(child.attrib.get("width", "0")), float(child.attrib.get("height", "0"))
                    if rw > 0 and rh > 0:
                        xs.extend((rx, rx + rw))
                        ys.extend((ry, ry + rh))
                except ValueError:
                    pass
            elif ct == "circle":
                try:
                    cx, cy, r = float(child.attrib.get("cx", "0")), float(child.attrib.get("cy", "0")), float(child.attrib.get("r", "0"))
                    xs.extend((cx - r, cx + r))
                    ys.extend((cy - r, cy + r))
                except ValueError:
                    pass
            elif ct == "line":
                try:
                    xs.extend((float(child.attrib.get("x1", "0")), float(child.attrib.get("x2", "0"))))
                    ys.extend((float(child.attrib.get("y1", "0")), float(child.attrib.get("y2", "0"))))
                except ValueError:
                    pass
            elif ct == "path":
                for x1, y1, x2, y2 in _parse_path_segments(child.attrib.get("d", "")):
                    xs.extend((x1, x2))
                    ys.extend((y1, y2))
        if xs and ys:
            bx1, bx2, by1, by2 = min(xs), max(xs), min(ys), max(ys)
            if bx2 > bx1 and by2 > by1:
                boxes.append((bx1, by1, bx2, by2))
    return boxes


def _collect_wire_stats(root: ET.Element) -> tuple[int, float, int, int, list[tuple[float, float, float, float]]]:
    """Extract (net_count, total_wire_len, total_bends, stub_count, all_segs) from standard SVG wires."""
    nets: set[str] = set()
    total_len = 0.0
    total_bends = 0
    stub_count = 0
    segs: list[tuple[float, float, float, float]] = []
    anon_idx = 0

    wire_containers = [
        g for g in root.iter()
        if _tag(g) == "g" and (set(g.attrib.get("class", "").split()) & {"wires", "wire", "nets", "rails"})
    ]
    if not wire_containers:
        # Style-agnostic fallback for third-party SVGs without explicit wire group classes
        symbol_nodes: set[int] = set()
        for g in root.iter():
            if _is_symbol_group(g):
                symbol_nodes.update(id(c) for c in g.iter())
        iter_nodes = [e for e in root.iter() if id(e) not in symbol_nodes]
    else:
        iter_nodes = [child for g in wire_containers for child in g.iter()]

    for child in iter_nodes:
        ct = _tag(child)
        if ct == "rect":
            fill = (child.attrib.get("fill") or "").lower()
            if fill in {"#ecfeff", "#f0fdfa"} or "stub" in (child.attrib.get("class") or ""):
                stub_count += 1
            continue
        if ct == "line":
            try:
                x1, y1 = float(child.attrib.get("x1", "0")), float(child.attrib.get("y1", "0"))
                x2, y2 = float(child.attrib.get("x2", "0")), float(child.attrib.get("y2", "0"))
            except ValueError:
                continue
            anon_idx += 1
            nets.add(child.attrib.get("data-net") or f"__l{anon_idx}")
            segs.append((x1, y1, x2, y2))
            total_len += ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
            continue
        if ct != "path":
            continue
        p_segs = _parse_path_segments(child.attrib.get("d", ""))
        if not p_segs:
            continue
        anon_idx += 1
        nets.add(child.attrib.get("data-net") or f"__p{anon_idx}")
        segs.extend(p_segs)
        for x1, y1, x2, y2 in p_segs:
            total_len += ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
        for i in range(1, len(p_segs)):
            ax1, ay1, ax2, ay2 = p_segs[i - 1]
            bx1, by1, bx2, by2 = p_segs[i]
            if abs(ax2 - bx1) <= 1.0 and abs(ay2 - by1) <= 1.0 and ((abs(ay1 - ay2) <= 0.5) != (abs(by1 - by2) <= 0.5)):
                total_bends += 1
    return max(1, len(nets)), total_len, total_bends, stub_count, segs


def _compute_symmetry_alignment(boxes: list[tuple[float, float, float, float]]) -> float:
    """Measure horizontal row alignment & bilateral symmetry fraction in [0.0, 1.0]."""
    if len(boxes) < 2:
        return 1.0
    centers = [((b[0] + b[2]) * 0.5, (b[1] + b[3]) * 0.5) for b in boxes]
    aligned = sum(
        1 for i, (cx, cy) in enumerate(centers)
        if any(j != i and (abs(cy - oy) <= 6.0 or abs(cx - ox) <= 6.0) for j, (ox, oy) in enumerate(centers))
    )
    return round(aligned / len(centers), 4)


def _count_interior_departures(
    segs: list[tuple[float, float, float, float]],
    boxes: list[tuple[float, float, float, float]],
) -> int:
    """Estimate terminal departure defects purely from wire endpoints vs symbol bounding boxes."""
    if not segs or not boxes:
        return 0
    defects = 0
    for x1, y1, x2, y2 in segs:
        length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
        if length < 6.0:
            continue
        for sx, sy, ex, ey in ((x1, y1, x2, y2), (x2, y2, x1, y1)):
            step = min(6.0, length * 0.4)
            px = sx + ((ex - sx) / length) * step
            py = sy + ((ey - sy) / length) * step
            for bx1, by1, bx2, by2 in boxes:
                on_edge = (
                    (bx1 - 6.0 <= sx <= bx2 + 6.0)
                    and (by1 - 6.0 <= sy <= by2 + 6.0)
                    and not (bx1 + 3.0 < sx < bx2 - 3.0 and by1 + 3.0 < sy < by2 - 3.0)
                )
                if on_edge and (bx1 + 3.0 < px < bx2 - 3.0) and (by1 + 3.0 < py < by2 - 3.0):
                    defects += 1
                    break
    return defects


def extract_layout_features(svg: str) -> LayoutFeatureVector:
    """Extract style-agnostic geometric features identically for Golden and Flow SVGs."""
    try:
        root = ET.fromstring(svg)
    except ET.ParseError:
        return LayoutFeatureVector(0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0, 0, 0, 0.0)

    boxes = _collect_group_bboxes(root)
    if boxes:
        min_x, min_y = min(b[0] for b in boxes), min(b[1] for b in boxes)
        max_x, max_y = max(b[2] for b in boxes), max(b[3] for b in boxes)
        env_w, env_h = max(1.0, max_x - min_x), max(1.0, max_y - min_y)
        sym_area = sum((b[2] - b[0]) * (b[3] - b[1]) for b in boxes)
        util = min(1.0, sym_area / (env_w * env_h))
        ar = max(env_w / env_h, env_h / env_w)
    else:
        vb = (root.attrib.get("viewBox") or "0 0 1 1").split()
        vw = float(vb[2]) if len(vb) == 4 else 1.0
        vh = float(vb[3]) if len(vb) == 4 else 1.0
        util = 0.0
        ar = max(vw / max(1.0, vh), vh / max(1.0, vw))

    net_count, total_len, total_bends, stub_count, segs = _collect_wire_stats(root)
    crossings = audit_wire_wire_crossings(svg)
    text_ov = audit_svg_text_overlaps(svg)
    text_clip = audit_svg_text_clipping(svg)
    term_dep = _count_interior_departures(segs, boxes)
    sym_align = _compute_symmetry_alignment(boxes)

    return LayoutFeatureVector(
        area_utilization=round(util, 4),
        aspect_ratio=round(ar, 3),
        wire_bends_per_net=round(total_bends / net_count, 3),
        wire_len_per_net=round(total_len / net_count, 2),
        wire_crossings_per_net=round(crossings / net_count, 3),
        local_stub_ratio=round(min(1.0, stub_count / max(1, net_count)), 4),
        text_overlaps=text_ov,
        text_clipping=text_clip,
        terminal_departures=term_dep,
        symmetry_alignment=sym_align,
    )
