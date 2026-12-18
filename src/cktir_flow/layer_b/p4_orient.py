"""Layer B — Post-placement device orientation & vertical channel-pin alignment passes."""
from __future__ import annotations

from collections import defaultdict

from cktir.model import Module

from ..layer_a.primitives import SymbolRender, count_overlaps, render_device_symbol


def _align_vertical_channel_pins(
    module: Module,
    placed_devs: dict[str, SymbolRender],
    placed_insts: dict[str, SymbolRender],
    slot_map: dict[str, object],
    power_rails: set[str],
    ground_rails: set[str],
) -> None:
    """Align vertically stacked active-device channel pins (D/S/C/E) onto the same x coordinate.

    When two vertically stacked MOS/BJT devices in the same column have opposite ``flip_x``,
    aligning their symbol centers offsets their channel leads by 32 px. Shifting the non-anchor
    device horizontally removes the unnecessary S-bend whenever the shift introduces 0 overlaps.
    """
    if len(placed_devs) < 2:
        return
    all_rails = power_rails | ground_rails
    port_names = set(module.ports.keys()) - all_rails
    channel_pins = {"D", "S", "C", "E"}
    active_kinds = {"nmos", "pmos", "npn", "pnp"}

    # Map non-rail nets to active channel pins
    net_chan: dict[str, list[tuple[str, float, float]]] = defaultdict(list)
    for ref, sym in placed_devs.items():
        dev = module.devices.get(ref)
        if dev is None or dev.kind not in active_kinds:
            continue
        for pname, pt in sym.pins.items():
            if pname not in channel_pins:
                continue
            net = dev.pins.get(pname, "")
            if net and net not in all_rails:
                net_chan[net].append((ref, pt[0], pt[1]))

    # Build adjacency of vertically stacked channel-connected active devices within 48 px in x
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
                if abs(y1 - y2) >= 40.0 and 0.5 < abs(x1 - x2) <= 48.0:
                    adj[r1].add(r2)
                    adj[r2].add(r1)

    if not adj:
        return

    def _chan_x(ref: str) -> float:
        sym = placed_devs[ref]
        for pn in ("D", "S", "C", "E"):
            if pn in sym.pins:
                return sym.pins[pn][0]
        return (sym.bbox[0] + sym.bbox[2]) * 0.5

    def _anchor_priority(ref: str) -> tuple[int, float, str]:
        dev = module.devices[ref]
        g_net = dev.pins.get("G") or dev.pins.get("B") or ""
        is_input_port_gate = 1 if g_net in port_names else 0
        cy = (placed_devs[ref].bbox[1] + placed_devs[ref].bbox[3]) * 0.5
        return (is_input_port_gate, cy, ref)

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
            dx = target_x - _chan_x(ref)
            if abs(dx) < 0.5 or abs(dx) > 48.0:
                continue
            sym = placed_devs[ref]
            cx = (sym.bbox[0] + sym.bbox[2]) * 0.5 + dx
            cy = (sym.bbox[1] + sym.bbox[3]) * 0.5
            slot = slot_map.get(ref)
            trial_syms[ref] = render_device_symbol(
                module.devices[ref],
                cx,
                cy,
                flip_x=getattr(slot, "flip_x", False),
                horizontal=getattr(slot, "horizontal", False),
            )
        if not trial_syms:
            continue
        test_bboxes = [
            trial_syms[r].bbox if r in trial_syms else sr.bbox for r, sr in placed_devs.items()
        ] + [sr.bbox for sr in placed_insts.values()]
        if count_overlaps(test_bboxes) == 0:
            placed_devs.update(trial_syms)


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
        if dev is None or dev.kind not in ("res", "cap", "ind"):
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
                dev,
                cx,
                cy,
                flip_x=getattr(slot, "flip_x", False),
                horizontal=is_horiz,
                swap_pn=want_swap,
            )



__all__ = [
    "_align_vertical_channel_pins",
    "_auto_orient_two_terminal_passives",
]
