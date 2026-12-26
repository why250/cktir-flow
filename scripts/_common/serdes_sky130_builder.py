"""Deterministic dual-rail orthogonal channel synthesizer for the 12 SKY130 SerDes 5G modules.

Uses M15+M16 sketch primitives (``fold_virtual_cells`` + ``verify_virtual_fold_svs``,
dual-rail ``RailSpec`` buses, explicit border ``port`` terminals, and collision-free
orthogonal channel routing on the 10*Z^2 lattice) without vendoring any external SPICE.
"""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

from cktir import Module

from cktir_flow.layer_a.bus import fold_module_arrays
from cktir_flow.layer_a.subckt_symbol import classify_subckt_pins
from cktir_flow.sketch import (
    MarkerSpec,
    PlaceSpec,
    RailSpec,
    RouteSpec,
    SketchSpec,
    StubSpec,
    build_auto_sketch_spec,
    fold_virtual_cells,
    verify_virtual_fold_svs,
)
from cktir_flow.sketch.geom_table import (
    pin_outward_normal,
    resolve_subckt_geometry,
    resolve_symbol_geometry,
)
from cktir_flow.sketch.types import PlacedSketchElement
from cktir_flow.sketch.virtual_fold import classify_rails

VIRTUAL_FOLD_MODULES: frozenset[str] = frozenset(
    {
        "pfd_5g_prog_pdk",
        "cp_5g_prog_pdk",
        "lf_5g_prog_pdk",
    }
)

_DIR_MAP: dict[tuple[int, int], str] = {
    (-1, 0): "left",
    (1, 0): "right",
    (0, -1): "up",
    (0, 1): "down",
}


