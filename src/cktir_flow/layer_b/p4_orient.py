"""Layer B — Post-placement device orientation & vertical channel-pin alignment passes."""
from __future__ import annotations

from collections import defaultdict

from cktir.model import Module

from ..layer_a.primitives import SymbolRender, count_overlaps, render_device_symbol

_ACTIVE_KINDS: frozenset[str] = frozenset({"nmos", "pmos", "npn", "pnp"})
_TWO_TERM_KINDS: frozenset[str] = frozenset({"res", "cap", "ind", "diode", "isrc", "vsrc"})
_PASSIVE_KINDS: frozenset[str] = frozenset({"res", "cap", "ind"})


def _is_vertical_two_term(sym: SymbolRender) -> bool:
    return (
        "P" in sym.pins
        and "N" in sym.pins
        and abs(sym.pins["P"][0] - sym.pins["N"][0]) < 1.0
    )


def _symbol_center(sym: SymbolRender) -> tuple[float, float]:
    if "P" in sym.pins and "N" in sym.pins:
        p_pt = sym.pins["P"]
        n_pt = sym.pins["N"]
        return ((p_pt[0] + n_pt[0]) * 0.5, (p_pt[1] + n_pt[1]) * 0.5)
    return ((sym.bbox[0] + sym.bbox[2]) * 0.5, (sym.bbox[1] + sym.bbox[3]) * 0.5)


