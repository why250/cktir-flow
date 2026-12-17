"""Layer B: Bipartite 1-WL color refinement for name-agnostic mirror orbit discovery."""
from __future__ import annotations

import hashlib
from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass

from cktir.model import Device, Module

from .snapshot import SymmetryPair

_TWO_PIN_SYMMETRIC_KINDS: frozenset[str] = frozenset({"res", "cap", "ind"})
_ACTIVE_KINDS: frozenset[str] = frozenset({"nmos", "pmos", "npn", "pnp", "jfet", "njfet", "pjfet"})


@dataclass(frozen=True)
class WLMirrorOrbit:
    """Automorphism equivalence class discovered by bipartite 1-WL color refinement."""

    orbit_id: str
    device_kind: str
    member_refs: tuple[str, ...]
    shared_anchor_nets: tuple[str, ...]
    color_hash: str


@dataclass(frozen=True)
class WLRefinementResult:
    """Complete output of bipartite 1-WL color refinement on a circuit module."""

    device_colors: dict[str, str]
    net_colors: dict[str, str]
    iterations: int
    mirror_orbits: tuple[WLMirrorOrbit, ...]
    symmetry_pairs: tuple[SymmetryPair, ...]


def _stable_hash(payload: str) -> str:
    """Return a deterministic 16-hex-char SHA-256 digest (immune to PYTHONHASHSEED)."""
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _canonical_pin_role(dev: Device, pin_name: str) -> str:
    """Normalize pin labels so symmetric 2-pin passives do not break automorphism."""
    kind = dev.kind.lower()
    if kind in _TWO_PIN_SYMMETRIC_KINDS:
        return "TERM"
    return pin_name.upper()


def _device_param_signature(dev: Device) -> str:
    """Build a canonical sizing signature ignoring instance names and irrelevant metadata."""
    if not dev.params:
        return ""
    items = sorted((str(k).lower(), str(v).strip().lower()) for k, v in dev.params.items())
    return ",".join(f"{k}={v}" for k, v in items)


def run_bipartite_1wl_refinement(
    module: Module,
    power_rails: Collection[str] = (),
    ground_rails: Collection[str] = (),
    *,
    max_iterations: int = 12,
    include_params: bool = False,
) -> WLRefinementResult:
    """Run deterministic bipartite 1-WL color refinement on the device-pin-net graph.

    Vertices are split into devices V_dev and nets V_net; edges carry canonical pin-role
    labels (e.g. G/D/S/B for MOSFETs, uniform TERM for symmetric 2-pin passives).
    Device reference names and internal net names are NEVER used in color initialization,
    enabling template-free mirror orbit discovery even under arbitrary net/device renaming.
    """
    p_rails = set(power_rails)
    g_rails = set(ground_rails)
    all_rails = p_rails | g_rails

    dev_refs = sorted(module.devices.keys())
    if not dev_refs:
        return WLRefinementResult(
            device_colors={},
            net_colors={},
            iterations=0,
            mirror_orbits=(),
            symmetry_pairs=(),
        )

    # Build bipartite incidence lists
    dev_inc: dict[str, list[tuple[str, str]]] = {}
    net_inc: dict[str, list[tuple[str, str]]] = defaultdict(list)

    for ref in dev_refs:
        dev = module.devices[ref]
        inc: list[tuple[str, str]] = []
        for pname in sorted(dev.pins.keys()):
            net = dev.pins[pname]
            if not net:
                continue
            role = _canonical_pin_role(dev, pname)
            inc.append((role, net))
            net_inc[net].append((role, ref))
        dev_inc[ref] = inc

    all_nets = sorted(net_inc.keys())

    # Initial colorings (strictly name-independent)
    dev_colors: dict[str, str] = {}
    for ref in dev_refs:
        dev = module.devices[ref]
        model_tok = str(getattr(dev, "model_ref", getattr(dev, "model", ""))).lower()
        sig = f"D|{dev.kind.lower()}|{model_tok}|{len(dev_inc[ref])}"
        if include_params:
            sig = f"{sig}|{_device_param_signature(dev)}"
        dev_colors[ref] = _stable_hash(sig)

    net_colors: dict[str, str] = {}
    for net in all_nets:
        if net in p_rails:
            tag = "N|RAIL_PWR"
        elif net in g_rails:
            tag = "N|RAIL_GND"
        elif net in module.ports:
            pdir = getattr(module.ports[net], "direction", "inout")
            tag = f"N|PORT|{str(pdir).lower()}|{len(net_inc[net])}"
        else:
            tag = f"N|INT|{len(net_inc[net])}"
        net_colors[net] = _stable_hash(tag)

    # Canonical partition signature for stabilization check
    def _partition_sig(d_col: dict[str, str], n_col: dict[str, str]) -> tuple[int, int]:
        return (len(set(d_col.values())), len(set(n_col.values())))

    iterations = 0
    prev_sig = _partition_sig(dev_colors, net_colors)

    for step in range(1, max(1, max_iterations) + 1):
        iterations = step
        next_net_colors: dict[str, str] = {}
        for net in all_nets:
            # Rails keep fixed global identity so rail fanout does not over-refine
            if net in all_rails:
                next_net_colors[net] = net_colors[net]
                continue
            nbrs = sorted(f"{role}:{dev_colors[ref]}" for role, ref in net_inc[net])
            next_net_colors[net] = _stable_hash(f"{net_colors[net]}|{'|'.join(nbrs)}")

        next_dev_colors: dict[str, str] = {}
        for ref in dev_refs:
            nbrs = sorted(f"{role}:{next_net_colors[net]}" for role, net in dev_inc[ref])
            next_dev_colors[ref] = _stable_hash(f"{dev_colors[ref]}|{'|'.join(nbrs)}")

        new_sig = _partition_sig(next_dev_colors, next_net_colors)
        dev_colors = next_dev_colors
        net_colors = next_net_colors
        if new_sig == prev_sig and step >= 2:
            break
        prev_sig = new_sig

    orbits, sym_pairs = _extract_mirror_orbits_and_pairs(
        module, dev_colors, all_rails
    )
    return WLRefinementResult(
        device_colors=dev_colors,
        net_colors=net_colors,
        iterations=iterations,
        mirror_orbits=tuple(orbits),
        symmetry_pairs=tuple(sym_pairs),
    )


