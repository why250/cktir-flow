"""Pure-data exact-on-lattice (10*Z^2) symbol pin offsets, normals, and keepout table."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass

from .types import BBox, GuardViolation, Orient, PlacedSketchElement, Point, Segment, SketchGeometryLock, SymbolHint


@dataclass(frozen=True)
class SymbolGeometry:
    kind: str
    orient: Orient
    pins: tuple[tuple[str, Point], ...]
    keepout: BBox
    effective_hint: SymbolHint = "box"


_CANONICAL_R0: dict[str, tuple[tuple[tuple[str, Point], ...], BBox]] = {
    "nmos": ((("D", (10, -20)), ("G", (-20, 0)), ("S", (10, 20))), (-20, -20, 16, 20)),
    "pmos": ((("S", (10, -20)), ("G", (-20, 0)), ("D", (10, 20))), (-20, -20, 16, 20)),
    "npn": ((("C", (10, -20)), ("B", (-20, 0)), ("E", (10, 20))), (-20, -20, 16, 20)),
    "pnp": ((("E", (10, -20)), ("B", (-20, 0)), ("C", (10, 20))), (-20, -20, 16, 20)),
    "passive": ((("P", (0, -20)), ("N", (0, 20))), (-8, -20, 8, 20)),
    "bsrc": ((("P", (0, -20)), ("N", (0, 20))), (-12, -20, 12, 20)),
    "diode": ((("A", (0, -20)), ("K", (0, 20))), (-8, -20, 8, 20)),
    "zener": ((("A", (0, -20)), ("K", (0, 20))), (-10, -20, 10, 20)),
    "varactor": ((("P", (0, -20)), ("N", (0, 20))), (-10, -20, 10, 20)),
    "tcoil": ((("P1", (-20, 0)), ("P2", (20, 0)), ("CT", (0, 20))), (-20, -10, 20, 20)),
    "mutual": ((), (-10, -10, 10, 10)),
    "vswitch": ((("P", (0, -20)), ("N", (0, 20)), ("CP", (-20, -10)), ("CN", (-20, 10))), (-20, -20, 10, 20)),
    "cswitch": ((("P", (-20, 0)), ("N", (20, 0))), (-20, -12, 20, 10)),
    "tgate": ((("A", (-20, 0)), ("B", (20, 0)), ("EN", (0, -20)), ("ENB", (0, 20))), (-20, -16, 20, 16)),
    "controlled": ((("P", (0, -20)), ("N", (0, 20)), ("CP", (-20, -10)), ("CN", (-20, 10))), (-20, -20, 12, 20)),
    "terminal": ((("P", (0, 0)),), (-6, -6, 6, 6)),
}
_CANONICAL_NORMALS: dict[str, dict[str, Point]] = {
    "nmos": {"D": (0, -1), "G": (-1, 0), "S": (0, 1), "B": (1, 0)},
    "pmos": {"S": (0, -1), "G": (-1, 0), "D": (0, 1), "B": (1, 0)},
    "npn": {"C": (0, -1), "B": (-1, 0), "E": (0, 1)},
    "pnp": {"E": (0, -1), "B": (-1, 0), "C": (0, 1)},
    "passive": {"P": (0, -1), "N": (0, 1)},
    "bsrc": {"P": (0, -1), "N": (0, 1)},
    "diode": {"A": (0, -1), "K": (0, 1), "P": (0, -1), "N": (0, 1)},
    "zener": {"A": (0, -1), "K": (0, 1), "P": (0, -1), "N": (0, 1)},
    "varactor": {"P": (0, -1), "N": (0, 1), "CTRL": (-1, 0)},
    "tcoil": {"P1": (-1, 0), "P2": (1, 0), "CT": (0, 1), "TAP": (0, 1), "C": (0, 1)},
    "mutual": {},
    "vswitch": {"P": (0, -1), "N": (0, 1), "CP": (-1, 0), "CN": (-1, 0)},
    "cswitch": {"P": (-1, 0), "N": (1, 0), "CLK": (0, -1)},
    "tgate": {"A": (-1, 0), "B": (1, 0), "EN": (0, -1), "ENB": (0, 1)},
    "controlled": {"P": (0, -1), "N": (0, 1), "CP": (-1, 0), "CN": (-1, 0)},
}
_TERMINAL_NORMALS: dict[str, Point] = {
    "port": (1, 0), "power": (0, 1), "vdd": (0, 1), "ground": (0, -1), "vss": (0, -1), "gnd": (0, -1),
}
_SIDE_NORMALS: dict[str, Point] = {"left": (-1, 0), "right": (1, 0), "top": (0, -1), "bottom": (0, 1)}
_KIND_ALIASES = {
    "nmos": "nmos", "nfet": "nmos", "nmos4": "nmos", "pmos": "pmos", "pfet": "pmos", "pmos4": "pmos",
    "npn": "npn", "pnp": "pnp", "res": "passive", "resistor": "passive", "r": "passive", "cap": "passive",
    "capacitor": "passive", "c": "passive", "ind": "passive", "inductor": "passive", "l": "passive",
    "bsrc": "bsrc", "bsource": "bsrc", "diode": "diode", "d": "diode", "zener": "zener",
    "varactor": "varactor", "varicap": "varactor", "tcoil": "tcoil", "mutual": "mutual", "k": "mutual",
    "vswitch": "vswitch", "sw": "vswitch", "cswitch": "cswitch", "tgate": "tgate",
    "vccs": "controlled", "vcvs": "controlled", "cccs": "controlled", "ccvs": "controlled",
    "vsrc": "passive", "vsource": "passive", "v": "passive", "isrc": "passive", "isource": "passive", "i": "passive",
    "port": "terminal", "power": "terminal", "ground": "terminal", "vdd": "terminal", "vss": "terminal", "gnd": "terminal",
}
_ORIENT_OPS = {
    "R0": lambda x, y: (x, y), "MY": lambda x, y: (-x, y), "MX": lambda x, y: (x, -y),
    "R90": lambda x, y: (y, -x), "R180": lambda x, y: (-x, -y), "R270": lambda x, y: (-y, x),
}


def resolve_symbol_geometry(
    kind: str, orient: Orient = "R0", *, explicit_bulk: bool = False, extra_pins: Collection[str] = (),
) -> SymbolGeometry:
    """Return exact 10*Z^2 pin offsets and body keepout for ``kind`` under ``orient``."""
    canon = _KIND_ALIASES.get(kind.lower())
    op = _ORIENT_OPS.get(orient)
    if canon is None or op is None:
        raise ValueError(f"Unsupported symbol kind/orientation: {kind!r}/{orient!r}")
    base_pins, (bx1, by1, bx2, by2) = _CANONICAL_R0[canon]
    pins_r0 = list(base_pins)
    if explicit_bulk and canon in ("nmos", "pmos"):
        pins_r0.append(("B", (20, 0)))
    elif canon == "varactor" and "CTRL" in extra_pins:
        pins_r0.append(("CTRL", (-20, 0)))
        bx1 = min(bx1, -20)
    elif canon == "cswitch" and "CLK" in extra_pins:
        pins_r0.append(("CLK", (0, -20)))
        by1 = min(by1, -20)
    pins = tuple((name, op(px, py)) for name, (px, py) in pins_r0)
    x1, y1, x2, y2 = (*op(bx1, by1), *op(bx2, by2))
    return SymbolGeometry(kind.lower(), orient, pins, (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)))


def pin_outward_normal(elem: PlacedSketchElement, pin_name: str) -> Point:
    """Return the unit cardinal outward departure normal ``(nx, ny)`` for ``elem.pin_name``."""
    op = _ORIENT_OPS.get(elem.orient)
    if op is None:
        raise ValueError(f"Unsupported orientation: {elem.orient!r}")
    if elem.is_instance:
        side = dict(elem.pin_sides).get(pin_name)
        if side in _SIDE_NORMALS:
            return op(*_SIDE_NORMALS[side])
        pt = dict(elem.pins).get(pin_name)
        if pt is not None:
            dx, dy = pt[0] - elem.x, pt[1] - elem.y
            return (1 if dx > 0 else -1, 0) if abs(dx) >= abs(dy) else (0, 1 if dy > 0 else -1)
        raise KeyError(f"Unknown pin {pin_name!r} on instance {elem.ref!r}")
    k = elem.kind.lower()
    if k in _TERMINAL_NORMALS:
        return op(*_TERMINAL_NORMALS[k])
    canon = _KIND_ALIASES.get(k)
    if canon is None:
        raise ValueError(f"Unsupported symbol kind: {elem.kind!r}")
    norm_r0 = _CANONICAL_NORMALS.get(canon, {}).get(pin_name)
    if norm_r0 is None:
        raise KeyError(f"Unknown pin {pin_name!r} on {elem.kind!r} ({elem.ref!r})")
    return op(*norm_r0)


def _snap_up_10(v: int) -> int:
    return ((v + 9) // 10) * 10


def _spread_axis(n: int, step: int = 20) -> list[int]:
    if n <= 0:
        return []
    start = -((n - 1) * step) // 2
    return [_snap_up_10(start + i * step) for i in range(n)]


def resolve_subckt_geometry(pin_layout: object, orient: Orient = "R0", *, symbol_hint: SymbolHint = "box") -> SymbolGeometry:
    """Return exact 10*Z^2 pin offsets and body keepout for a hierarchical subcircuit."""
    op = _ORIENT_OPS.get(orient)
    if op is None:
        raise ValueError(f"Unsupported orientation: {orient!r}")
    left = (*getattr(pin_layout, "left_inputs", ()), *getattr(pin_layout, "left_controls", ()))
    right = tuple(getattr(pin_layout, "right_outputs", ()))
    top = tuple(getattr(pin_layout, "top_power", ()))
    bot = tuple(getattr(pin_layout, "bottom_ground_neg", ()))
    if symbol_hint in ("inv", "buf", "gm") and len(left) == 1 and len(right) == 1:
        pins_r0 = [(left[0], (-20, 0)), (right[0], (20, 0))]
        pins_r0.extend((pname, (px, -20)) for pname, px in zip(top, _spread_axis(len(top)), strict=False))
        pins_r0.extend((pname, (px, 20)) for pname, px in zip(bot, _spread_axis(len(bot)), strict=False))
        half_h = 20 if symbol_hint == "gm" else 15
        pins = tuple((name, op(px, py)) for name, (px, py) in pins_r0)
        x1, y1, x2, y2 = (*op(-20, -half_h), *op(20, half_h))
        return SymbolGeometry("subckt", orient, pins, (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)), symbol_hint)
    if symbol_hint in ("opamp", "ota", "comp", "gm_diff") and len(left) == 2 and len(right) in (1, 2):
        pins_r0 = [(left[0], (-30, -10)), (left[1], (-30, 10))]
        pins_r0.extend([(right[0], (30, 0))] if len(right) == 1 else [(right[0], (30, -10)), (right[1], (30, 10))])
        pins_r0.extend((pname, (px, -30)) for pname, px in zip(top, _spread_axis(len(top)), strict=False))
        pins_r0.extend((pname, (px, 30)) for pname, px in zip(bot, _spread_axis(len(bot)), strict=False))
        pins = tuple((name, op(px, py)) for name, (px, py) in pins_r0)
        x1, y1, x2, y2 = (*op(-30, -20), *op(30, 20))
        return SymbolGeometry("subckt", orient, pins, (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)), symbol_hint)
    max_v = max(len(left), len(right), 1)
    max_h = max(len(top), len(bot), 1)
    half_h = max(30, _snap_up_10(((max_v + 1) * 20) // 2))
    half_w = max(40, _snap_up_10(((max_h + 1) * 20) // 2))
    pins_r0 = [
        *((pname, (-half_w, py)) for pname, py in zip(left, _spread_axis(len(left)), strict=False)),
        *((pname, (half_w, py)) for pname, py in zip(right, _spread_axis(len(right)), strict=False)),
        *((pname, (px, -half_h)) for pname, px in zip(top, _spread_axis(len(top)), strict=False)),
        *((pname, (px, half_h)) for pname, px in zip(bot, _spread_axis(len(bot)), strict=False)),
    ]
    pins = tuple((name, op(px, py)) for name, (px, py) in pins_r0)
    x1, y1, x2, y2 = (*op(-half_w, -half_h), *op(half_w, half_h))
    return SymbolGeometry("subckt", orient, pins, (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)), "box")


_NON_DEV_KINDS = frozenset({"port", "power", "ground", "vdd", "vss", "gnd"})
_DIR_NAME = {(1, 0): "right", (-1, 0): "left", (0, -1): "up", (0, 1): "down"}


def _incident_dirs_at_point(pt: Point, segs: list[tuple[str, Segment]]) -> list[tuple[str, Point]]:
    px, py = pt
    out: list[tuple[str, Point]] = []
    for net, (x1, y1, x2, y2) in segs:
        if x1 == x2 and y1 == y2:
            continue
        if (x1, y1) == pt:
            out.append((net, (0 if x2 == x1 else (1 if x2 > x1 else -1), 0 if y2 == y1 else (1 if y2 > y1 else -1))))
        elif (x2, y2) == pt:
            out.append((net, (0 if x1 == x2 else (1 if x1 > x2 else -1), 0 if y1 == y2 else (1 if y1 > y2 else -1))))
        elif y1 == y2 == py and min(x1, x2) < px < max(x1, x2):
            out.extend(((net, (-1, 0)), (net, (1, 0))))
        elif x1 == x2 == px and min(y1, y2) < py < max(y1, y2):
            out.extend(((net, (0, -1)), (net, (0, 1))))
    return out


def audit_terminal_departures(lock: SketchGeometryLock, all_net_segs: list[tuple[str, Segment]]) -> list[GuardViolation]:
    """Flag backward lead fold-backs, sideways terminal entries, and box-hugging subckt pin departures."""
    segs_by_x: dict[int, list[tuple[str, Segment]]] = defaultdict(list)
    segs_by_y: dict[int, list[tuple[str, Segment]]] = defaultdict(list)
    for item in all_net_segs:
        _, (x1, y1, x2, y2) = item
        if x1 == x2:
            segs_by_x[x1].append(item)
        if y1 == y2:
            segs_by_y[y1].append(item)

    viols: list[GuardViolation] = []
    for e in lock.elements:
        kl = e.kind.lower()
        is_term = kl in _NON_DEV_KINDS
        for pname, pt in e.pins:
            try:
                nx, ny = pin_outward_normal(e, pname)
            except (KeyError, ValueError):
                continue
            cand = segs_by_x.get(pt[0], []) + segs_by_y.get(pt[1], [])
            inc = _incident_dirs_at_point(pt, cand)
            if not inc:
                continue
            unique_dirs = {d for _, d in inc}
            if kl != "port" and (-nx, -ny) in unique_dirs:
                net = next(n for n, d in inc if d == (-nx, -ny))
                exp_name = _DIR_NAME.get((nx, ny), str((nx, ny)))
                viols.append(GuardViolation(
                    "TERMINAL_DEPARTURE_VIOLATION",
                    f"Conductor '{net}' departs backward {(-nx, -ny)} from {e.ref}.{pname} (expected outward {(nx, ny)})",
                    refs=(net, f"{e.ref}.{pname}"),
                    coords=pt,
                    hint=f"Exit {e.ref}.{pname} toward '{exp_name}' by >=10 units first, or mirror/rotate {e.ref}",
                ))
            elif is_term and len(unique_dirs) == 1:
                u = next(iter(unique_dirs))
                if u[0] * nx + u[1] * ny == 0:
                    net = inc[0][0]
                    exp_name = _DIR_NAME.get((nx, ny), str((nx, ny)))
                    viols.append(GuardViolation(
                        "TERMINAL_DEPARTURE_VIOLATION",
                        f"Terminal {e.ref} ({e.kind}) entered sideways along {u} instead of outward {(nx, ny)}",
                        refs=(net, f"{e.ref}.{pname}"),
                        coords=pt,
                        hint=f"Connect {e.ref} along '{exp_name}' (or rotate {e.ref} to match conductor axis)",
                    ))
            elif e.is_instance:
                sideways = [d for d in unique_dirs if d[0] * nx + d[1] * ny == 0]
                if sideways:
                    u = sideways[0]
                    net = next(n for n, d in inc if d == u)
                    exp_name = _DIR_NAME.get((nx, ny), str((nx, ny)))
                    viols.append(GuardViolation(
                        "TERMINAL_DEPARTURE_VIOLATION",
                        f"Subckt pin {e.ref}.{pname} departed sideways along {u} along box edge (expected outward {(nx, ny)})",
                        refs=(net, f"{e.ref}.{pname}"),
                        coords=pt,
                        hint=f"Exit {e.ref}.{pname} outward toward '{exp_name}' by >=10 units before bending",
                    ))
    return viols


def audit_dangling_wire_endpoints(
    lock: SketchGeometryLock,
    pin_entries: list[tuple[str, str, str, Point]],
) -> list[GuardViolation]:
    """Flag wire endpoints with only 1 incident direction (dead-end stubs or 180-deg foldbacks) terminating in mid-air."""
    valid_pts: dict[str, set[Point]] = defaultdict(set)
    all_elem_pins: set[Point] = {pt for e in lock.elements for _, pt in e.pins}
    for _ref, _pname, net, pt in pin_entries:
        valid_pts[net].add(pt)
    for r in lock.rails:
        valid_pts[r.net].update(((r.x_span[0], r.y), (r.x_span[1], r.y), (r.marker_x, r.y)))
    for snet, a, b in lock.stubs:
        valid_pts[snet].update((a, b))
    for m in lock.markers:
        valid_pts[m.net].add(m.anchor)

    viols: list[GuardViolation] = []
    for net, raw_segs in lock.wires:
        net_segs = [(net, s) for s in raw_segs if (s[0], s[1]) != (s[2], s[3])]
        if not net_segs:
            continue
        endpoints: set[Point] = set()
        for _, (x1, y1, x2, y2) in net_segs:
            endpoints.add((x1, y1))
            endpoints.add((x2, y2))
        allowed = valid_pts.get(net, set())
        for pt in sorted(endpoints):
            if pt in allowed or pt in all_elem_pins:
                continue
            dirs = {d for _, d in _incident_dirs_at_point(pt, net_segs)}
            if len(dirs) == 1:
                viols.append(GuardViolation(
                    "DANGLING_WIRE_ENDPOINT",
                    f"Dangling wire endpoint on '{net}' at {pt}",
                    refs=(net,),
                    coords=pt,
                    hint=f"Remove dead-end spur or connect '{net}' at {pt} to a pin, stub, or rail",
                ))
    return viols
