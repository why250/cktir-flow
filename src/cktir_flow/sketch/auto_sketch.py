"""Packaged zero-LLM deterministic 10*Z^2 SketchSpec synthesizer and compiler."""
from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Mapping
from dataclasses import replace

from cktir.model import Module
from cktir.motifs import classify_rails, detect_motifs
from cktir.schematic import CompiledSchematic

from ..layer_a.bus import fold_module_arrays
from ..layer_a.subckt_symbol import classify_subckt_pins
from .compiler import compile_sketch
from .corridor import FrozenObstacles, route_bounded_corridor
from .geom_table import resolve_subckt_geometry, resolve_symbol_geometry
from .guard import _colinear_overlap, _touch_endpoint_on_seg, audit_sketch_lock
from .labels import solve_cohort_labels
from .render_svg import _passive_value_text, render_sketch_svg
from .types import (
    BranchSpec,
    GuardViolation,
    MarkerSpec,
    MirrorSpec,
    PlaceSpec,
    RailSpec,
    RouteSpec,
    SketchGeometryLock,
    SketchSpec,
    StubSpec,
)

_PWR_TOKENS = ("VDD", "AVDD", "DVDD", "VCC", "VCCA", "VPWR", "VDD18", "VDD_IO", "VPP")
_GND_TOKENS = ("VSS", "AVSS", "DVSS", "GND", "VGND", "VSSA", "VNB", "SUB!")
_IN_TOKENS = ("in", "clk", "ref", "bias", "vb", "ib", "en", "rst", "ctrl", "sel", "sclk", "sdata", "up", "dn")
_OUT_TOKENS = ("out", "fout", "vcp", "vctrl", "vbgr", "vreg", "ldo")


def _is_power_net(name: str, pwr_rails: frozenset[str] = frozenset()) -> bool:
    u = name.upper()
    return name in pwr_rails or any(u == t or u.startswith(t + "_") or u.endswith("_" + t) for t in _PWR_TOKENS)


def _is_ground_net(name: str, gnd_rails: frozenset[str] = frozenset()) -> bool:
    u = name.upper()
    return name in gnd_rails or u in {"GND", "VSS", "AVSS", "DVSS", "VGND", "VSSA", "SUB!", "SUB", "0"} or any(u == t or u.startswith(t + "_") for t in _GND_TOKENS)


def _is_rail_like(name: str, pwr_rails: frozenset[str], gnd_rails: frozenset[str]) -> bool:
    return _is_power_net(name, pwr_rails) or _is_ground_net(name, gnd_rails) or name.upper() in {"NW", "NWA", "VPB", "VNB"}


def _device_tier(kind: str, is_inst: bool) -> int:
    if is_inst:
        return 1
    k = kind.lower()
    return 0 if k in {"pmos", "pnp", "pfet", "pmos4"} else (2 if k in {"nmos", "npn", "nfet", "nmos4", "diode"} else 1)


def _pin_outward_dir(px: int, py: int, kb: tuple[int, int, int, int]) -> str:
    return min((("left", abs(px - kb[0])), ("right", abs(px - kb[2])), ("up", abs(py - kb[1])), ("down", abs(py - kb[3]))), key=lambda kv: kv[1])[0]


def _seg_hits_box(seg: tuple[int, int, int, int], box: tuple[int, int, int, int], allow_pts: set[tuple[int, int]]) -> bool:
    x1, y1, x2, y2 = min(seg[0], seg[2]), min(seg[1], seg[3]), max(seg[0], seg[2]), max(seg[1], seg[3])
    bx1, by1, bx2, by2 = box
    if x1 == x2 and bx1 < x1 < bx2 and y1 < by2 and by1 < y2:
        return not (((x1, y1) in allow_pts and y1 == by2) or ((x1, y2) in allow_pts and y2 == by1))
    if y1 == y2 and by1 < y1 < by2 and x1 < bx2 and bx1 < x2:
        return not (((x1, y1) in allow_pts and x1 == bx2) or ((x2, y1) in allow_pts and x2 == bx1))
    return False


