"""Layer B — P4 CMOS Combinational: Complementary PMOS-over-NMOS gate-column placer."""
from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from cktir.model import Module
from cktir.motifs import Motif

from ..config import FlowConfig
from ..layer_a import snap_to_grid
from ..layer_a.primitives import SymbolRender, render_device_symbol
from .snapshot import PassSnapshot


@dataclass(frozen=True)
class _GateCluster:
    """A complementary CMOS logic cluster aligned into vertical (PMOS, NMOS) columns."""

    pairs: tuple[tuple[str | None, str | None], ...]
    sig_nets: frozenset[str]
    canon_key: str


def is_pure_cmos_combinational(module: Module, motifs: Sequence[Motif]) -> bool:
    """Return True iff module is a pure combinational CMOS gate cell (>=12 MOS, no diff_pair, <2 latches)."""
    if module.instances or len(module.devices) < 12:
        return False
    if not all(d.kind.lower() in {"nmos", "pmos"} for d in module.devices.values()):
        return False
    cc_count = sum(1 for mt in motifs if mt.kind == "cross_coupled_pair")
    if cc_count >= 2:
        return False
    # Analog bias/mirror circuits have diode-connected MOSFETs (G == D); combinational CMOS gates do not
    if any(
        (g := d.pins.get("G", "")) and g == d.pins.get("D", "")
        for d in module.devices.values()
    ):
        return False

    pmos_devs = [d for d in module.devices.values() if d.kind.lower() == "pmos"]
    nmos_devs = [d for d in module.devices.values() if d.kind.lower() == "nmos"]
    if not pmos_devs or not nmos_devs:
        return False
    polarity_ratio = min(len(pmos_devs), len(nmos_devs)) / max(len(pmos_devs), len(nmos_devs))
    if polarity_ratio < 0.4:
        return False

    p_gates = {d.pins.get("G", "") for d in pmos_devs} - {""}
    n_gates = {d.pins.get("G", "") for d in nmos_devs} - {""}
    shared_gates = p_gates & n_gates
    paired_count = sum(1 for d in module.devices.values() if d.pins.get("G", "") in shared_gates)
    return (paired_count / len(module.devices)) >= 0.75


def _pair_pmos_nmos_columns(
    module: Module,
    p_refs: list[str],
    n_refs: list[str],
) -> list[tuple[str | None, str | None]]:
    """Pair PMOS and NMOS refs sharing the same gate net into aligned vertical columns."""
    rem_n = list(n_refs)
    pairs: list[tuple[str | None, str | None]] = []
    for pr in p_refs:
        pg = module.devices[pr].pins.get("G", "")
        pd = module.devices[pr].pins.get("D", "")
        match_idx = None
        for idx, nr in enumerate(rem_n):
            nd = module.devices[nr]
            if pg and nd.pins.get("G", "") == pg and nd.pins.get("D", "") == pd:
                match_idx = idx
                break
        if match_idx is None and pg:
            for idx, nr in enumerate(rem_n):
                if module.devices[nr].pins.get("G", "") == pg:
                    match_idx = idx
                    break
        if match_idx is not None:
            pairs.append((pr, rem_n.pop(match_idx)))
        else:
            pairs.append((pr, None))
    for nr in rem_n:
        pairs.append((None, nr))
    return pairs


