"""Layer D: Style-agnostic SVG geometry feature extractor for golden-corpus calibration."""
from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass

from .defects import _parse_path_segments, _tag
from .visual_audit import audit_svg_text_clipping, audit_svg_text_overlaps, audit_wire_wire_crossings

_NUM_RE = re.compile(r"-?\d+(?:\.\d+)?")
_TF_CMD_RE = re.compile(r"(translate|scale|rotate|matrix)\s*\(([^)]*)\)")
_GEOM_TAGS: frozenset[str] = frozenset({"line", "path", "circle", "polygon", "polyline", "rect"})
_IDENTITY: tuple[float, float, float, float, float, float] = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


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
            "area_utilization": self.area_utilization, "aspect_ratio": self.aspect_ratio,
            "wire_bends_per_net": self.wire_bends_per_net, "wire_len_per_net": self.wire_len_per_net,
            "wire_crossings_per_net": self.wire_crossings_per_net, "local_stub_ratio": self.local_stub_ratio,
            "text_overlaps": float(self.text_overlaps), "text_clipping": float(self.text_clipping),
            "terminal_departures": float(self.terminal_departures), "symmetry_alignment": self.symmetry_alignment,
        }


def _mul_affine(m1: tuple[float, ...], m2: tuple[float, ...]) -> tuple[float, float, float, float, float, float]:
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (a1 * a2 + c1 * b2, b1 * a2 + d1 * b2, a1 * c2 + c1 * d2, b1 * c2 + d1 * d2,
            a1 * e2 + c1 * f2 + e1, b1 * e2 + d1 * f2 + f1)


def _parse_transform(tf_str: str) -> tuple[float, float, float, float, float, float]:
    if not tf_str:
        return _IDENTITY
    mat = _IDENTITY
    for cmd, args_str in _TF_CMD_RE.findall(tf_str):
        vals = [float(v) for v in _NUM_RE.findall(args_str)]
        if cmd == "translate" and vals:
            mat = _mul_affine(mat, (1.0, 0.0, 0.0, 1.0, vals[0], vals[1] if len(vals) > 1 else 0.0))
        elif cmd == "scale" and vals:
            mat = _mul_affine(mat, (vals[0], 0.0, 0.0, vals[1] if len(vals) > 1 else vals[0], 0.0, 0.0))
        elif cmd == "rotate" and vals:
            ca, sa = math.cos(math.radians(vals[0])), math.sin(math.radians(vals[0]))
            rot = (ca, sa, -sa, ca, 0.0, 0.0)
            if len(vals) >= 3:
                cx, cy = vals[1], vals[2]
                mat = _mul_affine(_mul_affine(_mul_affine(mat, (1.0, 0.0, 0.0, 1.0, cx, cy)), rot), (1.0, 0.0, 0.0, 1.0, -cx, -cy))
            else:
                mat = _mul_affine(mat, rot)
        elif cmd == "matrix" and len(vals) == 6:
            mat = _mul_affine(mat, (vals[0], vals[1], vals[2], vals[3], vals[4], vals[5]))
    return mat


def _apply_pt(m: tuple[float, ...], x: float, y: float) -> tuple[float, float]:
    return (m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5])


def _parse_points_segments(points_str: str, *, closed: bool = False) -> list[tuple[float, float, float, float]]:
    nums = [float(x) for x in _NUM_RE.findall(points_str or "")]
    pts = [(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]
    if len(pts) < 2:
        return []
    segs = [(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1]) for i in range(len(pts) - 1)]
    if closed and len(pts) >= 3:
        segs.append((pts[-1][0], pts[-1][1], pts[0][0], pts[0][1]))
    return segs


def _is_symbol_group(elem: ET.Element) -> bool:
    if _tag(elem) != "g":
        return False
    cls = set(elem.attrib.get("class", "").split())
    return bool(cls & {"symbol", "component", "device", "instance"}) or (
        "data-ref" in elem.attrib or "data-symbol-id" in elem.attrib
    )