def _segs_conflict(s1: tuple[int, int, int, int], s2: tuple[int, int, int, int]) -> bool:
    return _colinear_overlap(s1, s2) is not None or _touch_endpoint_on_seg(s1, s2) is not None


def _extract_semantics_bias(mod: Module) -> tuple[dict[str, int], set[str], set[str]]:
    sem = getattr(mod, "semantics", None)
    if sem is None:
        return {}, set(), set()
    stage_bias, pwr_extra, gnd_extra = {}, set(), set()
    blocks = sem.get("blocks", []) if isinstance(sem, Mapping) else getattr(sem, "blocks", ())
    for b_idx, blk in enumerate(blocks or ()):
        for ref in (blk.get("devices", []) if isinstance(blk, Mapping) else getattr(blk, "devices", ())) or ():
            stage_bias.setdefault(str(ref), b_idx)
    rails = sem.get("rails", {}) if isinstance(sem, Mapping) else getattr(sem, "rails", {})
    if isinstance(rails, Mapping):
        for rk, rlist in rails.items():
            items = [str(rlist)] if isinstance(rlist, str) else [str(x) for x in (rlist or ())]
            if any(t in str(rk).lower() for t in ("pwr", "vdd", "pos", "supply")):
                pwr_extra.update(items)
            elif any(t in str(rk).lower() for t in ("gnd", "vss", "neg", "ground")):
                gnd_extra.update(items)
    return stage_bias, pwr_extra, gnd_extra


def _detect_mirror_pairs(mod: Module, ref_explicit_bulk: dict[str, bool]) -> dict[str, str]:
    pairs: dict[str, str] = {}
    used: set[str] = set()
    try:
        motifs = detect_motifs(mod)
    except Exception:
        return pairs
    for m in motifs:
        if m.kind not in {"diff_pair", "current_mirror"} or len(m.devices) < 2:
            continue
        a, b = sorted((m.devices[0], m.devices[1]))
        if a in used or b in used or a not in mod.devices or b not in mod.devices:
            continue
        if mod.devices[a].kind.lower() != mod.devices[b].kind.lower() or ref_explicit_bulk.get(a) or ref_explicit_bulk.get(b):
            continue
        pairs[a] = b
        used.update((a, b))
    return pairs


