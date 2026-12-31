"""Zero-heuristic constructive invariant guard and Union-Find SVS diff for SketchGeometryLock."""
from __future__ import annotations

from collections import defaultdict

from cktir.model import Module
from cktir.motifs import classify_rails
from cktir.schematic.api import classify_visual_nets

from ..layer_a.bus import fold_module_arrays
from .geom_table import _NON_DEV_KINDS as _NON_DEV_KINDS  # noqa: F401
from .geom_table import audit_dangling_wire_endpoints, audit_terminal_departures
from .types import GRID_STEP, BBox, GuardViolation, PlacedSketchElement, Point, Segment, SketchGeometryLock


def _on_ortho_seg(pt: Point, seg: Segment) -> bool:
    px, py = pt
    x1, y1, x2, y2 = seg
    if y1 == y2 == py:
        return min(x1, x2) <= px <= max(x1, x2)
    if x1 == x2 == px:
        return min(y1, y2) <= py <= max(y1, y2)
    return False


def _seg_crosses_box_interior(seg: Segment, box: BBox, allowed_pts: set[Point]) -> Point | None:
    x1, y1, x2, y2 = seg
    if any(box[0] < px < box[2] and box[1] < py < box[3] for px, py in ((x1, y1), (x2, y2)) if (px, py) in allowed_pts):
        return None
    lx, rx = min(x1, x2), max(x1, x2)
    ty, by = min(y1, y2), max(y1, y2)
    if lx == rx and box[0] < lx < box[2] and ty < box[3] and box[1] < by:
        return (lx, max(ty, box[1]))
    if ty == by and box[1] < ty < box[3] and lx < box[2] and box[0] < rx:
        return (max(lx, box[0]), ty)
    return None


def _colinear_overlap(s1: Segment, s2: Segment) -> Point | None:
    ax1, ay1, ax2, ay2 = min(s1[0], s1[2]), min(s1[1], s1[3]), max(s1[0], s1[2]), max(s1[1], s1[3])
    bx1, by1, bx2, by2 = min(s2[0], s2[2]), min(s2[1], s2[3]), max(s2[0], s2[2]), max(s2[1], s2[3])
    if ay1 == ay2 and by1 == by2 and ay1 == by1 and ax1 < bx2 and bx1 < ax2:
        return (max(ax1, bx1), ay1)
    if ax1 == ax2 and bx1 == bx2 and ax1 == bx1 and ay1 < by2 and by1 < ay2:
        return (ax1, max(ay1, by1))
    return None


def _touch_endpoint_on_seg(s1: Segment, s2: Segment) -> Point | None:
    for pt in ((s1[0], s1[1]), (s1[2], s1[3])):
        if _on_ortho_seg(pt, s2):
            return pt
    for pt in ((s2[0], s2[1]), (s2[2], s2[3])):
        if _on_ortho_seg(pt, s1):
            return pt
    return None


def _collect_pin_entries(module: Module, elems: tuple[PlacedSketchElement, ...]) -> tuple[list[tuple[str, str, str, Point]], dict[tuple[str, str], set[Point]]]:
    pin_entries: list[tuple[str, str, str, Point]] = []
    elem_net_pts: dict[tuple[str, str], set[Point]] = defaultdict(set)
    for e in elems:
        inst = module.instances.get(e.ref) if e.is_instance else None
        dev = module.devices.get(e.ref) if inst is None else None
        for pname, pt in e.pins:
            net = (
                inst.pin_bindings.get(pname, "") if inst is not None
                else (dev.pins.get(pname, "") if dev is not None else (e.ref if e.kind.lower() == "port" else ""))
            )
            if net:
                pin_entries.append((e.ref, pname, net, pt))
                elem_net_pts[(e.ref, net)].add(pt)
    return pin_entries, elem_net_pts


