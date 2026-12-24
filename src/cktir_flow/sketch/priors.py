"""Deterministic synthesis priors extracted from CktIR motifs and netlist topology."""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from cktir.model import Module
from cktir.motifs import classify_rails, detect_motifs

_BIAS_TOKENS = ("bias", "vb", "ib", "vref", "vcm", "clk", "rst", "en")


def _classify_port_role(
    pname: str, pdir: str, power_rails: set[str], ground_rails: set[str], tier3: set[str],
) -> str:
    if pname in power_rails or pname in ground_rails:
        return "rail"
    if pdir == "out":
        return "signal_out"
    low = pname.lower()
    if pname in tier3 or any(tok in low for tok in _BIAS_TOKENS):
        return "bias_in"
    return "signal_in"


def extract_synthesis_priors(module: Module, *, high_fanout_threshold: int = 8) -> dict[str, Any]:
    """Build a compact, coordinate-free structural prior dict for sketch synthesis."""
    power_rails, ground_rails = classify_rails(module)
    rails = power_rails | ground_rails
    motifs = detect_motifs(module)

    net_refs: dict[str, set[str]] = defaultdict(set)
    tier2_ties: list[list[str]] = []
    for ref, dev in sorted(module.devices.items()):
        pin_by_net: dict[str, list[str]] = defaultdict(list)
        for pin_name, net in dev.pins.items():
            if not net or net in rails:
                continue
            net_refs[net].add(ref)
            pin_by_net[net].append(pin_name)
        for net, pnames in sorted(pin_by_net.items()):
            if len(pnames) >= 2:
                tier2_ties.append([ref, net, *sorted(pnames)])

    tier3_stubs = {
        net for net, refs in net_refs.items()
        if len(refs) >= high_fanout_threshold or any(tok in net.lower() for tok in _BIAS_TOKENS)
    }
    tier1_signal = {net for net in net_refs if net not in tier3_stubs}

    port_roles = {
        pname: _classify_port_role(pname, str(getattr(pdef, "direction", pdef)), power_rails, ground_rails, tier3_stubs)
        for pname, pdef in sorted(module.ports.items())
    }
    motif_rows = [
        {
            "kind": str(getattr(m, "kind", getattr(m, "motif_type", type(m).__name__))),
            "devices": sorted(str(d) for d in getattr(m, "devices", ())),
        }
        for m in motifs
    ]
    return {
        "module_name": module.name,
        "device_count": len(module.devices),
        "rails": {"power": sorted(power_rails), "ground": sorted(ground_rails)},
        "motifs": motif_rows,
        "visual_tiers": {
            "tier1_signal": sorted(tier1_signal),
            "tier2_micro_ties": tier2_ties,
            "tier3_stub": sorted(tier3_stubs),
        },
        "ports": port_roles,
        "signal_adjacency": {net: sorted(refs) for net, refs in sorted(net_refs.items())},
    }