def _bbox_of_subtree(
    elem: ET.Element,
    base_tf: tuple[float, float, float, float, float, float] = _IDENTITY,
) -> tuple[tuple[float, float, float, float] | None, int]:
    """Compute world-space geometric bbox and primitive count inside an SVG <g> subtree."""
    xs: list[float] = []
    ys: list[float] = []
    prim_count = 0

    def _add_pts(tf: tuple[float, ...], pts: list[tuple[float, float]]) -> None:
        for px, py in pts:
            wx, wy = _apply_pt(tf, px, py)
            xs.append(wx)
            ys.append(wy)

    def _walk(node: ET.Element, tf: tuple[float, float, float, float, float, float]) -> None:
        nonlocal prim_count
        ct = _tag(node)
        if ct in _GEOM_TAGS:
            try:
                if ct == "rect":
                    rx, ry = float(node.attrib.get("x", "0")), float(node.attrib.get("y", "0"))
                    rw, rh = float(node.attrib.get("width", "0")), float(node.attrib.get("height", "0"))
                    if rw > 0 and rh > 0:
                        _add_pts(tf, [(rx, ry), (rx + rw, ry), (rx, ry + rh), (rx + rw, ry + rh)])
                        prim_count += 1
                elif ct == "circle":
                    cx, cy, r = float(node.attrib.get("cx", "0")), float(node.attrib.get("cy", "0")), float(node.attrib.get("r", "0"))
                    if r > 0:
                        _add_pts(tf, [(cx - r, cy - r), (cx + r, cy + r), (cx - r, cy + r), (cx + r, cy - r)])
                        prim_count += 1
                elif ct == "line":
                    _add_pts(tf, [
                        (float(node.attrib.get("x1", "0")), float(node.attrib.get("y1", "0"))),
                        (float(node.attrib.get("x2", "0")), float(node.attrib.get("y2", "0"))),
                    ])
                    prim_count += 1
                elif ct == "path":
                    segs = _parse_path_segments(node.attrib.get("d", ""))
                    if segs:
                        prim_count += 1
                        _add_pts(tf, [(p[0], p[1]) for s in segs for p in ((s[0], s[1]), (s[2], s[3]))])
                elif ct in ("polyline", "polygon"):
                    segs = _parse_points_segments(node.attrib.get("points", ""), closed=(ct == "polygon"))
                    if segs:
                        prim_count += 1
                        _add_pts(tf, [(p[0], p[1]) for s in segs for p in ((s[0], s[1]), (s[2], s[3]))])
            except ValueError:
                pass
        for ch in node:
            _walk(ch, _mul_affine(tf, _parse_transform(ch.attrib.get("transform", ""))))

    _walk(elem, base_tf)
    if not xs or not ys:
        return None, prim_count
    bx1, bx2, by1, by2 = min(xs), max(xs), min(ys), max(ys)
    return ((bx1, by1, bx2, by2), prim_count) if (bx2 > bx1 and by2 > by1) else (None, prim_count)


def _union_bbox_area(boxes: list[tuple[float, float, float, float]]) -> float:
    """Compute exact union area of axis-aligned rectangles via X-coordinate sweep."""
    if not boxes:
        return 0.0
    xs = sorted({x for b in boxes for x in (b[0], b[2])})
    total = 0.0
    for i in range(len(xs) - 1):
        x_lo, x_hi = xs[i], xs[i + 1]
        if x_hi - x_lo <= 1e-9:
            continue
        ys = sorted((b[1], b[3]) for b in boxes if b[0] <= x_lo + 1e-9 and b[2] >= x_hi - 1e-9)
        if not ys:
            continue
        cur_y1, cur_y2, cov = ys[0][0], ys[0][1], 0.0
        for y1, y2 in ys[1:]:
            if y1 <= cur_y2:
                cur_y2 = max(cur_y2, y2)
            else:
                cov += cur_y2 - cur_y1
                cur_y1, cur_y2 = y1, y2
        total += (x_hi - x_lo) * (cov + cur_y2 - cur_y1)
    return total