def find_tier1_signal_stub_abuse(module: Module, lock: SketchGeometryLock) -> tuple[GuardViolation, ...]:
    """Detect 2..4-pin Tier-1 signal nets split across >=2 disconnected real-conductor islands."""
    folded = fold_module_arrays(module)
    tier1 = classify_visual_nets(folded).tier1_signal_nets
    if not tier1:
        return ()
    nc_pts = {m.anchor for m in lock.markers if m.role == "no_connect"}
    pin_entries, _ = _collect_pin_entries(folded, lock.elements)
    by_net: dict[str, list[tuple[str, str, Point]]] = defaultdict(list)
    for ref, pname, net, pt in pin_entries:
        if net in tier1 and pt not in nc_pts:
            by_net[net].append((ref, pname, pt))

    real_segs: list[Segment] = [s for _, segs in lock.wires for s in segs]
    real_segs.extend((r.x_span[0], r.y, r.x_span[1], r.y) for r in lock.rails)
    elem_by_ref = {e.ref: e for e in lock.elements}
    for r in lock.rails:
        for tref, tpin in r.taps:
            if (el := elem_by_ref.get(tref)) is not None and (pt := dict(el.pins).get(tpin)) is not None and pt[1] != r.y:
                real_segs.append((pt[0], pt[1], pt[0], r.y))

    parent: dict[str, str] = {}

    def _find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def _union(a: str, b: str) -> None:
        ra, rb = _find(a), _find(b)
        if ra != rb:
            parent[rb] = ra

    snodes = [f"s:{i}" for i in range(len(real_segs))]
    for sn in snodes:
        _find(sn)
    sboxes = [(min(s[0], s[2]), min(s[1], s[3]), max(s[0], s[2]), max(s[1], s[3])) for s in real_segs]
    for i, (s1, (ax1, ay1, ax2, ay2)) in enumerate(zip(real_segs, sboxes, strict=False)):
        for j in range(i + 1, len(real_segs)):
            bx1, by1, bx2, by2 = sboxes[j]
            if ax1 <= bx2 and bx1 <= ax2 and ay1 <= by2 and by1 <= ay2 and _touch_endpoint_on_seg(s1, real_segs[j]) is not None:
                _union(snodes[i], snodes[j])
    for _, jpt in lock.junctions:
        hits = [snodes[i] for i, s in enumerate(real_segs) if _on_ortho_seg(jpt, s)]
        for h in hits[1:]:
            _union(hits[0], h)

    stub_nets = {snet for snet, _, _ in lock.stubs}
    out: list[GuardViolation] = []
    for net in sorted(by_net):
        pins = by_net[net]
        if net not in stub_nets or not (2 <= len(pins) <= 4):
            continue
        pnodes: list[str] = []
        pt_owner: dict[Point, str] = {}
        for idx, (_ref, _pname, pt) in enumerate(pins):
            pnode = f"p:{net}:{idx}"
            _find(pnode)
            if pt in pt_owner:
                _union(pnode, pt_owner[pt])
            else:
                pt_owner[pt] = pnode
            for i, s in enumerate(real_segs):
                if _on_ortho_seg(pt, s):
                    _union(pnode, snodes[i])
            pnodes.append(pnode)
        roots = {_find(pn) for pn in pnodes}
        if len(roots) >= 2:
            pin_refs = tuple(f"{r}.{p}" for r, p, _ in pins)
            taps_hint = [[r, p] for r, p, _ in pins]
            coords = (*pins[0][2], *pins[-1][2])
            out.append(GuardViolation(
                "TIER1_SIGNAL_STUB_ABUSE",
                f"Tier-1 signal net '{net}' ({len(pins)} pins) is split across {len(roots)} stub-only islands",
                refs=(net, *pin_refs),
                coords=coords,
                hint=f"Replace stubs on '{net}' with RouteSpec(net='{net}', kind='auto_net', taps={taps_hint})",
            ))
    return tuple(out)


_OVERSIZED_FLAT_SHEET_THRESHOLD = 40