def _build_gate_clusters(
    module: Module,
    snap: PassSnapshot,
    power_rails: set[str],
    ground_rails: set[str],
) -> list[_GateCluster]:
    all_rails = power_rails | ground_rails
    used: set[str] = set()
    clusters: list[_GateCluster] = []

    def _add_cluster(pairs: list[tuple[str | None, str | None]]) -> None:
        refs = [r for p, n in pairs for r in (p, n) if r is not None]
        if not refs:
            return
        used.update(refs)
        sig = frozenset(
            net for r in refs for net in module.devices[r].pins.values() if net and net not in all_rails
        )
        clusters.append(_GateCluster(pairs=tuple(pairs), sig_nets=sig, canon_key=min(refs)))

    # 1) Complementary CMOS inverters (shared G and D, rail-sourced)
    sorted_p = [r for r in sorted(module.devices) if module.devices[r].kind.lower() == "pmos"]
    sorted_n = [r for r in sorted(module.devices) if module.devices[r].kind.lower() == "nmos"]
    for pr in sorted_p:
        if pr in used:
            continue
        pd = module.devices[pr]
        if pd.pins.get("S", "") not in power_rails:
            continue
        pg, pdr = pd.pins.get("G", ""), pd.pins.get("D", "")
        if not pg or not pdr or pdr in all_rails:
            continue
        for nr in sorted_n:
            if nr in used:
                continue
            nd = module.devices[nr]
            if nd.pins.get("S", "") in ground_rails and nd.pins.get("G", "") == pg and nd.pins.get("D", "") == pdr:
                _add_cluster([(pr, nr)])
                break

    # 2) Transmission gates from motifs or complementary D/S sharing
    for mt in snap.motifs:
        if mt.kind == "transmission_gate":
            devs = [r for r in mt.devices if r not in used]
            if len(devs) == 2:
                ps = [r for r in devs if module.devices[r].kind.lower() == "pmos"]
                ns = [r for r in devs if module.devices[r].kind.lower() == "nmos"]
                if len(ps) == 1 and len(ns) == 1:
                    _add_cluster([(ps[0], ns[0])])

    # 3) Multi-transistor logic cones meeting at a shared PMOS/NMOS output node
    p_nodes: dict[str, list[str]] = defaultdict(list)
    n_nodes: dict[str, list[str]] = defaultdict(list)
    for r in sorted(module.devices):
        if r in used:
            continue
        dev = module.devices[r]
        target = p_nodes if dev.kind.lower() == "pmos" else n_nodes
        for pin in ("D", "S"):
            net = dev.pins.get(pin, "")
            if net and net not in all_rails:
                target[net].append(r)

    shared_out_nets = sorted(
        set(p_nodes) & set(n_nodes),
        key=lambda net: (len(p_nodes[net]) + len(n_nodes[net]), net),
    )
    for out_net in shared_out_nets:
        p_seed = [r for r in p_nodes[out_net] if r not in used]
        n_seed = [r for r in n_nodes[out_net] if r not in used]
        if not p_seed or not n_seed:
            continue

        def _grow_cone(seed: list[str], kind: str, stop_net: str, cap: int = 6) -> list[str]:
            cone = list(seed[:cap])
            frontier = {
                net
                for r in cone
                for pin in ("D", "S")
                if (net := module.devices[r].pins.get(pin, "")) and net not in all_rails and net != stop_net
            }
            changed = True
            while changed and len(cone) < cap:
                changed = False
                for r in sorted(module.devices):
                    if r in used or r in cone or module.devices[r].kind.lower() != kind:
                        continue
                    ds = {module.devices[r].pins.get("D", ""), module.devices[r].pins.get("S", "")} - all_rails - {""}
                    if ds & frontier:
                        cone.append(r)
                        frontier |= ds - {stop_net}
                        changed = True
                        if len(cone) >= cap:
                            break
            return cone

        p_cone = _grow_cone(p_seed, "pmos", out_net)
        n_cone = _grow_cone(n_seed, "nmos", out_net)
        _add_cluster(_pair_pmos_nmos_columns(module, p_cone, n_cone))

    # 4) Remaining shared-gate complementary pairs
    for pr in sorted_p:
        if pr in used:
            continue
        pg = module.devices[pr].pins.get("G", "")
        if not pg or pg in all_rails:
            continue
        for nr in sorted_n:
            if nr in used:
                continue
            if module.devices[nr].pins.get("G", "") == pg:
                _add_cluster([(pr, nr)])
                break

    # 5) Remaining singletons
    for r in sorted(module.devices):
        if r in used:
            continue
        if module.devices[r].kind.lower() == "pmos":
            _add_cluster([(r, None)])
        else:
            _add_cluster([(None, r)])

    return clusters


