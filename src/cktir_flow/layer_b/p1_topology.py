"""Layer B — P1: Canonical topological ordering, rail/island discovery, and symmetry-safe Tarjan SCC cuts."""
from __future__ import annotations

from collections import defaultdict, deque

from cktir.model import Module
from cktir.motifs import Motif, classify_rails, detect_motifs

from .snapshot import PassSnapshot


def _build_directed_signal_graph(
    module: Module,
    all_rails: set[str],
) -> tuple[dict[str, set[str]], dict[tuple[str, str], set[str]]]:
    """Build directed signal-flow graph over devices/instances (control -> driven terminals)."""
    adj: dict[str, set[str]] = defaultdict(set)
    edge_nets: dict[tuple[str, str], set[str]] = defaultdict(set)

    net_drivers: dict[str, list[str]] = defaultdict(list)
    net_loads: dict[str, list[str]] = defaultdict(list)

    for ref in sorted(module.devices):
        dev = module.devices[ref]
        kind = dev.kind.lower()
        if kind in ("nmos", "pmos"):
            g_net = dev.pins.get("G", "")
            d_net = dev.pins.get("D", "")
            s_net = dev.pins.get("S", "")
            if g_net and g_net not in all_rails:
                net_loads[g_net].append(ref)
            if d_net and d_net not in all_rails:
                net_drivers[d_net].append(ref)
            if s_net and s_net not in all_rails:
                net_drivers[s_net].append(ref)
                net_loads[s_net].append(ref)
        elif kind in ("npn", "pnp"):
            b_net = dev.pins.get("B", "")
            c_net = dev.pins.get("C", "")
            e_net = dev.pins.get("E", "")
            if b_net and b_net not in all_rails:
                net_loads[b_net].append(ref)
            if c_net and c_net not in all_rails:
                net_drivers[c_net].append(ref)
            if e_net and e_net not in all_rails:
                net_drivers[e_net].append(ref)
                net_loads[e_net].append(ref)
        else:
            for pname in sorted(dev.pins):
                net = dev.pins[pname]
                if net and net not in all_rails:
                    net_drivers[net].append(ref)
                    net_loads[net].append(ref)

    for iname in sorted(module.instances):
        inst = module.instances[iname]
        node = f"inst:{iname}"
        for pname in sorted(inst.pin_bindings):
            net = inst.pin_bindings[pname]
            if not net or net in all_rails:
                continue
            upper = pname.upper()
            if any(tok in upper for tok in ("OUT", "Q", "VOP", "VON", "RDY", "EOC", "CLK_COMP")):
                net_drivers[net].append(node)
            elif any(tok in upper for tok in ("IN", "VIP", "VIN", "CLK", "RST", "SAMPLE")):
                net_loads[net].append(node)
            else:
                net_drivers[net].append(node)
                net_loads[net].append(node)

    for net in sorted(set(net_drivers) | set(net_loads)):
        for u in sorted(set(net_drivers[net])):
            for v in sorted(set(net_loads[net])):
                if u != v:
                    adj[u].add(v)
                    edge_nets[(u, v)].add(net)
    return adj, edge_nets


def _tarjan_sccs(nodes: list[str], adj: dict[str, set[str]]) -> list[list[str]]:
    """Deterministic Tarjan strongly connected components algorithm."""
    index_counter = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    sccs: list[list[str]] = []

    def _strongconnect(v: str) -> None:
        nonlocal index_counter
        indices[v] = index_counter
        lowlink[v] = index_counter
        index_counter += 1
        stack.append(v)
        on_stack.add(v)

        for w in sorted(adj.get(v, ())):
            if w not in indices:
                _strongconnect(w)
                lowlink[v] = min(lowlink[v], lowlink[w])
            elif w in on_stack:
                lowlink[v] = min(lowlink[v], indices[w])

        if lowlink[v] == indices[v]:
            comp: list[str] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                comp.append(w)
                if w == v:
                    break
            sccs.append(sorted(comp))

    for n in sorted(nodes):
        if n not in indices:
            _strongconnect(n)
    return sccs


