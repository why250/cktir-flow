"""Layer B: 3-pole SPQR-style decomposition into SERIES_SPINE, SHUNT_LIMB, and BRIDGE_CHORD."""
from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Collection
from dataclasses import dataclass
from enum import StrEnum

from cktir.model import Module

_TWO_TERM_PASSIVE_KINDS: frozenset[str] = frozenset({"res", "cap", "ind", "diode"})


class SPQRRole(StrEnum):
    """Canonical 3-pole structural role of a decomposed circuit sub-branch."""

    SERIES_SPINE = "SERIES_SPINE"  # Series backbone chain on primary signal path
    SHUNT_LIMB = "SHUNT_LIMB"  # Branch terminating on a power/ground rail
    BRIDGE_CHORD = "BRIDGE_CHORD"  # Cross-stage bridge connecting two distinct active poles


@dataclass(frozen=True)
class SPQRComponent:
    """Single decomposed 2-pole/3-pole structural component."""

    comp_id: str
    role: SPQRRole
    member_refs: tuple[str, ...]
    poles: tuple[str, ...]
    is_series: bool
    stage_span: int = 0


@dataclass(frozen=True)
class SPQRDecomposition:
    """Full SPQR-style decomposition of two-terminal passive subgraphs relative to active stages."""

    components: tuple[SPQRComponent, ...]
    spine_refs: frozenset[str]
    shunt_refs: frozenset[str]
    bridge_refs: frozenset[str]


def _estimate_net_stages(
    module: Module,
    all_rails: set[str],
    feedback_cuts: set[str],
) -> dict[str, int]:
    """Compute topological stage depths of non-rail nets from input ports via BFS."""
    net_to_devs: dict[str, list[str]] = defaultdict(list)
    dev_to_nets: dict[str, list[str]] = defaultdict(list)

    for ref in sorted(module.devices):
        dev = module.devices[ref]
        for net in dev.pins.values():
            if net and net not in all_rails and net not in feedback_cuts:
                net_to_devs[net].append(ref)
                dev_to_nets[ref].append(net)

    seeds: list[str] = []
    for pname in sorted(module.ports):
        if pname in all_rails:
            continue
        pdir = str(getattr(module.ports[pname], "direction", "inout")).lower()
        if pdir == "in":
            seeds.append(pname)
    if not seeds:
        seeds = [p for p in sorted(module.ports) if p not in all_rails]

    depth: dict[str, int] = {s: 0 for s in seeds}
    q: deque[str] = deque(seeds)
    while q:
        u = q.popleft()
        du = depth[u]
        for ref in sorted(set(net_to_devs.get(u, ()))):
            dev = module.devices[ref]
            # Step across active devices or series passives
            step = 1 if dev.kind.lower() not in _TWO_TERM_PASSIVE_KINDS else 1
            for v in sorted(set(dev_to_nets.get(ref, ()))):
                if v not in depth:
                    depth[v] = du + step
                    q.append(v)
    return depth


def _two_pin_endpoints(module: Module, ref: str) -> tuple[str, str] | None:
    dev = module.devices[ref]
    if dev.kind.lower() not in _TWO_TERM_PASSIVE_KINDS:
        return None
    nets = [n for n in dev.pins.values() if n]
    if len(nets) != 2:
        return None
    return (nets[0], nets[1])


