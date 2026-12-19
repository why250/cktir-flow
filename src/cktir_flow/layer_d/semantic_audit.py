"""Layer D — Semantic readability & universal circuit aesthetic audits."""
from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from cktir.model import Device, Module

from ..layer_a.primitives import SymbolRender
from .micro_geometry_audit import MicroGeometryAuditReport, audit_micro_geometry
from .orientation_audit import audit_mirror_gate_orientation

_INPUT_PORT_PREFIXES: tuple[str, ...] = ("VIN", "VIP", "IN", "CLK")
_BIAS_PORT_PREFIXES: tuple[str, ...] = ("VB", "IB", "BIAS", "VREF", "IREF")
_SUPPLY_PIN_NAMES: frozenset[str] = frozenset({"S", "P", "PLUS", "POS", "E", "A"})
_SINK_PIN_NAMES: frozenset[str] = frozenset({"D", "N", "MINUS", "NEG", "C", "K"})
_TWO_TERM_PASSIVE_KINDS: frozenset[str] = frozenset({"res", "cap", "ind", "diode"})
_SWITCH_KINDS: frozenset[str] = frozenset({"vswitch", "switch"})


@dataclass(frozen=True)
class SemanticReadabilityReport:
    """Structured semantic readability & circuit aesthetic audit for a compiled schematic."""

    dc_inversions: tuple[tuple[str, str], ...] = ()
    input_intrusions: tuple[str, ...] = ()
    bridge_span_violations: tuple[str, ...] = ()
    bias_colinearity_violations: tuple[tuple[str, tuple[str, ...]], ...] = ()
    switch_driver_violations: tuple[tuple[str, str], ...] = ()
    outward_mirror_gates: tuple[str, ...] = ()
    signal_path_reversals: tuple[tuple[str, str], ...] = ()
    micro_geometry: MicroGeometryAuditReport | None = None

    @property
    def passed(self) -> bool:
        return not self.dc_inversions and not self.input_intrusions and not self.signal_path_reversals

    @property
    def aesthetic_warning_count(self) -> int:
        return (
            len(self.bridge_span_violations)
            + len(self.bias_colinearity_violations)
            + len(self.switch_driver_violations)
            + len(self.outward_mirror_gates)
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "dc_inversions": [list(pair) for pair in self.dc_inversions],
            "input_intrusions": list(self.input_intrusions),
            "bridge_span_violations": list(self.bridge_span_violations),
            "bias_colinearity_violations": [
                {"net": net, "refs": list(refs)} for net, refs in self.bias_colinearity_violations
            ],
            "switch_driver_violations": [list(pair) for pair in self.switch_driver_violations],
            "outward_mirror_gates": list(self.outward_mirror_gates),
            "signal_path_reversals": [list(pair) for pair in self.signal_path_reversals],
            "aesthetic_warning_count": self.aesthetic_warning_count,
            **({"micro_geometry": self.micro_geometry.to_dict()} if self.micro_geometry is not None else {}),
        }


def _center_xy(sym: SymbolRender) -> tuple[float, float]:
    x1, y1, x2, y2 = sym.bbox
    return (0.5 * (x1 + x2), 0.5 * (y1 + y2))


def _is_primary_signal_input_port(port_name: str, direction: str, all_rails: set[str]) -> bool:
    if port_name in all_rails:
        return False
    up = port_name.upper()
    if any(up.startswith(pref) for pref in _BIAS_PORT_PREFIXES):
        return False
    if direction == "in":
        return True
    return any(up.startswith(pref) for pref in _INPUT_PORT_PREFIXES)


def _is_vdd_source_device(dev: Device, power_rails: set[str]) -> bool:
    kind = dev.kind.lower()
    if kind == "isrc":
        return any(dev.pins.get(p) in power_rails for p in ("P", "PLUS", "POS", "1"))
    if kind == "pmos":
        return dev.pins.get("S") in power_rails and dev.pins.get("D") not in power_rails
    return False


def _is_vss_sink_device(dev: Device, ground_rails: set[str]) -> bool:
    kind = dev.kind.lower()
    if kind == "isrc":
        return any(dev.pins.get(p) in ground_rails for p in ("N", "MINUS", "NEG", "2"))
    if kind == "nmos":
        return dev.pins.get("S") in ground_rails and dev.pins.get("D") not in ground_rails
    return False


