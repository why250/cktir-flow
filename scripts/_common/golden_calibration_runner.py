"""Layer D: Pairwise ranking calibration, Bradley-Terry sensitivity fit, and visual-diff audit."""
from __future__ import annotations

import io
import json
import math
import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from cktir_flow.layer_d.defects import audit_svg_text_clipping
from cktir_flow.layer_d.scene import (
    IDENTITY_AFFINE as _IDENTITY,
)
from cktir_flow.layer_d.scene import (
    ParsedSchematicScene,
    parse_schematic_svg_once,
)
from cktir_flow.layer_d.scene import (
    apply_point as _apply_pt,
)
from cktir_flow.layer_d.scene import (
    mul_affine as _mul_affine,
)
from cktir_flow.layer_d.scene import (
    parse_path_segments as _parse_path_segments,
)
from cktir_flow.layer_d.scene import (
    parse_points_segments as _parse_points_segments,
)
from cktir_flow.layer_d.scene import (
    parse_transform as _parse_transform,
)
from cktir_flow.layer_d.scene import (
    svg_tag as _tag,
)

_GEOM_TAGS: frozenset[str] = frozenset({"line", "path", "circle", "polygon", "polyline", "rect"})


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

    def _add_pts(tf: tuple[float, float, float, float, float, float], pts: list[tuple[float, float]]) -> None:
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


def _collect_group_bboxes(
    root: ET.Element,
    viewbox: tuple[float, float, float, float] | None,
) -> tuple[list[tuple[float, float, float, float]], set[int]]:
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

    canvas_area = (viewbox[2] * viewbox[3]) if (viewbox is not None and viewbox[2] > 0 and viewbox[3] > 0) else 1e9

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



def _count_text_overlaps(scene: ParsedSchematicScene, pad: float = 0.5) -> int:
    boxes = scene.text_boxes
    return sum(
        1 for i in range(len(boxes)) for j in range(i + 1, len(boxes))
        if (boxes[i][1][0] + pad < boxes[j][1][2] and boxes[j][1][0] + pad < boxes[i][1][2])
        and (boxes[i][1][1] + pad < boxes[j][1][3] and boxes[j][1][1] + pad < boxes[i][1][3])
    )

def extract_layout_features(
    svg: str,
    *,
    scene: ParsedSchematicScene | None = None,
) -> LayoutFeatureVector:
    """Extract style-agnostic geometric features identically for Golden and Flow SVGs."""
    sc = scene or parse_schematic_svg_once(svg)
    if sc.root is None:
        return LayoutFeatureVector(0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0, 0, 0, 0.0)

    boxes, symbol_nodes = _collect_group_bboxes(sc.root, sc.viewbox)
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
        vw, vh = (sc.viewbox[2], sc.viewbox[3]) if sc.viewbox is not None else (1.0, 1.0)
        util, ar = 0.0, max(vw / max(1.0, vh), vh / max(1.0, vw))

    net_count, total_len, total_bends, stub_count, segs, net_segs = _collect_wire_stats(sc.root, symbol_nodes)
    crossings = _count_orthogonal_crossings(net_segs)
    return LayoutFeatureVector(
        area_utilization=round(util, 4), aspect_ratio=round(ar, 3),
        wire_bends_per_net=round(total_bends / net_count, 3), wire_len_per_net=round(total_len / net_count, 2),
        wire_crossings_per_net=round(crossings / net_count, 3), local_stub_ratio=round(min(1.0, stub_count / max(1, net_count)), 4),
        text_overlaps=_count_text_overlaps(sc), text_clipping=audit_svg_text_clipping(svg, scene=sc),
        terminal_departures=_count_interior_departures(segs, boxes), symmetry_alignment=_compute_symmetry_alignment(boxes),
    )