def find_isolated_unwired_devices(lock: SketchGeometryLock) -> tuple[GuardViolation, ...]:
    """Flag devices with zero incident routed wires on multi-device sheets."""
    devs = [e for e in lock.elements if e.kind.lower() not in _NON_DEV_KINDS]
    if len(devs) < 2:
        return ()
    wire_segs: list[Segment] = [s for _, segs in lock.wires for s in segs]
    out: list[GuardViolation] = []
    for e in devs:
        if not any(_on_ortho_seg(pt, s) for _, pt in e.pins for s in wire_segs):
            out.append(GuardViolation(
                "ISOLATED_UNWIRED_DEVICE",
                f"Device '{e.ref}' has 0 incident routed wires on a {len(devs)}-device sheet",
                refs=(e.ref,),
                coords=(e.x, e.y),
                hint=f"Route at least one net connecting '{e.ref}' to a peer device via RouteSpec(..., kind='auto_net')",
            ))
    return tuple(out)


def find_oversized_flat_sheet(
    lock: SketchGeometryLock,
    *,
    max_devices: int = _OVERSIZED_FLAT_SHEET_THRESHOLD,
) -> tuple[GuardViolation, ...]:
    """Emit a non-fatal advisory when a flat sheet exceeds max_devices."""
    devs = [e for e in lock.elements if e.kind.lower() not in _NON_DEV_KINDS]
    if len(devs) <= max_devices:
        return ()
    return (GuardViolation(
        "OVERSIZED_FLAT_SHEET",
        f"Flat sheet '{lock.module_name}' has {len(devs)} devices (> {max_devices})",
        refs=(lock.module_name,),
        hint="Run `cktir refactor-hierarchy` to partition this flat sheet into subcircuits",
    ),)


