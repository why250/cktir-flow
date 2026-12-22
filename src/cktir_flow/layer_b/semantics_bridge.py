"""Layer B — Deterministic bridge from optional cktir Module.semantics to semantic-layout-plan-v3."""
from __future__ import annotations

import importlib
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

from .semantic_plan import SEMANTIC_PLAN_V3_SCHEMA, SemanticGroup, SemanticLayoutPlan

_SYMMETRIC_MOTIF_KINDS: frozenset[str] = frozenset({"diff_pair", "current_mirror", "cross_coupled_pair"})
_ACTIVE_DEVICE_KINDS: frozenset[str] = frozenset({"nmos", "pmos", "npn", "pnp", "jfet", "mesfet"})
_PASSIVE_TIE_KINDS: frozenset[str] = frozenset({"res", "cap", "ind", "diode"})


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
    constraints, hints = getattr(module, "constraints", None), getattr(module, "hints", None)
    if not (has_sem or (isinstance(constraints, Mapping) and bool(constraints.get("match"))) or (isinstance(hints, Mapping) and bool(hints.get("flow")))):
        return {}
    try:
        sem_mod = importlib.import_module("cktir.semantics")
        synth_fn, filter_fn = getattr(sem_mod, "synthesize_semantics", None), getattr(sem_mod, "filter_fresh_semantics", None)
    except ImportError:
        synth_fn = filter_fn = None
    if callable(synth_fn):
        return synth_fn(module)
    if has_sem and callable(filter_fn):
        return filter_fn(module)
    return dict(raw_sem) if has_sem else {}


def _is_auxiliary_tie_block(devices_map: Mapping[str, Any], refs: list[str], rail_nets: set[str]) -> bool:
    if not refs:
        return True
    for r in refs:
        dev = devices_map.get(r)
        if dev is None or getattr(dev, "kind", "") not in _PASSIVE_TIE_KINDS:
            return False
        sig = {str(n) for p, n in (getattr(dev, "pins", {}) or {}).items() if str(p).upper() not in {"B", "SUB", "DNW", "ISO"}}
        if not sig or not (sig <= rail_nets):
            return False
    return True