# Calibrated penalty weights over LayoutFeatureVector (pure geometric, zero style bias).
# v0.17.3 true-metric Bradley-Terry calibrated defaults (bounded within ±20% of v0.16.3 priors).
DEFAULT_CALIBRATION_WEIGHTS: dict[str, float] = {
    "util_deficit": 24.0,
    "aspect_excess": 5.0,
    "wire_bends_per_net": 3.4,
    "wire_len_per_net": 0.017,
    "wire_crossings_per_net": 5.2,
    "local_stub_excess": 24.0,
    "text_overlaps": 3.2,
    "text_clipping": 8.0,
    "terminal_departures": 2.2,
    "symmetry_deficit": 5.5,
}


@dataclass(frozen=True)
class CorpusPriors:
    """Empirical quantile priors extracted from a Golden SVG corpus."""

    sample_count: int
    quantiles: dict[str, dict[str, float]]


@dataclass(frozen=True)
class PairwiseAuditEntry:
    """Single Golden (G) vs Flow (F) pairwise ranking comparison."""

    circuit_id: str
    split: str
    golden_score: float
    flow_score: float
    gap: float  # Score(G) - Score(F)
    inverted: bool  # True when Score(F) >= Score(G) - margin
    feature_deltas: dict[str, float]  # feat(F) - feat(G)
    golden_features: dict[str, float]
    flow_features: dict[str, float]


@dataclass(frozen=True)
class CalibrationReport:
    """Aggregated pairwise ranking accuracy, inversion cases, and feature-delta attribution."""

    split: str
    margin: float
    pair_count: int
    pairwise_accuracy: float
    inversion_count: int
    inversion_rate: float
    mean_gap: float
    mean_feature_deltas: dict[str, float]
    weights: dict[str, float]
    top_inversions: tuple[PairwiseAuditEntry, ...]
    entries: tuple[PairwiseAuditEntry, ...]


def _percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 4)
    idx = (len(sorted_vals) - 1) * p
    lo = int(math.floor(idx))
    hi = min(len(sorted_vals) - 1, lo + 1)
    frac = idx - lo
    return round(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac, 4)


def extract_corpus_priors(vectors: Sequence[LayoutFeatureVector]) -> CorpusPriors:
    """Compute p25 / median / p75 geometric quantiles from a Golden SVG corpus."""
    if not vectors:
        return CorpusPriors(sample_count=0, quantiles={})
    keys = list(vectors[0].as_dict().keys())
    quantiles: dict[str, dict[str, float]] = {}
    for k in keys:
        vals = sorted(v.as_dict()[k] for v in vectors)
        quantiles[k] = {
            "p25": _percentile(vals, 0.25),
            "median": _percentile(vals, 0.50),
            "p75": _percentile(vals, 0.75),
        }
    return CorpusPriors(sample_count=len(vectors), quantiles=quantiles)


def _penalty_components(vec: LayoutFeatureVector) -> dict[str, float]:
    """Convert raw LayoutFeatureVector into non-negative defect terms for linear scoring."""
    return {
        "util_deficit": max(0.0, 0.32 - vec.area_utilization) + max(0.0, vec.area_utilization - 0.72) * 0.8,
        "aspect_excess": max(0.0, vec.aspect_ratio - 2.8),
        "wire_bends_per_net": max(0.0, vec.wire_bends_per_net),
        "wire_len_per_net": max(0.0, vec.wire_len_per_net),
        "wire_crossings_per_net": max(0.0, vec.wire_crossings_per_net),
        "local_stub_excess": max(0.0, vec.local_stub_ratio - 0.05),
        "text_overlaps": float(max(0, vec.text_overlaps)),
        "text_clipping": float(max(0, vec.text_clipping)),
        "terminal_departures": float(max(0, vec.terminal_departures)),
        "symmetry_deficit": max(0.0, 1.0 - vec.symmetry_alignment),
    }


def score_feature_vector(
    vec: LayoutFeatureVector,
    *,
    weights: Mapping[str, float] | None = None,
) -> float:
    """Compute unified style-agnostic layout score in [0.0, 100.0] for Golden or Flow SVGs."""
    w = weights or DEFAULT_CALIBRATION_WEIGHTS
    comps = _penalty_components(vec)
    penalty = sum(comps[k] * float(w.get(k, 0.0)) for k in comps)
    return round(max(0.0, min(100.0, 100.0 - penalty)), 2)


