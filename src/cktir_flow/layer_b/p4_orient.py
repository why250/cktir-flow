"""Layer B — Post-placement device orientation & vertical channel-pin alignment passes."""
from __future__ import annotations

from collections import defaultdict

from cktir.model import Module

from ..layer_a.primitives import SymbolRender, count_overlaps, render_device_symbol, symbol_center

_ACTIVE_KINDS: frozenset[str] = frozenset({"nmos", "pmos", "npn", "pnp"})
_TWO_TERM_KINDS: frozenset[str] = frozenset({"res", "cap", "ind", "diode", "isrc", "vsrc"})
_PASSIVE_KINDS: frozenset[str] = frozenset({"res", "cap", "ind"})


def _is_vertical_two_term(sym: SymbolRender) -> bool:
    return "P" in sym.pins and "N" in sym.pins and abs(sym.pins["P"][0] - sym.pins["N"][0]) < 1.0


def _symbol_center(sym: SymbolRender) -> tuple[float, float]:
    return symbol_center(sym)


def _infer_symbol_orientation(dev: object, sym: SymbolRender) -> tuple[bool, bool, bool]:
    """Read canonical (flip_x, horizontal, swap_pn) pose metadata from SymbolRender."""
    _ = dev
    return (sym.flip_x, sym.horizontal, sym.swap_pn)


def _collect_net_pins(
    module: Module,
    placed_devs: dict[str, SymbolRender],
    placed_insts: dict[str, SymbolRender] | None = None,
    *,
    exclude_rails: set[str] | frozenset[str] = frozenset(),
    exclude_refs: set[str] | frozenset[str] = frozenset(),
) -> dict[str, list[tuple[str, float, float]]]:
    net_pins: dict[str, list[tuple[str, float, float]]] = defaultdict(list)
    for ref, sym in placed_devs.items():
        dev = module.devices.get(ref)
        if dev is None or ref in exclude_refs:
            continue
        for pname, pt in sym.pins.items():
            net = dev.pins.get(pname, "")
            if net and net not in exclude_rails:
                net_pins[net].append((ref, pt[0], pt[1]))
    if placed_insts:
        for name, sym in placed_insts.items():
            inst = module.instances.get(name)
            if inst is None:
                continue
            for pname, pt in sym.pins.items():
                net = inst.pin_bindings.get(pname, "")
                if net and net not in exclude_rails:
                    net_pins[net].append((f"inst:{name}", pt[0], pt[1]))
    return net_pins


