"""Layer C: Signal-flow and net-connectivity ordering for analog motifs."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence

from cktir.model import Module
from cktir.motifs import Motif


def _motif_signal_nets(module: Module, motif: Motif, all_rails: frozenset[str] | set[str]) -> frozenset[str]:
    nets: set[str] = set()
    for ref in motif.devices:
        dev = module.devices.get(ref)
        if dev is not None:
            for net in dev.pins.values():
                if net and net not in all_rails:
                    nets.add(net)
    return frozenset(nets)


def order_motifs_by_signal_flow(
    module: Module,
    motifs: Sequence[Motif],
    *,
    col_map: Mapping[str, int] | None = None,
    all_rails: frozenset[str] | set[str] = frozenset(),
) -> list[Motif]:
    """Deterministically order motifs by (col_map stage, input-port adjacency, shared signal nets)."""
    if len(motifs) <= 1:
        return list(motifs)

    in_ports = {
        p.name for p in module.ports.values() if p.direction == "in" and p.name not in all_rails
    }
    out_ports = {
        p.name for p in module.ports.values() if p.direction == "out" and p.name not in all_rails
    }

    m_nets = [_motif_signal_nets(module, m, all_rails) for m in motifs]
    m_cols = [
        min((col_map.get(r, 0) for r in m.devices), default=0) if col_map else 0
        for m in motifs
    ]
    m_has_in = [0 if (nets & in_ports) else 1 for nets in m_nets]
    m_has_out = [1 if (nets & out_ports) else 0 for nets in m_nets]

    # De-weight global bias nets shared across many motifs so local signal-path edges dominate
    net_deg: dict[str, int] = defaultdict(int)
    for nets in m_nets:
        for net in nets:
            net_deg[net] += 1
    global_thresh = max(4, len(motifs))
    global_nets = {net for net, deg in net_deg.items() if deg >= global_thresh}
    m_local = [nets - global_nets for nets in m_nets]

    remaining = list(range(len(motifs)))
    start = min(
        remaining,
        key=lambda i: (m_cols[i], m_has_in[i], m_has_out[i], i),
    )
    ordered_idx = [start]
    remaining.remove(start)

    while remaining:
        last = ordered_idx[-1]
        prev2 = ordered_idx[-2] if len(ordered_idx) >= 2 else None
        last_local = m_local[last]
        last_all = m_nets[last]
        prev2_local = m_local[prev2] if prev2 is not None else frozenset()

        best = min(
            remaining,
            key=lambda i: (
                -(
                    4 * len(m_local[i] & last_local)
                    + 2 * len(m_local[i] & prev2_local)
                    + len(m_nets[i] & last_all)
                ),
                m_cols[i],
                m_has_out[i],
                i,
            ),
        )
        ordered_idx.append(best)
        remaining.remove(best)

    return [motifs[i] for i in ordered_idx]
