"""Layer B — Zero-coordinate deterministic bridge from optional cktir Module.semantics to SemanticHints."""
from __future__ import annotations

import importlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from ..layer_a.primitives import SymbolRender, count_overlaps
from .snapshot import PassSnapshot

_SYMMETRIC_MOTIF_KINDS: frozenset[str] = frozenset({"diff_pair", "current_mirror", "cross_coupled_pair"})
_ACTIVE_DEVICE_KINDS: frozenset[str] = frozenset({"nmos", "pmos", "npn", "pnp", "jfet", "mesfet"})
_PASSIVE_TIE_KINDS: frozenset[str] = frozenset({"res", "cap", "ind", "diode"})


@dataclass(frozen=True)
class SemanticGroup:
    """Ordered functional stage group extracted from Module.semantics."""

    id: str
    refs: tuple[str, ...]
    order: int = 0


@dataclass(frozen=True)
class SemanticRails:
    """Disjoint power, ground, and mid-rail net classifications."""

    power: tuple[str, ...] = ()
    ground: tuple[str, ...] = ()
    mid: tuple[str, ...] = ()

    @property
    def is_empty(self) -> bool:
        return not (self.power or self.ground or self.mid)


@dataclass(frozen=True)
class SemanticHints:
    """Zero-coordinate semantic hints driving P1/P2/P4/P6 when use_cktir_semantics=True."""

    rails: SemanticRails = SemanticRails()
    symmetry_pairs: tuple[tuple[str, str], ...] = ()
    groups: tuple[SemanticGroup, ...] = ()
    signal_paths: tuple[tuple[str, ...], ...] = ()
    feedback_nets: tuple[str, ...] = ()
    port_sides: tuple[tuple[str, tuple[str, ...]], ...] = ()
    stub_nets: tuple[str, ...] = ()

    def port_sides_map(self) -> dict[str, tuple[str, ...]]:
        return {side: ps for side, ps in self.port_sides if ps}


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
    if not (
        has_sem
        or (isinstance(constraints, Mapping) and bool(constraints.get("match")))
        or (isinstance(hints, Mapping) and bool(hints.get("flow")))
    ):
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


def _is_auxiliary_tie_block(devices_map: Mapping[str, Any], refs: list[str], rail_nets: set[str]) -> bool:
    if not refs:
        return True
    for r in refs:
        dev = devices_map.get(r)
        if dev is None or getattr(dev, "kind", "") not in _PASSIVE_TIE_KINDS:
            return False
        sig = {
            str(n)
            for p, n in (getattr(dev, "pins", {}) or {}).items()
            if str(p).upper() not in {"B", "SUB", "DNW", "ISO"}
        }
        if not sig or not (sig <= rail_nets):
            return False
    return True


