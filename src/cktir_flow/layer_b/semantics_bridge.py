"""Layer B — Deterministic bridge from optional cktir Module.semantics to semantic-layout-plan-v3."""
from __future__ import annotations

import importlib
from collections.abc import Mapping, Sequence
from typing import Any

from .semantic_plan import SEMANTIC_PLAN_V3_SCHEMA

_SYMMETRIC_MOTIF_KINDS: frozenset[str] = frozenset({"diff_pair", "current_mirror", "cross_coupled_pair"})


def _known_refs_and_nets(module: Any) -> tuple[set[str], set[str], set[str]]:
    dev_refs = set(getattr(module, "devices", {}).keys())
    inst_refs = set(getattr(module, "instances", {}).keys())
    nets = set(getattr(module, "ports", {}).keys())
    for dev in getattr(module, "devices", {}).values():
        nets.update(getattr(dev, "pins", {}).values())
    for inst in getattr(module, "instances", {}).values():
        nets.update(getattr(inst, "pin_bindings", {}).values())
    return dev_refs, inst_refs, nets


def _load_fresh_semantics(module: Any) -> dict[str, Any]:
    raw_sem = getattr(module, "semantics", None)
    has_sem = isinstance(raw_sem, Mapping) and bool(raw_sem)
    constraints = getattr(module, "constraints", None)
    has_match = isinstance(constraints, Mapping) and bool(constraints.get("match"))
    hints = getattr(module, "hints", None)
    has_flow = isinstance(hints, Mapping) and bool(hints.get("flow"))
    if not (has_sem or has_match or has_flow):
        return {}
    try:
        sem_mod = importlib.import_module("cktir.semantics")
        synth_fn = getattr(sem_mod, "synthesize_semantics", None)
        filter_fn = getattr(sem_mod, "filter_fresh_semantics", None)
    except ImportError:
        synth_fn = filter_fn = None
    if callable(synth_fn):
        return synth_fn(module)
    if has_sem and callable(filter_fn):
        return filter_fn(module)
    return dict(raw_sem) if has_sem else {}