def _align_vertical_channel_pins(
    module: Module,
    placed_devs: dict[str, SymbolRender],
    placed_insts: dict[str, SymbolRender],
    slot_map: dict[str, object],
    power_rails: set[str],
    ground_rails: set[str],
    *,
    locked_refs: frozenset[str] = frozenset(),
) -> None:
    """Align vertically stacked active-device channels (D/S/C/E) and series vertical 2-terminal devices."""
    if len(placed_devs) < 2:
        return
    all_rails = power_rails | ground_rails
    port_names = set(module.ports.keys()) - all_rails
    channel_pins = {"D", "S", "C", "E"}

    net_chan: dict[str, list[tuple[str, float, float]]] = defaultdict(list)
    for ref, sym in placed_devs.items():
        dev = module.devices.get(ref)
        if dev is None:
            continue
        if dev.kind in _ACTIVE_KINDS:
            pnames = [p for p in sym.pins if p in channel_pins]
        elif dev.kind in _TWO_TERM_KINDS and _is_vertical_two_term(sym):
            pnames = ["P", "N"]
        else:
            continue
        for pname in pnames:
            net = dev.pins.get(pname, "")
            if net and net not in all_rails:
                pt = sym.pins[pname]
                net_chan[net].append((ref, pt[0], pt[1]))

    adj: dict[str, set[str]] = defaultdict(set)
    for entries in net_chan.values():
        if len(entries) < 2:
            continue
        for i, (r1, x1, y1) in enumerate(entries):
            for r2, x2, y2 in entries[i + 1 :]:
                if r1 != r2 and abs(y1 - y2) >= 40.0 and abs(x1 - x2) <= 48.0:
                    adj[r1].add(r2)
                    adj[r2].add(r1)
    if not adj:
        return

    def _chan_x(ref: str) -> float:
        sym = placed_devs[ref]
        for pn in ("D", "S", "C", "E", "P", "N"):
            if pn in sym.pins:
                return sym.pins[pn][0]
        return symbol_center(sym)[0]

    def _anchor_priority(ref: str) -> tuple[int, int, int, float, str]:
        dev = module.devices[ref]
        g_net = dev.pins.get("G") or dev.pins.get("B") or ""
        return (
            1 if ref in locked_refs else 0,
            1 if dev.kind in _ACTIVE_KINDS else 0,
            1 if g_net in port_names else 0,
            symbol_center(placed_devs[ref])[1],
            ref,
        )

    visited: set[str] = set()
    inst_boxes = [sr.bbox for sr in placed_insts.values()]
    for start in sorted(adj.keys()):
        if start in visited:
            continue
        comp: list[str] = []
        stack = [start]
        while stack:
            cur = stack.pop()
            if cur in visited:
                continue
            visited.add(cur)
            comp.append(cur)
            stack.extend(nb for nb in adj[cur] if nb not in visited)
        if len(comp) < 2:
            continue
        aligned_full = False
        first_trials: dict[str, SymbolRender] = {}
        for idx, anchor_ref in enumerate(sorted(comp, key=_anchor_priority, reverse=True)):
            target_x = _chan_x(anchor_ref)
            trial_syms: dict[str, SymbolRender] = {}
            for ref in comp:
                if ref in locked_refs:
                    continue
                dx = target_x - _chan_x(ref)
                if abs(dx) < 0.5 or abs(dx) > 48.0:
                    continue
                sym = placed_devs[ref]
                base_cx, base_cy = _symbol_center(sym)
                slot = slot_map.get(ref)
                fx, hz, sw = _infer_symbol_orientation(module.devices[ref], sym)
                trial_syms[ref] = render_device_symbol(
                    module.devices[ref], base_cx + dx, base_cy,
                    flip_x=getattr(slot, "flip_x", fx) if slot is not None else fx,
                    horizontal=getattr(slot, "horizontal", hz) if slot is not None else hz,
                    swap_pn=sw,
                )
            if idx == 0:
                first_trials = trial_syms
            if not trial_syms:
                aligned_full = True
                break
            test_bboxes = [trial_syms[r].bbox if r in trial_syms else sr.bbox for r, sr in placed_devs.items()] + inst_boxes
            if count_overlaps(test_bboxes) == 0:
                placed_devs.update(trial_syms)
                aligned_full = True
                break
        if not aligned_full and first_trials:
            for ref, cand_sym in first_trials.items():
                single_bboxes = [cand_sym.bbox if r == ref else sr.bbox for r, sr in placed_devs.items()] + inst_boxes
                if count_overlaps(single_bboxes) == 0:
                    placed_devs[ref] = cand_sym


def _score_passive_y(
    y_val: float, cur_y: float, ray_targets: list[tuple[float, float, str | None]],
    stem_spans: list[tuple[float, float, float]],
    other_boxes_by_ref: dict[str, tuple[float, float, float, float]],
    other_inst_boxes: list[tuple[float, float, float, float]],
    text_by_ref: dict[str, list[tuple[float, float, float, float]]],
) -> tuple[int, int, float]:
    from ..layer_c.ortho_router import _segment_hits_any_obstacle

    blocked = 0
    for xa, xb, tgt_ref in ray_targets:
        boxes = [b for r, b in other_boxes_by_ref.items() if r != tgt_ref] + other_inst_boxes
        aux = [tb for r, tbs in text_by_ref.items() if r != tgt_ref for tb in tbs] + [
            (b[0], b[1] - 8.0, b[2], b[3] + 8.0) for b in boxes
        ]
        if _segment_hits_any_obstacle(min(xa, xb), y_val, max(xa, xb), y_val, boxes, aux):
            blocked += 1
    outside = sum(1 for _sx, lo, hi in stem_spans if not (lo - 1.0 <= y_val <= hi + 1.0))
    return (blocked, outside, abs(y_val - cur_y))