def audit_dc_flow_monotonicity(
    module: Module,
    placed_devs: Mapping[str, SymbolRender],
    power_rails: Collection[str],
    ground_rails: Collection[str],
    *,
    y_tolerance: float = 20.0,
) -> tuple[tuple[str, str], ...]:
    """Detect direct VDD-to-VSS DC conduction inversions where an upstream device sits below its downstream load."""
    p_rails = set(power_rails)
    g_rails = set(ground_rails)
    all_rails = p_rails | g_rails
    inversions: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()

    for ref_u in sorted(placed_devs):
        dev_u = module.devices.get(ref_u)
        if dev_u is None:
            continue
        _, cy_u = _center_xy(placed_devs[ref_u])
        kind_u = dev_u.kind.lower()

        if kind_u == "isrc" and _is_vdd_source_device(dev_u, p_rails):
            out_nets = {
                net
                for pin, net in dev_u.pins.items()
                if net not in all_rails and pin.upper() in _SINK_PIN_NAMES | {"2", "N", "MINUS"}
            }
            if not out_nets:
                out_nets = {net for net in dev_u.pins.values() if net not in all_rails}
            for ref_v in sorted(placed_devs):
                if ref_v == ref_u:
                    continue
                dev_v = module.devices.get(ref_v)
                if dev_v is None or dev_v.kind.lower() != "pmos":
                    continue
                if dev_v.pins.get("S") in out_nets:
                    _, cy_v = _center_xy(placed_devs[ref_v])
                    if cy_u > cy_v + y_tolerance and (ref_u, ref_v) not in seen:
                        seen.add((ref_u, ref_v))
                        inversions.append((ref_u, ref_v))

        if kind_u == "pmos":
            d_net = dev_u.pins.get("D")
            if d_net and d_net not in all_rails:
                for ref_v in sorted(placed_devs):
                    if ref_v == ref_u:
                        continue
                    dev_v = module.devices.get(ref_v)
                    if dev_v is None or not _is_vss_sink_device(dev_v, g_rails):
                        continue
                    if dev_v.pins.get("D") == d_net:
                        _, cy_v = _center_xy(placed_devs[ref_v])
                        if cy_u > cy_v + y_tolerance and (ref_u, ref_v) not in seen:
                            seen.add((ref_u, ref_v))
                            inversions.append((ref_u, ref_v))

    return tuple(inversions)


def audit_input_signal_intrusion(
    module: Module,
    placed_devs: Mapping[str, SymbolRender],
    power_rails: Collection[str],
    ground_rails: Collection[str],
    *,
    x_tolerance: float = 40.0,
) -> tuple[str, ...]:
    """Detect non-input-stage devices placed strictly to the left of primary signal input devices."""
    all_rails = set(power_rails) | set(ground_rails)
    in_ports = {
        pname
        for pname, port in module.ports.items()
        if _is_primary_signal_input_port(pname, getattr(port, "direction", "inout"), all_rails)
    }
    if not in_ports:
        return ()

    input_devs: set[str] = set()
    for ref, dev in module.devices.items():
        if ref not in placed_devs:
            continue
        if any(net in in_ports for net in dev.pins.values()):
            input_devs.add(ref)
    if not input_devs:
        return ()

    input_stage_nets: set[str] = set()
    for ref in input_devs:
        for pin, net in module.devices[ref].pins.items():
            if net not in all_rails and pin.upper() in {"S", "D", "P", "N"}:
                input_stage_nets.add(net)

    min_in_x = min(_center_xy(placed_devs[r])[0] for r in input_devs)
    intruders: list[str] = []
    for ref in sorted(placed_devs):
        if ref in input_devs:
            continue
        dev = module.devices.get(ref)
        if dev is None:
            continue
        cx, _ = _center_xy(placed_devs[ref])
        if cx < min_in_x - x_tolerance:
            if not any(net in input_stage_nets for net in dev.pins.values()):
                intruders.append(ref)
            else:
                in_sources = {
                    module.devices[r].pins.get("S")
                    for r in input_devs
                    if module.devices[r].pins.get("S") not in all_rails
                }
                if not any(net in in_sources for net in dev.pins.values()):
                    intruders.append(ref)

    return tuple(intruders)


