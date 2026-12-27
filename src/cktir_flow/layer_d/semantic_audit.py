"""Layer D — Semantic readability & universal circuit aesthetic audits."""
from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from cktir.model import Device, Module

from .micro_geometry_audit import MicroGeometryAuditReport, audit_micro_geometry


class _SymbolLike(Protocol):
    bbox: tuple[float, float, float, float]
    pins: Mapping[str, tuple[float, float]]

def symbol_center_xy(sym: _SymbolLike) -> tuple[float, float]:
    return ((sym.bbox[0] + sym.bbox[2]) / 2.0, (sym.bbox[1] + sym.bbox[3]) / 2.0)

_INPUT_PORT_PREFIXES = ("VIN", "VIP", "IN", "CLK")
_BIAS_PORT_PREFIXES = ("VB", "IB", "BIAS", "VREF", "IREF")
_SINK_PINS = frozenset({"D", "N", "MINUS", "NEG", "C", "K", "2"})
_PASSIVE_KINDS = frozenset({"res", "cap", "ind", "diode"})
_SWITCH_KINDS = frozenset({"vswitch", "switch"})

@dataclass(frozen=True)
class SemanticReadabilityReport:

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
        return len(self.bridge_span_violations) + len(self.bias_colinearity_violations) + len(self.switch_driver_violations) + len(self.outward_mirror_gates)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"passed": self.passed, "dc_inversions": [list(p) for p in self.dc_inversions], "input_intrusions": list(self.input_intrusions), "bridge_span_violations": list(self.bridge_span_violations), "bias_colinearity_violations": [{"net": n, "refs": list(rs)} for n, rs in self.bias_colinearity_violations], "switch_driver_violations": [list(p) for p in self.switch_driver_violations], "outward_mirror_gates": list(self.outward_mirror_gates), "signal_path_reversals": [list(p) for p in self.signal_path_reversals], "aesthetic_warning_count": self.aesthetic_warning_count}
        if self.micro_geometry is not None:
            d["micro_geometry"] = self.micro_geometry.to_dict()
        return d

def _is_primary_input(name: str, direction: str, rails: set[str]) -> bool:
    if name in rails or any(name.upper().startswith(p) for p in _BIAS_PORT_PREFIXES):
        return False
    return direction == "in" or any(name.upper().startswith(p) for p in _INPUT_PORT_PREFIXES)

def _is_vdd_src(dev: Device, p_rails: set[str]) -> bool:
    k = dev.kind.lower()
    return any(dev.pins.get(p) in p_rails for p in ("P", "PLUS", "POS", "1")) if k == "isrc" else (k == "pmos" and dev.pins.get("S") in p_rails and dev.pins.get("D") not in p_rails)

def _is_vss_sink(dev: Device, g_rails: set[str]) -> bool:
    k = dev.kind.lower()
    return any(dev.pins.get(p) in g_rails for p in ("N", "MINUS", "NEG", "2")) if k == "isrc" else (k == "nmos" and dev.pins.get("S") in g_rails and dev.pins.get("D") not in g_rails)

def audit_dc_flow_monotonicity(
    module: Module, placed_devs: Mapping[str, _SymbolLike], power_rails: Collection[str],
    ground_rails: Collection[str], *, y_tolerance: float = 20.0,
) -> tuple[tuple[str, str], ...]:
    p_rails, g_rails = set(power_rails), set(ground_rails)
    all_rails = p_rails | g_rails
    inversions: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    sorted_refs = sorted(placed_devs)
    for ref_u in sorted_refs:
        dev_u = module.devices.get(ref_u)
        if dev_u is None:
            continue
        _, cy_u = symbol_center_xy(placed_devs[ref_u])
        ku = dev_u.kind.lower()
        if ku == "isrc" and _is_vdd_src(dev_u, p_rails):
            out_nets = {n for p, n in dev_u.pins.items() if n not in all_rails and p.upper() in _SINK_PINS} or {
                n for n in dev_u.pins.values() if n not in all_rails
            }
            for ref_v in sorted_refs:
                dev_v = module.devices.get(ref_v)
                if (ref_v != ref_u and dev_v and dev_v.kind.lower() == "pmos" and dev_v.pins.get("S") in out_nets
                        and cy_u > symbol_center_xy(placed_devs[ref_v])[1] + y_tolerance and (ref_u, ref_v) not in seen):
                        seen.add((ref_u, ref_v))
                        inversions.append((ref_u, ref_v))
        if ku == "pmos" and (d_net := dev_u.pins.get("D")) and d_net not in all_rails:
            for ref_v in sorted_refs:
                dev_v = module.devices.get(ref_v)
                if (ref_v != ref_u and dev_v and _is_vss_sink(dev_v, g_rails) and dev_v.pins.get("D") == d_net
                        and cy_u > symbol_center_xy(placed_devs[ref_v])[1] + y_tolerance and (ref_u, ref_v) not in seen):
                        seen.add((ref_u, ref_v))
                        inversions.append((ref_u, ref_v))
    return tuple(inversions)