def _collect_group_bboxes(root: ET.Element) -> tuple[list[tuple[float, float, float, float]], set[int]]:
    """Extract world-space symbol bboxes from classed/data-symbol groups or classless leaf-<g> fallback."""
    boxes: list[tuple[float, float, float, float]] = []
    symbol_nodes: set[int] = set()

    def _walk_known(node: ET.Element, tf: tuple[float, float, float, float, float, float]) -> None:
        if _is_symbol_group(node):
            bbox, _ = _bbox_of_subtree(node, tf)
            if bbox is not None:
                boxes.append(bbox)
                symbol_nodes.update(id(c) for c in node.iter())
            return
        for ch in node:
            _walk_known(ch, _mul_affine(tf, _parse_transform(ch.attrib.get("transform", ""))))

    _walk_known(root, _parse_transform(root.attrib.get("transform", "")))
    if boxes:
        return boxes, symbol_nodes

    vb = [float(x) for x in _NUM_RE.findall(root.attrib.get("viewBox", ""))]
    canvas_area = (vb[2] * vb[3]) if len(vb) == 4 and vb[2] > 0 and vb[3] > 0 else 1e9

    def _walk_classless(node: ET.Element, tf: tuple[float, float, float, float, float, float]) -> None:
        if _tag(node) == "g":
            has_tf, has_child_g = bool(node.attrib.get("transform")), any(_tag(ch) == "g" for ch in node)
            if has_tf or not has_child_g:
                bbox, pc = _bbox_of_subtree(node, tf)
                if bbox is not None and (pc >= 1 if has_tf else pc >= 2):
                    w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
                    if w * h < canvas_area * 0.5 and max(w, h) <= 220.0 and (w * h >= 40.0 if has_tf else 100.0 <= w * h <= 40_000.0):
                        boxes.append(bbox)
                        symbol_nodes.update(id(c) for c in node.iter())
                        return
                if has_tf:
                    symbol_nodes.update(id(c) for c in node.iter())
                    return
        for ch in node:
            _walk_classless(ch, _mul_affine(tf, _parse_transform(ch.attrib.get("transform", ""))))

    _walk_classless(root, _parse_transform(root.attrib.get("transform", "")))
    return boxes, symbol_nodes


def _collect_wire_stats(
    root: ET.Element,
    symbol_nodes: set[int],
) -> tuple[int, float, int, int, list[tuple[float, float, float, float]], list[tuple[str, list[tuple[float, float, float, float]]]]]:
    """Extract wire metrics across <path>, <line>, and <polyline> without double-counting conductor-ink."""
    nets: set[str] = set()
    total_len, total_bends, stub_count, anon_idx = 0.0, 0, 0, 0
    segs: list[tuple[float, float, float, float]] = []
    net_segs: list[tuple[str, list[tuple[float, float, float, float]]]] = []

    wire_containers = [
        g for g in root.iter()
        if _tag(g) == "g" and (set(g.attrib.get("class", "").split()) & {"wires", "wire", "nets", "rails"})
    ]
    iter_nodes = [c for g in wire_containers for c in g.iter()] if wire_containers else [e for e in root.iter() if id(e) not in symbol_nodes]
    has_net_routes = any("data-net-id" in n.attrib for n in iter_nodes)

    for child in iter_nodes:
        ct = _tag(child)
        if has_net_routes and child.attrib.get("data-role") == "conductor-ink":
            continue
        if ct == "rect":
            if (child.attrib.get("fill") or "").lower() in {"#ecfeff", "#f0fdfa"} or "stub" in (child.attrib.get("class") or ""):
                stub_count += 1
            continue
        p_segs: list[tuple[float, float, float, float]] = []
        if ct == "line":
            try:
                p_segs = [(float(child.attrib.get("x1", "0")), float(child.attrib.get("y1", "0")),
                           float(child.attrib.get("x2", "0")), float(child.attrib.get("y2", "0")))]
            except ValueError:
                continue
        elif ct == "path":
            p_segs = _parse_path_segments(child.attrib.get("d", ""))
        elif ct == "polyline":
            p_segs = _parse_points_segments(child.attrib.get("points", ""), closed=False)
        else:
            continue
        if not p_segs:
            continue
        anon_idx += 1
        net_id = child.attrib.get("data-net") or child.attrib.get("data-net-id") or f"__{ct[0]}{anon_idx}"
        nets.add(net_id)
        segs.extend(p_segs)
        net_segs.append((net_id, p_segs))
        for x1, y1, x2, y2 in p_segs:
            total_len += ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
        for i in range(1, len(p_segs)):
            ax1, ay1, ax2, ay2 = p_segs[i - 1]
            bx1, by1, bx2, by2 = p_segs[i]
            if abs(ax2 - bx1) <= 1.0 and abs(ay2 - by1) <= 1.0 and ((abs(ay1 - ay2) <= 0.5) != (abs(by1 - by2) <= 0.5)):
                total_bends += 1
    return max(1, len(nets)), total_len, total_bends, stub_count, segs, net_segs