def build_auto_sketch_spec(module: Module, *, use_cktir_semantics: bool = False, max_routed_nets: int = 30) -> SketchSpec:
    """Build a deterministic, topology-aware routed 10*Z^2 SketchSpec without LLM calls."""
    mod = fold_module_arrays(module)
    refs: list[str] = sorted(mod.devices.keys()) + sorted(mod.instances.keys())
    if not refs:
        return SketchSpec(module_name=mod.name)

    base_pwr, base_gnd = classify_rails(mod)
    sem_bias, sem_pwr, sem_gnd = _extract_semantics_bias(mod) if use_cktir_semantics else ({}, set(), set())
    pwr_rails, gnd_rails = frozenset(base_pwr | sem_pwr), frozenset(base_gnd | sem_gnd)

    ref_is_inst = {r: (r in mod.instances) for r in refs}
    ref_pins_map: dict[str, dict[str, str]] = {}
    ref_explicit_bulk: dict[str, bool] = {}
    net_to_refs: dict[str, list[str]] = defaultdict(list)
    for r in refs:
        if ref_is_inst[r]:
            pm = dict(mod.instances[r].pin_bindings)
            ref_explicit_bulk[r] = False
        else:
            dev = mod.devices[r]
            pm = dict(dev.pins)
            bnet, snet = pm.get("B", ""), pm.get("S", "")
            ref_explicit_bulk[r] = (
                dev.kind.lower() in {"nmos", "pmos", "nfet", "pfet", "nmos4", "pmos4"}
                and bool(bnet) and bnet != snet and bnet not in pwr_rails and bnet not in gnd_rails
                and bnet.upper() not in {"VDD", "VSS", "GND", "AVDD", "AVSS", "DVDD", "DVSS"}
            )
        ref_pins_map[r] = pm
        for pnet in set(pm.values()):
            if pnet and not _is_rail_like(pnet, pwr_rails, gnd_rails):
                net_to_refs[pnet].append(r)

    mirror_pairs = _detect_mirror_pairs(mod, ref_explicit_bulk) if len(refs) <= 40 else {}
    unit_refs = [r for r in refs if r not in set(mirror_pairs.values())]

    sig_adj: dict[str, set[str]] = defaultdict(set)
    for rlist in net_to_refs.values():
        if len(rlist) <= 12:
            for a in rlist:
                sig_adj[a].update(b for b in rlist if b != a)

    in_ports = [pn for pn, po in sorted(mod.ports.items()) if not _is_rail_like(pn, pwr_rails, gnd_rails) and (getattr(po, "direction", "") == "in" or any(k in pn.lower() for k in _IN_TOKENS))]
    out_ports = {pn for pn, po in sorted(mod.ports.items()) if not _is_rail_like(pn, pwr_rails, gnd_rails) and pn not in in_ports and (getattr(po, "direction", "") == "out" or any(k in pn.lower() for k in _OUT_TOKENS))}
    in_ports.extend(pn for pn in sorted(mod.ports) if not _is_rail_like(pn, pwr_rails, gnd_rails) and pn not in in_ports and pn not in out_ports)

    stage: dict[str, int] = {}
    q: deque[str] = deque()
    for pn in in_ports:
        for r in net_to_refs.get(pn, ()):
            if r not in stage:
                stage[r] = 0
                q.append(r)
    if not q:
        stage[refs[0]] = 0
        q.append(refs[0])
    while q:
        u = q.popleft()
        for v in sorted(sig_adj.get(u, ())):
            if v not in stage:
                stage[v] = stage[u] + 1
                q.append(v)
    max_s = max(stage.values(), default=0)
    for r in refs:
        stage.setdefault(r, max_s + 1)

    target_cols = max(1, min(10, max(3, int(round((len(unit_refs) * 1.4) ** 0.5)))))
    ordered_units = sorted(unit_refs, key=lambda r: (sem_bias.get(r, stage[r]), stage[r], _device_tier(mod.devices[r].kind if not ref_is_inst[r] else "box", ref_is_inst[r]), r))
    cols: list[list[str]] = [[] for _ in range(target_cols)]
    per_col = (len(unit_refs) + target_cols - 1) // target_cols
    for idx, r in enumerate(ordered_units):
        cols[min(target_cols - 1, idx // max(1, per_col))].append(r)
    cols = [c for c in cols if c]
    for c in cols:
        c.sort(key=lambda r: (_device_tier(mod.devices[r].kind if not ref_is_inst[r] else "box", ref_is_inst[r]), r))

    has_insts = any(ref_is_inst.values())
    col_widths, col_heights = [], []
    for c in cols:
        max_w, hs = 80, []
        for r in c:
            if ref_is_inst[r]:
                cls = classify_subckt_pins(mod.instances[r].pin_bindings, module_name=mod.instances[r].module_name, power_rails=pwr_rails, ground_rails=gnd_rails, module_ports=mod.ports)
                g = resolve_subckt_geometry(cls, "R0")
            else:
                g = resolve_symbol_geometry(mod.devices[r].kind, "R0", explicit_bulk=ref_explicit_bulk[r])
            max_w = max(max_w, (g.keepout[2] - g.keepout[0]) * (2 if r in mirror_pairs else 1) + (80 if r in mirror_pairs else 0))
            hs.append(g.keepout[3] - g.keepout[1])
        col_widths.append(max_w)
        col_heights.append(hs)

    col_gap, row_gap = (160, 90) if has_insts else (100, 70)
    col_xs, cur_x = [], 180
    for w in col_widths:
        cx = ((cur_x + w // 2 + 9) // 10) * 10
        col_xs.append(cx)
        cur_x = cx + w // 2 + col_gap

    branches: list[BranchSpec] = []
    mirrors: list[MirrorSpec] = []
    places: list[PlaceSpec] = []
    for c_idx, c in enumerate(cols):
        cx, cur_y = col_xs[c_idx], 110
        for r_idx, r in enumerate(c):
            h = col_heights[c_idx][r_idx]
            cy = ((cur_y + h // 2 + 9) // 10) * 10
            if r in mirror_pairs:
                partner = mirror_pairs[r]
                bid = f"pair_{r}_{partner}"
                branches.append(BranchSpec(id=bid, items=(r,), axis_x=cx - 40, top_y=cy - 20))
                mirrors.append(MirrorSpec(id=f"mir_{r}_{partner}", source_id=bid, symmetry_x=cx, ref_map=((r, partner),)))
            else:
                places.append(PlaceSpec(r, "R0", at=(cx, cy), explicit_bulk=ref_explicit_bulk[r]))
            cur_y = cy + h // 2 + row_gap

    base_lock, _ = compile_sketch(mod, SketchSpec(module_name=mod.name, branches=tuple(branches), mirrors=tuple(mirrors), places=tuple(places)))
    elem_by_ref = {e.ref: e for e in base_lock.elements}
    all_keepouts = tuple(e.keepout for e in base_lock.elements)
    named_keepouts = tuple((e.ref, e.keepout) for e in base_lock.elements)

    placed_pins_by_net: dict[str, list[tuple[str, str, tuple[int, int]]]] = defaultdict(list)
    all_pin_pts: dict[tuple[int, int], str] = {}
    for e in base_lock.elements:
        pm = ref_pins_map.get(e.ref, {})
        for pname, pt in e.pins:
            if (net := pm.get(pname, "")):
                placed_pins_by_net[net].append((e.ref, pname, pt))
                all_pin_pts[pt] = net

    implicit_rail_nets = {net for _, _, net in base_lock.implicit_ties}
    foreign_pin_list = tuple((net, pt) for pt, net in all_pin_pts.items())
    rails: list[RailSpec] = []
    markers: list[MarkerSpec] = []
    committed_segs: list[tuple[str, tuple[int, int, int, int]]] = []
    rail_handled_nets: set[str] = set()

    if base_lock.elements:
        rail_x1 = ((min(e.keepout[0] for e in base_lock.elements) - 20) // 10) * 10
        rail_x2 = ((max(e.keepout[2] for e in base_lock.elements) + 29) // 10) * 10
        top_y = ((min(e.keepout[1] for e in base_lock.elements) - 40) // 10) * 10
        bot_y = ((max(e.keepout[3] for e in base_lock.elements) + 49) // 10) * 10

        def _try_rail(net: str, role: str, ry: int) -> None:
            taps, blocked, used_x = [], [], set()
            for ref, pname, pt in placed_pins_by_net.get(net, ()):
                seg = (pt[0], pt[1], pt[0], ry)
                pin_hit = any(fn != net and fp[0] == pt[0] and min(pt[1], ry) <= fp[1] <= max(pt[1], ry) for fn, fp in foreign_pin_list)
                if pt[0] not in used_x and not pin_hit and not any(_seg_hits_box(seg, kb, {pt}) for kb in all_keepouts) and not any(_segs_conflict(seg, s) for sn, s in committed_segs if sn != net):
                    taps.append((ref, pname))
                    used_x.add(pt[0])
                else:
                    blocked.append((ref, pname, pt))
            if blocked or not taps or (len(taps) < 2 and net not in implicit_rail_nets):
                return
            mx = rail_x1 if role == "power" else (((rail_x1 + rail_x2) // 2) // 10) * 10
            rails.append(RailSpec(net=net, role=role, y=ry, x_span=(rail_x1, rail_x2), marker_x=mx, taps=tuple(taps)))  # type: ignore[arg-type]
            committed_segs.append((net, (rail_x1, ry, rail_x2, ry)))
            for ref, pname in taps:
                pt = dict(elem_by_ref[ref].pins)[pname]
                if pt[1] != ry:
                    committed_segs.append((net, (pt[0], pt[1], pt[0], ry)))
            for ref, pname, pt in blocked:
                markers.append(MarkerSpec(ref, pname, net, role, _pin_outward_dir(pt[0], pt[1], elem_by_ref[ref].keepout), 10))  # type: ignore[arg-type]
            rail_handled_nets.add(net)

        pwr_cands = sorted([n for n in placed_pins_by_net if _is_power_net(n, pwr_rails)], key=lambda n: (-len(placed_pins_by_net[n]), n))
        gnd_cands = sorted([n for n in placed_pins_by_net if _is_ground_net(n, gnd_rails)], key=lambda n: (-len(placed_pins_by_net[n]), n))
        if pwr_cands:
            _try_rail(pwr_cands[0], "power", top_y)
        if gnd_cands:
            _try_rail(gnd_cands[0], "ground", bot_y)

    routes: list[RouteSpec] = []
    stubs: list[StubSpec] = []
    routed_nets: set[str] = set()
    cand_nets = [
        (net, pins) for net, pins in placed_pins_by_net.items()
        if 2 <= len(pins) <= 6 and not _is_rail_like(net, pwr_rails, gnd_rails) and net not in implicit_rail_nets
    ]
    cand_nets.sort(key=lambda it: (len(it[1]), (max(p[2][0] for p in it[1]) - min(p[2][0] for p in it[1])) + (max(p[2][1] for p in it[1]) - min(p[2][1] for p in it[1])), it[0]))

    for net, pins in cand_nets:
        if len(routed_nets) >= max_routed_nets:
            break
        used, mst_edges = {0}, []
        while len(used) < len(pins):
            _, bi, bj = min((abs(pins[i][2][0] - pins[j][2][0]) + abs(pins[i][2][1] - pins[j][2][1]), i, j) for i in used for j in range(len(pins)) if j not in used)
            used.add(bj)
            mst_edges.append((bi, bj))
        net_routes, net_segs, ok = [], [], True
        for bi, bj in mst_edges:
            (ra, pa_name, pta), (rb, pb_name, ptb) = pins[bi], pins[bj]
            if pta == ptb:
                continue
            allow_pts = {pta, ptb}
            chosen: tuple[RouteSpec, tuple[tuple[int, int, int, int], ...]] | None = None
            if pta[0] == ptb[0] or pta[1] == ptb[1]:
                cs = (pta[0], pta[1], ptb[0], ptb[1])
                no_pin = not any(fn != net and ((cs[0] == cs[2] == fp[0] and min(cs[1], cs[3]) <= fp[1] <= max(cs[1], cs[3])) or (cs[1] == cs[3] == fp[1] and min(cs[0], cs[2]) <= fp[0] <= max(cs[0], cs[2]))) for fn, fp in foreign_pin_list)
                if no_pin and not any(_seg_hits_box(cs, kb, allow_pts) for kb in all_keepouts) and not any(_segs_conflict(cs, s) for sn, s in committed_segs if sn != net):
                    chosen = (RouteSpec(net, "direct", a=(ra, pa_name), b=(rb, pb_name)), (cs,))
            if chosen is None:
                obs = FrozenObstacles(keepouts=named_keepouts, foreign_pins=foreign_pin_list, existing_wires=tuple(committed_segs))
                segs = route_bounded_corridor(pta, ptb, obstacles=obs, net=net, side="auto", pad_grids=3, max_bends=4, max_expanded_nodes=600)
                if not isinstance(segs, GuardViolation) and segs and not any(_segs_conflict(s, os) for s in segs for sn, os in committed_segs if sn != net) and not any(_seg_hits_box(s, kb, allow_pts) for s in segs for kb in all_keepouts):
                    vias = tuple(([segs[0][:2]] + [s[2:] for s in segs])[1:-1])
                    chosen = (RouteSpec(net, "ortho", a=(ra, pa_name), b=(rb, pb_name), via=vias), segs)
            if chosen is None:
                ok = False
                break
            net_routes.append(chosen[0])
            net_segs.extend(chosen[1])
        if ok and net_routes:
            routed_nets.add(net)
            routes.extend(net_routes)
            committed_segs.extend((net, s) for s in net_segs)

    for net, pins in sorted(placed_pins_by_net.items()):
        if net in rail_handled_nets:
            continue
        if net in routed_nets:
            if net in mod.ports:
                ref, pname, pt = pins[0]
                stubs.append(StubSpec(ref, pname, net, _pin_outward_dir(pt[0], pt[1], elem_by_ref[ref].keepout), 20, show_port_circle=True))
            continue
        for idx, (ref, pname, pt) in enumerate(pins):
            d = _pin_outward_dir(pt[0], pt[1], elem_by_ref[ref].keepout)
            if net in implicit_rail_nets and idx == 0:
                markers.append(MarkerSpec(ref, pname, net, "power" if _is_power_net(net, pwr_rails) else "ground", d, 10))
            stubs.append(StubSpec(ref, pname, net, d, 20, show_port_circle=(net in mod.ports and idx == 0)))

    cur_routes, cur_stubs, cur_rails, cur_markers = list(routes), list(stubs), list(rails), list(markers)
    for _ in range(4):
        spec = SketchSpec(mod.name, tuple(branches), tuple(mirrors), tuple(places), tuple(cur_rails), tuple(cur_routes), tuple(cur_stubs), tuple(cur_markers))
        lock, comp_viols = compile_sketch(mod, spec)
        guard_viols = audit_sketch_lock(mod, lock, check_port_terminals=True)
        bad_nets = {r for v in (*comp_viols, *guard_viols) if v.code in {"UNDECLARED_WIRE_SHORT_OR_TAP", "FOREIGN_BODY_OR_PIN_CROSSING", "SVS_NET_DIFF"} for r in v.refs if r in routed_nets or r in rail_handled_nets}
        if not bad_nets:
            return spec
        routed_nets -= bad_nets
        rail_handled_nets -= bad_nets
        cur_routes = [rt for rt in cur_routes if rt.net not in bad_nets]
        cur_rails = [rl for rl in cur_rails if rl.net not in bad_nets]
        cur_stubs = [st for st in cur_stubs if st.net not in bad_nets]
        cur_markers = [mk for mk in cur_markers if mk.net not in bad_nets]
        for net in sorted(bad_nets):
            for idx, (ref, pname, pt) in enumerate(placed_pins_by_net[net]):
                d = _pin_outward_dir(pt[0], pt[1], elem_by_ref[ref].keepout)
                if net in implicit_rail_nets and idx == 0:
                    cur_markers.append(MarkerSpec(ref, pname, net, "power" if _is_power_net(net, pwr_rails) else "ground", d, 10))
                cur_stubs.append(StubSpec(ref, pname, net, d, 20, show_port_circle=(net in mod.ports and idx == 0)))
    return SketchSpec(mod.name, tuple(branches), tuple(mirrors), tuple(places), tuple(cur_rails), tuple(cur_routes), tuple(cur_stubs), tuple(cur_markers))


def compile_auto_sketch(
    module: Module,
    *,
    dc_op: Mapping[str, float] | None = None,
    show_values: bool = False,
    theme: str | None = None,
    instance_prefix: str = "",
    use_cktir_semantics: bool = False,
    max_routed_nets: int = 30,
) -> tuple[SketchGeometryLock, CompiledSchematic]:
    """Synthesize, compile, label, and render a deterministic 10*Z^2 schematic without LLM calls."""
    spec = build_auto_sketch_spec(module, use_cktir_semantics=use_cktir_semantics, max_routed_nets=max_routed_nets)
    lock, _ = compile_sketch(module, spec)
    folded = fold_module_arrays(module)
    pvals = {e.ref: v for e in lock.elements if (d := folded.devices.get(e.ref)) and (v := _passive_value_text(d))}
    lock = replace(lock, labels=solve_cohort_labels(lock, device_values=pvals, port_nets=frozenset(folded.ports)))
    return lock, render_sketch_svg(module, lock, dc_op=dc_op, show_values=show_values, theme=theme, instance_prefix=instance_prefix)
