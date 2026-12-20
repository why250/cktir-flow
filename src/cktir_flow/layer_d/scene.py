"""Layer D: Single-parse SVG scene representation shared across all schematic audits."""
from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass

_NUM_RE = re.compile(r"-?\d+(?:\.\d+)?")
_PATH_TOKEN_RE = re.compile(r"[ML]|-?\d+(?:\.\d+)?")
_TF_CMD_RE = re.compile(r"(translate|scale|rotate|matrix)\s*\(([^)]*)\)")

Affine2D = tuple[float, float, float, float, float, float]
IDENTITY_AFFINE: Affine2D = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
_RAIL_STROKES: frozenset[str] = frozenset({"#dc2626", "#475569", "#1e293b", "#334155", "#64748b", "#0f172a"})


@dataclass(frozen=True)
class WirePathEntry:
    """Structured SVG ``<path>`` wire/rail record extracted in a single pass."""

    net: str
    net_class: str
    stroke: str
    in_wires_group: bool
    in_rails_group: bool
    has_data_net: bool
    subpaths: tuple[tuple[tuple[float, float], ...], ...]
    segments: tuple[tuple[float, float, float, float], ...]


@dataclass(frozen=True)
class TextEntry:
    """Structured SVG ``<text>`` record with ``<tspan>`` and affine transform support."""

    text: str
    bbox: tuple[float, float, float, float]
    x: float
    y: float
    font_size: float
    anchor: str
    css_class: str
    fill: str
    data_net_class: str
    category: str | None
    element_index: int


@dataclass(frozen=True)
class ParsedSchematicScene:
    """Immutable single-parse SVG scene shared by all Layer D geometry and aesthetic audits."""

    root: ET.Element | None = None
    viewbox: tuple[float, float, float, float] | None = None
    wire_paths: tuple[WirePathEntry, ...] = ()
    signal_wire_segments: tuple[tuple[float, float, float, float], ...] = ()
    tagged_wire_segments: tuple[tuple[str, float, float, float, float], ...] = ()
    data_net_wire_segments: tuple[tuple[float, float, float, float], ...] = ()
    signal_subpaths: tuple[tuple[tuple[float, float], ...], ...] = ()
    text_entries: tuple[TextEntry, ...] = ()
    text_boxes: tuple[tuple[str, tuple[float, float, float, float]], ...] = ()
    power_text_boxes: tuple[tuple[float, float, float, float], ...] = ()
    device_bboxes: tuple[tuple[float, float, float, float], ...] = ()
    top_power_rail_y: float | None = None
    floating_mutual_refs: tuple[str, ...] = ()
    shape_points: tuple[tuple[float, float], ...] = ()


_EMPTY_SCENE = ParsedSchematicScene()


def svg_tag(el: ET.Element) -> str:
    """Strip XML namespace prefix from an ElementTree tag."""
    return el.tag.rsplit("}", 1)[-1]


def mul_affine(m1: Affine2D, m2: Affine2D) -> Affine2D:
    """Compose two 2D SVG affine transforms ``(a, b, c, d, e, f)``."""
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (
        a1 * a2 + c1 * b2, b1 * a2 + d1 * b2,
        a1 * c2 + c1 * d2, b1 * c2 + d1 * d2,
        a1 * e2 + c1 * f2 + e1, b1 * e2 + d1 * f2 + f1,
    )