def seed_plan_from_semantics(module: Any) -> dict[str, Any] | None:
    """Translate fresh ``module.semantics`` into a validated anchor-free partial ``semantic-layout-plan-v3`` seed."""
    sem = _load_fresh_semantics(module)
    if not sem:
        return None
    dev_refs, inst_refs, known_nets = _known_refs_and_nets(module)
    all_refs = dev_refs | inst_refs
    if not all_refs:
        return None
    ports_map, devices_map = getattr(module, "ports", {}) or {}, getattr(module, "devices", {}) or {}
    known_ports = set(ports_map.keys())

    # 1. Rails (disjoint power / ground / mid lists)
    rails_out: dict[str, list[str]] = {}
    used_rails: set[str] = set()
    if isinstance(raw_rails := sem.get("rails"), Mapping):
        for rkey in ("power", "ground", "mid"):
            cleaned = [n for net in (raw_rails.get(rkey) or ()) if (n := str(net).strip()) and n in known_nets and n not in used_rails]
            dedup = list(dict.fromkeys(cleaned))
            if dedup:
                rails_out[rkey] = dedup
                used_rails.update(dedup)

    # 2. Symmetry pairs from symmetric motifs and 2-device active transistor matching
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
        if isinstance(m, Mapping) and str(m.get("kind") or "") in _SYMMETRIC_MOTIF_KINDS:
            devs = [str(d) for d in (m.get("devices") or ()) if str(d) in all_refs]
            if len(devs) >= 2:
                _add_pair(devs[0], devs[1])
    for grp in sem.get("matching") or ():
        if isinstance(grp, Mapping):
            devs = [str(d) for d in (grp.get("devices") or ()) if str(d) in all_refs]
            if len(devs) == 2 and all(d in devices_map and getattr(devices_map[d], "kind", "") in _ACTIVE_DEVICE_KINDS for d in devs):
                _add_pair(devs[0], devs[1])

    # 3. Functional groups (omit purely passive networks & rail-only well-tie blocks)
    rail_nets = set(used_rails) | {pn for pn, p in ports_map.items() if getattr(p, "direction", "") in ("power", "ground") or getattr(p, "category", "") in ("power", "ground")}
    is_purely_passive = bool(dev_refs) and not inst_refs and all(getattr(d, "kind", "") not in _ACTIVE_DEVICE_KINDS for d in devices_map.values())
    groups_out: list[dict[str, Any]] = []
    if not is_purely_passive:
        for idx, blk in enumerate(sem.get("blocks") or ()):
            if isinstance(blk, Mapping):
                gid = str(blk.get("id") or f"block_{idx}").strip()
                refs = [str(d) for d in (blk.get("devices") or ()) if str(d) in all_refs]
                if gid and refs and not _is_auxiliary_tie_block(devices_map, refs, rail_nets):
                    groups_out.append({"id": gid, "refs": refs, "order": len(groups_out)})

    # 4. Left-to-right signal paths & port sides
    signal_paths_out: list[list[str]] = []
    left_ports: list[str] = []
    right_ports: list[str] = []
    for sp in sem.get("signal_paths") or ():
        if not isinstance(sp, Mapping) or not isinstance(raw_path := sp.get("path"), Sequence) or isinstance(raw_path, (str, bytes)):
            continue
        tokens = [str(tok).strip() for tok in raw_path if str(tok).strip()]
        chain = list(dict.fromkeys(s for s in tokens if s in all_refs))
        if len(chain) >= 2:
            signal_paths_out.append(chain)
        if chain and tokens:
            p0, p_last = tokens[0], tokens[-1]
            if p0 in known_ports and p0 not in rail_nets and getattr(ports_map.get(p0), "direction", "") != "out" and p0 not in right_ports and p0 not in left_ports:
                left_ports.append(p0)
            if p_last in known_ports and p_last not in rail_nets and p_last != p0 and getattr(ports_map.get(p_last), "direction", "") != "in" and p_last not in left_ports and p_last not in right_ports:
                right_ports.append(p_last)
    port_sides_out = {k: v for k, v in (("left", left_ports), ("right", right_ports)) if v}

    # 5. Feedback nets
    feedback_nets = list(dict.fromkeys(n for fb in (sem.get("feedback_nets") or ()) if isinstance(fb, Mapping) and (n := str(fb.get("net") or "").strip()) and n in known_nets))

    if not (rails_out or sym_pairs or groups_out or signal_paths_out or feedback_nets or port_sides_out):
        return None
    plan: dict[str, Any] = {"schema": SEMANTIC_PLAN_V3_SCHEMA, "partial": True, "placements": []}
    for k, v in (("symmetry_pairs", sym_pairs), ("groups", groups_out), ("rails", rails_out), ("signal_paths", signal_paths_out), ("port_sides", port_sides_out)):
        if v:
            plan[k] = v
    if feedback_nets:
        plan["net_hints"] = {"feedback_nets": feedback_nets}
    return plan


def project_plan_to_core_module(plan: SemanticLayoutPlan, core_mod: Any) -> SemanticLayoutPlan:
    """Filter an anchor-free SemanticLayoutPlan to refs/nets present in ``core_mod``."""
    vrefs = set(getattr(core_mod, "devices", {}).keys()) | set(getattr(core_mod, "instances", {}).keys())
    vports = set(getattr(core_mod, "ports", {}).keys())
    return replace(
        plan,
        symmetry_pairs=tuple((a, b) for a, b in plan.symmetry_pairs if a in vrefs and b in vrefs),
        groups=tuple(SemanticGroup(id=g.id, refs=tuple(r for r in g.refs if r in vrefs), order=g.order) for g in plan.groups if any(r in vrefs for r in g.refs)),
        signal_paths=tuple(c for sp in plan.signal_paths if len(c := tuple(r for r in sp if r in vrefs)) >= 2),
        port_sides=tuple((side, tuple(p for p in ps if p in vports)) for side, ps in plan.port_sides if any(p in vports for p in ps)),
    )


__all__ = ["project_plan_to_core_module", "seed_plan_from_semantics"]
