"""Deterministic synthesis priors extracted from CktIR motifs, signal graph, and visual tiers."""
from __future__ import annotations

from typing import Any

from cktir.model import Module
from cktir.motifs import classify_rails, detect_motifs
from cktir.schematic.api import classify_visual_nets
from cktir.semantics import build_signal_graph


def _classify_port_role(
    pname: str, pdir: str, power_rails: set[str], ground_rails: set[str], tier3: frozenset[str],
) -> str:
    if pname in power_rails or pname in ground_rails:
        return "rail"
    if pdir == "out":
        return "signal_out"
    low = pname.lower()
    if pname in tier3 or any(tok in low for tok in ("bias", "vb", "ib", "vref", "vcm")):
        return "bias_in"
    return "signal_in"


def extract_synthesis_priors(module: Module) -> dict[str, Any]:
    """Build a compact, coordinate-free structural prior dict for sketch synthesis."""
    power_rails, ground_rails = classify_rails(module)
    motifs = detect_motifs(module)
    sig_graph = build_signal_graph(module)
    tiers = classify_visual_nets(module)

    port_roles = {
        pname: _classify_port_role(pname, str(getattr(pdef, "direction", pdef)), power_rails, ground_rails, tiers.tier3_stub_nets)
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
            "tier1_signal": sorted(tiers.tier1_signal_nets),
            "tier2_micro_ties": [list(t) for t in tiers.tier2_micro_ties],
            "tier3_stub": sorted(tiers.tier3_stub_nets),
        },
        "ports": port_roles,
        "signal_adjacency": {
            net: sorted(refs) for net, refs in sorted(sig_graph.net_refs.items())
        },
    }