def audit_sketch_lock(
    module: Module,
    lock: SketchGeometryLock,
    *,
    check_port_terminals: bool = False,
    check_signal_continuity: bool = False,
    check_isolated_devices: bool = False,
) -> tuple[GuardViolation, ...]:
    """Audit ``lock`` strictly read-only against lattice, keepout, crossing, short, departure, and SVS invariants."""
    module = fold_module_arrays(module)
    violations: list[GuardViolation] = []

    # 1. OFF_LATTICE_COORD
    for e in lock.elements:
        for pname, (px, py) in e.pins:
            if px % GRID_STEP != 0 or py % GRID_STEP != 0:
                violations.append(GuardViolation("OFF_LATTICE_COORD", f"Pin {e.ref}.{pname} at {(px, py)} off {GRID_STEP}*Z^2", refs=(e.ref,), coords=(px, py), hint="Snap element origin to 10*Z^2"))
    for net, segs in lock.wires:
        for s in segs:
            if any(c % GRID_STEP != 0 for c in s):
                violations.append(GuardViolation("OFF_LATTICE_COORD", f"Wire segment on '{net}' {s} off {GRID_STEP}*Z^2", refs=(net,), coords=s, hint="Snap wire vertices to multiples of 10"))
    for net, a, b in lock.stubs:
        if any(c % GRID_STEP != 0 for c in (*a, *b)):
            violations.append(GuardViolation("OFF_LATTICE_COORD", f"Stub on '{net}' {(a, b)} off {GRID_STEP}*Z^2", refs=(net,), coords=(*a, *b), hint="Snap stub endpoints to multiples of 10"))
    for m in lock.markers:
        if any(c % GRID_STEP != 0 for c in (*m.anchor, *m.tip)):
            violations.append(GuardViolation("OFF_LATTICE_COORD", f"Marker on '{m.net}' {(m.anchor, m.tip)} off {GRID_STEP}*Z^2", refs=(m.net,), coords=(*m.anchor, *m.tip), hint="Snap marker endpoints to multiples of 10"))
    for net, pt in lock.junctions:
        if pt[0] % GRID_STEP != 0 or pt[1] % GRID_STEP != 0:
            violations.append(GuardViolation("OFF_LATTICE_COORD", f"Junction on '{net}' at {pt} off {GRID_STEP}*Z^2", refs=(net,), coords=pt, hint="Snap junction to multiples of 10"))

    # 2. KEEP_OUT_COLLISION
    elems = lock.elements
    for i in range(len(elems)):
        a = elems[i]
        for j in range(i + 1, len(elems)):
            b = elems[j]
            ox1, oy1 = max(a.keepout[0], b.keepout[0]), max(a.keepout[1], b.keepout[1])
            ox2, oy2 = min(a.keepout[2], b.keepout[2]), min(a.keepout[3], b.keepout[3])
            if ox1 < ox2 and oy1 < oy2:
                violations.append(GuardViolation(
                    "KEEP_OUT_COLLISION",
                    f"Keepout overlap between {a.ref} and {b.ref} over {(ox1, oy1, ox2, oy2)}",
                    refs=(a.ref, b.ref), coords=(ox1, oy1, ox2, oy2),
                    hint=f"Separate {a.ref} and {b.ref} by at least {ox2 - ox1 + GRID_STEP}x or {oy2 - oy1 + GRID_STEP}y",
                ))

    for e in elems:
        if e.kind.lower() in _NON_DEV_KINDS:
            continue
        if e.is_instance:
            inst = module.instances.get(e.ref)
            if inst is None:
                violations.append(GuardViolation("SVS_NET_DIFF", f"Element '{e.ref}' is marked as subckt instance in lockfile but absent from module.instances", refs=(e.ref,), hint="Re-export lockfile from current module IR"))
            elif e.module_name and inst.module_name != e.module_name:
                violations.append(GuardViolation("SVS_NET_DIFF", f"Subckt instance '{e.ref}' lockfile module '{e.module_name}' mismatches IR module '{inst.module_name}'", refs=(e.ref,), hint="Re-export lockfile so subckt module_name matches IR"))
        elif e.ref in module.instances and e.ref not in module.devices:
            ir_inst = module.instances[e.ref]
            ir_mod = ir_inst.module_name
            kl, ml = e.kind.lower(), ir_mod.lower()
            is_mos_wrapper = len(ir_inst.pin_bindings) == 4 and (
                (kl in {"nmos", "nfet", "nmos4"} and ("nfet" in ml or "nmos" in ml))
                or (kl in {"pmos", "pfet", "pmos4"} and ("pfet" in ml or "pmos" in ml))
            )
            if not is_mos_wrapper:
                violations.append(GuardViolation("SVS_NET_DIFF", f"Element '{e.ref}' is primitive '{e.kind}' in lockfile but subckt instance '{ir_mod}' in IR", refs=(e.ref,), hint="Re-export lockfile with is_instance=True and matching subckt pins"))

    pin_entries, elem_net_pts = _collect_pin_entries(module, elems)
    nc_pts = {m.anchor for m in lock.markers if m.role == "no_connect"}

    # 3. FOREIGN_BODY_OR_PIN_CROSSING (uniformly across wires, stubs, and non-no_connect marker leads)
    wire_net_segs: list[tuple[str, Segment]] = [(n, s) for n, segs in lock.wires for s in segs]
    all_net_segs: list[tuple[str, Segment]] = [
        *wire_net_segs,
        *((n, (a[0], a[1], b[0], b[1])) for n, a, b in lock.stubs),
        *((m.net, (m.anchor[0], m.anchor[1], m.tip[0], m.tip[1])) for m in lock.markers if m.role != "no_connect"),
    ]
    pins_by_x: dict[int, list[tuple[str, str, str, Point]]] = defaultdict(list)
    pins_by_y: dict[int, list[tuple[str, str, str, Point]]] = defaultdict(list)
    for pe in pin_entries:
        pins_by_x[pe[3][0]].append(pe)
        pins_by_y[pe[3][1]].append(pe)
    all_seg_boxes = [(min(s[0], s[2]), min(s[1], s[3]), max(s[0], s[2]), max(s[1], s[3])) for _, s in all_net_segs]
    for (net, seg), (sx1, sy1, sx2, sy2) in zip(all_net_segs, all_seg_boxes, strict=False):
        for e in elems:
            kb = e.keepout
            if sx1 >= kb[2] or sx2 <= kb[0] or sy1 >= kb[3] or sy2 <= kb[1]:
                continue
            hit = _seg_crosses_box_interior(seg, kb, elem_net_pts.get((e.ref, net), set()))
            if hit is not None:
                safe_y = ((kb[1] - GRID_STEP) // GRID_STEP) * GRID_STEP
                violations.append(GuardViolation(
                    "FOREIGN_BODY_OR_PIN_CROSSING",
                    f"Conductor '{net}' crosses {e.ref} body at {hit}",
                    refs=(net, e.ref), coords=hit,
                    hint=f"Reroute '{net}' around {e.ref} via corridor or y={safe_y}",
                ))
        cand_pins = pins_by_y.get(sy1, ()) if sy1 == sy2 else (pins_by_x.get(sx1, ()) if sx1 == sx2 else pin_entries)
        for ref, pname, pnet, pt in cand_pins:
            if pnet != net and sx1 <= pt[0] <= sx2 and sy1 <= pt[1] <= sy2 and _on_ortho_seg(pt, seg):
                violations.append(GuardViolation(
                    "FOREIGN_BODY_OR_PIN_CROSSING",
                    f"Conductor '{net}' hits foreign pin {ref}.{pname} ({pnet}) at {pt}",
                    refs=(net, f"{ref}.{pname}"), coords=pt,
                    hint=f"Offset conductor '{net}' by +/-{GRID_STEP} away from {pt}",
                ))

    # 4. UNDECLARED_WIRE_SHORT_OR_TAP
    for i, ((n1, s1), (ax1, ay1, ax2, ay2)) in enumerate(zip(all_net_segs, all_seg_boxes, strict=False)):
        for j in range(i + 1, len(all_net_segs)):
            n2, s2 = all_net_segs[j]
            if n1 == n2:
                continue
            bx1, by1, bx2, by2 = all_seg_boxes[j]
            if ax1 > bx2 or bx1 > ax2 or ay1 > by2 or by1 > ay2:
                continue
            ov = _colinear_overlap(s1, s2) or _touch_endpoint_on_seg(s1, s2)
            if ov is not None:
                violations.append(GuardViolation(
                    "UNDECLARED_WIRE_SHORT_OR_TAP",
                    f"Conductors '{n1}' and '{n2}' short/overlap at {ov}",
                    refs=(n1, n2), coords=ov,
                    hint=f"Separate '{n1}' and '{n2}' onto distinct {GRID_STEP}-grid tracks",
                ))

    # 4b. TERMINAL_DEPARTURE_VIOLATION (includes rail bars for pass-through context)
    dep_segs = [*all_net_segs, *((r.net, (r.x_span[0], r.y, r.x_span[1], r.y)) for r in lock.rails)]
    violations.extend(audit_terminal_departures(lock, dep_segs))
    violations.extend(audit_dangling_wire_endpoints(lock, pin_entries))

    # 5. SVS_NET_DIFF (Union-Find over segments, stubs, rails, markers, junctions, implicit ties, and pins)
    parent: dict[str, str] = {}

    def _find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def _union(a: str, b: str) -> None:
        ra, rb = _find(a), _find(b)
        if ra != rb:
            parent[rb] = ra

    geom_segs: list[Segment] = [s for _, s in wire_net_segs]
    for r in lock.rails:
        geom_segs.append((r.x_span[0], r.y, r.x_span[1], r.y))
    stub_seg_nodes: list[tuple[int, str]] = []
    for snet, a, b in lock.stubs:
        stub_seg_nodes.append((len(geom_segs), f"stub:{snet}"))
        geom_segs.append((a[0], a[1], b[0], b[1]))

    snodes = [f"seg:{i}" for i in range(len(geom_segs))]
    for sn in snodes:
        _find(sn)
    gboxes = [(min(s[0], s[2]), min(s[1], s[3]), max(s[0], s[2]), max(s[1], s[3])) for s in geom_segs]
    for i, (s1, (ax1, ay1, ax2, ay2)) in enumerate(zip(geom_segs, gboxes, strict=False)):
        for j in range(i + 1, len(geom_segs)):
            bx1, by1, bx2, by2 = gboxes[j]
            if ax1 <= bx2 and bx1 <= ax2 and ay1 <= by2 and by1 <= ay2 and _touch_endpoint_on_seg(s1, geom_segs[j]) is not None:
                _union(snodes[i], snodes[j])
    for idx, snode in stub_seg_nodes:
        _union(snode, snodes[idx])
    for _, jpt in lock.junctions:
        hits = [snodes[i] for i, s in enumerate(geom_segs) if _on_ortho_seg(jpt, s)]
        for h in hits[1:]:
            _union(hits[0], h)
    for r in lock.rails:
        rnode = f"rail:{r.net}"
        for i, s in enumerate(geom_segs):
            if _on_ortho_seg((r.marker_x, r.y), s):
                _union(rnode, snodes[i])
    for m in lock.markers:
        if m.role == "no_connect":
            continue
        rnode = f"rail:{m.net}"
        _find(rnode)
        for i, s in enumerate(geom_segs):
            if _on_ortho_seg(m.anchor, s):
                _union(rnode, snodes[i])

    net_to_pins: dict[str, list[str]] = defaultdict(list)
    for ref, pname, net, pt in pin_entries:
        if pt in nc_pts:
            continue
        pnode = f"pin:{ref}.{pname}"
        _find(pnode)
        for i, s in enumerate(geom_segs):
            if _on_ortho_seg(pt, s):
                _union(pnode, snodes[i])
        for m in lock.markers:
            if m.role != "no_connect" and pt == m.anchor:
                _union(pnode, f"rail:{m.net}")
        net_to_pins[net].append(pnode)
    for ref, pname, net in lock.implicit_ties:
        pnode = f"pin:{ref}.{pname}"
        _union(pnode, f"rail:{net}")
        net_to_pins[net].append(pnode)

    comp_nets: dict[str, set[str]] = defaultdict(set)
    for net, pnodes in sorted(net_to_pins.items()):
        roots = {_find(pn) for pn in pnodes}
        if len(pnodes) >= 2 and len(roots) > 1:
            eps = tuple(pn.removeprefix("pin:") for pn in pnodes)
            violations.append(GuardViolation("SVS_NET_DIFF", f"Open net '{net}' across {eps}", refs=eps, hint=f"Connect all pins of '{net}' via route/rail/stub/marker"))
        for r_root in roots:
            comp_nets[r_root].add(net)
    for nets in comp_nets.values():
        if len(nets) >= 2:
            snets = tuple(sorted(nets))
            violations.append(GuardViolation("SVS_NET_DIFF", f"Shorted nets {snets}", refs=snets, hint="Remove unintended wire overlap or shared junction"))

    if check_port_terminals:
        power_rails, ground_rails = classify_rails(module)
        rail_nets = power_rails | ground_rails
        visible_ports = {e.ref for e in elems if e.kind.lower() == "port"} | {snet for snet, _, _ in lock.stubs}
        for pname in sorted(module.ports):
            if pname in rail_nets or pname not in net_to_pins or pname in visible_ports:
                continue
            sample_pin = net_to_pins[pname][0].removeprefix("pin:")
            ref_hint, _, pin_hint = sample_pin.partition(".")
            violations.append(GuardViolation(
                "MISSING_PORT_TERMINAL",
                f"Connected signal port '{pname}' has no visible port terminal or stub",
                refs=(pname,),
                hint=f"Add StubSpec('{ref_hint}', '{pin_hint}', '{pname}', direction='right') or PlaceSpec('{pname}', ...)",
            ))

    if check_signal_continuity:
        violations.extend(find_tier1_signal_stub_abuse(module, lock))
    if check_isolated_devices:
        violations.extend(find_isolated_unwired_devices(lock))

    return tuple(violations)


def compute_sketch_area_utilization(lock: SketchGeometryLock) -> float:
    """Canonical keepout-to-viewbox area utilization ratio in [0.0, 1.0]."""
    if not lock.elements:
        return 0.0
    dev_area = sum(max(0, e.keepout[2] - e.keepout[0]) * max(0, e.keepout[3] - e.keepout[1]) for e in lock.elements)
    vx1, vy1, vx2, vy2 = lock.viewbox
    if vx2 > vx1 and vy2 > vy1:
        vb_area = (vx2 - vx1) * (vy2 - vy1)
    else:
        min_x, min_y = min(e.keepout[0] for e in lock.elements), min(e.keepout[1] for e in lock.elements)
        max_x, max_y = max(e.keepout[2] for e in lock.elements), max(e.keepout[3] for e in lock.elements)
        vb_area = (max_x - min_x + 48) * (max_y - min_y + 48)
    return round(min(1.0, dev_area / max(1.0, float(vb_area))), 4)


def audit_sketch_aesthetics(module: Module, lock: SketchGeometryLock) -> tuple[GuardViolation, ...]:
    """Read-only, non-blocking aesthetic diagnostics (crowding, dangling ticks, dup ports, ragged GND, stub abuse)."""
    from .labels import count_label_collisions, solve_cohort_labels

    warns: list[GuardViolation] = []
    pnets = frozenset(p for p, pd in module.ports.items() if str(getattr(pd, "category", "signal")) != "power")
    labels = lock.labels or solve_cohort_labels(lock, port_nets=pnets)
    ll, _ = count_label_collisions(lock, labels, port_nets=pnets, min_gap=3)
    if ll > 0:
        warns.append(GuardViolation("CROWDED_LABELS", f"{ll} adjacent label pair(s) closer than 3px", hint="Increase spacing or adjust label_overrides"))
    wire_by_net: dict[str, tuple[Segment, ...]] = dict(lock.wires)
    port_counts: dict[str, int] = defaultdict(int)
    for e in lock.elements:
        if e.kind.lower() == "port" and e.ref in pnets:
            port_counts[e.ref] += 1
    for idx, (snet, a, b) in enumerate(lock.stubs):
        flag = lock.stub_port_circles[idx] if idx < len(lock.stub_port_circles) else None
        if snet in pnets and flag is not False:
            port_counts[snet] += 1
        elif snet not in pnets and (abs(b[0] - a[0]) + abs(b[1] - a[1])) <= 10 and any(_on_ortho_seg(a, s) for s in wire_by_net.get(snet, ())):
            warns.append(GuardViolation("DANGLING_LABEL_TICK", f"Short label-only stub tick on '{snet}' at {a}", refs=(snet,), coords=a, hint=f"Use RouteSpec('{snet}', ..., label=True)"))
    for pnet, cnt in sorted(port_counts.items()):
        if cnt > 1:
            warns.append(GuardViolation("DUPLICATE_PORT_STUB", f"External port '{pnet}' has {cnt} port elements/stubs", refs=(pnet,), hint=f"Set show_port_circle=False on internal '{pnet}' taps"))
    gnd_m = [m for m in lock.markers if m.role == "ground"]
    if len({m.anchor[0] for m in gnd_m}) >= 3 and len({m.anchor[1] for m in gnd_m}) >= 2:
        warns.append(GuardViolation("RAGGED_GROUND_FLOOR", f"{len(gnd_m)} local ground markers span multiple y-levels", refs=tuple(sorted({m.net for m in gnd_m})), hint="Use an aligned bottom VSS RailSpec"))
    warns.extend(find_tier1_signal_stub_abuse(module, lock))
    warns.extend(find_isolated_unwired_devices(lock))
    warns.extend(find_oversized_flat_sheet(lock))
    return tuple(warns)


from .metrics import SKETCH_AUDITED_METRICS, compute_sketch_layout_metrics  # noqa: E402, F401