def seed_hints_from_semantics(module: Any) -> SemanticHints | None:
    """Translate fresh ``module.semantics`` into a zero-coordinate ``SemanticHints`` bundle."""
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
    rails_map: dict[str, tuple[str, ...]] = {"power": (), "ground": (), "mid": ()}
    used_rails: set[str] = set()
    if isinstance(raw_rails := sem.get("rails"), Mapping):
        for rkey in ("power", "ground", "mid"):
            cleaned = [
                n
                for net in (raw_rails.get(rkey) or ())
                if (n := str(net).strip()) and n in known_nets and n not in used_rails
            ]
            dedup = tuple(dict.fromkeys(cleaned))
            if dedup:
                rails_map[rkey] = dedup
                used_rails.update(dedup)
    rails = SemanticRails(power=rails_map["power"], ground=rails_map["ground"], mid=rails_map["mid"])

    # 2. Symmetry pairs from symmetric motifs and 2-device active transistor matching
    sym_pairs: list[tuple[str, str]] = []
    seen_pairs: set[tuple[str, str]] = set()

    def _add_pair(a: str, b: str) -> None:
        if a == b or a not in all_refs or b not in all_refs:
            return
        key = (a, b) if a < b else (b, a)
        if key not in seen_pairs:
            seen_pairs.add(key)
            sym_pairs.append((a, b))

    for m in sem.get("motifs") or ():
        if isinstance(m, Mapping) and str(m.get("kind") or "") in _SYMMETRIC_MOTIF_KINDS:
            devs = [str(d) for d in (m.get("devices") or ()) if str(d) in all_refs]
            if len(devs) >= 2:
                _add_pair(devs[0], devs[1])
    for grp in sem.get("matching") or ():
        if isinstance(grp, Mapping):
            devs = [str(d) for d in (grp.get("devices") or ()) if str(d) in all_refs]
            if len(devs) == 2 and all(
                d in devices_map and getattr(devices_map[d], "kind", "") in _ACTIVE_DEVICE_KINDS for d in devs
            ):
                _add_pair(devs[0], devs[1])

    # 3. Functional groups (omit purely passive networks & rail-only well-tie blocks)
    rail_nets = set(used_rails) | {
        pn
        for pn, p in ports_map.items()
        if getattr(p, "direction", "") in ("power", "ground") or getattr(p, "category", "") in ("power", "ground")
    }
    is_purely_passive = bool(dev_refs) and not inst_refs and all(
        getattr(d, "kind", "") not in _ACTIVE_DEVICE_KINDS for d in devices_map.values()
    )
    groups_out: list[SemanticGroup] = []
    if not is_purely_passive:
        for idx, blk in enumerate(sem.get("blocks") or ()):
            if isinstance(blk, Mapping):
                gid = str(blk.get("id") or f"block_{idx}").strip()
                refs = [str(d) for d in (blk.get("devices") or ()) if str(d) in all_refs]
                if gid and refs and not _is_auxiliary_tie_block(devices_map, refs, rail_nets):
                    groups_out.append(SemanticGroup(id=gid, refs=tuple(refs), order=len(groups_out)))

    # 4. Left-to-right signal paths & port sides
    signal_paths_out: list[tuple[str, ...]] = []
    left_ports: list[str] = []
    right_ports: list[str] = []
    for sp in sem.get("signal_paths") or ():
        if not isinstance(sp, Mapping) or not isinstance(raw_path := sp.get("path"), Sequence) or isinstance(raw_path, (str, bytes)):
            continue
        tokens = [str(tok).strip() for tok in raw_path if str(tok).strip()]
        chain = tuple(dict.fromkeys(s for s in tokens if s in all_refs))
        if len(chain) >= 2:
            signal_paths_out.append(chain)
        if chain and tokens:
            p0, p_last = tokens[0], tokens[-1]
            if p0 in known_ports and p0 not in rail_nets and getattr(ports_map.get(p0), "direction", "") != "out" and p0 not in right_ports and p0 not in left_ports:
                left_ports.append(p0)
            if p_last in known_ports and p_last not in rail_nets and p_last != p0 and getattr(ports_map.get(p_last), "direction", "") != "in" and p_last not in left_ports and p_last not in right_ports:
                right_ports.append(p_last)
    port_sides = tuple((k, tuple(v)) for k, v in (("left", left_ports), ("right", right_ports)) if v)

    # 5. Feedback nets
    feedback_nets = tuple(
        dict.fromkeys(
            n
            for fb in (sem.get("feedback_nets") or ())
            if isinstance(fb, Mapping) and (n := str(fb.get("net") or "").strip()) and n in known_nets
        )
    )

    if rails.is_empty and not (sym_pairs or groups_out or signal_paths_out or feedback_nets or port_sides):
        return None
    return SemanticHints(
        rails=rails,
        symmetry_pairs=tuple(sym_pairs),
        groups=tuple(groups_out),
        signal_paths=tuple(signal_paths_out),
        feedback_nets=feedback_nets,
        port_sides=port_sides,
    )


def project_hints_to_core_module(hints: SemanticHints, core_mod: Any) -> SemanticHints:
    """Filter SemanticHints to refs/ports present in ``core_mod``."""
    vrefs = set(getattr(core_mod, "devices", {}).keys()) | set(getattr(core_mod, "instances", {}).keys())
    vports = set(getattr(core_mod, "ports", {}).keys())
    return replace(
        hints,
        symmetry_pairs=tuple((a, b) for a, b in hints.symmetry_pairs if a in vrefs and b in vrefs),
        groups=tuple(
            SemanticGroup(id=g.id, refs=tuple(r for r in g.refs if r in vrefs), order=g.order)
            for g in hints.groups
            if any(r in vrefs for r in g.refs)
        ),
        signal_paths=tuple(c for sp in hints.signal_paths if len(c := tuple(r for r in sp if r in vrefs)) >= 2),
        port_sides=tuple((side, tuple(p for p in ps if p in vports)) for side, ps in hints.port_sides if any(p in vports for p in ps)),
    )