def fit_bradley_terry_weights(
    pairs: Sequence[tuple[LayoutFeatureVector, LayoutFeatureVector]],
    *,
    base_weights: Mapping[str, float] | None = None,
    lr: float = 0.25,
    epochs: int = 160,
    l2: float = 0.08,
    max_rel_delta: float | None = 0.30,
) -> dict[str, float]:
    """Pure-stdlib Bradley-Terry / logistic sensitivity fit so Score(G) > Score(F) on calibration pairs."""
    keys = list(DEFAULT_CALIBRATION_WEIGHTS.keys())
    init = dict(base_weights or DEFAULT_CALIBRATION_WEIGHTS)
    if not pairs:
        return init

    # Normalize each feature difference scale for numerically stable gradient ascent
    scales: dict[str, float] = {}
    diffs: list[dict[str, float]] = []
    for g_vec, f_vec in pairs:
        gc = _penalty_components(g_vec)
        fc = _penalty_components(f_vec)
        diffs.append({k: fc[k] - gc[k] for k in keys})
    for k in keys:
        rms = math.sqrt(sum(d[k] * d[k] for d in diffs) / len(diffs))
        scales[k] = max(rms, 1e-3)

    # Optimize bounded non-negative multipliers around base weights
    mult = {k: 1.0 for k in keys}
    for _ in range(epochs):
        grad = {k: 0.0 for k in keys}
        for d in diffs:
            # Score(G) - Score(F) = sum_k w_k * (fc_k - gc_k)
            margin_val = sum((init[k] * mult[k]) * d[k] for k in keys)
            # Sigmoid of scaled margin (target: margin_val > 0)
            z = max(-30.0, min(30.0, margin_val * 0.25))
            prob = 1.0 / (1.0 + math.exp(-z))
            err = 1.0 - prob
            for k in keys:
                grad[k] += err * (d[k] / scales[k])
        inv_n = 1.0 / len(diffs)
        for k in keys:
            step = lr * (grad[k] * inv_n - l2 * (mult[k] - 1.0))
            lo_m = max(0.25, 1.0 - max_rel_delta) if max_rel_delta is not None else 0.25
            hi_m = min(3.0, 1.0 + max_rel_delta) if max_rel_delta is not None else 3.0
            mult[k] = max(lo_m, min(hi_m, mult[k] + step))

    return {k: round(init[k] * mult[k], 4) for k in keys}


def evaluate_calibration_pairs(
    pairs: Sequence[tuple[str, str, LayoutFeatureVector, LayoutFeatureVector]],
    *,
    split: str = "calibration",
    margin: float = 8.0,
    top_k: int = 15,
    weights: Mapping[str, float] | None = None,
) -> CalibrationReport:
    """Evaluate (circuit_id, split, golden_vec, flow_vec) pairs for ranking accuracy and inversions."""
    w = dict(weights or DEFAULT_CALIBRATION_WEIGHTS)
    entries: list[PairwiseAuditEntry] = []
    delta_sums: dict[str, float] = {}

    for cid, sp, g_vec, f_vec in pairs:
        g_sc = score_feature_vector(g_vec, weights=w)
        f_sc = score_feature_vector(f_vec, weights=w)
        gap = round(g_sc - f_sc, 2)
        gd = g_vec.as_dict()
        fd = f_vec.as_dict()
        deltas = {k: round(fd[k] - gd[k], 4) for k in gd}
        for k, val in deltas.items():
            delta_sums[k] = delta_sums.get(k, 0.0) + val
        entries.append(
            PairwiseAuditEntry(
                circuit_id=cid,
                split=sp,
                golden_score=g_sc,
                flow_score=f_sc,
                gap=gap,
                inverted=(f_sc >= g_sc - margin),
                feature_deltas=deltas,
                golden_features=gd,
                flow_features=fd,
            )
        )

    n = len(entries)
    if n == 0:
        return CalibrationReport(
            split=split, margin=margin, pair_count=0, pairwise_accuracy=0.0,
            inversion_count=0, inversion_rate=0.0, mean_gap=0.0,
            mean_feature_deltas={}, weights=w, top_inversions=(), entries=(),
        )

    correct = sum(1 for e in entries if e.golden_score > e.flow_score)
    inversions = [e for e in entries if e.inverted]
    inversions.sort(key=lambda e: (e.gap, e.circuit_id))
    mean_deltas = {k: round(v / n, 4) for k, v in sorted(delta_sums.items())}
    mean_gap = round(sum(e.gap for e in entries) / n, 2)

    return CalibrationReport(
        split=split,
        margin=margin,
        pair_count=n,
        pairwise_accuracy=round(correct / n, 4),
        inversion_count=len(inversions),
        inversion_rate=round(len(inversions) / n, 4),
        mean_gap=mean_gap,
        mean_feature_deltas=mean_deltas,
        weights=w,
        top_inversions=tuple(inversions[: max(1, top_k)]),
        entries=tuple(entries),
    )


