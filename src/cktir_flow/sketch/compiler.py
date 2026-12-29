"""Relational schematic sketch algebra compiler (branch/mirror/place/rail/route/stub/marker)."""
from __future__ import annotations

from collections import defaultdict

from cktir.model import Module
from cktir.motifs import classify_rails

from ..layer_a.bus import fold_module_arrays
from ..layer_a.subckt_symbol import classify_subckt_pins
from .corridor import FrozenObstacles, route_bounded_corridor
from .geom_table import pin_outward_normal, resolve_subckt_geometry, resolve_symbol_geometry
from .net_router import reroute_high_crossing_auto_nets, route_auto_net
from .types import (
    GRID_STEP,
    BBox,
    GuardViolation,
    Orient,
    PlacedMarker,
    PlacedSketchElement,
    Point,
    RouteSpec,
    Segment,
    SketchGeometryLock,
    SketchSpec,
    SymbolHint,
)

_ECCENTRIC_KINDS = frozenset({"nmos", "nfet", "nmos4", "pmos", "pfet", "pmos4", "npn", "pnp"})
_MIRROR_ORIENT: dict[Orient, Orient] = {
    "R0": "MY", "MY": "R0", "R90": "R270", "R270": "R90", "R180": "MX", "MX": "R180",
}
_DIR_VEC = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}
_IMPLICIT_TIE_PINS = ("B", "SUB", "DNW", "ISO")


def _infer_kind(module: Module, ref: str) -> str:
    if ref in module.instances:
        return "subckt"
    dev = module.devices.get(ref)
    return str(dev.kind).lower() if dev is not None else ("port" if ref in module.ports else "res")


def _pin_sides_from_layout(layout: object) -> tuple[tuple[str, str], ...]:
    pairs: list[tuple[str, str]] = []
    for attr, side in (("left_inputs", "left"), ("left_controls", "left"), ("right_outputs", "right"), ("top_power", "top"), ("bottom_ground_neg", "bottom")):
        pairs.extend((str(p), side) for p in getattr(layout, attr, ()))
    return tuple(pairs)


def _make_element(
    module: Module, ref: str, kind: str, x: int, y: int, orient: Orient,
    *, cohort: str = "", explicit_bulk: bool = False, symbol_hint: SymbolHint = "box",
) -> PlacedSketchElement:
    inst = module.instances.get(ref)
    if inst is not None:
        p_rails, g_rails = classify_rails(module)
        layout = classify_subckt_pins(inst.pin_bindings, module_name=inst.module_name, power_rails=p_rails, ground_rails=g_rails, module_ports=module.ports)
        g = resolve_subckt_geometry(layout, orient, symbol_hint=symbol_hint)
        pins = tuple((p, (x + dx, y + dy)) for p, (dx, dy) in g.pins)
        kb = (x + g.keepout[0], y + g.keepout[1], x + g.keepout[2], y + g.keepout[3])
        return PlacedSketchElement(ref, "subckt", x, y, orient, pins, kb, cohort, False, True, str(inst.module_name), _pin_sides_from_layout(layout), g.effective_hint)
    dev = module.devices.get(ref)
    g = resolve_symbol_geometry(kind, orient, explicit_bulk=explicit_bulk, extra_pins=dev.pins.keys() if dev is not None else ())
    kl = kind.lower()
    pin_map: dict[str, str] = {}
    if kl in ("diode", "d", "zener") and dev is not None and "P" in dev.pins and "A" not in dev.pins:
        pin_map = {"A": "P", "K": "N"}
    elif kl == "tcoil" and dev is not None and "CT" not in dev.pins:
        pin_map = {"CT": "TAP"} if "TAP" in dev.pins else ({"CT": "C"} if "C" in dev.pins else {})
    pins = tuple((pin_map.get(p, p), (x + dx, y + dy)) for p, (dx, dy) in g.pins)
    kb = (x + g.keepout[0], y + g.keepout[1], x + g.keepout[2], y + g.keepout[3])
    return PlacedSketchElement(ref, kind, x, y, orient, pins, kb, cohort, explicit_bulk)


def _resolve_ep(ep: tuple[str, str] | Point | None, elems: dict[str, PlacedSketchElement]) -> Point | None:
    if ep is None:
        return None
    if isinstance(ep[0], int):
        return (int(ep[0]), int(ep[1]))
    el = elems.get(str(ep[0]))
    return dict(el.pins).get(str(ep[1])) if el is not None else None