def _shared_signal_nets(module: Module, ref_a: str, ref_b: str, all_rails: set[str]) -> tuple[str, ...]:
    nets_a = {n for n in module.devices[ref_a].pins.values() if n and n not in all_rails}
    nets_b = {n for n in module.devices[ref_b].pins.values() if n and n not in all_rails}
    return tuple(sorted(nets_a & nets_b))


def _is_parallel_duplicate(module: Module, ref_a: str, ref_b: str) -> bool:
    """Return True if two devices share identical pin-to-net bindings (parallel fingers, not mirrors)."""
    da, db = module.devices[ref_a], module.devices[ref_b]
    if da.kind.lower() != db.kind.lower():
        return False
    if da.kind.lower() in _TWO_PIN_SYMMETRIC_KINDS:
        return frozenset(da.pins.values()) == frozenset(db.pins.values())
    return dict(da.pins) == dict(db.pins)


def _extract_mirror_orbits_and_pairs(
    module: Module,
    dev_colors: dict[str, str],
    all_rails: set[str],
) -> tuple[list[WLMirrorOrbit], list[SymmetryPair]]:
    """Extract non-trivial mirror orbits and concrete SymmetryPairs from stabilized 1-WL colors."""
    color_groups: dict[str, list[str]] = defaultdict(list)
    for ref in sorted(dev_colors):
        color_groups[dev_colors[ref]].append(ref)

    orbits: list[WLMirrorOrbit] = []
    sym_pairs: list[SymmetryPair] = []
    used_pairs: set[frozenset[str]] = set()

    for color_hash in sorted(color_groups):
        members = sorted(color_groups[color_hash])
        if len(members) < 2:
            continue
        kind = module.devices[members[0]].kind.lower()

        # Filter out pure parallel-finger duplicates from mirror pairing
        if len(members) == 2:
            a, b = members
            if _is_parallel_duplicate(module, a, b):
                continue
            shared = _shared_signal_nets(module, a, b, all_rails)
            # Accept pair if active devices or passives connected to a shared signal anchor
            # or differential symmetric ports
            if not shared and kind not in _ACTIVE_KINDS:
                continue
            orbits.append(
                WLMirrorOrbit(
                    orbit_id=f"wl_orbit_{color_hash[:8]}",
                    device_kind=kind,
                    member_refs=(a, b),
                    shared_anchor_nets=shared,
                    color_hash=color_hash,
                )
            )
            key = frozenset((a, b))
            if key not in used_pairs:
                used_pairs.add(key)
                sym_pairs.append(SymmetryPair(left_ref=a, right_ref=b, kind="wl_mirror"))
            continue

        # For larger orbits (size >= 3), pair elements that share a non-rail anchor net
        # (e.g., two separate diff-pairs of identical topology sharing distinct tail nodes)
        anchor_buckets: dict[tuple[str, ...], list[str]] = defaultdict(list)
        for idx, ref in enumerate(members):
            for other in members[idx + 1 :]:
                if _is_parallel_duplicate(module, ref, other):
                    continue
                shared = _shared_signal_nets(module, ref, other, all_rails)
                if shared:
                    bucket = anchor_buckets[shared]
                    if ref not in bucket:
                        bucket.append(ref)
                    if other not in bucket:
                        bucket.append(other)

        for shared_key in sorted(anchor_buckets):
            sub_members = tuple(sorted(anchor_buckets[shared_key]))
            if len(sub_members) < 2:
                continue
            orbits.append(
                WLMirrorOrbit(
                    orbit_id=f"wl_orbit_{color_hash[:8]}_{len(orbits)}",
                    device_kind=kind,
                    member_refs=sub_members,
                    shared_anchor_nets=shared_key,
                    color_hash=color_hash,
                )
            )
            if len(sub_members) == 2:
                a, b = sub_members
                key = frozenset((a, b))
                if key not in used_pairs:
                    used_pairs.add(key)
                    sym_pairs.append(SymmetryPair(left_ref=a, right_ref=b, kind="wl_mirror"))

    return orbits, sym_pairs


__all__ = [
    "WLMirrorOrbit",
    "WLRefinementResult",
    "run_bipartite_1wl_refinement",
]