def _count_orthogonal_crossings(net_segs: list[tuple[str, list[tuple[float, float, float, float]]]], tol: float = 1.0) -> int:
    h_segs, v_segs = [], []
    for nid, segs in net_segs:
        for x1, y1, x2, y2 in segs:
            if abs(y1 - y2) <= 0.5 and abs(x2 - x1) > 2.0 * tol:
                h_segs.append((nid, y1, min(x1, x2), max(x1, x2)))
            elif abs(x1 - x2) <= 0.5 and abs(y2 - y1) > 2.0 * tol:
                v_segs.append((nid, x1, min(y1, y2), max(y1, y2)))
    return sum(
        1 for hn, hy, hx1, hx2 in h_segs for vn, vx, vy1, vy2 in v_segs
        if hn != vn and (hx1 + tol < vx < hx2 - tol) and (vy1 + tol < hy < vy2 - tol)
    )


def _compute_symmetry_alignment(boxes: list[tuple[float, float, float, float]]) -> float:
    if len(boxes) < 2:
        return 1.0
    centers = [((b[0] + b[2]) * 0.5, (b[1] + b[3]) * 0.5) for b in boxes]
    aligned = sum(
        1 for i, (cx, cy) in enumerate(centers)
        if any(j != i and (abs(cy - oy) <= 6.0 or abs(cx - ox) <= 6.0) for j, (ox, oy) in enumerate(centers))
    )
    return round(aligned / len(centers), 4)


def _count_interior_departures(segs: list[tuple[float, float, float, float]], boxes: list[tuple[float, float, float, float]]) -> int:
    """Estimate terminal departure defects from external wire endpoints entering symbol interiors."""
    if not segs or not boxes:
        return 0
    defects = 0
    for x1, y1, x2, y2 in segs:
        length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
        if length < 6.0:
            continue
        for sx, sy, ex, ey in ((x1, y1, x2, y2), (x2, y2, x1, y1)):
            step = min(6.0, length * 0.4)
            px, py = sx + ((ex - sx) / length) * step, sy + ((ey - sy) / length) * step
            for bx1, by1, bx2, by2 in boxes:
                on_edge = (
                    (bx1 - 6.0 <= sx <= bx2 + 6.0) and (by1 - 6.0 <= sy <= by2 + 6.0)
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

    boxes, symbol_nodes = _collect_group_bboxes(root)
    if boxes:
        cell_boxes = [
            (b[0] - max(0.0, (48.0 - (b[2] - b[0])) * 0.5), b[1] - max(0.0, (48.0 - (b[3] - b[1])) * 0.5),
             b[2] + max(0.0, (48.0 - (b[2] - b[0])) * 0.5), b[3] + max(0.0, (48.0 - (b[3] - b[1])) * 0.5))
            for b in boxes
        ]
        min_x, min_y = min(b[0] for b in cell_boxes), min(b[1] for b in cell_boxes)
        max_x, max_y = max(b[2] for b in cell_boxes), max(b[3] for b in cell_boxes)
        env_w, env_h = max(1.0, max_x - min_x), max(1.0, max_y - min_y)
        util, ar = min(1.0, _union_bbox_area(cell_boxes) / (env_w * env_h)), max(env_w / env_h, env_h / env_w)
    else:
        vb = [float(x) for x in _NUM_RE.findall(root.attrib.get("viewBox", ""))]
        vw, vh = (vb[2], vb[3]) if len(vb) == 4 else (1.0, 1.0)
        util, ar = 0.0, max(vw / max(1.0, vh), vh / max(1.0, vw))

    net_count, total_len, total_bends, stub_count, segs, net_segs = _collect_wire_stats(root, symbol_nodes)
    crossings = max(audit_wire_wire_crossings(svg), _count_orthogonal_crossings(net_segs))
    return LayoutFeatureVector(
        area_utilization=round(util, 4), aspect_ratio=round(ar, 3),
        wire_bends_per_net=round(total_bends / net_count, 3), wire_len_per_net=round(total_len / net_count, 2),
        wire_crossings_per_net=round(crossings / net_count, 3), local_stub_ratio=round(min(1.0, stub_count / max(1, net_count)), 4),
        text_overlaps=audit_svg_text_overlaps(svg), text_clipping=audit_svg_text_clipping(svg),
        terminal_departures=_count_interior_departures(segs, boxes), symmetry_alignment=_compute_symmetry_alignment(boxes),
    )