def _snap10(v: int) -> int:
    return ((v + 9) // 10) * 10


def _element_local_geom(
    mod: Module,
    ref: str,
    pwr_nets: frozenset[str],
    gnd_nets: frozenset[str],
) -> tuple[str, tuple[tuple[str, tuple[int, int]], ...], tuple[int, int, int, int], tuple[tuple[str, str], ...], dict[str, str]]:
    """Return (kind, local_pins, local_keepout, pin_sides, pin_to_net) for a device or instance."""
    if ref in mod.instances:
        inst = mod.instances[ref]
        layout = classify_subckt_pins(
            inst.pin_bindings,
            module_name=inst.module_name,
            power_rails=pwr_nets,
            ground_rails=gnd_nets,
            module_ports=mod.ports,
        )
        g = resolve_subckt_geometry(layout, "R0")
        pin_sides: list[tuple[str, str]] = []
        for attr, side in (
            ("left_inputs", "left"),
            ("left_controls", "left"),
            ("right_outputs", "right"),
            ("top_power", "top"),
            ("bottom_ground_neg", "bottom"),
        ):
            for pn in getattr(layout, attr, ()):
                pin_sides.append((pn, side))
        return ("subckt", g.pins, g.keepout, tuple(pin_sides), dict(inst.pin_bindings), False)
    dev = mod.devices[ref]
    kind = str(dev.kind).lower()
    bnet = dev.pins.get("B")
    explicit_bulk = bool(bnet is not None and bnet not in (pwr_nets | gnd_nets))
    g = resolve_symbol_geometry(kind, "R0", explicit_bulk=explicit_bulk, extra_pins=dev.pins.keys())
    pin_map = {k: v for k, v in dev.pins.items()}
    return (kind, g.pins, g.keepout, (), pin_map, explicit_bulk)


def _topological_ref_order(mod: Module, refs: list[str], rail_nets: frozenset[str]) -> list[str]:
    """Order refs left-to-right from input ports toward output ports via BFS."""
    net_to_refs: dict[str, list[str]] = defaultdict(list)
    ref_nets: dict[str, set[str]] = {}
    for ref in refs:
        nets: set[str] = set()
        if ref in mod.instances:
            nets.update(mod.instances[ref].pin_bindings.values())
        else:
            nets.update(mod.devices[ref].pins.values())
        nets -= rail_nets
        ref_nets[ref] = nets
        for n in nets:
            net_to_refs[n].append(ref)

    out_ports = {
        p for p in mod.ports
        if p not in rail_nets and any(k in p.lower() for k in ("out", "up", "dn", "vctrl", "vo", "q", "clk_out"))
    }
    in_ports = {p for p in mod.ports if p not in rail_nets and p not in out_ports}

    dist: dict[str, int] = {}
    frontier = sorted({r for p in in_ports for r in net_to_refs.get(p, ())})
    for r in frontier:
        dist[r] = 0
    step = 0
    while frontier:
        nxt: list[str] = []
        step += 1
        for r in frontier:
            for n in ref_nets[r]:
                for nb in net_to_refs[n]:
                    if nb not in dist:
                        dist[nb] = step
                        nxt.append(nb)
        frontier = sorted(set(nxt))
    return sorted(refs, key=lambda r: (dist.get(r, 9999), r))


def prepare_serdes_module(mod: Module) -> tuple[Module, Any | None]:
    """Optionally apply verified virtual cell folding for flat pure-CMOS SerDes modules."""
    if mod.name in VIRTUAL_FOLD_MODULES:
        res = fold_virtual_cells(mod)
        if not verify_virtual_fold_svs(mod, res):
            raise RuntimeError(f"Virtual fold SVS failed for {mod.name}")
        return res.top_module, res
    return mod, None


def build_serdes_sketch_spec(mod: Module) -> SketchSpec:
    """Build a collision-free, dual-rail, continuously routed SketchSpec for a SKY130 SerDes module."""
    folded = fold_module_arrays(mod)
    refs = list(folded.devices.keys()) + list(folded.instances.keys())
    if len(refs) <= 2:
        return build_auto_sketch_spec(mod)

    pwr_nets, gnd_nets = classify_rails(folded)
    rail_nets = pwr_nets | gnd_nets
    ordered_refs = _topological_ref_order(folded, refs, rail_nets)
    n_elems = len(ordered_refs)

    # Choose balanced 2D grid dimensions
    n_cols = max(3, min(10, int(math.ceil(math.sqrt(n_elems * 1.4)))))
    n_rows = int(math.ceil(n_elems / n_cols))

    grid_pos: dict[str, tuple[int, int]] = {}
    for idx, ref in enumerate(ordered_refs):
        grid_pos[ref] = (idx // n_cols, idx % n_cols)

    # Collect local geometry & pin outward normals for every element
    elem_info: dict[str, dict[str, Any]] = {}
    net_pins: dict[str, list[tuple[str, str, str]]] = defaultdict(list)  # net -> [(ref, pname, dir_name)]

    for ref in ordered_refs:
        kind, pins, keepout, pin_sides, pin_map, explicit_bulk = _element_local_geom(folded, ref, pwr_nets, gnd_nets)
        tmp_el = PlacedSketchElement(ref, kind, 0, 0, "R0", pins, keepout, "", explicit_bulk, ref in folded.instances, folded.instances[ref].module_name if ref in folded.instances else "", pin_sides)
        pin_dirs: dict[str, str] = {}
        pin_offsets: dict[str, tuple[int, int]] = {}
        for pname, pt in pins:
            net = pin_map.get(pname)
            if net is None:
                continue
            nx, ny = pin_outward_normal(tmp_el, pname)
            dname = _DIR_MAP[(nx, ny)]
            pin_dirs[pname] = dname
            pin_offsets[pname] = pt
            net_pins[net].append((ref, pname, dname))
        elem_info[ref] = {
            "kind": kind,
            "keepout": keepout,
            "pin_dirs": pin_dirs,
            "pin_offsets": pin_offsets,
            "explicit_bulk": explicit_bulk,
        }

    # Partition non-rail nets into routed signal nets vs Tier-2 stubs vs 1-pin ports/NC
    # Route all signal nets with 2..6 pins (strict superset of all Tier-1 2..4 pin nets)
    # plus all ground rail nets (routed via per-row ground trunk to bottom RailSpec so 0 RAGGED_GROUND_FLOOR).
    routed_signal_nets: list[str] = []
    tier2_stub_nets: list[str] = []
    single_port_nets: list[str] = []
    floating_nets: list[str] = []

    for net, plist in sorted(net_pins.items()):
        if net in rail_nets:
            continue
        if 2 <= len(plist) <= 6:
            routed_signal_nets.append(net)
        elif len(plist) > 6:
            tier2_stub_nets.append(net)
        elif net in folded.ports:
            single_port_nets.append(net)
        else:
            floating_nets.append(net)

    routed_gnd_nets = sorted(n for n in gnd_nets if n in net_pins)

    # Assign each routed signal net to a horizontal channel H_chan[r] (below row r, r in 0..n_rows-1)
    net_to_hchan: dict[str, int] = {}
    hchan_trunks: dict[int, list[str]] = defaultdict(list)
    for net in routed_signal_nets:
        rows = sorted(grid_pos[ref][0] for ref, _, _ in net_pins[net])
        med_row = rows[len(rows) // 2]
        net_to_hchan[net] = med_row
        hchan_trunks[med_row].append(net)

    # For each routed ground net, assign one horizontal sub-trunk per row that has pins on it
    gnd_row_pins: dict[tuple[str, int], list[tuple[str, str, str]]] = defaultdict(list)
    for gnet in routed_gnd_nets:
        for ref, pname, dname in net_pins[gnet]:
            r, _ = grid_pos[ref]
            gnd_row_pins[(gnet, r)].append((ref, pname, dname))

    # Count tracks needed in every vertical and horizontal channel
    # Vertical channel c lies between col c and col c+1 (c = -1 is left margin, c = n_cols-1 is right margin)
    right_v_pins: dict[int, list[tuple[str, str, str]]] = defaultdict(list)  # col c -> pins exiting into left half of V_chan[c]
    left_v_pins: dict[int, list[tuple[str, str, str]]] = defaultdict(list)   # col c -> pins exiting into right half of V_chan[c-1]
    up_h_pins: dict[int, list[tuple[str, str, str]]] = defaultdict(list)     # row r -> UP pins needing hy_local in H_chan[r-1]
    down_h_pins: dict[int, list[tuple[str, str, str]]] = defaultdict(list)   # row r -> DOWN pins needing hy_local in H_chan[r]

    all_routed_nets = routed_signal_nets + routed_gnd_nets
    for net in all_routed_nets:
        for ref, pname, dname in net_pins[net]:
            r, c = grid_pos[ref]
            if dname == "left":
                left_v_pins[c].append((net, ref, pname))
            elif dname == "right":
                right_v_pins[c].append((net, ref, pname))
            elif dname == "up":
                up_h_pins[r].append((net, ref, pname))
                right_v_pins[c].append((net, ref, pname))
            else:  # down
                down_h_pins[r].append((net, ref, pname))
                right_v_pins[c].append((net, ref, pname))

    # Compute column x-extents and row y-extents (relative to anchor 0,0)
    col_min_kx = [0] * n_cols
    col_max_kx = [0] * n_cols
    row_min_ky = [0] * n_rows
    row_max_ky = [0] * n_rows
    for ref in ordered_refs:
        r, c = grid_pos[ref]
        kx1, ky1, kx2, ky2 = elem_info[ref]["keepout"]
        col_min_kx[c] = min(col_min_kx[c], kx1)
        col_max_kx[c] = max(col_max_kx[c], kx2)
        row_min_ky[r] = min(row_min_ky[r], ky1)
        row_max_ky[r] = max(row_max_ky[r], ky2)

    TRACK_STEP = 20
    STUB_CLEAR = 60
    BAND_GAP = 30

    # Allocate column anchor X positions
    # Left border for input ports + left margin channel V_chan[-1]
    left_margin_tracks = len(left_v_pins[0])
    left_port_x = 100
    cur_x = left_port_x + 80 + left_margin_tracks * TRACK_STEP + STUB_CLEAR
    col_anchor_x: list[int] = []
    for c in range(n_cols):
        ax = _snap10(cur_x - col_min_kx[c])
        col_anchor_x.append(ax)
        col_right = ax + col_max_kx[c]
        r_tracks = len(right_v_pins[c])
        l_next_tracks = len(left_v_pins[c + 1]) if c + 1 < n_cols else 0
        cur_x = col_right + STUB_CLEAR + r_tracks * TRACK_STEP + BAND_GAP + l_next_tracks * TRACK_STEP + STUB_CLEAR

    # Right side: ground risers + right border output ports
    gnd_riser_base_x = _snap10(cur_x + 20)
    right_port_x = _snap10(gnd_riser_base_x + max(1, len(routed_gnd_nets)) * TRACK_STEP + 60)

    # Allocate row anchor Y positions
    # Top rail + top channel H_chan[-1] (for row 0 UP pins)
    top_rail_y = 100
    top_up_tracks = len(up_h_pins[0])
    cur_y = top_rail_y + 80 + top_up_tracks * TRACK_STEP + STUB_CLEAR
    row_anchor_y: list[int] = []
    hchan_trunk_start_y: dict[int, int] = {}
    hchan_gnd_start_y: dict[int, int] = {}
    for r in range(n_rows):
        ay = _snap10(cur_y - row_min_ky[r])
        row_anchor_y.append(ay)
        row_bot = ay + row_max_ky[r]
        d_tracks = len(down_h_pins[r])
        sig_tracks = len(hchan_trunks[r])
        gnd_tracks = sum(1 for gnet in routed_gnd_nets if (gnet, r) in gnd_row_pins)
        u_next_tracks = len(up_h_pins[r + 1]) if r + 1 < n_rows else 0

        trunk_y0 = _snap10(row_bot + STUB_CLEAR + d_tracks * TRACK_STEP + BAND_GAP)
        hchan_trunk_start_y[r] = trunk_y0
        gnd_y0 = trunk_y0 + sig_tracks * TRACK_STEP
        hchan_gnd_start_y[r] = gnd_y0
        cur_y = gnd_y0 + gnd_tracks * TRACK_STEP + BAND_GAP + u_next_tracks * TRACK_STEP + STUB_CLEAR

    bottom_rail_y = _snap10(cur_y + 40)

    # Assign unique vx track to every routed pin
    pin_vx: dict[tuple[str, str], int] = {}
    for c in range(n_cols):
        # Right-exiting pins (including UP/DOWN pins of col c) go into left half of V_chan[c]
        col_right = col_anchor_x[c] + col_max_kx[c]
        vx0 = _snap10(col_right + STUB_CLEAR)
        # Sort stably by row, ref, pin
        r_list = sorted(right_v_pins[c], key=lambda t: (grid_pos[t[1]][0], t[1], t[2]))
        for idx, (_, ref, pname) in enumerate(r_list):
            pin_vx[(ref, pname)] = vx0 + idx * TRACK_STEP

        # Left-exiting pins of col c go into right half of V_chan[c-1]
        col_left = col_anchor_x[c] + col_min_kx[c]
        vx_l0 = _snap10(col_left - STUB_CLEAR)
        l_list = sorted(left_v_pins[c], key=lambda t: (grid_pos[t[1]][0], t[1], t[2]))
        for idx, (_, ref, pname) in enumerate(l_list):
            pin_vx[(ref, pname)] = vx_l0 - idx * TRACK_STEP

    # Assign unique hy_local to every UP and DOWN routed pin
    # Sort by absolute pin x DESCENDING so rightmost pin turns right closest to the row,
    # and leftmost pin passes cleanly outside it without crossing its vertical escape!
    pin_hy_local: dict[tuple[str, str], int] = {}
    for r in range(n_rows):
        row_top = row_anchor_y[r] + row_min_ky[r]
        hy_u0 = _snap10(row_top - STUB_CLEAR)
        u_list = sorted(
            up_h_pins[r],
            key=lambda t: -(col_anchor_x[grid_pos[t[1]][1]] + elem_info[t[1]]["pin_offsets"][t[2]][0]),
        )
        for idx, (_, ref, pname) in enumerate(u_list):
            pin_hy_local[(ref, pname)] = hy_u0 - idx * TRACK_STEP

        row_bot = row_anchor_y[r] + row_max_ky[r]
        hy_d0 = _snap10(row_bot + STUB_CLEAR)
        d_list = sorted(
            down_h_pins[r],
            key=lambda t: -(col_anchor_x[grid_pos[t[1]][1]] + elem_info[t[1]]["pin_offsets"][t[2]][0]),
        )
        for idx, (_, ref, pname) in enumerate(d_list):
            pin_hy_local[(ref, pname)] = hy_d0 + idx * TRACK_STEP

    # Build Places (elements + border ports for routed external signal ports)
    places: list[PlaceSpec] = []
    for ref in ordered_refs:
        r, c = grid_pos[ref]
        places.append(PlaceSpec(ref, orient="R0", at=(col_anchor_x[c], row_anchor_y[r]), explicit_bulk=elem_info[ref]["explicit_bulk"]))

    # Assign unique hy_net to every routed signal net and emit routes (+ border Port if external)
    routes: list[RouteSpec] = []
    stubs: list[StubSpec] = []
    markers: list[MarkerSpec] = []
    rails: list[RailSpec] = []

    out_port_hints = ("out", "up", "dn", "vctrl", "vo", "q", "clk_out", "mon", "sense")
    net_hy: dict[str, int] = {}
    for r in range(n_rows):
        y0 = hchan_trunk_start_y[r]
        for idx, net in enumerate(hchan_trunks[r]):
            net_hy[net] = y0 + idx * TRACK_STEP

    for net in routed_signal_nets:
        hy = net_hy[net]
        xs: list[int] = []
        for ref, pname, dname in net_pins[net]:
            r, c = grid_pos[ref]
            ax, ay = col_anchor_x[c], row_anchor_y[r]
            ox, oy = elem_info[ref]["pin_offsets"][pname]
            px, py = ax + ox, ay + oy
            vx = pin_vx[(ref, pname)]
            xs.append(vx)
            if dname in ("left", "right"):
                routes.append(RouteSpec(net, "ortho", a=(ref, pname), b=(vx, hy), via=((vx, py),)))
            else:
                hy_loc = pin_hy_local[(ref, pname)]
                routes.append(RouteSpec(net, "ortho", a=(ref, pname), b=(vx, hy), via=((px, hy_loc), (vx, hy_loc))))

        # If this routed net is an external module port, attach a border port terminal at hy
        if net in folded.ports:
            is_out = any(k in net.lower() for k in out_port_hints)
            if is_out:
                places.append(PlaceSpec(net, orient="MY", at=(right_port_x, hy)))
                xs.append(right_port_x)
            else:
                places.append(PlaceSpec(net, orient="R0", at=(left_port_x, hy)))
                xs.append(left_port_x)

        min_x, max_x = min(xs), max(xs)
        if min_x < max_x:
            routes.append(RouteSpec(net, "direct", a=(min_x, hy), b=(max_x, hy), label=True))

    # Tier-2 high-fanout signal nets -> clean length=20 stubs (single port circle if external port)
    for net in tier2_stub_nets:
        is_port = net in folded.ports
        for idx, (ref, pname, dname) in enumerate(net_pins[net]):
            show_circle = bool(is_port and idx == 0)
            stubs.append(StubSpec(ref, pname, net, direction=dname, length=20, show_port_circle=show_circle))  # type: ignore[arg-type]

    # Single-pin external ports -> length=20 port stub
    for net in single_port_nets:
        ref, pname, dname = net_pins[net][0]
        stubs.append(StubSpec(ref, pname, net, direction=dname, length=20, show_port_circle=True))  # type: ignore[arg-type]

    # Floating 1-pin internal nets -> no_connect marker
    for net in floating_nets:
        ref, pname, dname = net_pins[net][0]
        markers.append(MarkerSpec(ref, pname, net, "no_connect", direction=dname, length=10))  # type: ignore[arg-type]

    # Power rails & local power markers (zero RAGGED_GROUND_FLOOR risk)
    rail_x1 = left_port_x + 40
    rail_x2 = right_port_x - 40
    for idx, pnet in enumerate(sorted(n for n in pwr_nets if n in net_pins)):
        rails.append(RailSpec(pnet, "power", y=top_rail_y - idx * 40, x_span=(rail_x1, rail_x2), marker_x=rail_x1 + 40, taps=(("__bus__", "__bus__"),)))
        for ref, pname, dname in net_pins[pnet]:
            markers.append(MarkerSpec(ref, pname, pnet, "power", direction=dname, length=10))  # type: ignore[arg-type]

    # Ground rails & per-row ground trunks connected via right-margin riser to bottom RailSpec
    row_gnd_offset: dict[int, int] = defaultdict(int)
    for g_idx, gnet in enumerate(routed_gnd_nets):
        gy_rail = bottom_rail_y + g_idx * 40
        rx = gnd_riser_base_x + g_idx * TRACK_STEP
        rails.append(RailSpec(gnet, "ground", y=gy_rail, x_span=(rail_x1, max(rail_x2, rx + 40)), marker_x=rail_x1 + 40, taps=(("__riser__", "__riser__"),)))
        riser_ys: list[int] = [gy_rail]
        for r in range(n_rows):
            rpins = gnd_row_pins.get((gnet, r), [])
            if not rpins:
                continue
            hy = hchan_gnd_start_y[r] + row_gnd_offset[r] * TRACK_STEP
            row_gnd_offset[r] += 1
            riser_ys.append(hy)
            xs = [rx]
            for ref, pname, dname in rpins:
                _, c = grid_pos[ref]
                ax, ay = col_anchor_x[c], row_anchor_y[r]
                ox, oy = elem_info[ref]["pin_offsets"][pname]
                px, py = ax + ox, ay + oy
                vx = pin_vx[(ref, pname)]
                xs.append(vx)
                if dname in ("left", "right"):
                    routes.append(RouteSpec(gnet, "ortho", a=(ref, pname), b=(vx, hy), via=((vx, py),)))
                else:
                    hy_loc = pin_hy_local[(ref, pname)]
                    routes.append(RouteSpec(gnet, "ortho", a=(ref, pname), b=(vx, hy), via=((px, hy_loc), (vx, hy_loc))))
            routes.append(RouteSpec(gnet, "direct", a=(min(xs), hy), b=(max(xs), hy)))
        if len(riser_ys) >= 2:
            routes.append(RouteSpec(gnet, "direct", a=(rx, min(riser_ys)), b=(rx, max(riser_ys))))

    return SketchSpec(
        module_name=folded.name,
        places=tuple(places),
        rails=tuple(rails),
        routes=tuple(routes),
        stubs=tuple(stubs),
        markers=tuple(markers),
    )