def parse_transform(tf_str: str) -> Affine2D:
    """Parse an SVG ``transform`` attribute into an affine matrix ``(a, b, c, d, e, f)``."""
    if not tf_str:
        return IDENTITY_AFFINE
    mat = IDENTITY_AFFINE
    for cmd, args_str in _TF_CMD_RE.findall(tf_str):
        vals = [float(v) for v in _NUM_RE.findall(args_str)]
        if cmd == "translate" and vals:
            mat = mul_affine(mat, (1.0, 0.0, 0.0, 1.0, vals[0], vals[1] if len(vals) > 1 else 0.0))
        elif cmd == "scale" and vals:
            mat = mul_affine(mat, (vals[0], 0.0, 0.0, vals[1] if len(vals) > 1 else vals[0], 0.0, 0.0))
        elif cmd == "rotate" and vals:
            ca, sa = math.cos(math.radians(vals[0])), math.sin(math.radians(vals[0]))
            rot = (ca, sa, -sa, ca, 0.0, 0.0)
            if len(vals) >= 3:
                cx, cy = vals[1], vals[2]
                mat = mul_affine(mul_affine(mul_affine(mat, (1.0, 0.0, 0.0, 1.0, cx, cy)), rot), (1.0, 0.0, 0.0, 1.0, -cx, -cy))
            else:
                mat = mul_affine(mat, rot)
        elif cmd == "matrix" and len(vals) == 6:
            mat = mul_affine(mat, (vals[0], vals[1], vals[2], vals[3], vals[4], vals[5]))
    return mat


def apply_point(m: Affine2D, x: float, y: float) -> tuple[float, float]:
    """Apply an affine transform matrix to a 2D point."""
    if m == IDENTITY_AFFINE:
        return (x, y)
    return (m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5])


def parse_path_subpaths(d_attr: str) -> list[list[tuple[float, float]]]:
    """Parse ``M``/``L`` polylines from an SVG path ``d`` attribute."""
    tokens = _PATH_TOKEN_RE.findall(d_attr)
    subpaths: list[list[tuple[float, float]]] = []
    cur: list[tuple[float, float]] = []
    cmd, i = "", 0
    while i < len(tokens):
        tok = tokens[i]
        if tok in ("M", "L"):
            cmd = tok
            i += 1
            continue
        if i + 1 >= len(tokens):
            break
        pt = (float(tokens[i]), float(tokens[i + 1]))
        i += 2
        if cmd == "M":
            if len(cur) >= 2:
                subpaths.append(cur)
            cur, cmd = [pt], "L"
        elif cmd == "L":
            cur.append(pt)
    if len(cur) >= 2:
        subpaths.append(cur)
    return subpaths


def parse_path_segments(d_attr: str) -> list[tuple[float, float, float, float]]:
    """Parse non-degenerate ``M``/``L`` line segments from an SVG path ``d`` attribute."""
    return [
        (pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1])
        for pts in parse_path_subpaths(d_attr)
        for i in range(len(pts) - 1)
        if abs(pts[i][0] - pts[i + 1][0]) > 1e-6 or abs(pts[i][1] - pts[i + 1][1]) > 1e-6
    ]


def parse_points_segments(points_str: str, *, closed: bool = False) -> list[tuple[float, float, float, float]]:
    """Parse segments from an SVG ``<polyline>`` or ``<polygon>`` ``points`` attribute."""
    nums = [float(x) for x in _NUM_RE.findall(points_str or "")]
    pts = [(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]
    if len(pts) < 2:
        return []
    segs = [(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1]) for i in range(len(pts) - 1)]
    if closed and len(pts) >= 3:
        segs.append((pts[-1][0], pts[-1][1], pts[0][0], pts[0][1]))
    return segs


def estimate_text_bbox(
    x: float,
    y: float,
    text: str,
    font_size: float = 10.0,
    anchor: str = "start",
    *,
    pad_x: float = 0.0,
    pad_y: float = 0.0,
) -> tuple[float, float, float, float]:
    """Unified SVG ``<text>`` bounding box estimator from anchor, font-size, and text length."""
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
    return (x1 - pad_x, y - h * 0.82 - pad_y, x2 + pad_x, y + h * 0.22 + pad_y)


def _safe_float(val: str | None, default: float = 0.0) -> float:
    if val is None:
        return default
    try:
        return float(val.replace("px", "").strip())
    except ValueError:
        return default


def _parse_viewbox(root: ET.Element) -> tuple[float, float, float, float] | None:
    nums = [float(n) for n in _NUM_RE.findall(root.attrib.get("viewBox", ""))]
    return (nums[0], nums[1], nums[2], nums[3]) if len(nums) == 4 else None


