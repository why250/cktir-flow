"""Layer C: Post-wrap pin-facing orientation (flip_x) and intra-band adjacent-swap refinement."""
from __future__ import annotations

from collections import defaultdict

from cktir.model import Module

from ..layer_a.primitives import SymbolRender, render_device_symbol
from .corridor_expand import _has_symbol_overlap, _infer_flip_x, _infer_horizontal

_ACTIVE_34_KINDS: frozenset[str] = frozenset({"nmos", "pmos", "npn", "pnp", "njfet", "pjfet", "nfet", "pfet"})


def _build_net_pin_map(
    module: Module,
    placed_devs: dict[str, SymbolRender],
    placed_insts: dict[str, SymbolRender],
    rails: set[str],
) -> dict[str, list[tuple[str, float, float]]]:
    """Map each non-rail net to its list of ``(owner_key, x, y)`` pin coordinates."""
    net_pins: dict[str, list[tuple[str, float, float]]] = defaultdict(list)
    for ref, sym in placed_devs.items():
        dev = module.devices.get(ref)
        if dev is None:
            continue
        for pname, nname in dev.pins.items():
            if nname in rails:
                continue
            pt = sym.pins.get(pname)
            if pt is not None:
                net_pins[nname].append((f"d:{ref}", pt[0], pt[1]))
    for iname, sym in placed_insts.items():
        inst = module.instances.get(iname)
        if inst is None:
            continue
        for pname, nname in (getattr(inst, "pin_bindings", None) or {}).items():
            if nname in rails:
                continue
            pt = sym.pins.get(pname)
            if pt is not None:
                net_pins[nname].append((f"i:{iname}", pt[0], pt[1]))
    return net_pins


def _nets_hpwl(
    net_names: set[str],
    net_pins: dict[str, list[tuple[str, float, float]]],
    overrides: dict[str, SymbolRender],
    module: Module,
) -> float:
    """Compute total HPWL across ``net_names`` with optional symbol coordinate overrides."""
    total = 0.0
    for nname in net_names:
        pts: list[tuple[float, float]] = []
        for owner, x, y in net_pins.get(nname, ()):
            if owner in overrides:
                continue
            pts.append((x, y))
        for owner, sym in overrides.items():
            if owner.startswith("d:"):
                dev = module.devices.get(owner[2:])
                if dev is not None:
                    for pname, pn in dev.pins.items():
                        if pn == nname and pname in sym.pins:
                            pts.append(sym.pins[pname])
        if len(pts) >= 2:
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            total += (max(xs) - min(xs)) + (max(ys) - min(ys))
    return total


def optimize_device_orientations(
    module: Module,
    placed_devs: dict[str, SymbolRender],
    placed_insts: dict[str, SymbolRender],
    *,
    locked_refs: frozenset[str] = frozenset(),
    rails: set[str] | frozenset[str] = frozenset(),
    min_hpwl_gain: float = 20.0,
    grid_unit: int = 20,
) -> dict[str, SymbolRender]:
    """Flip unlocked 3/4-pin active devices horizontally when doing so strictly cuts connected HPWL."""
    del grid_unit
    if len(placed_devs) < 2:
        return dict(placed_devs)

    rail_set = set(rails)
    devs = dict(placed_devs)
    net_pins = _build_net_pin_map(module, devs, placed_insts, rail_set)

    for ref in sorted(devs):
        if ref in locked_refs:
            continue
        dev = module.devices.get(ref)
        if dev is None or dev.kind.lower() not in _ACTIVE_34_KINDS:
            continue
        sym = devs[ref]
        if "G" not in sym.pins and "B" not in sym.pins:
            continue
        ctrl_pin = "G" if "G" in sym.pins else "B"
        ctrl_net = dev.pins.get(ctrl_pin)
        if not ctrl_net or ctrl_net in rail_set:
            continue

        cx = (sym.bbox[0] + sym.bbox[2]) * 0.5
        cy = (sym.bbox[1] + sym.bbox[3]) * 0.5
        peer_xs = [x for owner, x, _ in net_pins.get(ctrl_net, ()) if owner != f"d:{ref}"]
        if not peer_xs:
            continue
        centroid_x = sum(peer_xs) / len(peer_xs)
        pin_x = sym.pins[ctrl_pin][0]
        if (pin_x - cx) * (centroid_x - cx) >= 0.0:
            continue

        cur_flip = _infer_flip_x(sym)
        cand = render_device_symbol(
            dev,
            cx,
            cy,
            flip_x=not cur_flip,
            horizontal=_infer_horizontal(sym),
        )
        test_devs = dict(devs)
        test_devs[ref] = cand
        if _has_symbol_overlap(test_devs, placed_insts):
            continue

        touched = {n for n in dev.pins.values() if n not in rail_set}
        before = _nets_hpwl(touched, net_pins, {f"d:{ref}": sym}, module)
        after = _nets_hpwl(touched, net_pins, {f"d:{ref}": cand}, module)
        if before - after >= min_hpwl_gain:
            devs[ref] = cand
            net_pins = _build_net_pin_map(module, devs, placed_insts, rail_set)

    return devs