def _infer_symbol_orientation(dev: object, sym: SymbolRender) -> tuple[bool, bool, bool]:
    """Infer (flip_x, horizontal, swap_pn) directly from a rendered symbol's pin geometry."""
    kind = getattr(dev, "kind", "")
    if kind in _ACTIVE_KINDS:
        g_pt = sym.pins.get("G") or sym.pins.get("B")
        ch_pt = sym.pins.get("D") or sym.pins.get("C") or sym.pins.get("S") or sym.pins.get("E")
        flip_x = bool(g_pt is not None and ch_pt is not None and g_pt[0] > ch_pt[0])
        return (flip_x, False, False)
    if "P" in sym.pins and "N" in sym.pins:
        p_pt = sym.pins["P"]
        n_pt = sym.pins["N"]
        horizontal = abs(p_pt[1] - n_pt[1]) < 1.0
        swap_pn = (p_pt[0] > n_pt[0]) if horizontal else (p_pt[1] > n_pt[1])
        return (False, horizontal, swap_pn)
    return (False, False, False)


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
    """Align vertically stacked active-device channels (D/S/C/E) and series vertical 2-terminal devices.

    When vertically stacked MOS/BJT devices have opposite ``flip_x``, or when a vertical
    2-terminal load/degeneration device (e.g. inductor/resistor/cap) stacks directly above or
    below a MOS/BJT channel lead, aligning symbol centers offsets their leads by 16–32 px.
    Shifting non-anchor devices horizontally onto the anchor's channel x removes these jogs
    whenever the shift introduces 0 overlaps.
    """
    if len(placed_devs) < 2:
        return
    all_rails = power_rails | ground_rails
    port_names = set(module.ports.keys()) - all_rails
    channel_pins = {"D", "S", "C", "E"}

    # Map non-rail nets to active channel pins and vertical 2-terminal pins
    net_chan: dict[str, list[tuple[str, float, float]]] = defaultdict(list)
    for ref, sym in placed_devs.items():
        dev = module.devices.get(ref)
        if dev is None:
            continue
        if dev.kind in _ACTIVE_KINDS:
            for pname, pt in sym.pins.items():
                if pname not in channel_pins:
                    continue
                net = dev.pins.get(pname, "")
                if net and net not in all_rails:
                    net_chan[net].append((ref, pt[0], pt[1]))
        elif dev.kind in _TWO_TERM_KINDS and _is_vertical_two_term(sym):
            for pname in ("P", "N"):
                net = dev.pins.get(pname, "")
                if net and net not in all_rails:
                    pt = sym.pins[pname]
                    net_chan[net].append((ref, pt[0], pt[1]))

    # Build adjacency of vertically stacked channel-connected devices within 48 px in x
    adj: dict[str, set[str]] = defaultdict(set)
    for entries in net_chan.values():
        if len(entries) < 2:
            continue
        for i in range(len(entries)):
            r1, x1, y1 = entries[i]
            for j in range(i + 1, len(entries)):
                r2, x2, y2 = entries[j]
                if r1 == r2:
                    continue
                if abs(y1 - y2) >= 40.0 and abs(x1 - x2) <= 48.0:
                    adj[r1].add(r2)
                    adj[r2].add(r1)

    if not adj:
        return

    def _chan_x(ref: str) -> float:
        sym = placed_devs[ref]
        for pn in ("D", "S", "C", "E", "P", "N"):
            if pn in sym.pins:
                return sym.pins[pn][0]
        return (sym.bbox[0] + sym.bbox[2]) * 0.5

    def _anchor_priority(ref: str) -> tuple[int, int, int, float, str]:
        dev = module.devices[ref]
        is_locked = 1 if ref in locked_refs else 0
        is_active = 1 if dev.kind in _ACTIVE_KINDS else 0
        g_net = dev.pins.get("G") or dev.pins.get("B") or ""
        is_input_port_gate = 1 if g_net in port_names else 0
        cy = (placed_devs[ref].bbox[1] + placed_devs[ref].bbox[3]) * 0.5
        return (is_locked, is_active, is_input_port_gate, cy, ref)

    visited: set[str] = set()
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
            for nb in adj[cur]:
                if nb not in visited:
                    stack.append(nb)
        if len(comp) < 2:
            continue
        anchor_ref = max(comp, key=_anchor_priority)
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
            inferred_flip_x, inferred_horiz, inferred_swap = _infer_symbol_orientation(
                module.devices[ref], sym
            )
            trial_syms[ref] = render_device_symbol(
                module.devices[ref], base_cx + dx, base_cy,
                flip_x=getattr(slot, "flip_x", inferred_flip_x) if slot is not None else inferred_flip_x,
                horizontal=getattr(slot, "horizontal", inferred_horiz) if slot is not None else inferred_horiz,
                swap_pn=inferred_swap,
            )
        if not trial_syms:
            continue
        test_bboxes = [
            trial_syms[r].bbox if r in trial_syms else sr.bbox for r, sr in placed_devs.items()
        ] + [sr.bbox for sr in placed_insts.values()]
        if count_overlaps(test_bboxes) == 0:
            placed_devs.update(trial_syms)
        else:
            for ref, cand_sym in trial_syms.items():
                single_bboxes = [
                    cand_sym.bbox if r == ref else sr.bbox for r, sr in placed_devs.items()
                ] + [sr.bbox for sr in placed_insts.values()]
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
    net_pins: dict[str, list[tuple[str, float, float]]] = defaultdict(list)
    for ref, sym in placed_devs.items():
        dev = module.devices.get(ref)
        if dev is None or ref in coupled_mutuals:
            continue
        for pname, pt in sym.pins.items():
            net = dev.pins.get(pname, "")
            if net and net not in all_rails:
                net_pins[net].append((ref, pt[0], pt[1]))

    all_xs = [b for r, sym in placed_devs.items() if r not in coupled_mutuals for b in (sym.bbox[0], sym.bbox[2])]
    min_x, max_x = min(all_xs, default=180.0) - 60.0, max(all_xs, default=800.0) + 60.0
    text_by_ref = {
        r: extract_symbol_text_obstacles([sr.svg], include_device_values=True, include_device_refs=True)
        for r, sr in placed_devs.items()
        if r not in coupled_mutuals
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
            stems = [(sx, min(ys), max(ys)) for sx, ys in by_x.items() if max(ys) - min(ys) >= 40.0]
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
                edge_x = min_x if is_left else max_x
                has_peer_between = any(
                    (b[2] < pin_pt[0] if is_left else b[0] > pin_pt[0]) and (b[1] - 12.0 <= cur_y <= b[3] + 12.0)
                    for b in other_boxes
                )
                if not has_peer_between:
                    ray_targets.append((pin_pt[0], edge_x, None))

        cur_score = _score_passive_y(cur_y, cur_y, ray_targets, stem_spans, other_boxes_by_ref, inst_boxes, other_text_by_ref)
        if cur_score[0] == 0 and cur_score[1] == 0:
            continue

        slot = slot_map.get(ref)
        inferred_flip_x, inferred_horiz, inferred_swap = _infer_symbol_orientation(dev, sym)
        base_cx, base_cy = 0.5 * (sym.bbox[0] + sym.bbox[2]), 0.5 * (sym.bbox[1] + sym.bbox[3])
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
                flip_x=getattr(slot, "flip_x", inferred_flip_x) if slot is not None else inferred_flip_x,
                horizontal=getattr(slot, "horizontal", inferred_horiz) if slot is not None else inferred_horiz,
                swap_pn=inferred_swap,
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

    net_pins: dict[str, list[tuple[str, float, float]]] = defaultdict(list)
    for ref, sym in placed_devs.items():
        dev = module.devices.get(ref)
        if dev is None:
            continue
        for pname, pt in sym.pins.items():
            net = dev.pins.get(pname, "")
            if net and net not in all_rails:
                net_pins[net].append((ref, pt[0], pt[1]))
    for name, sym in placed_insts.items():
        inst = module.instances.get(name)
        if inst is None:
            continue
        for pname, pt in sym.pins.items():
            net = inst.pin_bindings.get(pname, "")
            if net and net not in all_rails:
                net_pins[net].append((f"inst:{name}", pt[0], pt[1]))

    for ref in sorted(placed_devs.keys()):
        sym = placed_devs[ref]
        dev = module.devices.get(ref)
        if ref in locked_refs or dev is None or dev.kind not in _PASSIVE_KINDS or not _is_vertical_two_term(sym):
            continue
        cur_x, cur_y = _symbol_center(sym)

        # Skip passives already vertically aligned with a peer pin on any non-rail net
        already_aligned = False
        for pname in ("P", "N"):
            net = dev.pins.get(pname, "")
            if not net or net in all_rails:
                continue
            py = sym.pins[pname][1]
            if any(oref != ref and abs(ox - cur_x) < 1.0 and abs(oy - py) >= 24.0 for oref, ox, oy in net_pins.get(net, ())):
                already_aligned = True
                break
        if already_aligned:
            continue

        # Look for a horizontal peer span on either non-rail pin
        best_span: tuple[float, float, float] | None = None
        for pname in ("P", "N"):
            net = dev.pins.get(pname, "")
            if not net or net in all_rails:
                continue
            others = [(ox, oy) for oref, ox, oy in net_pins.get(net, ()) if oref != ref]
            if len(others) < 2:
                continue
            for i in range(len(others)):
                x1, y1 = others[i]
                for j in range(i + 1, len(others)):
                    x2, y2 = others[j]
                    if abs(y1 - y2) >= 1.0 or abs(cur_y - y1) < 40.0:
                        continue
                    x_lo, x_hi = (x1, x2) if x1 < x2 else (x2, x1)
                    if x_hi - x_lo < 24.0:
                        continue
                    if x_lo + 8.0 <= cur_x <= x_hi - 8.0:
                        continue
                    mid_x = round((x_lo + x_hi) * 0.5)
                    if abs(mid_x - cur_x) <= 96.0:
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
            # Fallback: snap under a nearby non-rail pin (e.g. 4-terminal or horizontal passive lead) within <= 48px
            pin_cands = [
                (abs(ox - cur_x), ox, oy)
                for pname in ("P", "N")
                for net in (dev.pins.get(pname, ""),)
                if net and net not in all_rails
                for oref, ox, oy in net_pins.get(net, ())
                if oref != ref and abs(oy - cur_y) >= 40.0 and 1.0 <= abs(ox - cur_x) <= 48.0
            ]
            if not pin_cands:
                continue
            _, snap_x, span_y = min(pin_cands, key=lambda t: t[0])
            cands.append(float(snap_x))
        cur_swapped = sym.pins["P"][1] > sym.pins["N"][1]
        slot = slot_map.get(ref)
        for cand_x in cands:
            if abs(cand_x - cur_x) > 96.0:
                continue
            trial = render_device_symbol(
                dev, cand_x, cur_y, flip_x=getattr(slot, "flip_x", False), horizontal=False, swap_pn=cur_swapped
            )
            if span_y is not None and trial.bbox[1] - 4.0 <= span_y <= trial.bbox[3] + 4.0:
                continue
            test_bboxes = [trial.bbox if r == ref else sr.bbox for r, sr in placed_devs.items()] + [
                sr.bbox for sr in placed_insts.values()
            ]
            if count_overlaps(test_bboxes) == 0:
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
    """Align symmetric two-terminal passives (res/cap/ind) so P/N pins face their connected neighbors.

    Ensures VDD-connected vertical passives put the rail pin on top, VSS-connected ones put the
    rail pin on bottom, and signal-path horizontal/vertical passives avoid unnecessary wrap-around
    detours without changing symbol geometry or device polarity of diodes/sources.
    """
    if not placed_devs:
        return

    net_pts: dict[str, list[tuple[float, float, str]]] = defaultdict(list)
    all_xs: list[float] = []
    all_ys: list[float] = []
    for ref, sym in placed_devs.items():
        dev = module.devices.get(ref)
        if dev is None:
            continue
        for pname, pt in sym.pins.items():
            net = dev.pins.get(pname)
            if net:
                net_pts[net].append((pt[0], pt[1], ref))
                all_xs.append(pt[0])
                all_ys.append(pt[1])
    for name, sym in placed_insts.items():
        inst = module.instances.get(name)
        if inst is None:
            continue
        for pname, pt in sym.pins.items():
            net = inst.pin_bindings.get(pname)
            if net:
                net_pts[net].append((pt[0], pt[1], f"inst:{name}"))
                all_xs.append(pt[0])
                all_ys.append(pt[1])

    if not all_xs:
        return
    min_x, max_x = min(all_xs), max(all_xs)
    min_y, max_y = min(all_ys), max(all_ys)

    side_by_port: dict[str, str] = {}
    for side, ports in port_sides.items():
        for port in ports:
            side_by_port[port] = side

    for ref, sym in list(placed_devs.items()):
        dev = module.devices.get(ref)
        if dev is None or dev.kind not in _PASSIVE_KINDS:
            continue
        if "P" not in sym.pins or "N" not in sym.pins:
            continue
        p_net = dev.pins.get("P", "")
        n_net = dev.pins.get("N", "")
        if not p_net or not n_net or p_net == n_net:
            continue

        p_pt = sym.pins["P"]
        n_pt = sym.pins["N"]
        cx = (p_pt[0] + n_pt[0]) * 0.5
        cy = (p_pt[1] + n_pt[1]) * 0.5
        is_horiz = abs(p_pt[1] - n_pt[1]) < 1.0
        want_swap: bool | None = None

        if not is_horiz:
            # Rail-anchored vertical passives: power always up, ground always down
            if (p_net in ground_rails and n_net not in ground_rails) or (
                n_net in power_rails and p_net not in power_rails
            ):
                want_swap = True
            elif (p_net in power_rails and n_net not in power_rails) or (
                n_net in ground_rails and p_net not in ground_rails
            ):
                want_swap = False
            else:
                p_ys = [pt[1] for pt in net_pts.get(p_net, ()) if pt[2] != ref]
                n_ys = [pt[1] for pt in net_pts.get(n_net, ()) if pt[2] != ref]
                if p_net in side_by_port:
                    if side_by_port[p_net] == "top":
                        p_ys.append(min_y - 200.0)
                    elif side_by_port[p_net] == "bottom":
                        p_ys.append(max_y + 200.0)
                if n_net in side_by_port:
                    if side_by_port[n_net] == "top":
                        n_ys.append(min_y - 200.0)
                    elif side_by_port[n_net] == "bottom":
                        n_ys.append(max_y + 200.0)
                if p_ys and n_ys:
                    avg_p_y = sum(p_ys) / len(p_ys)
                    avg_n_y = sum(n_ys) / len(n_ys)
                    if avg_p_y > avg_n_y + 8.0:
                        want_swap = True
                    elif avg_n_y > avg_p_y + 8.0:
                        want_swap = False
        else:
            p_xs = [pt[0] for pt in net_pts.get(p_net, ()) if pt[2] != ref]
            n_xs = [pt[0] for pt in net_pts.get(n_net, ()) if pt[2] != ref]
            if p_net in side_by_port:
                if side_by_port[p_net] == "left":
                    p_xs.append(min_x - 200.0)
                elif side_by_port[p_net] == "right":
                    p_xs.append(max_x + 200.0)
            if n_net in side_by_port:
                if side_by_port[n_net] == "left":
                    n_xs.append(min_x - 200.0)
                elif side_by_port[n_net] == "right":
                    n_xs.append(max_x + 200.0)
            if p_xs and n_xs:
                avg_p_x = sum(p_xs) / len(p_xs)
                avg_n_x = sum(n_xs) / len(n_xs)
                if avg_p_x > avg_n_x + 8.0:
                    want_swap = True
                elif avg_n_x > avg_p_x + 8.0:
                    want_swap = False

        if want_swap is None:
            continue
        # Only re-render when current pin order differs from desired order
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