def audit_input_signal_intrusion(
    module: Module, placed_devs: Mapping[str, _SymbolLike], power_rails: Collection[str],
    ground_rails: Collection[str], *, x_tolerance: float = 40.0,
) -> tuple[str, ...]:
    all_rails = set(power_rails) | set(ground_rails)
    in_ports = {n for n, p in module.ports.items() if _is_primary_input(n, getattr(p, "direction", "inout"), all_rails)}
    input_devs = {r for r, d in module.devices.items() if r in placed_devs and any(n in in_ports for n in d.pins.values())}
    if not input_devs:
        return ()
    stage_nets = {n for r in input_devs for p, n in module.devices[r].pins.items() if n not in all_rails and p.upper() in {"S", "D", "P", "N"}}
    in_sources = {module.devices[r].pins.get("S") for r in input_devs if module.devices[r].pins.get("S") not in all_rails}
    min_in_x = min(symbol_center_xy(placed_devs[r])[0] for r in input_devs)
    return tuple(
        r for r in sorted(placed_devs)
        if r not in input_devs and (dev := module.devices.get(r)) is not None
        and symbol_center_xy(placed_devs[r])[0] < min_in_x - x_tolerance
        and (not any(n in stage_nets for n in dev.pins.values()) or not any(n in in_sources for n in dev.pins.values()))
    )

def find_passive_bridge_chains(module: Module, all_rails: set[str]) -> list[tuple[tuple[str, ...], str, str]]:
    net_devs: dict[str, set[str]] = defaultdict(set)
    passive_ends: dict[str, tuple[str, str]] = {}
    for ref, dev in module.devices.items():
        for net in dev.pins.values():
            if net:
                net_devs[net].add(ref)
        if dev.kind.lower() in _PASSIVE_KINDS:
            nets = [n for n in dev.pins.values() if n]
            if len(nets) == 2 and nets[0] != nets[1] and nets[0] not in all_rails and nets[1] not in all_rails:
                passive_ends[ref] = (nets[0], nets[1])
    if not passive_ends:
        return []
    ports = set(module.ports)
    series_nodes = {n for n, rs in net_devs.items() if n not in all_rails and n not in ports and len(rs) == 2 and all(r in passive_ends for r in rs)}
    visited: set[str] = set()
    chains: list[tuple[tuple[str, ...], str, str]] = []
    for start in sorted(passive_ends):
        if start in visited:
            continue
        stack, comp = [start], set()
        while stack:
            cur = stack.pop()
            if cur in comp:
                continue
            comp.add(cur)
            stack.extend(nxt for net in passive_ends[cur] if net in series_nodes for nxt in net_devs[net] if nxt not in comp)
        visited.update(comp)
        ext = [net for r in comp for net in passive_ends[r] if net not in series_nodes]
        if len(ext) == 2 and ext[0] != ext[1]:
            chains.append((tuple(sorted(comp)), ext[0], ext[1]))
    return chains

def audit_bridge_chord_spans(
    module: Module, placed_devs: Mapping[str, _SymbolLike], power_rails: Collection[str],
    ground_rails: Collection[str], *, x_tolerance: float = 80.0,
) -> tuple[str, ...]:
    all_rails = set(power_rails) | set(ground_rails)
    chains = find_passive_bridge_chains(module, all_rails)
    if not chains:
        return ()
    anchor_xs: dict[str, list[float]] = defaultdict(list)
    for ref, sym in placed_devs.items():
        if (dev := module.devices.get(ref)) and dev.kind.lower() not in _PASSIVE_KINDS:
            cx, _ = symbol_center_xy(sym)
            for net in dev.pins.values():
                if net and net not in all_rails:
                    anchor_xs[net].append(cx)
    viols: set[str] = set()
    for refs, na, nb in chains:
        xa, xb = anchor_xs.get(na), anchor_xs.get(nb)
        if xa and xb:
            lo, hi = min(min(xa), min(xb)) - x_tolerance, max(max(xa), max(xb)) + x_tolerance
            viols.update(r for r in refs if r in placed_devs and not (lo <= symbol_center_xy(placed_devs[r])[0] <= hi))
    return tuple(sorted(viols))

