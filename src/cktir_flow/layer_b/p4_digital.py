"""Layer B — P4 Digital: Multi-latch CMOS multi-band sequential cell placement and 45-degree X-crossing helper."""
from __future__ import annotations

import math
from collections import defaultdict

from cktir.model import Module

from ..config import FlowConfig
from ..layer_a import D4_FLIP_X, D4_IDENTITY, build_device_box, render_device_box, snap_to_grid
from ..layer_a.primitives import SymbolRender
from .snapshot import PassSnapshot

_DigitalCluster = tuple[str, list[str], list[str], set[str]]


def build_cross_coupled_x_svg(
    left_sym: SymbolRender,
    right_sym: SymbolRender,
    *,
    stroke: str = "#0284c7",
) -> list[str]:
    """Emit symmetric 45-degree X-crossing diagonals for a cross-coupled pair (endpoint-only audit safe)."""
    ld_x, ld_y = left_sym.pins["D"]
    lg_x, lg_y = left_sym.pins["G"]
    rd_x, rd_y = right_sym.pins["D"]
    rg_x, rg_y = right_sym.pins["G"]
    mid_x = (ld_x + rd_x) / 2.0
    d1 = f"M {ld_x:.1f} {ld_y:.1f} L {mid_x - 16:.1f} {ld_y:.1f} L {mid_x + 16:.1f} {rg_y:.1f} L {rg_x:.1f} {rg_y:.1f}"
    d2 = f"M {rd_x:.1f} {rd_y:.1f} L {mid_x + 16:.1f} {rd_y:.1f} L {mid_x - 16:.1f} {lg_y:.1f} L {lg_x:.1f} {lg_y:.1f}"
    return [
        f'    <path d="{d1}" fill="none" stroke="{stroke}" stroke-width="1.8" stroke-linejoin="round"/>',
        f'    <path d="{d2}" fill="none" stroke="{stroke}" stroke-width="1.8" stroke-linejoin="round"/>',
    ]


def _align_gate_columns(
    module: Module,
    p_list: list[str],
    n_list: list[str],
) -> tuple[list[str], list[str]]:
    """Reorder PMOS refs to match NMOS gate nets while preserving series NMOS drain-to-source order."""
    if not p_list or not n_list:
        return p_list, n_list
    rem_p = list(p_list)
    aligned_p: list[str] = []
    for nr in n_list:
        ng = module.devices[nr].pins.get("G", "")
        nd = module.devices[nr].pins.get("D", "")
        match_idx = None
        for idx, pr in enumerate(rem_p):
            pd = module.devices[pr]
            if ng and pd.pins.get("G", "") == ng and pd.pins.get("D", "") == nd:
                match_idx = idx
                break
        if match_idx is None and ng:
            for idx, pr in enumerate(rem_p):
                if module.devices[pr].pins.get("G", "") == ng:
                    match_idx = idx
                    break
        if match_idx is not None:
            aligned_p.append(rem_p.pop(match_idx))
    aligned_p.extend(rem_p)
    return aligned_p, n_list


def _order_digital_clusters(
    row_cls: list[_DigitalCluster],
    *,
    in_ports: set[str],
    out_ports: set[str],
    global_nets: set[str],
) -> list[_DigitalCluster]:
    """Order digital clusters along local data-path affinity while ignoring high-fanout global nets."""
    if len(row_cls) <= 1:
        return row_cls
    remaining = list(range(len(row_cls)))
    start_idx = min(
        remaining,
        key=lambda i: (
            0 if (row_cls[i][3] & in_ports) else 1,
            0 if row_cls[i][0] == "inv" else (1 if row_cls[i][0] == "tg" else 2),
            i,
        ),
    )
    ordered = [row_cls[start_idx]]
    remaining.remove(start_idx)
    while remaining:
        prev_local = ordered[-1][3] - global_nets
        prev2_local = (ordered[-2][3] - global_nets) if len(ordered) >= 2 else set()
        best = max(
            remaining,
            key=lambda i: (
                2 * len((row_cls[i][3] - global_nets) & prev_local)
                + len((row_cls[i][3] - global_nets) & prev2_local),
                len(row_cls[i][3] & ordered[-1][3]),
                -(1 if row_cls[i][3] & out_ports else 0),
                -i,
            ),
        )
        ordered.append(row_cls[best])
        remaining.remove(best)
    return ordered