def find_passive_bridge_chains(
    module: Module,
    all_rails: set[str],
) -> list[tuple[tuple[str, ...], str, str]]:
    """Collapse series 2-terminal passive chains (e.g. Miller R+C) into logical (refs, net_a, net_b) bridges."""
    net_devs: dict[str, set[str]] = defaultdict(set)
    passive_ends: dict[str, tuple[str, str]] = {}
    for ref, dev in module.devices.items():
        for net in dev.pins.values():
            if net:
                net_devs[net].add(ref)
        if dev.kind.lower() in _TWO_TERM_PASSIVE_KINDS:
            nets = [n for n in dev.pins.values() if n]
            if len(nets) == 2 and nets[0] != nets[1] and nets[0] not in all_rails and nets[1] not in all_rails:
                passive_ends[ref] = (nets[0], nets[1])

    if not passive_ends:
        return []

    port_set = set(module.ports.keys())
    series_nodes = {
        net
        for net, refs in net_devs.items()
        if net not in all_rails
        and net not in port_set
        and len(refs) == 2
        and all(r in passive_ends for r in refs)
    }

    visited: set[str] = set()
    chains: list[tuple[tuple[str, ...], str, str]] = []
    for start in sorted(passive_ends):
        if start in visited:
            continue
        # Walk connected component over series_nodes
        stack = [start]
        comp: set[str] = set()
        while stack:
            cur = stack.pop()
            if cur in comp:
                continue
            comp.add(cur)
            for net in passive_ends[cur]:
                if net in series_nodes:
                    for nxt in net_devs[net]:
                        if nxt not in comp:
                            stack.append(nxt)
        visited.update(comp)
        ext_nets = [
            net
            for r in comp
            for net in passive_ends[r]
            if net not in series_nodes
        ]
        if len(ext_nets) == 2 and ext_nets[0] != ext_nets[1]:
            chains.append((tuple(sorted(comp)), ext_nets[0], ext_nets[1]))
    return chains


def audit_bridge_chord_spans(
    module: Module,
    placed_devs: Mapping[str, SymbolRender],
    power_rails: Collection[str],
    ground_rails: Collection[str],
    *,
    x_tolerance: float = 80.0,
) -> tuple[str, ...]:
    """Detect interior 2-terminal passive bridge chains drifting outside their anchor stage span [x_u, x_v]."""
    all_rails = set(power_rails) | set(ground_rails)
    chains = find_passive_bridge_chains(module, all_rails)
    if not chains:
        return ()

    net_anchor_xs: dict[str, list[float]] = defaultdict(list)
    for ref, sym in placed_devs.items():
        dev = module.devices.get(ref)
        if dev is None or dev.kind.lower() in _TWO_TERM_PASSIVE_KINDS:
            continue
        cx, _ = _center_xy(sym)
        for net in dev.pins.values():
            if net and net not in all_rails:
                net_anchor_xs[net].append(cx)

    violations: list[str] = []
    for chain_refs, net_a, net_b in chains:
        xs_a = net_anchor_xs.get(net_a)
        xs_b = net_anchor_xs.get(net_b)
        if not xs_a or not xs_b:
            continue
        lo_x = min(min(xs_a), min(xs_b)) - x_tolerance
        hi_x = max(max(xs_a), max(xs_b)) + x_tolerance
        for ref in chain_refs:
            if ref not in placed_devs:
                continue
            cx, _ = _center_xy(placed_devs[ref])
            if cx < lo_x or cx > hi_x:
                violations.append(ref)
    return tuple(sorted(set(violations)))