def _protected_symmetry_pairs(module: Module, motifs: list[Motif]) -> set[frozenset[str]]:
    """Collect all symmetric pairs (cross-coupled, mirror, diff-pair) that must never be single-side cut."""
    protected: set[frozenset[str]] = set()
    for m in motifs:
        if m.kind in ("cross_coupled", "current_mirror", "diff_pair") and len(m.devices) >= 2:
            for i in range(len(m.devices)):
                for j in range(i + 1, len(m.devices)):
                    protected.add(frozenset((m.devices[i], m.devices[j])))
    for pair in module.constraints.get("match", []):
        if isinstance(pair, (list, tuple)) and len(pair) == 2:
            protected.add(frozenset((str(pair[0]), str(pair[1]))))
    return protected


def _find_signal_islands(module: Module, all_rails: set[str]) -> tuple[frozenset[str], ...]:
    """Partition devices and instances into connected signal islands (ignoring power/ground rails)."""
    undir: dict[str, set[str]] = defaultdict(set)
    net_members: dict[str, list[str]] = defaultdict(list)

    all_nodes: list[str] = []
    for ref in sorted(module.devices):
        all_nodes.append(ref)
        for net in module.devices[ref].pins.values():
            if net and net not in all_rails:
                net_members[net].append(ref)
    for iname in sorted(module.instances):
        node = f"inst:{iname}"
        all_nodes.append(node)
        for net in module.instances[iname].pin_bindings.values():
            if net and net not in all_rails:
                net_members[net].append(node)

    for members in net_members.values():
        uniq = sorted(set(members))
        for i in range(len(uniq)):
            for j in range(i + 1, len(uniq)):
                undir[uniq[i]].add(uniq[j])
                undir[uniq[j]].add(uniq[i])

    visited: set[str] = set()
    islands: list[frozenset[str]] = []
    for node in sorted(all_nodes):
        if node in visited:
            continue
        comp: set[str] = set()
        q: deque[str] = deque([node])
        visited.add(node)
        while q:
            cur = q.popleft()
            comp.add(cur)
            for nb in sorted(undir.get(cur, ())):
                if nb not in visited:
                    visited.add(nb)
                    q.append(nb)
        islands.append(frozenset(comp))
    islands.sort(key=lambda s: (-len(s), min(s)))
    return tuple(islands)


def run_p1_topology(module: Module) -> PassSnapshot:
    """Execute P1: canonical ordering, rail/island discovery, and symmetry-safe Tarjan SCC feedback cuts."""
    power_rails, ground_rails = classify_rails(module)
    all_rails = power_rails | ground_rails

    device_order = tuple(sorted(module.devices))
    instance_order = tuple(sorted(module.instances))
    all_nodes = [*device_order, *(f"inst:{iname}" for iname in instance_order)]

    motifs = detect_motifs(module)
    protected_pairs = _protected_symmetry_pairs(module, motifs)
    islands = _find_signal_islands(module, all_rails)

    adj, edge_nets = _build_directed_signal_graph(module, all_rails)
    sccs = _tarjan_sccs(all_nodes, adj)

    # Identify feedback cut nets strictly outside protected symmetric pairs
    feedback_cuts: set[str] = set()
    out_ports = {p.name for p in module.ports.values() if p.direction == "out" and p.name not in all_rails}
    for comp in sccs:
        if len(comp) < 2:
            continue
        comp_set = set(comp)
        # Never cut inside a 2-node protected symmetric pair (e.g. cross-coupled latch)
        if len(comp) == 2 and frozenset(comp) in protected_pairs:
            continue
        candidate_nets: list[tuple[int, str]] = []
        for u in comp:
            for v in sorted(adj.get(u, ())):
                if v not in comp_set:
                    continue
                if frozenset((u, v)) in protected_pairs:
                    continue
                for net in sorted(edge_nets.get((u, v), ())):
                    priority = 0 if net in out_ports else 1
                    candidate_nets.append((priority, net))
        if candidate_nets:
            candidate_nets.sort()
            feedback_cuts.add(candidate_nets[0][1])

    return PassSnapshot(
        stage="P1",
        module_name=module.name,
        history=("P1",),
        device_order=device_order,
        instance_order=instance_order,
        power_rails=frozenset(power_rails),
        ground_rails=frozenset(ground_rails),
        signal_islands=islands,
        feedback_cuts=frozenset(feedback_cuts),
        motifs=tuple(motifs),
    )