def _fold_digital_bands(
    ordered: list[_DigitalCluster],
    *,
    global_nets: set[str],
    x_pitch: float,
    cluster_gap: float,
    row_pitch: float = 300.0,
    target_ar: float = 1.9,
) -> list[list[_DigitalCluster]]:
    """Fold a wide ordered sequence of CMOS digital clusters into balanced min-cut horizontal bands."""
    n = len(ordered)
    if n <= 2:
        return [ordered]
    widths = [max(len(p), len(n_l), 1) * x_pitch + cluster_gap for _, p, n_l, _ in ordered]
    total_w = sum(widths)
    num_bands = max(2, min(6, int(round(math.sqrt(total_w / max(1.0, row_pitch * target_ar))))))
    num_bands = min(num_bands, n)
    if num_bands <= 1:
        return [ordered]

    target_w = total_w / num_bands
    pref_w = [0.0]
    for w in widths:
        pref_w.append(pref_w[-1] + w)

    # Precompute local net cut count at every split boundary i (between ordered[:i] and ordered[i:])
    local_sets = [sn - global_nets for _, _, _, sn in ordered]
    cut_at = [0] * (n + 1)
    for i in range(1, n):
        left_nets = set().union(*local_sets[:i])
        right_nets = set().union(*local_sets[i:])
        cut_at[i] = len(left_nets & right_nets)

    inf = float("inf")
    dp = [[inf] * (n + 1) for _ in range(num_bands + 1)]
    parent = [[-1] * (n + 1) for _ in range(num_bands + 1)]
    dp[0][0] = 0.0
    for b in range(1, num_bands + 1):
        for j in range(b, n - (num_bands - b) + 1):
            for i in range(b - 1, j):
                if dp[b - 1][i] == inf:
                    continue
                seg_w = pref_w[j] - pref_w[i]
                imbalance = ((seg_w - target_w) / max(1.0, target_w)) ** 2 * 18.0
                cut_cost = float(cut_at[i]) * 2.5 if b > 1 else 0.0
                cand = dp[b - 1][i] + imbalance + cut_cost
                if cand < dp[b][j]:
                    dp[b][j] = cand
                    parent[b][j] = i

    splits: list[int] = [n]
    cur = n
    for b in range(num_bands, 0, -1):
        prev = parent[b][cur]
        if prev < 0:
            break
        splits.append(prev)
        cur = prev
    splits.reverse()
    if len(splits) != num_bands + 1:
        # Fallback to greedy width-balanced split
        bands: list[list[_DigitalCluster]] = [[] for _ in range(num_bands)]
        bi, acc = 0, 0.0
        for cl, w in zip(ordered, widths, strict=True):
            if bi < num_bands - 1 and bands[bi] and (acc + w) > target_w * 1.1:
                bi += 1
                acc = 0.0
            bands[bi].append(cl)
            acc += w
        return [b for b in bands if b]
    return [ordered[splits[k] : splits[k + 1]] for k in range(num_bands) if splits[k] < splits[k + 1]]