def run_3pole_spqr_decomposition(
    module: Module,
    power_rails: Collection[str] = (),
    ground_rails: Collection[str] = (),
    *,
    feedback_cuts: Collection[str] = (),
) -> SPQRDecomposition:
    """Decompose two-terminal branches into SERIES_SPINE, SHUNT_LIMB, and BRIDGE_CHORD.

    Method:
    1. Partition devices into active anchors and two-terminal passive edges.
    2. Contract maximal degree-2 internal passive chains (S-nodes in SPQR).
    3. Group parallel branches sharing identical pole pairs (P-nodes in SPQR).
    4. Classify each reduced branch against the 3-pole anchor skeleton (rails + active poles):
       - ``SHUNT_LIMB``: one pole is a power/ground rail (or both poles are rails).
       - ``BRIDGE_CHORD``: both poles are non-rail active-anchor nets with topological stage
         span >= 1 (or explicitly marked in ``feedback_cuts``) where at least one active path
         or distinct stage connects them.
       - ``SERIES_SPINE``: signal-path series/parallel branch without rail termination or
         cross-stage bridging (e.g., input/output series R/C or passive ladder spine).
    """
    p_rails = set(power_rails)
    g_rails = set(ground_rails)
    all_rails = p_rails | g_rails
    fb_cuts = set(feedback_cuts)

    active_nets: set[str] = set()
    passive_edges: dict[str, tuple[str, str]] = {}
    net_passive_refs: dict[str, list[str]] = defaultdict(list)

    for ref in sorted(module.devices):
        dev = module.devices[ref]
        ep = _two_pin_endpoints(module, ref)
        if ep is None:
            for net in dev.pins.values():
                if net and net not in all_rails:
                    active_nets.add(net)
        else:
            u, v = ep
            passive_edges[ref] = (u, v)
            net_passive_refs[u].append(ref)
            net_passive_refs[v].append(ref)

    if not passive_edges:
        return SPQRDecomposition(
            components=(),
            spine_refs=frozenset(),
            shunt_refs=frozenset(),
            bridge_refs=frozenset(),
        )

    # Identify anchor poles (rails, module ports, active-device nets, or degree != 2 passive junctions)
    def _is_pole(net: str) -> bool:
        if net in all_rails or net in module.ports or net in active_nets:
            return True
        return len(net_passive_refs.get(net, ())) != 2

    # 1. Contract maximal degree-2 series chains between poles (S-reduction)
    visited: set[str] = set()
    raw_chains: list[tuple[tuple[str, ...], str, str, bool]] = []

    for ref in sorted(passive_edges):
        if ref in visited:
            continue
        u, v = passive_edges[ref]
        if u == v:
            visited.add(ref)
            raw_chains.append(((ref,), u, v, False))
            continue

        # Walk both directions from ref until hitting poles
        chain_deque: deque[str] = deque([ref])
        visited.add(ref)

        def _walk(buf: deque[str], start_net: str, prev_ref: str, append_right: bool) -> str:
            cur_net = start_net
            cur_ref = prev_ref
            while not _is_pole(cur_net):
                nbrs = [r for r in net_passive_refs[cur_net] if r != cur_ref and r not in visited]
                if len(nbrs) != 1:
                    break
                nxt_ref = nbrs[0]
                visited.add(nxt_ref)
                if append_right:
                    buf.append(nxt_ref)
                else:
                    buf.appendleft(nxt_ref)
                a, b = passive_edges[nxt_ref]
                cur_net = b if a == cur_net else a
                cur_ref = nxt_ref
            return cur_net

        pole_a = _walk(chain_deque, u, ref, append_right=False)
        pole_b = _walk(chain_deque, v, ref, append_right=True)
        members = tuple(chain_deque)
        raw_chains.append((members, pole_a, pole_b, len(members) >= 2))

    # 2. Compute net topological depths for bridge vs. spine classification
    net_depth = _estimate_net_stages(module, all_rails, fb_cuts)

    # 3. Group parallel single-edge branches sharing the same unordered pole pair (P-reduction)
    parallel_groups: dict[tuple[str, str], list[tuple[tuple[str, ...], bool]]] = defaultdict(list)
    for members, pa, pb, is_series in raw_chains:
        key = (pa, pb) if pa <= pb else (pb, pa)
        parallel_groups[key].append((members, is_series))

    components: list[SPQRComponent] = []
    spine_refs: set[str] = set()
    shunt_refs: set[str] = set()
    bridge_refs: set[str] = set()

    for idx, (pole_key, entries) in enumerate(sorted(parallel_groups.items())):
        pa, pb = pole_key
        all_members = tuple(r for members, _ in entries for r in members)
        is_series = any(flag for _, flag in entries)
        stage_span = abs(net_depth.get(pa, 0) - net_depth.get(pb, 0))

        # Strict 3-pole role classification
        if pa in all_rails or pb in all_rails:
            role = SPQRRole.SHUNT_LIMB
            shunt_refs.update(all_members)
        elif (
            pa != pb
            and pa in active_nets
            and pb in active_nets
            and (stage_span >= 1 or pa in fb_cuts or pb in fb_cuts or is_series)
        ):
            role = SPQRRole.BRIDGE_CHORD
            bridge_refs.update(all_members)
        else:
            role = SPQRRole.SERIES_SPINE
            spine_refs.update(all_members)

        components.append(
            SPQRComponent(
                comp_id=f"spqr_{role.value.lower()}_{idx}",
                role=role,
                member_refs=all_members,
                poles=(pa, pb),
                is_series=is_series,
                stage_span=stage_span,
            )
        )

    return SPQRDecomposition(
        components=tuple(components),
        spine_refs=frozenset(spine_refs),
        shunt_refs=frozenset(shunt_refs),
        bridge_refs=frozenset(bridge_refs),
    )


__all__ = [
    "SPQRComponent",
    "SPQRDecomposition",
    "SPQRRole",
    "run_3pole_spqr_decomposition",
]
