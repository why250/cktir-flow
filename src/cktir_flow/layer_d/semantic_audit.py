"""Layer D — Semantic readability audits (DC VDD-to-VSS monotonicity & input signal-flow intrusion)."""
from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Any

from cktir.model import Device, Module

from ..layer_a.primitives import SymbolRender

_INPUT_PORT_PREFIXES: tuple[str, ...] = ("VIN", "VIP", "IN", "CLK")
_BIAS_PORT_PREFIXES: tuple[str, ...] = ("VB", "IB", "BIAS", "VREF", "IREF")
_SUPPLY_PIN_NAMES: frozenset[str] = frozenset({"S", "P", "PLUS", "POS", "E", "A"})
_SINK_PIN_NAMES: frozenset[str] = frozenset({"D", "N", "MINUS", "NEG", "C", "K"})


@dataclass(frozen=True)
class SemanticReadabilityReport:
    """Structured semantic readability audit for a compiled flat schematic."""

    dc_inversions: tuple[tuple[str, str], ...] = ()
    input_intrusions: tuple[str, ...] = ()

    @property
    def passed(self) -> bool:
        return not self.dc_inversions and not self.input_intrusions

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "dc_inversions": [list(pair) for pair in self.dc_inversions],
            "input_intrusions": list(self.input_intrusions),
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


def _device_tied_to_rail(dev: Device, rails: set[str]) -> bool:
    return any(net in rails for net in dev.pins.values())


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
    """Detect direct VDD-to-VSS DC conduction inversions where an upstream device sits below its downstream load.

    Checks two canonical analog DC conduction edges (non-rail shared interior nets):
    1. Tail current source (`isrc` tied to `VDD`) feeding a PMOS differential pair source (`S`).
    2. PMOS transistor (`D`) directly driving an NMOS active load (`D`) tied to `VSS` on a shared net
       where the PMOS is not diode-connected and sits on a strictly lower Y coordinate (`cy_pmos > cy_nmos`).
    """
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

        # Rule 1: VDD-tied current source feeding a PMOS source (tail node) must sit above the PMOS
        if kind_u == "isrc" and _is_vdd_source_device(dev_u, p_rails):
            out_nets = {net for pin, net in dev_u.pins.items() if net not in all_rails and pin.upper() in _SINK_PIN_NAMES | {"2", "N", "MINUS"}}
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

        # Rule 2: PMOS drain directly feeding a VSS-tied NMOS drain must sit above the NMOS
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

    # Allow devices sharing a direct source/drain net with the input stage (e.g. coaxial tail/active load)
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
            # Exclude coaxial tail sources or loads that belong directly to the input stage column
            if not any(net in input_stage_nets for net in dev.pins.values()):
                intruders.append(ref)
            else:
                # Even if sharing an interior net (e.g. output stage gate driven by diff-pair drain),
                # a device sitting strictly left of the input pair is still an intrusion unless it is
                # a tail source tied to S of the input pair.
                in_sources = {
                    module.devices[r].pins.get("S")
                    for r in input_devs
                    if module.devices[r].pins.get("S") not in all_rails
                }
                if not any(net in in_sources for net in dev.pins.values()):
                    intruders.append(ref)

    return tuple(intruders)


def audit_semantic_readability(
    module: Module,
    placed_devs: Mapping[str, SymbolRender],
    power_rails: Collection[str],
    ground_rails: Collection[str],
) -> SemanticReadabilityReport:
    """Run DC conduction monotonicity and input signal-flow intrusion audits."""
    return SemanticReadabilityReport(
        dc_inversions=audit_dc_flow_monotonicity(module, placed_devs, power_rails, ground_rails),
        input_intrusions=audit_input_signal_intrusion(module, placed_devs, power_rails, ground_rails),
    )


__all__ = [
    "SemanticReadabilityReport",
    "audit_dc_flow_monotonicity",
    "audit_input_signal_intrusion",
    "audit_semantic_readability",
]
