"""Deterministic synthesis priors extracted from CktIR motifs and netlist topology."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict
from typing import Any

from cktir.model import Module
from cktir.motifs import classify_rails, detect_motifs

from ..layer_a.bus import fold_module_arrays
from .semantic_ops import SUPPORTED_SEMANTIC_ACTIONS

_BIAS_TOKENS = ("bias", "vb", "ib", "vref", "vcm", "clk", "rst", "en")
_PASSIVE_KINDS = frozenset({"res", "r", "cap", "c", "ind", "l"})
_PASSIVE_VALUE_KEYS = ("value", "r", "c", "l")
_SEMANTIC_KEYS = ("rails", "blocks", "signal_paths", "feedback_nets", "matching", "intent_notes")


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


def _device_primary_value(kind: str, params: dict[str, Any]) -> str:
    if kind.lower() not in _PASSIVE_KINDS:
        return ""
    for key in _PASSIVE_VALUE_KEYS:
        if key in params and str(params[key]).strip():
            return str(params[key]).strip()
    return ""


def extract_synthesis_priors(module: Module, *, high_fanout_threshold: int = 8) -> dict[str, Any]:
    """Build a compact, coordinate-free structural prior dict for sketch synthesis."""
    module = fold_module_arrays(module)
    power_rails, ground_rails = classify_rails(module)
    rails = power_rails | ground_rails
    motifs = detect_motifs(module)

    net_refs: dict[str, set[str]] = defaultdict(set)
    fallback_tier2: list[list[str]] = []
    devices_map: dict[str, dict[str, Any]] = {}
    for ref, dev in sorted(module.devices.items()):
        devices_map[ref] = {
            "kind": str(dev.kind),
            "pins": dict(dev.pins),
            "value": _device_primary_value(str(dev.kind), dev.params or {}),
        }
        pin_by_net: dict[str, list[str]] = defaultdict(list)
        for pin_name, net in dev.pins.items():
            if not net or net in rails:
                continue
            net_refs[net].add(ref)
            pin_by_net[net].append(pin_name)
        for net, pnames in sorted(pin_by_net.items()):
            if len(pnames) >= 2:
                fallback_tier2.append([ref, net, *sorted(pnames)])

    try:
        from cktir.schematic.api import classify_visual_nets

        vt = classify_visual_nets(module, high_fanout_threshold=high_fanout_threshold)
        tier1_signal = set(vt.tier1_signal_nets)
        tier2_ties = [list(t) for t in vt.tier2_micro_ties]
        tier3_stubs = set(vt.tier3_stub_nets)
    except ImportError:
        tier3_stubs = {
            net for net, refs in net_refs.items()
            if len(refs) >= high_fanout_threshold or any(tok in net.lower() for tok in _BIAS_TOKENS)
        }
        tier1_signal = {net for net in net_refs if net not in tier3_stubs}
        tier2_ties = fallback_tier2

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
    raw_sem = getattr(module, "semantics", None) or {}
    semantics = {k: raw_sem[k] for k in _SEMANTIC_KEYS if isinstance(raw_sem, dict) and raw_sem.get(k)}
    return {
        "module_name": module.name,
        "device_count": len(module.devices),
        "devices": devices_map,
        "instances": {
            name: {"module_name": str(inst.module_name), "pins": dict(inst.pin_bindings)}
            for name, inst in sorted(module.instances.items())
        },
        "arrays": {
            "device_arrays": [str(a.raw_ref) for a in (getattr(module, "device_arrays", ()) or ())],
            "instance_arrays": [str(a.raw_name) for a in (getattr(module, "instance_arrays", ()) or ())],
            "port_buses": [str(b.raw_name) for b in (getattr(module, "port_buses", ()) or ())],
        },
        "rails": {"power": sorted(power_rails), "ground": sorted(ground_rails)},
        "layout_hints": {
            "rail_frame": "dual_rail" if (power_rails and ground_rails and sum(1 for d in module.devices.values() if any(n in ground_rails for n in d.pins.values())) >= 3) else "top_rail_local_gnd",
            "prefer_inline_route_labels": True,
        },
        "motifs": motif_rows,
        "visual_tiers": {
            "tier1_signal": sorted(tier1_signal),
            "tier2_micro_ties": tier2_ties,
            "tier3_stub": sorted(tier3_stubs),
        },
        "ports": port_roles,
        "required_port_stubs": sorted(p for p, role in port_roles.items() if role != "rail" and p in net_refs),
        "signal_adjacency": {net: sorted(refs) for net, refs in sorted(net_refs.items())},
        "semantics": semantics,
    }


def build_seed_sketch_prior(
    module: Module,
    *,
    use_seed_skeleton: bool = True,
    min_elements: int = 8,
    use_cktir_semantics: bool = False,
) -> dict[str, Any] | None:
    """Build an optional editable Turn-0 SketchSpec skeleton via auto_sketch for >= min_elements."""
    if not use_seed_skeleton:
        return None
    folded = fold_module_arrays(module)
    elem_count = len(folded.devices) + len(folded.instances)
    if elem_count < min_elements:
        return None
    from .auto_sketch import build_auto_sketch_spec

    spec = build_auto_sketch_spec(folded, use_cktir_semantics=use_cktir_semantics)
    payload = asdict(spec)
    payload["_seed_meta"] = {
        "source": "auto_sketch",
        "element_count": elem_count,
        "editable": True,
        "supported_semantic_actions": list(SUPPORTED_SEMANTIC_ACTIONS),
    }
    return payload