def _align_horizontal_passives_to_corridors(
    module: Module, placed_devs: dict[str, SymbolRender], placed_insts: dict[str, SymbolRender],
    slot_map: dict[str, object], power_rails: set[str], ground_rails: set[str],
    *, locked_refs: frozenset[str] = frozenset(),
) -> None:
    """Shift horizontal 2-terminal signal passives into clear inter-tier corridors aligned with neighbor stems."""
    if len(placed_devs) < 2:
        return
    from ..layer_a.symbols_rf import resolve_coupled_mutual_refs
    from ..layer_d.defects import extract_symbol_text_obstacles

    all_rails = power_rails | ground_rails
    port_names = set(module.ports.keys()) - all_rails
    coupled_mutuals = set(resolve_coupled_mutual_refs(module, placed_devs))
    net_pins = _collect_net_pins(module, placed_devs, exclude_rails=all_rails, exclude_refs=coupled_mutuals)
    all_xs = [b for r, sym in placed_devs.items() if r not in coupled_mutuals for b in (sym.bbox[0], sym.bbox[2])]
    min_x, max_x = min(all_xs, default=180.0) - 60.0, max(all_xs, default=800.0) + 60.0
    text_by_ref = {
        r: extract_symbol_text_obstacles([sr.svg], include_device_values=True, include_device_refs=True)
        for r, sr in placed_devs.items() if r not in coupled_mutuals
    }
    inst_boxes = [sr.bbox for sr in placed_insts.values()]

    for ref, sym in list(placed_devs.items()):
        dev = module.devices.get(ref)
        if ref in locked_refs or ref in coupled_mutuals or dev is None or dev.kind not in _TWO_TERM_KINDS or "P" not in sym.pins or "N" not in sym.pins:
            continue
        p_pt, n_pt = sym.pins["P"], sym.pins["N"]
        net_p, net_n = dev.pins.get("P", ""), dev.pins.get("N", "")
        if abs(p_pt[1] - n_pt[1]) >= 1.0 or abs(p_pt[0] - n_pt[0]) < 20.0 or not net_p or not net_n or net_p == net_n or net_p in all_rails or net_n in all_rails:
            continue

        cur_y = p_pt[1]
        left_pt, left_net, right_pt, right_net = (n_pt, net_n, p_pt, net_p) if n_pt[0] < p_pt[0] else (p_pt, net_p, n_pt, net_n)
        other_boxes_by_ref = {r: sr.bbox for r, sr in placed_devs.items() if r != ref and r not in coupled_mutuals}
        other_text_by_ref = {r: tbs for r, tbs in text_by_ref.items() if r != ref}
        other_boxes = list(other_boxes_by_ref.values()) + inst_boxes

        stem_spans: list[tuple[float, float, float]] = []
        ray_targets: list[tuple[float, float, str | None]] = []
        for pin_pt, net_name, is_left in ((left_pt, left_net, True), (right_pt, right_net, False)):
            others = [(r, ox, oy) for r, ox, oy in net_pins.get(net_name, ()) if r != ref]
            if not others:
                continue
            by_x: dict[float, list[float]] = defaultdict(list)
            for _r, ox, oy in others:
                by_x[round(ox, 1)].append(oy)
            stems = [
                (sx, min(ys), max(ys)) for sx, ys in by_x.items()
                if max(ys) - min(ys) >= 40.0 and ((sx <= pin_pt[0] + 1.0) if is_left else (sx >= pin_pt[0] - 1.0))
            ]
            if stems:
                nearest = min(stems, key=lambda st: abs(st[0] - pin_pt[0]))
                stem_spans.append(nearest)
                stem_ref = next((r for r, ox, oy in others if abs(ox - nearest[0]) < 1.0 and abs(oy - cur_y) < 1.0), None)
                ray_targets.append((pin_pt[0], nearest[0], stem_ref))
            else:
                same_row = [(r, ox, oy) for r, ox, oy in others if abs(oy - cur_y) < 40.0]
                if same_row:
                    nr, nox, _noy = min(same_row, key=lambda pt: abs(pt[1] - pin_pt[0]))
                    ray_targets.append((pin_pt[0], nox, nr))
            if net_name in port_names:
                has_peer_between = any(
                    (b[2] < pin_pt[0] if is_left else b[0] > pin_pt[0]) and (b[1] - 12.0 <= cur_y <= b[3] + 12.0)
                    for b in other_boxes
                )
                if not has_peer_between:
                    ray_targets.append((pin_pt[0], min_x if is_left else max_x, None))

        cur_score = _score_passive_y(cur_y, cur_y, ray_targets, stem_spans, other_boxes_by_ref, inst_boxes, other_text_by_ref)
        if cur_score[0] == 0 and cur_score[1] == 0:
            continue

        slot = slot_map.get(ref)
        fx, hz, sw = _infer_symbol_orientation(dev, sym)
        base_cx, base_cy = symbol_center(sym)
        padded_other = [(b[0] - 4.0, b[1] - 4.0, b[2] + 4.0, b[3] + 4.0) for b in other_boxes]
        best_score, best_sym = cur_score, None
        for dy in range(-56, 57, 4):
            if dy == 0:
                continue
            sc = _score_passive_y(cur_y + dy, cur_y, ray_targets, stem_spans, other_boxes_by_ref, inst_boxes, other_text_by_ref)
            if sc >= best_score:
                continue
            cand_sym = render_device_symbol(
                dev, base_cx, base_cy + dy,
                flip_x=getattr(slot, "flip_x", fx) if slot is not None else fx,
                horizontal=getattr(slot, "horizontal", hz) if slot is not None else hz,
                swap_pn=sw,
            )
            if count_overlaps([cand_sym.bbox, *padded_other]) == 0:
                best_score, best_sym = sc, cand_sym
        if best_sym is not None and (best_score[0] < cur_score[0] or best_score[1] < cur_score[1]):
            placed_devs[ref] = best_sym