def audit_common_gate_bias_colinearity(
    module: Module,
    placed_devs: Mapping[str, SymbolRender],
    power_rails: Collection[str],
    ground_rails: Collection[str],
    *,
    band_height: float = 340.0,
    y_tolerance: float = 60.0,
) -> tuple[tuple[str, tuple[str, ...]], ...]:
    """Detect matched rail-tied common-gate bias/mirror MOSFETs staggered vertically within the same band."""
    p_rails = set(power_rails)
    g_rails = set(ground_rails)
    all_rails = p_rails | g_rails
    in_ports = {
        pname
        for pname, port in module.ports.items()
        if _is_primary_signal_input_port(pname, getattr(port, "direction", "inout"), all_rails)
    }

    groups: dict[tuple[str, str], list[tuple[str, float]]] = defaultdict(list)
    for ref in sorted(placed_devs):
        dev = module.devices.get(ref)
        if dev is None:
            continue
        kind = dev.kind.lower()
        if kind not in ("nmos", "pmos"):
            continue
        g_net = dev.pins.get("G", "")
        s_net = dev.pins.get("S", "")
        if not g_net or g_net in all_rails or g_net in in_ports:
            continue
        # Only check rail-tied bias/mirror devices (excludes cascode stacks whose S is interior)
        if kind == "pmos" and s_net not in p_rails:
            continue
        if kind == "nmos" and s_net not in g_rails:
            continue
        _, cy = _center_xy(placed_devs[ref])
        groups[(g_net, kind)].append((ref, cy))

    violations: list[tuple[str, tuple[str, ...]]] = []
    for (g_net, _kind), items in sorted(groups.items()):
        if len(items) < 2:
            continue
        # Cluster into horizontal bands so 2-band folded layouts never false-positive across bands
        by_y = sorted(items, key=lambda kv: kv[1])
        bands: list[list[tuple[str, float]]] = [[by_y[0]]]
        for item in by_y[1:]:
            if item[1] - bands[-1][-1][1] > band_height:
                bands.append([item])
            else:
                bands[-1].append(item)
        for band in bands:
            if len(band) >= 2 and (band[-1][1] - band[0][1]) > y_tolerance:
                violations.append((g_net, tuple(sorted(r for r, _ in band))))
    return tuple(violations)


def audit_switch_driver_adjacency(
    module: Module,
    placed_devs: Mapping[str, SymbolRender],
    placed_insts: Mapping[str, SymbolRender],
    power_rails: Collection[str],
    ground_rails: Collection[str],
    *,
    max_distance: float = 1100.0,
) -> tuple[tuple[str, str], ...]:
    """Detect ideal switches placed excessively far from their driving inverter/buffer instance."""
    if not placed_insts:
        return ()
    all_rails = set(power_rails) | set(ground_rails)
    inst_driven_nets: dict[str, list[str]] = defaultdict(list)
    for iref, inst in module.instances.items():
        if iref not in placed_insts:
            continue
        for pname, net in inst.pin_bindings.items():
            if not net or net in all_rails:
                continue
            up = pname.upper()
            if up in {"Y", "Q", "OUT", "VOUT", "ZN", "Z"} or "OUT" in up:
                inst_driven_nets[net].append(iref)

    if not inst_driven_nets:
        return ()

    violations: list[tuple[str, str]] = []
    for ref in sorted(placed_devs):
        dev = module.devices.get(ref)
        if dev is None or dev.kind.lower() not in _SWITCH_KINDS:
            continue
        ctrl_nets = {
            net
            for pname, net in dev.pins.items()
            if pname.upper() in {"CP", "CN", "G", "CTRL"} and net in inst_driven_nets
        }
        if not ctrl_nets:
            continue
        sx, sy = _center_xy(placed_devs[ref])
        for cnet in sorted(ctrl_nets):
            drivers = inst_driven_nets[cnet]
            nearest_iref, nearest_d = min(
                (
                    (iref, math.hypot(sx - _center_xy(placed_insts[iref])[0], sy - _center_xy(placed_insts[iref])[1]))
                    for iref in drivers
                ),
                key=lambda kv: kv[1],
            )
            if nearest_d > max_distance:
                violations.append((ref, f"inst:{nearest_iref}"))
    return tuple(violations)