def audit_common_gate_bias_colinearity(
    module: Module, placed_devs: Mapping[str, _SymbolLike], power_rails: Collection[str],
    ground_rails: Collection[str], *, band_height: float = 340.0, y_tolerance: float = 60.0,
) -> tuple[tuple[str, tuple[str, ...]], ...]:
    p_rails, g_rails = set(power_rails), set(ground_rails)
    all_rails = p_rails | g_rails
    in_ports = {n for n, p in module.ports.items() if _is_primary_input(n, getattr(p, "direction", "inout"), all_rails)}
    groups: dict[tuple[str, str], list[tuple[str, float]]] = defaultdict(list)
    for ref in sorted(placed_devs):
        dev = module.devices.get(ref)
        if dev is None or (k := dev.kind.lower()) not in ("nmos", "pmos"):
            continue
        gn, sn = dev.pins.get("G", ""), dev.pins.get("S", "")
        if gn and gn not in all_rails and gn not in in_ports and ((k == "pmos" and sn in p_rails) or (k == "nmos" and sn in g_rails)):
            groups[(gn, k)].append((ref, symbol_center_xy(placed_devs[ref])[1]))
    viols: list[tuple[str, tuple[str, ...]]] = []
    for (gn, _k), items in sorted(groups.items()):
        if len(items) < 2:
            continue
        by_y = sorted(items, key=lambda kv: kv[1])
        bands: list[list[tuple[str, float]]] = [[by_y[0]]]
        for it in by_y[1:]:
            (bands.append([it]) if it[1] - bands[-1][-1][1] > band_height else bands[-1].append(it))
        viols.extend((gn, tuple(sorted(r for r, _ in b))) for b in bands if len(b) >= 2 and b[-1][1] - b[0][1] > y_tolerance)
    return tuple(viols)

def audit_switch_driver_adjacency(
    module: Module, placed_devs: Mapping[str, _SymbolLike], placed_insts: Mapping[str, _SymbolLike],
    power_rails: Collection[str], ground_rails: Collection[str], *, max_distance: float = 1100.0,
) -> tuple[tuple[str, str], ...]:
    if not placed_insts:
        return ()
    all_rails = set(power_rails) | set(ground_rails)
    driven: dict[str, list[str]] = defaultdict(list)
    for iref, inst in module.instances.items():
        if iref in placed_insts:
            for pn, net in inst.pin_bindings.items():
                if net and net not in all_rails and (pn.upper() in {"Y", "Q", "OUT", "VOUT", "ZN", "Z"} or "OUT" in pn.upper()):
                    driven[net].append(iref)
    viols: list[tuple[str, str]] = []
    for ref in sorted(placed_devs):
        dev = module.devices.get(ref)
        if dev is None or dev.kind.lower() not in _SWITCH_KINDS:
            continue
        sx, sy = symbol_center_xy(placed_devs[ref])
        for cnet in sorted({n for p, n in dev.pins.items() if p.upper() in {"CP", "CN", "G", "CTRL"} and n in driven}):
            iref, dist = min(((ir, math.hypot(sx - symbol_center_xy(placed_insts[ir])[0], sy - symbol_center_xy(placed_insts[ir])[1])) for ir in driven[cnet]), key=lambda kv: kv[1])
            if dist > max_distance:
                viols.append((ref, f"inst:{iref}"))
    return tuple(viols)

def audit_signal_path_monotonicity(placed_devs: Mapping[str, _SymbolLike], placed_insts: Mapping[str, _SymbolLike], signal_paths: Sequence[Sequence[str]], *, x_tolerance: float = 20.0) -> tuple[tuple[str, str], ...]:
    reversals, seen = [], set()
    for path in signal_paths:
        for u, v in zip(path, path[1:], strict=False):
            su, sv = placed_devs.get(u) or placed_insts.get(u), placed_devs.get(v) or placed_insts.get(v)
            if su and sv and symbol_center_xy(su)[0] > symbol_center_xy(sv)[0] + x_tolerance and (u, v) not in seen:
                seen.add((u, v))
                reversals.append((u, v))
    return tuple(reversals)

def audit_semantic_readability(
    module: Module, placed_devs: Mapping[str, _SymbolLike], power_rails: Collection[str],
    ground_rails: Collection[str], *, placed_insts: Mapping[str, _SymbolLike] = (),
    sym_pairs: Sequence[tuple[str, str]] = (), signal_paths: Sequence[Sequence[str]] = (),
    wire_segments: Sequence[tuple[float, float, float, float]] | None = None,
    port_anchors: Mapping[str, tuple[float, float]] | None = None,
) -> SemanticReadabilityReport:
    inst_map: Mapping[str, _SymbolLike] = dict(placed_insts) if placed_insts else {}
    mg = audit_micro_geometry(module, placed_devs, wire_segments, port_anchors or {}, power_rails, ground_rails) if wire_segments is not None else None
    return SemanticReadabilityReport(
        audit_dc_flow_monotonicity(module, placed_devs, power_rails, ground_rails),
        audit_input_signal_intrusion(module, placed_devs, power_rails, ground_rails),
        audit_bridge_chord_spans(module, placed_devs, power_rails, ground_rails),
        audit_common_gate_bias_colinearity(module, placed_devs, power_rails, ground_rails),
        audit_switch_driver_adjacency(module, placed_devs, inst_map, power_rails, ground_rails),
        (), audit_signal_path_monotonicity(placed_devs, inst_map, signal_paths), mg,
    )

__all__ = ["SemanticReadabilityReport", "audit_bridge_chord_spans", "audit_common_gate_bias_colinearity", "audit_dc_flow_monotonicity", "audit_input_signal_intrusion", "audit_semantic_readability", "audit_signal_path_monotonicity", "audit_switch_driver_adjacency", "find_passive_bridge_chains"]