def _align_shunt_vertical_passives(
    module: Module, placed_devs: dict[str, SymbolRender], placed_insts: dict[str, SymbolRender],
    slot_map: dict[str, object], power_rails: set[str], ground_rails: set[str],
    *, locked_refs: frozenset[str] = frozenset(),
) -> None:
    """Shift off-span vertical shunt passives under their connected horizontal span or nearby lead."""
    if len(placed_devs) < 2:
        return
    all_rails = power_rails | ground_rails
    net_pins = _collect_net_pins(module, placed_devs, placed_insts, exclude_rails=all_rails)

    for ref in sorted(placed_devs.keys()):
        sym = placed_devs[ref]
        dev = module.devices.get(ref)
        if ref in locked_refs or dev is None or dev.kind not in _PASSIVE_KINDS or "CTRL" in dev.pins or not _is_vertical_two_term(sym):
            continue
        cur_x, cur_y = _symbol_center(sym)
        if any(
            oref != ref and abs(ox - cur_x) < 1.0 and abs(oy - sym.pins[pname][1]) >= 24.0
            for pname in ("P", "N") for net in (dev.pins.get(pname, ""),) if net and net not in all_rails
            for oref, ox, oy in net_pins.get(net, ())
        ):
            continue

        best_span: tuple[float, float, float] | None = None
        for pname in ("P", "N"):
            net = dev.pins.get(pname, "")
            if not net or net in all_rails:
                continue
            others = [(ox, oy) for oref, ox, oy in net_pins.get(net, ()) if oref != ref]
            for i, (x1, y1) in enumerate(others):
                for x2, y2 in others[i + 1 :]:
                    if abs(y1 - y2) >= 1.0 or abs(cur_y - y1) < 40.0:
                        continue
                    x_lo, x_hi = (x1, x2) if x1 < x2 else (x2, x1)
                    if x_hi - x_lo >= 24.0 and not (x_lo + 8.0 <= cur_x <= x_hi - 8.0) and abs(round((x_lo + x_hi) * 0.5) - cur_x) <= 96.0:
                        best_span = (x_lo + 8.0, x_hi - 8.0, y1)
                        break
                if best_span is not None:
                    break
            if best_span is not None:
                break

        cands: list[float] = []
        span_y: float | None = None
        if best_span is not None:
            lo_x, hi_x, span_y = best_span
            mid_x = round((lo_x + hi_x) * 0.5)
            cands.append(float(mid_x))
            for delta in range(4, int(hi_x - lo_x) + 1, 4):
                if mid_x - delta >= lo_x:
                    cands.append(float(mid_x - delta))
                if mid_x + delta <= hi_x:
                    cands.append(float(mid_x + delta))
        else:
            pin_cands = [
                (abs(ox - cur_x), ox, oy)
                for pname in ("P", "N") for net in (dev.pins.get(pname, ""),) if net and net not in all_rails
                for oref, ox, oy in net_pins.get(net, ())
                if oref != ref and abs(oy - cur_y) >= 40.0 and 1.0 <= abs(ox - cur_x) <= 48.0
            ]
            if not pin_cands:
                continue
            _, snap_x, span_y = min(pin_cands, key=lambda t: t[0])
            cands.append(float(snap_x))

        cur_swapped = sym.pins["P"][1] > sym.pins["N"][1]
        slot = slot_map.get(ref)
        inst_boxes = [sr.bbox for sr in placed_insts.values()]
        for cand_x in cands:
            if abs(cand_x - cur_x) > 96.0:
                continue
            trial = render_device_symbol(
                dev, cand_x, cur_y, flip_x=getattr(slot, "flip_x", False), horizontal=False, swap_pn=cur_swapped
            )
            if span_y is not None and trial.bbox[1] - 4.0 <= span_y <= trial.bbox[3] + 4.0:
                continue
            if count_overlaps([trial.bbox if r == ref else sr.bbox for r, sr in placed_devs.items()] + inst_boxes) == 0:
                placed_devs[ref] = trial
                break


