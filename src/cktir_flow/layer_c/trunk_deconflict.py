"""Layer C: Monotonic post-route parallel trunk deconfliction.

Slides or re-routes conflicting horizontal trunks onto clear Left-Edge parallel
tracks after the main routing pass finishes, strictly reducing
``parallel_double_lines`` while preserving zero stubs, zero shorts, pin
connectivity, and bounded crossings/bends.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence

from ..config import GRID_UNIT
from .channel_tracks import count_parallel_double_line_conflicts, suggest_clear_parallel_tracks
from .ortho_geom import _count_perp_crossings, _index_prior_hv
from .trunk_bus import _segs_strictly_clear, try_orthogonal_trunk_bus_route


def _count_short_segments(segs: Sequence[tuple[float, float, float, float]]) -> int:
    return sum(
        1
        for x1, y1, x2, y2 in segs
        if 0.5 < (abs(x2 - x1) + abs(y2 - y1)) < 10.0
    )


def _extract_stroke(svg_lines: Sequence[str], default: str = "#0369a1") -> str:
    for ln in svg_lines:
        idx = ln.find('stroke="')
        if idx >= 0:
            end = ln.find('"', idx + 8)
            if end > idx + 8:
                return ln[idx + 8 : end]
    return default


def _render_ortho_segments(
    segs: Sequence[tuple[float, float, float, float]],
    *,
    stroke: str,
    preserve_lines: Sequence[str] = (),
) -> tuple[list[str], float, int]:
    """Render orthogonal segments with exact T-junction dots, total length, and bend count."""
    svg_lines: list[str] = []
    total_len = 0.0
    endpoint_dirs: dict[tuple[float, float], set[str]] = defaultdict(set)
    endpoint_deg: dict[tuple[float, float], int] = defaultdict(int)
    for x1, y1, x2, y2 in segs:
        seg_len = abs(x2 - x1) + abs(y2 - y1)
        if seg_len < 0.5:
            continue
        total_len += seg_len
        svg_lines.append(
            f'    <path d="M {x1:.1f} {y1:.1f} L {x2:.1f} {y2:.1f}" fill="none" stroke="{stroke}" '
            f'stroke-width="1.8" stroke-linecap="butt" stroke-linejoin="miter"/>'
        )
        p1 = (round(x1, 1), round(y1, 1))
        p2 = (round(x2, 1), round(y2, 1))
        orient = "H" if abs(y1 - y2) <= 0.5 else "V"
        endpoint_dirs[p1].add(orient)
        endpoint_dirs[p2].add(orient)
        endpoint_deg[p1] += 1
        endpoint_deg[p2] += 1

    juncs: set[tuple[float, float]] = {pt for pt, deg in endpoint_deg.items() if deg >= 3}
    for x1, y1, x2, y2 in segs:
        if abs(y1 - y2) <= 0.5:
            lo, hi = (x1, x2) if x1 <= x2 else (x2, x1)
            for px, py in endpoint_deg:
                if abs(py - y1) <= 0.5 and lo + 0.5 < px < hi - 0.5:
                    juncs.add((px, py))
        elif abs(x1 - x2) <= 0.5:
            lo, hi = (y1, y2) if y1 <= y2 else (y2, y1)
            for px, py in endpoint_deg:
                if abs(px - x1) <= 0.5 and lo + 0.5 < py < hi - 0.5:
                    juncs.add((px, py))

    h_segs = [
        (min(x1, x2), max(x1, x2), round((y1 + y2) * 0.5, 1))
        for x1, y1, x2, y2 in segs
        if abs(y1 - y2) <= 0.5 and abs(x2 - x1) >= 0.5
    ]
    v_segs = [
        (round((x1 + x2) * 0.5, 1), min(y1, y2), max(y1, y2))
        for x1, y1, x2, y2 in segs
        if abs(x1 - x2) <= 0.5 and abs(y2 - y1) >= 0.5
    ]
    for hx1, hx2, hy in h_segs:
        for vx, vy1, vy2 in v_segs:
            if hx1 + 0.5 < vx < hx2 - 0.5 and vy1 + 0.5 < hy < vy2 - 0.5:
                juncs.add((vx, hy))

    for jx, jy in sorted(juncs):
        svg_lines.append(f'    <circle cx="{jx:.1f}" cy="{jy:.1f}" r="2.6" fill="{stroke}"/>')
    svg_lines.extend(preserve_lines)
    bends = sum(1 for pt, dirs in endpoint_dirs.items() if len(dirs) == 2 and endpoint_deg[pt] == 2)
    return svg_lines, round(total_len, 1), bends


def _all_pins_connected(
    segs: Sequence[tuple[float, float, float, float]],
    net_pts: Sequence[tuple[float, float]],
) -> bool:
    for px, py in net_pts:
        if not any(
            (abs(sy1 - sy2) <= 0.5 and abs(py - sy1) <= 0.6 and min(sx1, sx2) - 0.6 <= px <= max(sx1, sx2) + 0.6)
            or (abs(sx1 - sx2) <= 0.5 and abs(px - sx1) <= 0.6 and min(sy1, sy2) - 0.6 <= py <= max(sy1, sy2) + 0.6)
            for sx1, sy1, sx2, sy2 in segs
        ):
            return False
    return True


def _try_slide_conflicting_h_trunk(
    segs: Sequence[tuple[float, float, float, float]],
    net_pts: Sequence[tuple[float, float]],
    other_h: Sequence[tuple[float, float, float]],
    other_v: Sequence[tuple[float, float, float]],
    other_segs: Sequence[tuple[float, float, float, float]],
    other_pins: Sequence[tuple[float, float]],
    obstacles: Sequence[tuple[float, float, float, float]],
    aux_obstacles: Sequence[tuple[float, float, float, float]],
    *,
    stroke: str,
    preserve_lines: Sequence[str],
    crossing_penalty: float,
    orig_bends: int,
    grid_unit: int,
) -> tuple[list[str], float, int, list[tuple[float, float, float, float]]] | None:
    """Slide a single conflicting horizontal trunk segment to a clear parallel track."""
    pdl_before = count_parallel_double_line_conflicts(segs, other_h, other_v)
    if pdl_before <= 0:
        return None
    xings_before = _count_perp_crossings(segs, other_h, other_v)
    short_before = _count_short_segments(segs)
    step = float(max(10, grid_unit))

    conflicting_h_indices: list[int] = [
        i
        for i, s in enumerate(segs)
        if abs(s[1] - s[3]) <= 0.5
        and abs(s[2] - s[0]) >= 20.0
        and count_parallel_double_line_conflicts([s], other_h, ()) > 0
    ]
    if not conflicting_h_indices:
        return None

    best: tuple[tuple[int, float, int, float], list[tuple[float, float, float, float]]] | None = None
    for h_idx in conflicting_h_indices:
        hx1, hy, hx2, _ = segs[h_idx]
        lo_x, hi_x = (hx1, hx2) if hx1 <= hx2 else (hx2, hx1)
        if any(
            j != h_idx
            and abs(s[1] - s[3]) <= 0.5
            and abs(s[1] - hy) <= 0.5
            and max(lo_x, min(s[0], s[2])) <= min(hi_x, max(s[0], s[2])) + 0.5
            for j, s in enumerate(segs)
        ):
            continue

        cand_ys = list(suggest_clear_parallel_tracks(hy, lo_x, hi_x, other_h, pitch=step))
        for d in (12.0, -12.0, 14.0, -14.0, 16.0, -16.0, 20.0, -20.0, 24.0, -24.0, 30.0, -30.0, 36.0, -36.0):
            cand_ys.append(round(hy + d, 1))

        for new_y in dict.fromkeys(round(c, 1) for c in cand_ys):
            if abs(new_y - hy) < 1.0:
                continue
            new_segs: list[tuple[float, float, float, float]] = []
            valid_transform = True
            for j, (x1, y1, x2, y2) in enumerate(segs):
                if j == h_idx:
                    new_segs.append((lo_x, new_y, hi_x, new_y))
                    continue
                if abs(x1 - x2) <= 0.5 and lo_x - 0.5 <= x1 <= hi_x + 0.5:
                    t1 = abs(y1 - hy) <= 0.5
                    t2 = abs(y2 - hy) <= 0.5
                    if t1 and t2:
                        valid_transform = False
                        break
                    if t1:
                        if abs(y2 - new_y) >= 0.5:
                            new_segs.append((x1, new_y, x2, y2))
                        continue
                    if t2:
                        if abs(y1 - new_y) >= 0.5:
                            new_segs.append((x1, y1, x2, new_y))
                        continue
                new_segs.append((x1, y1, x2, y2))
            if not valid_transform:
                continue
            for px, py in net_pts:
                if abs(py - hy) <= 0.5 and lo_x - 0.5 <= px <= hi_x + 0.5:
                    covered = any(
                        abs(sx1 - sx2) <= 0.5
                        and abs(sx1 - px) <= 0.5
                        and min(sy1, sy2) - 0.5 <= min(py, new_y)
                        and max(sy1, sy2) + 0.5 >= max(py, new_y)
                        for sx1, sy1, sx2, sy2 in new_segs
                    )
                    if not covered:
                        new_segs.append((px, py, px, new_y))
            if not _all_pins_connected(new_segs, net_pts):
                continue
            if not _segs_strictly_clear(
                new_segs, obstacles, aux_obstacles, other_pins, other_segs, net_pins=net_pts
            ):
                continue
            pdl_after = count_parallel_double_line_conflicts(new_segs, other_h, other_v)
            if pdl_after >= pdl_before:
                continue
            xings_after = _count_perp_crossings(new_segs, other_h, other_v)
            if xings_after > xings_before + 1:
                continue
            if _count_short_segments(new_segs) > short_before:
                continue
            cost_key = (
                pdl_after,
                xings_after * crossing_penalty + abs(new_y - hy) * 0.2,
                xings_after,
                abs(new_y - hy),
            )
            if best is None or cost_key < best[0]:
                best = (cost_key, new_segs)

    if best is None:
        return None
    svg_lines, tlen, bends = _render_ortho_segments(best[1], stroke=stroke, preserve_lines=preserve_lines)
    if bends > orig_bends + 2:
        return None
    return svg_lines, tlen, bends, best[1]


def deconflict_parallel_trunks(
    routed_records: list[tuple[str, list[str], float, int, bool, list[tuple[float, float, float, float]]]],
    *,
    net_points: Mapping[str, Sequence[tuple[float, float]]],
    base_prior_segs: Sequence[tuple[float, float, float, float]],
    obstacles: Sequence[tuple[float, float, float, float]],
    aux_obstacles: Sequence[tuple[float, float, float, float]],
    all_pin_pts: Sequence[tuple[float, float]],
    crossing_penalty: float = 12.0,
    grid_unit: int = GRID_UNIT,
    max_passes: int = 2,
) -> int:
    """Monotonically slide or re-route conflicting trunks onto clear parallel tracks."""
    improved = 0
    for _ in range(max(1, max_passes)):
        pass_changed = False
        for idx, (net, w_lines, _w_len, w_bends, is_stub, segs) in enumerate(routed_records):
            if is_stub or not segs:
                continue
            pts = net_points.get(net, ())
            if len(pts) < 2:
                continue
            other_segs: list[tuple[float, float, float, float]] = list(base_prior_segs)
            for j, rec in enumerate(routed_records):
                if j != idx and rec[5]:
                    other_segs.extend(rec[5])
            ph, pv = _index_prior_hv(other_segs)
            pdl_before = count_parallel_double_line_conflicts(segs, ph, pv)
            if pdl_before <= 0:
                continue
            other_pins = [
                pt
                for pt in all_pin_pts
                if not any(abs(pt[0] - p[0]) < 1.0 and abs(pt[1] - p[1]) < 1.0 for p in pts)
            ]
            stroke = _extract_stroke(w_lines)
            preserve_lines = [ln for ln in w_lines if "<text" in ln]

            slid = _try_slide_conflicting_h_trunk(
                segs,
                pts,
                ph,
                pv,
                other_segs,
                other_pins,
                obstacles,
                aux_obstacles,
                stroke=stroke,
                preserve_lines=preserve_lines,
                crossing_penalty=crossing_penalty,
                orig_bends=w_bends,
                grid_unit=grid_unit,
            )
            if slid is not None:
                c_lines, c_len, c_bends, c_segs = slid
                routed_records[idx] = (net, c_lines, c_len, c_bends, False, c_segs)
                improved += 1
                pass_changed = True
                continue

            if preserve_lines or not (3 <= len(pts) <= 18):
                continue
            cand = try_orthogonal_trunk_bus_route(
                pts,
                obstacles,
                (ph, pv),
                other_pins,
                crossing_penalty=crossing_penalty,
                aux_obstacles=aux_obstacles,
                prior_segs=other_segs,
                stroke=stroke,
                grid_unit=grid_unit,
            )
            if cand is None:
                continue
            c_lines, c_len, c_bends, c_segs = cand
            pdl_after = count_parallel_double_line_conflicts(c_segs, ph, pv)
            if pdl_after >= pdl_before:
                continue
            xings_before = _count_perp_crossings(segs, ph, pv)
            xings_after = _count_perp_crossings(c_segs, ph, pv)
            if xings_after > xings_before + 1 or c_bends > w_bends + 2:
                continue
            if _count_short_segments(c_segs) > _count_short_segments(segs):
                continue
            routed_records[idx] = (net, c_lines, c_len, c_bends, False, c_segs)
            improved += 1
            pass_changed = True
        if not pass_changed:
            break
    return improved


__all__ = ["deconflict_parallel_trunks"]