def _seg_hits_keepouts(seg: Segment, keepouts: list[BBox], endpoints: set[Point]) -> bool:
    x1, y1, x2, y2 = min(seg[0], seg[2]), min(seg[1], seg[3]), max(seg[0], seg[2]), max(seg[1], seg[3])
    if any(bx1 < px < bx2 and by1 < py < by2 for px, py in endpoints for bx1, by1, bx2, by2 in keepouts):
        return False
    return any(
        (x1 == x2 and bx1 < x1 < bx2 and y1 < by2 and by1 < y2)
        or (y1 == y2 and by1 < y1 < by2 and x1 < bx2 and bx1 < x2)
        for bx1, by1, bx2, by2 in keepouts
    )


def _connect_series_pair(
    module: Module, top_el: PlacedSketchElement, bot_el: PlacedSketchElement, wires: dict[str, list[Segment]],
) -> None:
    d_top, d_bot = module.devices.get(top_el.ref), module.devices.get(bot_el.ref)
    if d_top is None or d_bot is None:
        return
    for pt_name, (tx, ty) in top_el.pins:
        tnet = d_top.pins.get(pt_name)
        if not tnet:
            continue
        for pb_name, (bx, by) in bot_el.pins:
            if d_bot.pins.get(pb_name) == tnet and tx == bx and ty <= by:
                if (tx, ty) != (bx, by):
                    wires[tnet].append((tx, ty, bx, by))
                return


def _clean_ortho_polyline(pts: list[Point]) -> list[Segment]:
    """Expand orthogonal hops and fold collinear merges + 180-degree backtrack spurs."""
    poly: list[Point] = []
    for pt in pts:
        if poly and poly[-1][0] != pt[0] and poly[-1][1] != pt[1]:
            poly.append((pt[0], poly[-1][1]))
        poly.append(pt)
    cleaned: list[Point] = []
    for pt in poly:
        while cleaned and cleaned[-1] == pt:
            cleaned.pop()
        while len(cleaned) >= 2 and (
            (cleaned[-2][0] == cleaned[-1][0] == pt[0])
            or (cleaned[-2][1] == cleaned[-1][1] == pt[1])
        ):
            cleaned.pop()
        if not cleaned or cleaned[-1] != pt:
            cleaned.append(pt)
    return [(a[0], a[1], b[0], b[1]) for a, b in zip(cleaned, cleaned[1:], strict=False) if a != b]


def _compute_junctions(wires: dict[str, list[Segment]]) -> tuple[tuple[str, Point], ...]:
    out: list[tuple[str, Point]] = []
    for net in sorted(wires):
        segs = wires[net]
        deg: dict[Point, int] = defaultdict(int)
        for x1, y1, x2, y2 in segs:
            deg[(x1, y1)] += 1
            deg[(x2, y2)] += 1
        for px, py in list(deg):
            for x1, y1, x2, y2 in segs:
                if (y1 == y2 == py and min(x1, x2) < px < max(x1, x2)) or (x1 == x2 == px and min(y1, y2) < py < max(y1, y2)):
                    deg[(px, py)] += 2
        out.extend((net, pt) for pt in sorted(p for p, d in deg.items() if d >= 3))
    return tuple(out)