def seed_plan_from_semantics(module: Any) -> dict[str, Any] | None:
    """Translate fresh ``module.semantics`` into a validated anchor-free partial ``semantic-layout-plan-v3`` seed.

    Returns ``None`` when ``module`` carries no fresh semantics or runs on older ``cktir`` hosts
    without ``Module.semantics``.
    """
    sem = _load_fresh_semantics(module)
    if not sem:
        return None

    dev_refs, inst_refs, known_nets = _known_refs_and_nets(module)
    all_refs = dev_refs | inst_refs
    if not all_refs:
        return None
    ports_map = getattr(module, "ports", {}) or {}
    known_ports = set(ports_map.keys())

    # 1. Rails (disjoint power / ground / mid lists)
    rails_out: dict[str, list[str]] = {}
    used_rails: set[str] = set()
    raw_rails = sem.get("rails")
    if isinstance(raw_rails, Mapping):
        for rkey in ("power", "ground", "mid"):
            cleaned: list[str] = []
            for net in raw_rails.get(rkey) or ():
                n = str(net).strip()
                if n and n in known_nets and n not in used_rails and n not in cleaned:
                    cleaned.append(n)
                    used_rails.add(n)
            if cleaned:
                rails_out[rkey] = cleaned

    # 2. Symmetry pairs from symmetric motifs and matching groups
    sym_pairs: list[list[str]] = []
    seen_pairs: set[tuple[str, str]] = set()

    def _add_pair(a: str, b: str) -> None:
        if a == b or a not in all_refs or b not in all_refs:
            return
        key = (a, b) if a < b else (b, a)
        if key not in seen_pairs:
            seen_pairs.add(key)
            sym_pairs.append([a, b])

    for m in sem.get("motifs") or ():
        if not isinstance(m, Mapping):
            continue
        if str(m.get("kind") or "") in _SYMMETRIC_MOTIF_KINDS:
            devs = [str(d) for d in (m.get("devices") or ()) if str(d) in all_refs]
            if len(devs) >= 2:
                _add_pair(devs[0], devs[1])

    for grp in sem.get("matching") or ():
        if not isinstance(grp, Mapping):
            continue
        devs = [str(d) for d in (grp.get("devices") or ()) if str(d) in all_refs]
        for idx in range(0, len(devs) - 1, 2):
            _add_pair(devs[idx], devs[idx + 1])

    # 3. Functional groups from blocks
    groups_out: list[dict[str, Any]] = []
    for idx, blk in enumerate(sem.get("blocks") or ()):
        if not isinstance(blk, Mapping):
            continue
        gid = str(blk.get("id") or f"block_{idx}").strip()
        refs = [str(d) for d in (blk.get("devices") or ()) if str(d) in all_refs]
        if gid and refs:
            groups_out.append({"id": gid, "refs": refs, "order": idx})

    # 4. Left-to-right signal paths (ref chains >= 2) plus leading/trailing signal port sides
    rail_nets = set(used_rails) | {
        pn
        for pn, p in ports_map.items()
        if getattr(p, "direction", "") in ("power", "ground")
        or getattr(p, "category", "") in ("power", "ground")
    }
    signal_paths_out: list[list[str]] = []
    left_ports: list[str] = []
    right_ports: list[str] = []
    for sp in sem.get("signal_paths") or ():
        if not isinstance(sp, Mapping):
            continue
        raw_path = sp.get("path")
        if not isinstance(raw_path, Sequence) or isinstance(raw_path, (str, bytes)):
            continue
        tokens = [str(tok).strip() for tok in raw_path if str(tok).strip()]
        if not tokens:
            continue
        chain: list[str] = []
        for s in tokens:
            if s in all_refs and s not in chain:
                chain.append(s)
        if len(chain) >= 2:
            signal_paths_out.append(chain)
        if chain:
            p0 = tokens[0]
            if (
                p0 in known_ports
                and p0 not in rail_nets
                and getattr(ports_map.get(p0), "direction", "") != "out"
                and p0 not in right_ports
                and p0 not in left_ports
            ):
                left_ports.append(p0)
            p_last = tokens[-1]
            if (
                p_last in known_ports
                and p_last not in rail_nets
                and p_last != p0
                and getattr(ports_map.get(p_last), "direction", "") != "in"
                and p_last not in left_ports
                and p_last not in right_ports
            ):
                right_ports.append(p_last)
    port_sides_out: dict[str, list[str]] = {}
    if left_ports:
        port_sides_out["left"] = left_ports
    if right_ports:
        port_sides_out["right"] = right_ports

    # 5. Feedback nets
    feedback_nets: list[str] = []
    for fb in sem.get("feedback_nets") or ():
        if not isinstance(fb, Mapping):
            continue
        net = str(fb.get("net") or "").strip()
        if net and net in known_nets and net not in feedback_nets:
            feedback_nets.append(net)

    # If no actionable layout semantics were extracted, return None rather than a no-op plan
    if not (rails_out or sym_pairs or groups_out or signal_paths_out or feedback_nets or port_sides_out):
        return None

    # Emit an anchor-free constraint seed (no synthetic coordinates overriding native placement)
    plan: dict[str, Any] = {
        "schema": SEMANTIC_PLAN_V3_SCHEMA,
        "partial": True,
        "placements": [],
    }
    if sym_pairs:
        plan["symmetry_pairs"] = sym_pairs
    if groups_out:
        plan["groups"] = groups_out
    if rails_out:
        plan["rails"] = rails_out
    if signal_paths_out:
        plan["signal_paths"] = signal_paths_out
    if port_sides_out:
        plan["port_sides"] = port_sides_out
    if feedback_nets:
        plan["net_hints"] = {"feedback_nets": feedback_nets}
    return plan


__all__ = ["seed_plan_from_semantics"]