def audit_intercolumn_bus_excess_bends(
    wire_segments_by_net: Mapping[str, Sequence[tuple[float, float, float, float]]],
    *,
    max_bends_per_net: int = 3,
    min_span_px: float = 80.0,
) -> tuple[tuple[str, int], ...]:
    """Audit routed nets with significant span whose bend count exceeds ``max_bends_per_net``."""
    excess: list[tuple[str, int]] = []
    for net in sorted(wire_segments_by_net):
        segs = wire_segments_by_net[net]
        if len(segs) <= max_bends_per_net + 1:
            continue
        xs = [x for s in segs for x in (s[0], s[2])]
        ys = [y for s in segs for y in (s[1], s[3])]
        if (max(xs) - min(xs)) + (max(ys) - min(ys)) < min_span_px:
            continue
        bends = 0
        for i in range(len(segs) - 1):
            a, b = segs[i], segs[i + 1]
            if abs(a[2] - b[0]) <= 0.5 and abs(a[3] - b[1]) <= 0.5:
                ah = abs(a[1] - a[3]) < 0.5
                bh = abs(b[1] - b[3]) < 0.5
                if ah != bh:
                    bends += 1
        if bends > max_bends_per_net:
            excess.append((net, bends))
    return tuple(excess)


def audit_signal_path_monotonicity(
    placed_devs: Mapping[str, SymbolRender],
    placed_insts: Mapping[str, SymbolRender],
    signal_paths: Sequence[Sequence[str]],
    *,
    x_tolerance: float = 20.0,
) -> tuple[tuple[str, str], ...]:
    """Detect left-to-right signal propagation reversals along declared v3 ``signal_paths``."""
    if not signal_paths:
        return ()
    reversals: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for path in signal_paths:
        for i in range(len(path) - 1):
            u, v = path[i], path[i + 1]
            su = placed_devs.get(u) or placed_insts.get(u)
            sv = placed_devs.get(v) or placed_insts.get(v)
            if su is None or sv is None:
                continue
            if _center_xy(su)[0] > _center_xy(sv)[0] + x_tolerance and (u, v) not in seen:
                seen.add((u, v))
                reversals.append((u, v))
    return tuple(reversals)


def audit_semantic_readability(
    module: Module,
    placed_devs: Mapping[str, SymbolRender],
    power_rails: Collection[str],
    ground_rails: Collection[str],
    *,
    placed_insts: Mapping[str, SymbolRender] = (),
    sym_pairs: Sequence[tuple[str, str]] = (),
    signal_paths: Sequence[Sequence[str]] = (),
    wire_segments: Sequence[tuple[float, float, float, float]] | None = None,
    port_anchors: Mapping[str, tuple[float, float]] | None = None,
) -> SemanticReadabilityReport:
    """Run DC monotonicity, input signal-flow intrusion, and universal circuit aesthetic audits."""
    inst_map: Mapping[str, SymbolRender] = dict(placed_insts) if placed_insts else {}
    return SemanticReadabilityReport(
        dc_inversions=audit_dc_flow_monotonicity(module, placed_devs, power_rails, ground_rails),
        input_intrusions=audit_input_signal_intrusion(module, placed_devs, power_rails, ground_rails),
        bridge_span_violations=audit_bridge_chord_spans(module, placed_devs, power_rails, ground_rails),
        bias_colinearity_violations=audit_common_gate_bias_colinearity(
            module, placed_devs, power_rails, ground_rails
        ),
        switch_driver_violations=audit_switch_driver_adjacency(
            module, placed_devs, inst_map, power_rails, ground_rails
        ),
        outward_mirror_gates=audit_mirror_gate_orientation(
            module, placed_devs, power_rails, ground_rails, sym_pairs=sym_pairs
        ),
        signal_path_reversals=audit_signal_path_monotonicity(
            placed_devs, inst_map, signal_paths
        ),
        micro_geometry=(
            audit_micro_geometry(
                module, placed_devs, wire_segments, port_anchors or {}, power_rails, ground_rails
            )
            if wire_segments is not None
            else None
        ),
    )


__all__ = [
    "SemanticReadabilityReport",
    "audit_bridge_chord_spans",
    "audit_common_gate_bias_colinearity",
    "audit_dc_flow_monotonicity",
    "audit_input_signal_intrusion",
    "audit_intercolumn_bus_excess_bends",
    "audit_mirror_gate_orientation",
    "audit_semantic_readability",
    "audit_signal_path_monotonicity",
    "audit_switch_driver_adjacency",
    "find_passive_bridge_chains",
]
