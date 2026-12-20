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
    if not isinstance(raw_sem, Mapping) or not raw_sem:
        return {}
    try:
        sem_mod = importlib.import_module("cktir.semantics")
        filter_fn = getattr(sem_mod, "filter_fresh_semantics", None)
    except ImportError:
        filter_fn = None
    if callable(filter_fn):
        return filter_fn(module)
    return dict(raw_sem)


def _device_tier(module: Any, ref: str) -> float:
    dev = getattr(module, "devices", {}).get(ref)
    if dev is not None and getattr(dev, "kind", "") == "pmos":
        return 0.0
    return 1.0


def seed_plan_from_semantics(module: Any) -> dict[str, Any] | None:
    """Translate fresh ``module.semantics`` into a validated partial ``semantic-layout-plan-v3`` seed.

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

    # 4. Left-to-right signal paths (device/instance ref chains with >= 2 refs)
    signal_paths_out: list[list[str]] = []
    for sp in sem.get("signal_paths") or ():
        if not isinstance(sp, Mapping):
            continue
        raw_path = sp.get("path")
        if not isinstance(raw_path, Sequence) or isinstance(raw_path, (str, bytes)):
            continue
        chain: list[str] = []
        for tok in raw_path:
            s = str(tok).strip()
            if s in all_refs and s not in chain:
                chain.append(s)
        if len(chain) >= 2:
            signal_paths_out.append(chain)

    # 5. Feedback nets
    feedback_nets: list[str] = []
    for fb in sem.get("feedback_nets") or ():
        if not isinstance(fb, Mapping):
            continue
        net = str(fb.get("net") or "").strip()
        if net and net in known_nets and net not in feedback_nets:
            feedback_nets.append(net)

    # If no actionable layout semantics were extracted, return None rather than a no-op plan
    if not (rails_out or sym_pairs or groups_out or signal_paths_out or feedback_nets):
        return None

    # 6. Minimal collision-free anchor placements for partial=True completion
    placements: list[dict[str, Any]] = []
    placed_refs: set[str] = set()
    if sym_pairs:
        a, b = sym_pairs[0]
        tier = _device_tier(module, a)
        placements.append({"ref": a, "col": 1.0, "tier": tier, "flip_x": False})
        placements.append({"ref": b, "col": 3.0, "tier": tier, "flip_x": True})
        placed_refs.update((a, b))
    elif signal_paths_out:
        for idx, ref in enumerate(signal_paths_out[0]):
            placements.append({"ref": ref, "col": float(idx * 2), "tier": _device_tier(module, ref)})
            placed_refs.add(ref)
    elif groups_out:
        ref = groups_out[0]["refs"][0]
        placements.append({"ref": ref, "col": 0.0, "tier": _device_tier(module, ref)})
        placed_refs.add(ref)
    else:
        ref = sorted(all_refs)[0]
        placements.append({"ref": ref, "col": 0.0, "tier": _device_tier(module, ref)})
        placed_refs.add(ref)

    plan: dict[str, Any] = {
        "schema": SEMANTIC_PLAN_V3_SCHEMA,
        "partial": True,
        "placements": placements,
    }
    if sym_pairs:
        plan["symmetry_pairs"] = sym_pairs
    if groups_out:
        plan["groups"] = groups_out
    if rails_out:
        plan["rails"] = rails_out
    if signal_paths_out:
        plan["signal_paths"] = signal_paths_out
    if feedback_nets:
        plan["net_hints"] = {"feedback_nets": feedback_nets}
    return plan


__all__ = ["seed_plan_from_semantics"]
