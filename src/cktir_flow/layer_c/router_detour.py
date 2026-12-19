"""Layer C: Post-routing U-detour straightening for single-path orthogonal wires."""
from __future__ import annotations


def straighten_u_detours_in_path(
    w_lines: list[str],
    *,
    obstacles: list[tuple[float, float, float, float]],
    aux_obstacles: list[tuple[float, float, float, float]],
    other_pins: list[tuple[float, float]],
    prior_segs: list[tuple[float, float, float, float]],
) -> tuple[list[str], float, int, list[tuple[float, float, float, float]]] | None:
    """Collapse redundant 3-segment U-detours (off-grid micro-jogs) in single-path SVG routes."""
    import re

    from .router import _corner_hits_prior, _segment_is_clear

    if not w_lines:
        return None
    path_idxs = [i for i, ln in enumerate(w_lines) if "<path " in ln and ' d="' in ln]
    if len(path_idxs) != 1:
        return None
    idx = path_idxs[0]
    line = w_lines[idx]
    m = re.search(r'd="([^"]+)"', line)
    if not m:
        return None
    d_str = m.group(1)

    # Split into M-subpaths
    raw_subs = [s.strip() for s in re.split(r"(?=M\s)", d_str.strip()) if s.strip()]
    new_subs: list[str] = []
    all_segs: list[tuple[float, float, float, float]] = []
    total_len = 0.0
    total_bends = 0
    changed = False

    parsed_subs: list[list[tuple[float, float]]] = []
    for sub in raw_subs:
        nums = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", sub)]
        if len(nums) < 4 or len(nums) % 2 != 0:
            return None
        parsed_subs.append([(nums[k], nums[k + 1]) for k in range(0, len(nums), 2)])

    # Collect all endpoints across subpaths so T-junction anchors are never displaced
    all_endpoints: list[tuple[float, float]] = [
        pt for sub_pts in parsed_subs for pt in (sub_pts[0], sub_pts[-1])
    ]

    def _has_junction_on_span(span_pts: list[tuple[float, float]], sub_start: tuple[float, float], sub_end: tuple[float, float]) -> bool:
        for ep in all_endpoints:
            if (abs(ep[0] - sub_start[0]) <= 1.0 and abs(ep[1] - sub_start[1]) <= 1.0) or (
                abs(ep[0] - sub_end[0]) <= 1.0 and abs(ep[1] - sub_end[1]) <= 1.0
            ):
                continue
            for idx_s in range(len(span_pts) - 1):
                a, b = span_pts[idx_s], span_pts[idx_s + 1]
                if (
                    min(a[0], b[0]) - 2.0 <= ep[0] <= max(a[0], b[0]) + 2.0
                    and min(a[1], b[1]) - 2.0 <= ep[1] <= max(a[1], b[1]) + 2.0
                ):
                    return True
        return False

    for pts in parsed_subs:
        sub_start, sub_end = pts[0], pts[-1]
        # Iteratively collapse 4-point U-detours (2 bends -> 0) and Z-staircases (2 bends -> 1 L-corner)
        improved = True
        while improved and len(pts) >= 4:
            improved = False
            for k in range(len(pts) - 3):
                if _has_junction_on_span(pts[k : k + 4], sub_start, sub_end):
                    continue
                p0, p3 = pts[k], pts[k + 3]
                if (abs(p0[0] - p3[0]) <= 1.0 or abs(p0[1] - p3[1]) <= 1.0) and _segment_is_clear(
                    p0[0], p0[1], p3[0], p3[1],
                    obstacles=obstacles, aux_obstacles=aux_obstacles,
                    other_pins=other_pins, prior_segs=prior_segs,
                ):
                    pts = [*pts[: k + 1], *pts[k + 3 :]]
                    improved = True
                    changed = True
                    break
                # Z-staircase -> 1-bend L collapse (strictly reduces bend count by 1)
                for cx, cy in ((p3[0], p0[1]), (p0[0], p3[1])):
                    if _corner_hits_prior(cx, cy, prior_segs):
                        continue
                    if _segment_is_clear(
                        p0[0], p0[1], cx, cy,
                        obstacles=obstacles, aux_obstacles=aux_obstacles,
                        other_pins=other_pins, prior_segs=prior_segs,
                    ) and _segment_is_clear(
                        cx, cy, p3[0], p3[1],
                        obstacles=obstacles, aux_obstacles=aux_obstacles,
                        other_pins=other_pins, prior_segs=prior_segs,
                    ):
                        pts = [*pts[: k + 1], (cx, cy), *pts[k + 3 :]]
                        improved = True
                        changed = True
                        break
                if improved:
                    break
        # Also collapse any 3-point collinear redundancy
        comp: list[tuple[float, float]] = [pts[0]]
        for p in pts[1:]:
            if abs(p[0] - comp[-1][0]) <= 1e-3 and abs(p[1] - comp[-1][1]) <= 1e-3:
                continue
            if len(comp) >= 2:
                a, b = comp[-2], comp[-1]
                if (abs(a[0] - b[0]) <= 1e-3 and abs(b[0] - p[0]) <= 1e-3) or (
                    abs(a[1] - b[1]) <= 1e-3 and abs(b[1] - p[1]) <= 1e-3
                ):
                    comp[-1] = p
                    changed = True
                    continue
            comp.append(p)

        sub_d = f"M {comp[0][0]:.1f} {comp[0][1]:.1f} " + " ".join(
            f"L {px:.1f} {py:.1f}" for px, py in comp[1:]
        )
        new_subs.append(sub_d)
        for k in range(len(comp) - 1):
            a, b = comp[k], comp[k + 1]
            all_segs.append((a[0], a[1], b[0], b[1]))
            total_len += abs(b[0] - a[0]) + abs(b[1] - a[1])
        total_bends += max(0, len(comp) - 2)

    if not changed:
        return None
    new_d = " ".join(new_subs)
    new_lines = list(w_lines)
    new_lines[idx] = line[: m.start(1)] + new_d + line[m.end(1) :]
    return new_lines, total_len, total_bends, all_segs