def compile_sketch(module: Module, sketch: SketchSpec, *, solve_labels: bool = False) -> tuple[SketchGeometryLock, tuple[GuardViolation, ...]]:
    """Deterministically compile a relational ``SketchSpec`` onto 10*Z^2 with Strict Locality."""
    module = fold_module_arrays(module)
    elems: dict[str, PlacedSketchElement] = {}
    branch_members: dict[str, list[str]] = {}
    wires: dict[str, list[Segment]] = defaultdict(list)
    stubs: list[tuple[str, Point, Point]] = []
    stub_port_circles: list[bool | None] = []
    markers: list[PlacedMarker] = []
    route_labels: list[tuple[str, Point]] = []
    violations: list[GuardViolation] = []

    for br in sketch.branches:
        members: list[str] = []
        y_cur = br.top_y + 20
        for idx, ref in enumerate(br.items):
            kind = _infer_kind(module, ref)
            orient: Orient = br.orients[idx] if idx < len(br.orients) else "R0"
            cx = br.axis_x + (-10 if orient == "R0" else (10 if orient == "MY" else 0)) if kind in _ECCENTRIC_KINDS else br.axis_x
            el = _make_element(module, ref, kind, cx, y_cur, orient, cohort=br.id)
            elems[ref] = el
            members.append(ref)
            if idx > 0:
                _connect_series_pair(module, elems[br.items[idx - 1]], el, wires)
            y_cur += 40 + br.gap
        branch_members[br.id] = members

    for mir in sketch.mirrors:
        src_refs = branch_members.get(mir.source_id, [mir.source_id] if mir.source_id in elems else [])
        rmap = dict(mir.ref_map)
        mir_refs: list[str] = []
        for idx, sref in enumerate(src_refs):
            sel = elems[sref]
            tref = rmap.get(sref, f"{sref}_m")
            tel = _make_element(module, tref, sel.kind, 2 * mir.symmetry_x - sel.x, sel.y, _MIRROR_ORIENT[sel.orient], cohort=mir.source_id, explicit_bulk=sel.explicit_bulk)
            elems[tref] = tel
            mir_refs.append(tref)
            if idx > 0:
                _connect_series_pair(module, elems[mir_refs[idx - 1]], tel, wires)
        branch_members[mir.id] = mir_refs

    for pl in sketch.places:
        kind = _infer_kind(module, pl.ref)
        if pl.at is not None:
            px, py = pl.at
        elif pl.align_pin is not None:
            my_pin, tgt_ref, tgt_pin, dx, dy = pl.align_pin
            tgt_pt = _resolve_ep((tgt_ref, tgt_pin), elems)
            my_off = dict(resolve_subckt_geometry(classify_subckt_pins(module.instances[pl.ref].pin_bindings, module_name=module.instances[pl.ref].module_name, module_ports=module.ports), pl.orient).pins).get(my_pin) if pl.ref in module.instances else dict(resolve_symbol_geometry(kind, pl.orient, explicit_bulk=pl.explicit_bulk).pins).get(my_pin)
            if tgt_pt is None or my_off is None:
                violations.append(GuardViolation("SVS_NET_DIFF", f"Cannot resolve align_pin for {pl.ref}", refs=(pl.ref, tgt_ref)))
                continue
            px, py = tgt_pt[0] + dx - my_off[0], tgt_pt[1] + dy - my_off[1]
        else:
            continue
        elems[pl.ref] = _make_element(module, pl.ref, kind, px, py, pl.orient, explicit_bulk=pl.explicit_bulk, symbol_hint=pl.symbol_hint)

    for rep in sketch.repeats:
        for idx, ref in enumerate(rep.refs):
            kind = _infer_kind(module, ref)
            elems[ref] = _make_element(module, ref, kind, rep.start_x + idx * rep.dx, rep.start_y + idx * rep.dy, rep.orient, cohort=rep.id, symbol_hint=rep.symbol_hint)
        branch_members[rep.id] = list(rep.refs)

    for r in sketch.rails:
        wires[r.net].append((r.x_span[0], r.y, r.x_span[1], r.y))
        tap_list = list(r.taps) or [
            (ref, pname) for ref, el in elems.items()
            for pname, (px, _) in el.pins
            if ((module.instances[ref].pin_bindings if ref in module.instances else (module.devices[ref].pins if ref in module.devices else {})).get(pname) == r.net and r.x_span[0] <= px <= r.x_span[1])
        ]
        for tref, tpin in tap_list:
            if (pt := _resolve_ep((tref, tpin), elems)) is not None and pt[1] != r.y:
                wires[r.net].append((pt[0], pt[1], pt[0], r.y))

    for st in sketch.stubs:
        if (pt := _resolve_ep((st.ref, st.pin), elems)) is None:
            violations.append(GuardViolation("SVS_NET_DIFF", f"Stub anchor {st.ref}.{st.pin} not found", refs=(st.ref,)))
            continue
        vx, vy = _DIR_VEC[st.direction]
        stubs.append((st.net, pt, (pt[0] + vx * st.length, pt[1] + vy * st.length)))
        stub_port_circles.append(st.show_port_circle)

    for mk in sketch.markers:
        if (pt := _resolve_ep((mk.ref, mk.pin), elems)) is None:
            violations.append(GuardViolation("SVS_NET_DIFF", f"Marker anchor {mk.ref}.{mk.pin} not found", refs=(mk.ref,)))
            continue
        if mk.role == "no_connect":
            markers.append(PlacedMarker(mk.net, "no_connect", pt, pt))
        else:
            vx, vy = _DIR_VEC[mk.direction]
            markers.append(PlacedMarker(mk.net, mk.role, pt, (pt[0] + vx * mk.length, pt[1] + vy * mk.length)))

    def _build_obs() -> FrozenObstacles:
        fpins = tuple(
            ((module.instances[r_ref].pin_bindings if r_ref in module.instances else (module.devices[r_ref].pins if r_ref in module.devices else {})).get(pname, r_ref), pt)
            for r_ref, el in elems.items() for pname, pt in el.pins
        )
        return FrozenObstacles(
            keepouts=tuple((r_ref, el.keepout) for r_ref, el in elems.items()),
            foreign_pins=fpins,
            existing_wires=(
                tuple((wn, s) for wn, segs in wires.items() for s in segs)
                + tuple((sn, (a[0], a[1], t[0], t[1])) for sn, a, t in stubs)
                + tuple((m.net, (m.anchor[0], m.anchor[1], m.tip[0], m.tip[1])) for m in markers if m.role != "no_connect")
            ),
            marker_bars=tuple(
                (m.net, (m.tip[0] - GRID_STEP, m.tip[1], m.tip[0] + GRID_STEP, m.tip[1]))
                for m in markers if m.role in ("power", "ground")
            ),
        )

    strict_subckt_pts = frozenset(pt for el in elems.values() if el.is_instance for _, pt in el.pins)

    def _ep_normal(ep: tuple[str, str] | Point | None) -> Point | None:
        if ep is None or isinstance(ep[0], int):
            return None
        el = elems.get(str(ep[0]))
        if el is None:
            return None
        try:
            return pin_outward_normal(el, str(ep[1]))
        except (KeyError, ValueError):
            return None

    def _compile_route(rt: RouteSpec) -> None:
        if rt.kind == "auto_net":
            tap_list = [(p, _ep_normal(tp)) for tp in rt.taps if (p := _resolve_ep(tp, elems)) is not None]
            if len(tap_list) < 2:
                violations.append(GuardViolation("SVS_NET_DIFF", f"auto_net '{rt.net}' requires >= 2 resolved taps", refs=(rt.net,)))
                return
            res = route_auto_net(tap_list, obstacles=_build_obs(), net=rt.net, side=rt.side, pad_grids=rt.pad_grids, max_bends=rt.max_bends, strict_outward=strict_subckt_pts)
            if isinstance(res, GuardViolation):
                violations.append(res)
            else:
                wires[rt.net].extend(res)
            return
        if rt.kind == "diode":
            el = elems.get(rt.diode_ref)
            if el is None:
                violations.append(GuardViolation("SVS_NET_DIFF", f"Diode ref '{rt.diode_ref}' not placed", refs=(rt.diode_ref,)))
                return
            pm = dict(el.pins)
            if "D" in pm and "G" in pm:
                (dx, dy), (gx, gy) = pm["D"], pm["G"]
                wires[rt.net].extend(((gx, gy, gx, dy), (gx, dy, dx, dy)))
            return
        if rt.kind == "trunk":
            pts = [p for tp in rt.taps if (p := _resolve_ep(tp, elems)) is not None]
            if not pts:
                return
            if rt.axis == "h":
                xs = [p[0] for p in pts]
                if min(xs) != max(xs):
                    wires[rt.net].append((min(xs), rt.coord, max(xs), rt.coord))
                wires[rt.net].extend((px, py, px, rt.coord) for px, py in pts if py != rt.coord)
            else:
                ys = [p[1] for p in pts]
                if min(ys) != max(ys):
                    wires[rt.net].append((rt.coord, min(ys), rt.coord, max(ys)))
                wires[rt.net].extend((px, py, rt.coord, py) for px, py in pts if px != rt.coord)
            return

        pa, pb = _resolve_ep(rt.a, elems), _resolve_ep(rt.b, elems)
        if pa is None or pb is None:
            violations.append(GuardViolation("SVS_NET_DIFF", f"Unresolved route endpoints for net '{rt.net}'"))
            return
        if rt.kind == "direct":
            if pa[0] == pb[0] or pa[1] == pb[1]:
                wires[rt.net].append((pa[0], pa[1], pb[0], pb[1]))
                return
            kboxes = [e.keepout for e in elems.values()]
            for cand in (((pa[0], pa[1], pb[0], pa[1]), (pb[0], pa[1], pb[0], pb[1])), ((pa[0], pa[1], pa[0], pb[1]), (pa[0], pb[1], pb[0], pb[1]))):
                if not any(_seg_hits_keepouts(s, kboxes, {pa, pb}) for s in cand):
                    wires[rt.net].extend(cand)
                    return
            violations.append(GuardViolation("FOREIGN_BODY_OR_PIN_CROSSING", f"Both L-elbows blocked for direct route '{rt.net}'", coords=(*pa, *pb), hint="Use ortho(via=...) or corridor"))
            return
        if rt.kind == "ortho":
            wires[rt.net].extend(_clean_ortho_polyline([pa, *rt.via, pb]))
            return
        if rt.kind == "corridor":
            obs = _build_obs()
            n_a = _ep_normal(rt.a)
            n_b = _ep_normal(rt.b)
            sa, sb = pa in strict_subckt_pts, pb in strict_subckt_pts
            res = route_bounded_corridor(pa, pb, obstacles=obs, net=rt.net, side=rt.side, pad_grids=rt.pad_grids, max_bends=rt.max_bends, src_normal=n_a, dst_normal=n_b, strict_src_normal=sa, strict_dst_normal=sb)
            if isinstance(res, GuardViolation) and (sa or sb):
                res = route_bounded_corridor(pa, pb, obstacles=obs, net=rt.net, side=rt.side, pad_grids=rt.pad_grids, max_bends=rt.max_bends, src_normal=n_a, dst_normal=n_b)
            if isinstance(res, GuardViolation):
                violations.append(res)
            else:
                wires[rt.net].extend(res)

    def _auto_sort_key(rt: RouteSpec) -> tuple[int, int, str]:
        pts = [p for tp in rt.taps if (p := _resolve_ep(tp, elems)) is not None]
        hpwl = (max(p[0] for p in pts) - min(p[0] for p in pts)) + (max(p[1] for p in pts) - min(p[1] for p in pts)) if pts else 0
        return (len(pts), hpwl, rt.net)

    ordered_routes = [rt for rt in sketch.routes if rt.kind != "auto_net"] + sorted(
        (rt for rt in sketch.routes if rt.kind == "auto_net"), key=_auto_sort_key
    )
    auto_records: list[tuple[str, list[tuple[Point, Point | None]], str, int, int, list[Segment]]] = []
    labeled_auto_nets: list[str] = []
    for rt in ordered_routes:
        before = len(wires[rt.net])
        _compile_route(rt)
        if rt.kind == "auto_net" and len(wires[rt.net]) > before:
            taps_res = [(p, _ep_normal(tp)) for tp in rt.taps if (p := _resolve_ep(tp, elems)) is not None]
            auto_records.append((rt.net, taps_res, rt.side, rt.pad_grids, rt.max_bends, list(wires[rt.net][before:])))
            if rt.label:
                labeled_auto_nets.append(rt.net)
        elif rt.label and len(wires[rt.net]) > before:
            best = max(wires[rt.net][before:], key=lambda s: abs(s[2] - s[0]) + abs(s[3] - s[1]))
            route_labels.append((rt.net, ((best[0] + best[2]) // 2, (best[1] + best[3]) // 2)))

    if len(auto_records) >= 2:
        reroute_high_crossing_auto_nets(auto_records, wires, _build_obs, strict_outward=strict_subckt_pts)
    for net_name in labeled_auto_nets:
        if wires[net_name]:
            best = max(wires[net_name], key=lambda s: abs(s[2] - s[0]) + abs(s[3] - s[1]))
            route_labels.append((net_name, ((best[0] + best[2]) // 2, (best[1] + best[3]) // 2)))

    implicit_ties = tuple(
        (ref, pname, dev.pins[pname])
        for ref, el in elems.items()
        if (dev := module.devices.get(ref)) is not None
        for pname in _IMPLICIT_TIE_PINS
        if pname in dev.pins and pname not in dict(el.pins) and not (pname == "B" and el.explicit_bulk)
    )
    spc = tuple(stub_port_circles) if any(v is not None for v in stub_port_circles) else ()
    lock = SketchGeometryLock(
        module_name=sketch.module_name, grid_step=GRID_STEP, elements=tuple(elems.values()),
        wires=tuple((n, tuple(segs)) for n, segs in sorted(wires.items()) if segs),
        junctions=_compute_junctions(wires), stubs=tuple(stubs), rails=sketch.rails,
        implicit_ties=implicit_ties, markers=tuple(markers), route_labels=tuple(route_labels), stub_port_circles=spc,
    )
    if solve_labels:
        from dataclasses import replace

        from .labels import solve_cohort_labels
        from .render_svg import _passive_value_text

        pvals = {e.ref: v for e in lock.elements if (d := module.devices.get(e.ref)) and (v := _passive_value_text(d))}
        lock = replace(lock, labels=solve_cohort_labels(lock, device_values=pvals, port_nets=frozenset(module.ports)))
    return lock, tuple(violations)