def _place_cmos_digital_cell(
    module: Module,
    snap: PassSnapshot,
    power_rails: set[str],
    ground_rails: set[str],
    config: FlowConfig,
) -> tuple[dict[str, SymbolRender], list[str], set[tuple[str, str, str]]]:
    """Place a multi-latch CMOS digital cell into compact PMOS-over-NMOS functional bands."""
    g = config.grid_unit
    all_rails = power_rails | ground_rails
    used: set[str] = set()

    # Cluster format: (kind, pmos_refs, nmos_refs, signal_nets)
    clusters: list[_DigitalCluster] = []

    # 1) Pair PMOS & NMOS cross-coupled pairs sharing the same two latch nodes
    cc_pmos: list[tuple[frozenset[str], tuple[str, ...]]] = []
    cc_nmos: list[tuple[frozenset[str], tuple[str, ...]]] = []
    for mt in snap.motifs:
        if mt.kind == "cross_coupled_pair":
            devs = tuple(mt.devices)
            nodes = frozenset({mt.nets.get("node_l", ""), mt.nets.get("node_r", "")} - {""} - all_rails)
            if all(module.devices[r].kind.lower() == "pmos" for r in devs):
                cc_pmos.append((nodes, devs))
            elif all(module.devices[r].kind.lower() == "nmos" for r in devs):
                cc_nmos.append((nodes, devs))

    matched_n: set[int] = set()
    for p_nodes, p_devs in cc_pmos:
        n_devs_list: list[str] = []
        for idx, (n_nodes, n_devs) in enumerate(cc_nmos):
            if idx not in matched_n and n_nodes == p_nodes:
                n_devs_list.extend(n_devs)
                matched_n.add(idx)
                break
        p_devs_list = list(p_devs)
        used.update(p_devs_list)
        used.update(n_devs_list)
        # Pull in single reset/set rail-sourced MOSFETs tied directly to these latch nodes
        for ref, dev in sorted(module.devices.items()):
            if ref in used:
                continue
            d_net = dev.pins.get("D", "")
            s_net = dev.pins.get("S", "")
            if d_net in p_nodes and s_net in all_rails:
                if dev.kind.lower() == "pmos":
                    p_devs_list.append(ref)
                else:
                    n_devs_list.append(ref)
                used.add(ref)
        sig_nets = {
            net
            for r in (*p_devs_list, *n_devs_list)
            for net in module.devices[r].pins.values()
            if net not in all_rails
        }
        clusters.append(("latch", p_devs_list, n_devs_list, sig_nets))

    # 2) Transmission gates (complementary NMOS + PMOS sharing D & S)
    for mt in snap.motifs:
        if mt.kind == "transmission_gate":
            devs = [r for r in mt.devices if r not in used]
            if len(devs) == 2:
                p_list = [r for r in devs if module.devices[r].kind.lower() == "pmos"]
                n_list = [r for r in devs if module.devices[r].kind.lower() == "nmos"]
                used.update(devs)
                sig_nets = {
                    net
                    for r in devs
                    for net in module.devices[r].pins.values()
                    if net not in all_rails
                }
                clusters.append(("tg", p_list, n_list, sig_nets))

    # 3) Remaining complementary CMOS inverters (shared G and D, rail-sourced)
    rem_p = [r for r in sorted(module.devices) if r not in used and module.devices[r].kind.lower() == "pmos"]
    rem_n = [r for r in sorted(module.devices) if r not in used and module.devices[r].kind.lower() == "nmos"]
    for pr in list(rem_p):
        if pr in used:
            continue
        pd = module.devices[pr]
        if pd.pins.get("S", "") not in power_rails:
            continue
        pg, pdr = pd.pins.get("G", ""), pd.pins.get("D", "")
        for nr in list(rem_n):
            if nr in used:
                continue
            nd = module.devices[nr]
            if nd.pins.get("S", "") in ground_rails and nd.pins.get("G", "") == pg and nd.pins.get("D", "") == pdr:
                used.add(pr)
                used.add(nr)
                sig_nets = {n for n in (pg, pdr) if n and n not in all_rails}
                clusters.append(("inv", [pr], [nr], sig_nets))
                break

    # 4) Remaining multi-input CMOS gates (parallel PMOS sharing drain + connected NMOS stack)
    by_p_drain: dict[str, list[str]] = defaultdict(list)
    for r in sorted(module.devices):
        if r not in used and module.devices[r].kind.lower() == "pmos":
            by_p_drain[module.devices[r].pins.get("D", "")].append(r)

    for out_net, p_list in sorted(by_p_drain.items()):
        if not out_net or out_net in all_rails:
            continue
        # Follow connected unused NMOS chain starting from out_net
        n_list: list[str] = []
        frontier = {out_net}
        changed = True
        while changed:
            changed = False
            for r in sorted(module.devices):
                if r in used or r in n_list or module.devices[r].kind.lower() != "nmos":
                    continue
                d_net = module.devices[r].pins.get("D", "")
                s_net = module.devices[r].pins.get("S", "")
                if d_net in frontier or s_net in frontier:
                    n_list.append(r)
                    if d_net not in all_rails:
                        frontier.add(d_net)
                    if s_net not in all_rails:
                        frontier.add(s_net)
                    changed = True
        p_aligned, n_aligned = _align_gate_columns(module, p_list, n_list)
        used.update(p_aligned)
        used.update(n_aligned)
        sig_nets = {
            net
            for r in (*p_aligned, *n_aligned)
            for net in module.devices[r].pins.values()
            if net not in all_rails
        }
        clusters.append(("gate", p_aligned, n_aligned, sig_nets))

    # 4b) Leftover same-polarity series stacks chained via internal D/S nets
    for kind_str in ("nmos", "pmos"):
        for seed in sorted(module.devices):
            if seed in used or module.devices[seed].kind.lower() != kind_str:
                continue
            chain = [seed]
            frontier = {
                n for pin in ("D", "S")
                if (n := module.devices[seed].pins.get(pin, "")) and n not in all_rails
            }
            changed = True
            while changed and len(chain) < 6:
                changed = False
                for r in sorted(module.devices):
                    if r in used or r in chain or module.devices[r].kind.lower() != kind_str:
                        continue
                    ds = {module.devices[r].pins.get("D", ""), module.devices[r].pins.get("S", "")} - all_rails - {""}
                    if ds & frontier:
                        chain.append(r)
                        frontier |= ds
                        changed = True
                        if len(chain) >= 6:
                            break
            if len(chain) >= 2:
                # Order chain from non-rail drain toward rail source for clean series wiring
                ordered_chain: list[str] = []
                rem = list(chain)
                heads = [r for r in rem if module.devices[r].pins.get("D", "") not in {
                    module.devices[o].pins.get("S", "") for o in rem if o != r
                }]
                cur = heads[0] if heads else rem[0]
                while rem:
                    ordered_chain.append(cur)
                    rem.remove(cur)
                    s_net = module.devices[cur].pins.get("S", "")
                    nxt = next((o for o in rem if module.devices[o].pins.get("D", "") == s_net), None)
                    cur = nxt if nxt is not None else (rem[0] if rem else "")
                used.update(ordered_chain)
                sig_nets = {
                    net for r in ordered_chain for net in module.devices[r].pins.values() if net not in all_rails
                }
                if kind_str == "pmos":
                    clusters.append(("series", ordered_chain, [], sig_nets))
                else:
                    clusters.append(("series", [], ordered_chain, sig_nets))

    # 5) Any leftover devices as singletons
    for r in sorted(module.devices):
        if r not in used:
            dev = module.devices[r]
            sig_nets = {net for net in dev.pins.values() if net not in all_rails}
            if dev.kind.lower() == "pmos":
                clusters.append(("single", [r], [], sig_nets))
            else:
                clusters.append(("single", [], [r], sig_nets))
            used.add(r)

    out_ports = {p.name for p in module.ports.values() if p.direction == "out" and p.name not in all_rails}
    in_ports = {p.name for p in module.ports.values() if p.direction == "in" and p.name not in all_rails}

    # Identify high-fanout global nets (e.g. CLK, CLKB, RST) so local data-path edges drive ordering
    net_cluster_deg: dict[str, int] = defaultdict(int)
    for _k, _p, _n, sn in clusters:
        for net in sn:
            net_cluster_deg[net] += 1
    global_nets = {net for net, deg in net_cluster_deg.items() if deg >= 4}

    x_pitch = 120.0
    cluster_gap = 40.0
    total_cols = sum(max(len(p), len(n_l), 1) for _, p, n_l, _ in clusters)

    if total_cols <= 14:
        # Preserve classic 2-row sequential/combinational layout for compact digital cells (e.g. SAR_SEQ_STAGE)
        gate_nets = {n for k, _, _, sn in clusters if k == "gate" for n in sn}
        row0: list[_DigitalCluster] = []
        row1: list[_DigitalCluster] = []
        for cl in clusters:
            kind, _p, _n, sn = cl
            if kind == "gate" or (kind == "inv" and (sn & gate_nets) and (sn & out_ports)):
                row1.append(cl)
            else:
                row0.append(cl)
        row0 = _order_digital_clusters(row0, in_ports=in_ports, out_ports=out_ports, global_nets=global_nets)
        row1 = _order_digital_clusters(row1, in_ports=in_ports, out_ports=out_ports, global_nets=global_nets)
        rows = [r for r in (row0, row1) if r]
    else:
        ordered_all = _order_digital_clusters(
            clusters, in_ports=in_ports, out_ports=out_ports, global_nets=global_nets
        )
        rows = _fold_digital_bands(
            ordered_all,
            global_nets=global_nets,
            x_pitch=x_pitch,
            cluster_gap=cluster_gap,
        )

    placed_devs: dict[str, SymbolRender] = {}
    box_svg: list[str] = []
    box_pairs: set[tuple[str, str, str]] = set()

    for row_idx, r_clusters in enumerate(rows):
        pmos_y = snap_to_grid(160.0 + row_idx * 300.0, g)
        nmos_y = snap_to_grid(pmos_y + 140.0, g)
        cur_x = snap_to_grid(180.0, g)
        for kind, p_list, n_list, _sn in r_clusters:
            cols = max(len(p_list), len(n_list), 1)
            for ci in range(cols):
                cx = snap_to_grid(cur_x + ci * x_pitch, g)
                if ci < len(p_list):
                    pr = p_list[ci]
                    t = D4_FLIP_X if (kind == "latch" and ci == 0) else D4_IDENTITY
                    placed_devs[pr] = render_device_box(
                        build_device_box(module.devices[pr], transform=t),
                        module.devices[pr],
                        cx,
                        pmos_y,
                    )
                if ci < len(n_list):
                    nr = n_list[ci]
                    t = D4_FLIP_X if (kind == "latch" and ci == 0) else D4_IDENTITY
                    placed_devs[nr] = render_device_box(
                        build_device_box(module.devices[nr], transform=t),
                        module.devices[nr],
                        cx,
                        nmos_y,
                    )
                # Emit crisp 0-bend vertical links when stacked PMOS & NMOS share G or D at identical X
                if ci < len(p_list) and ci < len(n_list):
                    pr, nr = p_list[ci], n_list[ci]
                    psym, nsym = placed_devs[pr], placed_devs[nr]
                    for pin_name in ("G", "D"):
                        pnet = module.devices[pr].pins.get(pin_name, "")
                        nnet = module.devices[nr].pins.get(pin_name, "")
                        if (
                            pnet
                            and pnet == nnet
                            and pnet not in all_rails
                            and pin_name in psym.pins
                            and pin_name in nsym.pins
                        ):
                            pt1, pt2 = psym.pins[pin_name], nsym.pins[pin_name]
                            if abs(pt1[0] - pt2[0]) <= 1.0:
                                box_svg.append(
                                    f'    <path d="M {pt1[0]:.1f} {pt1[1]:.1f} L {pt2[0]:.1f} {pt2[1]:.1f}" '
                                    f'fill="none" stroke="#0369a1" stroke-width="1.6" stroke-linecap="butt"/>'
                                )
                                box_pairs.add((pnet, pr, f"{nr}:{pin_name}"))
            # Emit crisp 0-bend horizontal common-drain bus for parallel PMOS in multi-input gates
            if kind == "gate" and len(p_list) >= 2:
                d_net = module.devices[p_list[0]].pins.get("D", "")
                if d_net and d_net not in all_rails and all(module.devices[r].pins.get("D", "") == d_net for r in p_list):
                    d_items = sorted(((placed_devs[r].pins["D"], r) for r in p_list), key=lambda it: it[0][0])
                    if all(abs(pt[1] - d_items[0][0][1]) <= 1.0 for pt, _ in d_items):
                        for k in range(len(d_items) - 1):
                            (p0, r0), (p1, r1) = d_items[k], d_items[k + 1]
                            box_svg.append(
                                f'    <path d="M {p0[0]:.1f} {p0[1]:.1f} L {p1[0]:.1f} {p1[1]:.1f}" '
                                f'fill="none" stroke="#0369a1" stroke-width="1.6" stroke-linecap="butt"/>'
                            )
                            box_pairs.add((d_net, r0, f"{r1}:D"))
            # Emit crisp 2-bend staircases for 2-pin series NMOS chains inside multi-input gates
            if kind == "gate" and len(n_list) >= 2:
                for k in range(len(n_list) - 1):
                    r0, r1 = n_list[k], n_list[k + 1]
                    s_net = module.devices[r0].pins.get("S", "")
                    d_net_next = module.devices[r1].pins.get("D", "")
                    if s_net and s_net == d_net_next and s_net not in all_rails and s_net not in module.ports:
                        p_s = placed_devs[r0].pins["S"]
                        p_d = placed_devs[r1].pins["D"]
                        mid_x = snap_to_grid((placed_devs[r0].bbox[2] + placed_devs[r1].bbox[0]) / 2.0, g)
                        box_svg.append(
                            f'    <path d="M {p_s[0]:.1f} {p_s[1]:.1f} L {mid_x:.1f} {p_s[1]:.1f} '
                            f'L {mid_x:.1f} {p_d[1]:.1f} L {p_d[0]:.1f} {p_d[1]:.1f}" '
                            f'fill="none" stroke="#0369a1" stroke-width="1.6" stroke-linecap="butt"/>'
                        )
                        box_pairs.add((s_net, r0, f"{r1}:D"))
            # Emit crisp 45-degree internal X-crossings for cross-coupled pairs inside latches
            if kind == "latch":
                for pair_list in (p_list[:2], n_list[:2]):
                    if len(pair_list) == 2:
                        r0, r1 = pair_list
                        s0, s1 = placed_devs[r0], placed_devs[r1]
                        d0_net = module.devices[r0].pins.get("D", "")
                        d1_net = module.devices[r1].pins.get("D", "")
                        g0_net = module.devices[r0].pins.get("G", "")
                        g1_net = module.devices[r1].pins.get("G", "")
                        if d0_net and d0_net == g1_net and d1_net and d1_net == g0_net:
                            p_d0, p_g1 = s0.pins["D"], s1.pins["G"]
                            p_d1, p_g0 = s1.pins["D"], s0.pins["G"]
                            box_svg.append(
                                f'    <path d="M {p_d0[0]:.1f} {p_d0[1]:.1f} L {p_g1[0]:.1f} {p_g1[1]:.1f}" '
                                f'fill="none" stroke="#0369a1" stroke-width="1.6" stroke-linecap="round"/>'
                            )
                            box_svg.append(
                                f'    <path d="M {p_d1[0]:.1f} {p_d1[1]:.1f} L {p_g0[0]:.1f} {p_g0[1]:.1f}" '
                                f'fill="none" stroke="#0369a1" stroke-width="1.6" stroke-linecap="round"/>'
                            )
                            box_pairs.add((d0_net, r0, r1))
                            box_pairs.add((d1_net, r1, r0))
            cur_x = snap_to_grid(cur_x + cols * x_pitch + cluster_gap, g)

    return placed_devs, box_svg, box_pairs