def _extract_device_group_bbox(elem: ET.Element, tf: Affine2D) -> tuple[float, float, float, float] | None:
    xs: list[float] = []
    ys: list[float] = []

    def _add(m: Affine2D, px: float, py: float) -> None:
        wx, wy = apply_point(m, px, py)
        xs.append(wx)
        ys.append(wy)

    def _walk(node: ET.Element, cur_tf: Affine2D) -> None:
        ct = svg_tag(node)
        if ct == "path":
            for x1, y1, x2, y2 in parse_path_segments(node.attrib.get("d", "")):
                _add(cur_tf, x1, y1)
                _add(cur_tf, x2, y2)
        elif ct == "line":
            _add(cur_tf, _safe_float(node.attrib.get("x1")), _safe_float(node.attrib.get("y1")))
            _add(cur_tf, _safe_float(node.attrib.get("x2")), _safe_float(node.attrib.get("y2")))
        elif ct == "rect":
            rx, ry = _safe_float(node.attrib.get("x")), _safe_float(node.attrib.get("y"))
            rw, rh = _safe_float(node.attrib.get("width")), _safe_float(node.attrib.get("height"))
            _add(cur_tf, rx, ry)
            _add(cur_tf, rx + rw, ry + rh)
        elif ct == "circle":
            cx, cy, r = _safe_float(node.attrib.get("cx")), _safe_float(node.attrib.get("cy")), _safe_float(node.attrib.get("r"))
            _add(cur_tf, cx - r, cy - r)
            _add(cur_tf, cx + r, cy + r)
        elif ct == "polygon":
            for pair in node.attrib.get("points", "").split():
                if "," in pair:
                    px_s, py_s = pair.split(",", 1)
                    _add(cur_tf, _safe_float(px_s), _safe_float(py_s))
        for child in node:
            _walk(child, mul_affine(cur_tf, parse_transform(child.attrib.get("transform", ""))))

    _walk(elem, tf)
    return (min(xs), min(ys), max(xs), max(ys)) if (xs and ys) else None


def _classify_text(
    cls: str,
    fill: str,
    net_cls: str,
    txt: str,
    *,
    is_root_child: bool,
    group_ctx: str,
    group_ref: str,
    inst_name_seen: list[bool] | None,
) -> str | None:
    if is_root_child:
        if cls.startswith("schematic-header") or (not cls and net_cls != "power" and fill != "#dc2626"):
            return "header"
        if cls in ("instance-name", "device-value", "dc-op"):
            return cls.replace("-", "_")
    elif group_ctx == "instance":
        found = inst_name_seen[0] if inst_name_seen is not None else False
        if cls == "instance-name" or (not found and ((group_ref and txt == group_ref) or fill == "#0f172a")):
            if inst_name_seen is not None:
                inst_name_seen[0] = True
            return "instance_name"
    elif group_ctx == "device" and (cls == "device-value" or fill == "#2563eb"):
        return "device_value"
    elif group_ctx == "dc_op":
        return "dc_op"
    return None