def _compute_group_col_offsets(
    groups: Sequence[SemanticGroup],
    col_by_ref: Mapping[str, float],
) -> dict[str, float]:
    """Insert inter-stage horizontal spacing only between horizontally disjoint group bands."""
    if not groups or len({g.order for g in groups}) < 2:
        return {}
    intervals: list[tuple[float, float, int, SemanticGroup]] = []
    for grp in groups:
        cols = [float(col_by_ref[ref]) for ref in grp.refs if ref in col_by_ref]
        if cols:
            intervals.append((min(cols), max(cols), grp.order, grp))
    if len(intervals) < 2:
        return {}
    intervals.sort(key=lambda item: (item[0], item[1], item[2]))
    bands: list[tuple[float, float, list[SemanticGroup], set[int]]] = []
    for lo, hi, order_val, grp in intervals:
        if bands and lo <= bands[-1][1] + 1e-6:
            p_lo, p_hi, p_grps, p_orders = bands[-1]
            p_grps.append(grp)
            p_orders.add(order_val)
            bands[-1] = (p_lo, max(p_hi, hi), p_grps, p_orders)
        else:
            bands.append((lo, hi, [grp], {order_val}))
    if len(bands) < 2:
        return {}
    offsets: dict[str, float] = {}
    rank = 0
    prev_orders: set[int] | None = None
    band_step = 0.25 if len(col_by_ref) >= 25 else 0.6
    for _, _, band_grps, band_orders in bands:
        if prev_orders is not None and not (len(prev_orders) == 1 and prev_orders == band_orders):
            rank += 1
        off = rank * band_step
        for grp in band_grps:
            for ref in grp.refs:
                offsets[ref] = off
        prev_orders = band_orders
    return offsets


def _shift_symbol_x(sym: SymbolRender, dx: float) -> SymbolRender:
    if abs(dx) < 1e-6:
        return sym
    x1, y1, x2, y2 = sym.bbox
    shifted_pins = {k: (v[0] + dx, v[1]) for k, v in sym.pins.items()}
    shifted_svg = f'<g transform="translate({dx:.1f},0)">{sym.svg}</g>'
    return SymbolRender(
        svg=shifted_svg,
        pins=shifted_pins,
        bbox=(x1 + dx, y1, x2 + dx, y2),
        label_pos=(sym.label_pos[0] + dx, sym.label_pos[1]) if sym.label_pos else None,
        label_bboxes=tuple((b[0] + dx, b[1], b[2] + dx, b[3]) for b in sym.label_bboxes),
    )


def apply_group_band_offsets(
    snap: PassSnapshot,
    hints: SemanticHints,
    *,
    col_pitch: float = 140.0,
    grid_unit: int = 20,
) -> PassSnapshot:
    """Apply zero-overlap inter-stage horizontal spacing on base_snap when SemanticHints has disjoint bands."""
    if snap.box_internal_svg or not hints.groups:
        return snap
    placed_devs = dict(snap.placed_devs)
    placed_insts = dict(snap.placed_insts)
    col_by_ref: dict[str, float] = {
        ref: ((sr.bbox[0] + sr.bbox[2]) * 0.5) / col_pitch for ref, sr in placed_devs.items()
    }
    col_by_ref.update({
        ref: ((sr.bbox[0] + sr.bbox[2]) * 0.5) / col_pitch for ref, sr in placed_insts.items()
    })
    offsets = _compute_group_col_offsets(hints.groups, col_by_ref)
    if not any(abs(v) > 1e-6 for v in offsets.values()):
        return snap
    new_devs = {
        ref: _shift_symbol_x(sr, round(offsets.get(ref, 0.0) * col_pitch / grid_unit) * grid_unit)
        for ref, sr in placed_devs.items()
    }
    new_insts = {
        ref: _shift_symbol_x(sr, round(offsets.get(ref, 0.0) * col_pitch / grid_unit) * grid_unit)
        for ref, sr in placed_insts.items()
    }
    if count_overlaps([sr.bbox for sr in new_devs.values()] + [sr.bbox for sr in new_insts.values()]) > 0:
        return snap
    return snap.evolve(
        "P4",
        placed_devs=tuple(sorted(new_devs.items())),
        placed_insts=tuple(sorted(new_insts.items())),
    )


__all__ = [
    "SemanticGroup",
    "SemanticHints",
    "SemanticRails",
    "apply_group_band_offsets",
    "project_hints_to_core_module",
    "seed_hints_from_semantics",
]