def render_visual_diff_png(
    golden_svg: str,
    flow_svg: str,
    out_png: Path,
    *,
    title: str = "",
    golden_score: float = 0.0,
    flow_score: float = 0.0,
) -> bool:
    """Render side-by-side Golden vs Flow PNG when optional cairosvg + Pillow are installed."""
    try:
        import cairosvg  # type: ignore[import-not-found]
        from PIL import Image, ImageDraw  # type: ignore[import-not-found]
    except Exception:
        return False

    g_bytes = cairosvg.svg2png(bytestring=golden_svg.encode("utf-8"), output_width=640)
    f_bytes = cairosvg.svg2png(bytestring=flow_svg.encode("utf-8"), output_width=640)
    g_img = Image.open(io.BytesIO(g_bytes)).convert("RGB")
    f_img = Image.open(io.BytesIO(f_bytes)).convert("RGB")

    pad, hdr = 16, 36
    w = g_img.width + f_img.width + pad * 3
    h = max(g_img.height, f_img.height) + hdr + pad * 2
    canvas = Image.new("RGB", (w, h), (255, 255, 255))
    draw = ImageDraw.Draw(canvas)
    draw.text((pad, 10), f"{title} | Golden: {golden_score:.1f}", fill=(15, 23, 42))
    draw.text((g_img.width + pad * 2, 10), f"Flow: {flow_score:.1f}", fill=(15, 118, 110))
    canvas.paste(g_img, (pad, hdr))
    canvas.paste(f_img, (g_img.width + pad * 2, hdr))
    out_png.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_png)
    return True


def write_calibration_reports(report: CalibrationReport, out_dir: Path) -> tuple[Path, Path]:
    """Write calibration_report.json and human-readable calibration_report.md to out_dir."""
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "calibration_report.json"
    md_path = out_dir / "calibration_report.md"

    json_path.write_text(json.dumps(asdict(report), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    lines = [
        f"# Golden Corpus Calibration Report (`{report.split}`)",
        "",
        f"- **Pairs evaluated**: {report.pair_count}",
        f"- **Pairwise Ranking Accuracy** (`Score(G) > Score(F)`): **{report.pairwise_accuracy * 100:.1f}%**",
        f"- **Inversion Rate** (`Score(F) >= Score(G) - {report.margin:.1f}`): **{report.inversion_rate * 100:.1f}%** ({report.inversion_count}/{report.pair_count})",
        f"- **Mean Gap** (`Score(G) - Score(F)`): **{report.mean_gap:+.2f}**",
        "",
        "## Mean Feature Deltas (`feat(F) - feat(G)`)",
        "",
        "| Feature | Mean Delta |",
        "| :--- | ---: |",
        *(f"| `{k}` | {v:+.4f} |" for k, v in sorted(report.mean_feature_deltas.items())),
        "",
        "## Top Inversion Cases",
        "",
        "| Circuit | Golden | Flow | Gap |",
        "| :--- | ---: | ---: | ---: |",
        *(f"| `{e.circuit_id}` | {e.golden_score:.1f} | {e.flow_score:.1f} | {e.gap:+.2f} |" for e in report.top_inversions),
        "",
    ]
    md_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, md_path