def _auto_orient_two_terminal_passives(
    module: Module,
    placed_devs: dict[str, SymbolRender],
    placed_insts: dict[str, SymbolRender],
    slot_map: dict[str, object],
    port_sides: dict[str, tuple[str, ...]],
    power_rails: set[str],
    ground_rails: set[str],
) -> None:
    """Align symmetric two-terminal passives (res/cap/ind) so P/N pins face their connected neighbors."""
    if not placed_devs:
        return
    net_pins = _collect_net_pins(module, placed_devs, placed_insts)
    all_pts = [(x, y) for entries in net_pins.values() for _r, x, y in entries]
    if not all_pts:
        return
    min_x, max_x = min(p[0] for p in all_pts), max(p[0] for p in all_pts)
    min_y, max_y = min(p[1] for p in all_pts), max(p[1] for p in all_pts)
    side_by_port = {port: side for side, ports in port_sides.items() for port in ports}

    def _swap_from_neighbors(ref: str, p_net: str, n_net: str, axis: int, lo_s: str, hi_s: str, lo_v: float, hi_v: float) -> bool | None:
        coords: list[list[float]] = []
        for net in (p_net, n_net):
            vals = [e[axis + 1] for e in net_pins.get(net, ()) if e[0] != ref]
            side = side_by_port.get(net)
            if side == lo_s:
                vals.append(lo_v - 200.0)
            elif side == hi_s:
                vals.append(hi_v + 200.0)
            coords.append(vals)
        if not (coords[0] and coords[1]):
            return None
        avg_p, avg_n = sum(coords[0]) / len(coords[0]), sum(coords[1]) / len(coords[1])
        return True if avg_p > avg_n + 8.0 else (False if avg_n > avg_p + 8.0 else None)

    for ref, sym in list(placed_devs.items()):
        dev = module.devices.get(ref)
        if dev is None or dev.kind not in _PASSIVE_KINDS or "P" not in sym.pins or "N" not in sym.pins:
            continue
        p_net, n_net = dev.pins.get("P", ""), dev.pins.get("N", "")
        if not p_net or not n_net or p_net == n_net:
            continue
        p_pt, n_pt = sym.pins["P"], sym.pins["N"]
        cx, cy = (p_pt[0] + n_pt[0]) * 0.5, (p_pt[1] + n_pt[1]) * 0.5
        is_horiz = abs(p_pt[1] - n_pt[1]) < 1.0
        want_swap: bool | None = None
        if not is_horiz:
            if (p_net in ground_rails and n_net not in ground_rails) or (n_net in power_rails and p_net not in power_rails):
                want_swap = True
            elif (p_net in power_rails and n_net not in power_rails) or (n_net in ground_rails and p_net not in ground_rails):
                want_swap = False
            else:
                want_swap = _swap_from_neighbors(ref, p_net, n_net, 1, "top", "bottom", min_y, max_y)
        else:
            want_swap = _swap_from_neighbors(ref, p_net, n_net, 0, "left", "right", min_x, max_x)
        if want_swap is None:
            continue
        cur_swapped = (p_pt[0] > n_pt[0]) if is_horiz else (p_pt[1] > n_pt[1])
        if want_swap != cur_swapped:
            slot = slot_map.get(ref)
            placed_devs[ref] = render_device_symbol(
                dev, cx, cy, flip_x=getattr(slot, "flip_x", False), horizontal=is_horiz, swap_pn=want_swap
            )


__all__ = [
    "_align_shunt_vertical_passives",
    "_align_vertical_channel_pins",
    "_auto_orient_two_terminal_passives",
]