def _band_swap_cost(
    net_names: set[str],
    net_pins: dict[str, list[tuple[str, float, float]]],
    overrides: dict[str, SymbolRender],
    module: Module,
) -> float:
    """Combined HPWL + horizontal span overlap metric for deterministic adjacent-swap evaluation."""
    hpwl = _nets_hpwl(net_names, net_pins, overrides, module)
    x_spans: list[tuple[float, float]] = []
    for nname in net_names:
        xs = [x for owner, x, _ in net_pins.get(nname, ()) if owner not in overrides]
        for owner, sym in overrides.items():
            if owner.startswith("d:"):
                dev = module.devices.get(owner[2:])
                if dev is not None:
                    for pname, pn in dev.pins.items():
                        if pn == nname and pname in sym.pins:
                            xs.append(sym.pins[pname][0])
        if len(xs) >= 2:
            x_spans.append((min(xs), max(xs)))
    overlap = 0.0
    for i, (a1, a2) in enumerate(x_spans):
        for b1, b2 in x_spans[i + 1 :]:
            ov = min(a2, b2) - max(a1, b1)
            if ov > 1.0:
                overlap += ov * 0.15
    return hpwl + overlap


def refine_band_x_order(
    module: Module,
    placed_devs: dict[str, SymbolRender],
    placed_insts: dict[str, SymbolRender],
    *,
    locked_refs: frozenset[str] = frozenset(),
    rails: set[str] | frozenset[str] = frozenset(),
    max_passes: int = 3,
    grid_unit: int = 20,
) -> dict[str, SymbolRender]:
    """Run deterministic adjacent-swap passes within each horizontal band to cut HPWL & span overlap."""
    if len(placed_devs) < 3 or max_passes <= 0:
        return dict(placed_devs)

    rail_set = set(rails)
    devs = dict(placed_devs)

    unlocked = [
        (ref, (devs[ref].bbox[0] + devs[ref].bbox[2]) * 0.5, (devs[ref].bbox[1] + devs[ref].bbox[3]) * 0.5)
        for ref in sorted(devs)
        if ref not in locked_refs
    ]
    unlocked.sort(key=lambda item: (item[2], item[1], item[0]))
    bands: list[list[str]] = []
    band_ys: list[float] = []
    for ref, _cx, cy in unlocked:
        if bands and abs(cy - band_ys[-1]) <= float(grid_unit):
            bands[-1].append(ref)
        else:
            bands.append([ref])
            band_ys.append(cy)

    for _ in range(max_passes):
        improved = False
        net_pins = _build_net_pin_map(module, devs, placed_insts, rail_set)
        for band in bands:
            if len(band) < 2:
                continue
            band.sort(key=lambda r: ((devs[r].bbox[0] + devs[r].bbox[2]) * 0.5, r))
            for i in range(len(band) - 1):
                ra, rb = band[i], band[i + 1]
                sa, sb = devs[ra], devs[rb]
                da, db = module.devices.get(ra), module.devices.get(rb)
                if da is None or db is None:
                    continue
                cxa, cya = (sa.bbox[0] + sa.bbox[2]) * 0.5, (sa.bbox[1] + sa.bbox[3]) * 0.5
                cxb, cyb = (sb.bbox[0] + sb.bbox[2]) * 0.5, (sb.bbox[1] + sb.bbox[3]) * 0.5
                if abs(cxb - cxa) > 320.0:
                    continue
                new_a = render_device_symbol(da, cxb, cya, flip_x=_infer_flip_x(sa), horizontal=_infer_horizontal(sa))
                new_b = render_device_symbol(db, cxa, cyb, flip_x=_infer_flip_x(sb), horizontal=_infer_horizontal(sb))
                test_devs = dict(devs)
                test_devs[ra], test_devs[rb] = new_a, new_b
                if _has_symbol_overlap(test_devs, placed_insts):
                    continue
                touched = {n for n in (*da.pins.values(), *db.pins.values()) if n not in rail_set}
                before = _band_swap_cost(touched, net_pins, {f"d:{ra}": sa, f"d:{rb}": sb}, module)
                after = _band_swap_cost(touched, net_pins, {f"d:{ra}": new_a, f"d:{rb}": new_b}, module)
                if before - after >= 20.0:
                    devs[ra], devs[rb] = new_a, new_b
                    band[i], band[i + 1] = rb, ra
                    net_pins = _build_net_pin_map(module, devs, placed_insts, rail_set)
                    improved = True
        if not improved:
            break

    return devs