def parse_schematic_svg_once(svg: str) -> ParsedSchematicScene:
    """Parse an SVG schematic once into a structured scene shared by all Layer D audits."""
    if not svg or not svg.strip():
        return _EMPTY_SCENE
    try:
        root = ET.fromstring(svg)
    except ET.ParseError:
        return _EMPTY_SCENE

    viewbox = _parse_viewbox(root)
    wire_paths: list[WirePathEntry] = []
    signal_wire_segments: list[tuple[float, float, float, float]] = []
    tagged_wire_segments: list[tuple[str, float, float, float, float]] = []
    data_net_wire_segments: list[tuple[float, float, float, float]] = []
    signal_subpaths: list[tuple[tuple[float, float], ...]] = []
    text_entries: list[TextEntry] = []
    text_boxes: list[tuple[str, tuple[float, float, float, float]]] = []
    power_text_boxes: list[tuple[float, float, float, float]] = []
    device_bboxes: list[tuple[float, float, float, float]] = []
    power_rail_ys: list[float] = []
    floating_mutual_refs: list[str] = []
    shape_points: list[tuple[float, float]] = []
    anon_wire_idx = 0
    cat_elem_idx = 0

    def _walk(
        node: ET.Element,
        tf: Affine2D,
        is_root_child: bool = False,
        in_wires: bool = False,
        in_rails: bool = False,
        group_ctx: str = "",
        group_ref: str = "",
        inst_name_seen: list[bool] | None = None,
    ) -> None:
        nonlocal anon_wire_idx, cat_elem_idx
        t = svg_tag(node)
        cls = node.attrib.get("class", "")
        cls_tokens = set(cls.split())

        if t == "g":
            n_wires, n_rails = in_wires or ("wires" in cls_tokens), in_rails or ("rails" in cls_tokens)
            n_ctx, n_ref, n_seen = group_ctx, group_ref, inst_name_seen
            if is_root_child:
                if cls.startswith(("device", "instance")):
                    bbox = _extract_device_group_bbox(node, tf)
                    if bbox is not None:
                        device_bboxes.append(bbox)
                if cls.startswith("instance"):
                    n_ctx, n_ref, n_seen = "instance", node.attrib.get("data-ref", ""), [False]
                elif cls.startswith("device"):
                    n_ctx, n_ref = "device", node.attrib.get("data-ref", "")
                elif cls == "dc-op-annotations":
                    n_ctx = "dc_op"
                elif cls in ("rail power", "power-flag"):
                    n_ctx = "power_rail_group"
            if cls == "device mutual" and (m_ref := node.attrib.get("data-ref", "")) and (
                any(svg_tag(c) == "rect" for c in node.iter())
                and any(svg_tag(c) == "line" for c in node.iter())
                and not any(
                    "mutual-coupling" in c.attrib.get("class", "") or "mutual-coupling" in c.attrib.get("id", "")
                    for c in node.iter()
                )
            ):
                floating_mutual_refs.append(m_ref)
            for child in node:
                c_tf = mul_affine(tf, parse_transform(child.attrib.get("transform", "")))
                _walk(child, c_tf, False, n_wires, n_rails, n_ctx, n_ref, n_seen)
            return

        if t == "path":
            subpaths_tf = tuple(
                tuple(apply_point(tf, px, py) for px, py in sp)
                for sp in parse_path_subpaths(node.attrib.get("d", ""))
            )
            segs_tf: list[tuple[float, float, float, float]] = []
            for sp in subpaths_tf:
                for i in range(len(sp) - 1):
                    x1, y1, x2, y2 = sp[i][0], sp[i][1], sp[i + 1][0], sp[i + 1][1]
                    if abs(x1 - x2) > 1e-6 or abs(y1 - y2) > 1e-6:
                        segs_tf.append((x1, y1, x2, y2))
                        shape_points.extend(((x1, y1), (x2, y2)))

            stroke = node.attrib.get("stroke", "").lower()
            net_attr, net_class = node.attrib.get("data-net", ""), node.attrib.get("data-net-class", "")
            if segs_tf and stroke and stroke not in _RAIL_STROKES:
                signal_subpaths.extend(subpaths_tf)
            if is_root_child and (net_class == "power" or "power" in cls_tokens or stroke == "#dc2626"):
                for x1, y1, x2, y2 in segs_tf:
                    if abs(y1 - y2) < 0.5 and abs(x2 - x1) >= 20.0:
                        power_rail_ys.append(y1)
            if net_attr:
                data_net_wire_segments.extend(
                    s for s in segs_tf if abs(s[0] - s[2]) >= 0.5 or abs(s[1] - s[3]) >= 0.5
                )
            if in_wires or in_rails:
                if net_attr:
                    net_name = net_attr
                else:
                    anon_wire_idx += 1
                    net_name = f"__anon_{anon_wire_idx}"
                wire_paths.append(
                    WirePathEntry(net_name, net_class, stroke, in_wires, in_rails, bool(net_attr), subpaths_tf, tuple(segs_tf))
                )
                if in_wires:
                    signal_wire_segments.extend(segs_tf)
                tagged_wire_segments.extend((net_name, x1, y1, x2, y2) for x1, y1, x2, y2 in segs_tf)
            return

        if t == "line":
            shape_points.extend((
                apply_point(tf, _safe_float(node.attrib.get("x1")), _safe_float(node.attrib.get("y1"))),
                apply_point(tf, _safe_float(node.attrib.get("x2")), _safe_float(node.attrib.get("y2"))),
            ))
            return

        if t == "rect":
            rx, ry = _safe_float(node.attrib.get("x")), _safe_float(node.attrib.get("y"))
            rw, rh = _safe_float(node.attrib.get("width")), _safe_float(node.attrib.get("height"))
            shape_points.extend((apply_point(tf, rx, ry), apply_point(tf, rx + rw, ry + rh)))
            return

        if t == "polygon":
            for pair in node.attrib.get("points", "").split():
                if "," in pair:
                    px_s, py_s = pair.split(",", 1)
                    shape_points.append(apply_point(tf, _safe_float(px_s), _safe_float(py_s)))
            return

        if t == "text":
            txt = "".join(node.itertext()).strip()
            if not txt:
                return
            x_s, y_s = node.attrib.get("x"), node.attrib.get("y")
            tx, ty = apply_point(tf, _safe_float(x_s), _safe_float(y_s))
            fs = _safe_float(node.attrib.get("font-size", "10"), 10.0)
            scale_y = math.hypot(tf[2], tf[3])
            if abs(scale_y - 1.0) > 1e-6 and scale_y > 1e-6:
                fs *= scale_y
            anchor, fill, net_cls = node.attrib.get("text-anchor", "start"), node.attrib.get("fill", ""), node.attrib.get("data-net-class", "")
            bbox = estimate_text_bbox(tx, ty, txt, fs, anchor)
            if x_s is not None and y_s is not None:
                text_boxes.append((txt, bbox))
            if is_root_child and (net_cls == "power" or "power" in cls_tokens or fill == "#dc2626"):
                hw = max(14.0, len(txt) * 3.8 + 4.0)
                power_text_boxes.append((tx - hw, ty - 11.0, tx + hw, ty + 2.0))
            elif group_ctx == "power_rail_group":
                hw = max(12.0, len(txt) * 3.5 + 3.0)
                power_text_boxes.append((tx - hw, ty - 10.0, tx + hw, ty + 2.0))
            cat = _classify_text(
                cls, fill, net_cls, txt,
                is_root_child=is_root_child, group_ctx=group_ctx, group_ref=group_ref, inst_name_seen=inst_name_seen,
            )
            elem_idx = cat_elem_idx if cat is not None else -1
            if cat is not None:
                cat_elem_idx += 1
            text_entries.append(TextEntry(txt, bbox, tx, ty, fs, anchor, cls, fill, net_cls, cat, elem_idx))
            return

        for child in node:
            c_tf = mul_affine(tf, parse_transform(child.attrib.get("transform", "")))
            _walk(child, c_tf, False, in_wires, in_rails, group_ctx, group_ref, inst_name_seen)

    root_tf = parse_transform(root.attrib.get("transform", ""))
    for child in root:
        _walk(child, mul_affine(root_tf, parse_transform(child.attrib.get("transform", ""))), True)

    return ParsedSchematicScene(
        root=root,
        viewbox=viewbox,
        wire_paths=tuple(wire_paths),
        signal_wire_segments=tuple(signal_wire_segments),
        tagged_wire_segments=tuple(tagged_wire_segments),
        data_net_wire_segments=tuple(data_net_wire_segments),
        signal_subpaths=tuple(signal_subpaths),
        text_entries=tuple(text_entries),
        text_boxes=tuple(text_boxes),
        power_text_boxes=tuple(power_text_boxes),
        device_bboxes=tuple(device_bboxes),
        top_power_rail_y=min(power_rail_ys) if power_rail_ys else None,
        floating_mutual_refs=tuple(floating_mutual_refs),
        shape_points=tuple(shape_points),
    )


__all__ = [
    "Affine2D",
    "IDENTITY_AFFINE",
    "ParsedSchematicScene",
    "TextEntry",
    "WirePathEntry",
    "apply_point",
    "estimate_text_bbox",
    "mul_affine",
    "parse_path_segments",
    "parse_path_subpaths",
    "parse_points_segments",
    "parse_schematic_svg_once",
    "parse_transform",
    "svg_tag",
]
