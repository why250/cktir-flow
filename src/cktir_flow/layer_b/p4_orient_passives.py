"""Layer B — Automatic 2-terminal passive orientation & pin-swap optimization."""
from __future__ import annotations

from collections import defaultdict

from cktir.model import Module

from ..layer_a.primitives import SymbolRender, render_device_symbol

_PASSIVE_KINDS: frozenset[str] = frozenset({"res", "cap", "ind"})
_TWO_TERM_KINDS: frozenset[str] = frozenset({"res", "cap", "ind", "diode", "isrc", "vsrc"})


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