def _order_clusters_signal_flow(
    clusters: list[_GateCluster],
    module: Module,
    *,
    col_map: Mapping[str, int],
    all_rails: set[str],
) -> list[_GateCluster]:
    if len(clusters) <= 1:
        return clusters
    in_ports = {p.name for p in module.ports.values() if p.direction == "in" and p.name not in all_rails}
    out_ports = {p.name for p in module.ports.values() if p.direction == "out" and p.name not in all_rails}

    net_deg: dict[str, int] = defaultdict(int)
    for cl in clusters:
        for net in cl.sig_nets:
            net_deg[net] += 1
    global_nets = {net for net, deg in net_deg.items() if deg >= 4}

    cl_cols = [
        min((col_map.get(r, 0) for p, n in cl.pairs for r in (p, n) if r is not None), default=0)
        for cl in clusters
    ]
    remaining = list(range(len(clusters)))
    start = min(
        remaining,
        key=lambda i: (
            0 if (clusters[i].sig_nets & in_ports) else 1,
            cl_cols[i],
            1 if (clusters[i].sig_nets & out_ports) else 0,
            clusters[i].canon_key,
        ),
    )
    ordered = [start]
    remaining.remove(start)
    while remaining:
        last_sig = clusters[ordered[-1]].sig_nets
        last_local = last_sig - global_nets
        prev2_local = (clusters[ordered[-2]].sig_nets - global_nets) if len(ordered) >= 2 else frozenset()
        best = min(
            remaining,
            key=lambda i: (
                -(
                    4 * len((clusters[i].sig_nets - global_nets) & last_local)
                    + 2 * len((clusters[i].sig_nets - global_nets) & prev2_local)
                    + len(clusters[i].sig_nets & last_sig)
                ),
                1 if (clusters[i].sig_nets & out_ports) else 0,
                cl_cols[i],
                clusters[i].canon_key,
            ),
        )
        ordered.append(best)
        remaining.remove(best)
    return [clusters[i] for i in ordered]


def _split_into_bands(clusters: list[_GateCluster]) -> list[list[_GateCluster]]:
    total_cols = sum(len(cl.pairs) for cl in clusters)
    if total_cols <= 7 or len(clusters) <= 2:
        return [clusters]

    # Choose 2 bands for medium cells or aspect-balanced multi-band count (up to 6) for wide cells
    num_bands = 2 if total_cols <= 16 else min(6, max(3, int(round(math.sqrt(total_cols * 120.0 / 570.0)))))
    if num_bands == 2:
        best_cut: tuple[int, int, int] | None = None
        cum = 0
        for idx in range(1, len(clusters)):
            cum += len(clusters[idx - 1].pairs)
            if cum < 2 or (total_cols - cum) < 2:
                continue
            left_nets = {n for cl in clusters[:idx] for n in cl.sig_nets}
            right_nets = {n for cl in clusters[idx:] for n in cl.sig_nets}
            cut = len(left_nets & right_nets)
            imbalance = abs(cum - (total_cols - cum))
            cand = (cut, imbalance, idx)
            if best_cut is None or cand < best_cut:
                best_cut = cand
        if best_cut is not None:
            split_i = best_cut[2]
            return [clusters[:split_i], clusters[split_i:]]

    target = total_cols / num_bands
    bands: list[list[_GateCluster]] = [[] for _ in range(num_bands)]
    bi = 0
    b_cols = 0
    for cl in clusters:
        c_len = len(cl.pairs)
        if bi < num_bands - 1 and bands[bi] and (b_cols + c_len) > target * 1.1:
            bi += 1
            b_cols = 0
        bands[bi].append(cl)
        b_cols += c_len
    return [b for b in bands if b]


def place_cmos_combinational_cell(
    module: Module,
    snap: PassSnapshot,
    power_rails: set[str],
    ground_rails: set[str],
    config: FlowConfig,
    *,
    col_map: Mapping[str, int],
) -> tuple[dict[str, SymbolRender], list[str], set[tuple[str, str, str]]]:
    """Place a pure CMOS combinational cell into compact PMOS-over-NMOS gate-aligned bands."""
    g = config.grid_unit
    all_rails = power_rails | ground_rails
    clusters = _build_gate_clusters(module, snap, power_rails, ground_rails)
    ordered = _order_clusters_signal_flow(clusters, module, col_map=col_map, all_rails=all_rails)
    bands = _split_into_bands(ordered)

    placed_devs: dict[str, SymbolRender] = {}
    x_pitch = 120.0
    cluster_gap = 20.0

    for band_idx, b_clusters in enumerate(bands):
        pmos_y = snap_to_grid(160.0 + band_idx * 300.0, g)
        nmos_y = snap_to_grid(pmos_y + 140.0, g)
        cur_x = snap_to_grid(180.0, g)
        for cl in b_clusters:
            for ci, (p_ref, n_ref) in enumerate(cl.pairs):
                cx = snap_to_grid(cur_x + ci * x_pitch, g)
                if p_ref is not None:
                    placed_devs[p_ref] = render_device_symbol(module.devices[p_ref], cx, pmos_y, flip_x=False)
                if n_ref is not None:
                    placed_devs[n_ref] = render_device_symbol(module.devices[n_ref], cx, nmos_y, flip_x=False)
            cur_x = snap_to_grid(cur_x + len(cl.pairs) * x_pitch + cluster_gap, g)

    return placed_devs, [], set()
