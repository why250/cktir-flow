"""Layer B — P2: Symmetry axis binding (motifs + 1-WL mirror orbits) and explicit hints.flow backbone."""
from __future__ import annotations

from cktir.model import Module

from ..layer_a.boxes import build_box_ir
from .snapshot import PassSnapshot, SymmetryPair
from .wl_symmetry import run_bipartite_1wl_refinement


def _extract_flow_spine(module: Module) -> tuple[str, ...]:
    """Extract canonical signal backbone from module.hints.get('flow') when present."""
    raw = module.hints.get("flow")
    if isinstance(raw, (list, tuple)):
        return tuple(str(x).strip() for x in raw if str(x).strip())
    if isinstance(raw, str) and raw.strip():
        return tuple(tok.strip() for tok in raw.replace("->", ",").split(",") if tok.strip())
    return ()


def run_p2_symmetry(
    module: Module,
    snap: PassSnapshot,
    *,
    merge_wl_pairs: bool = False,
) -> PassSnapshot:
    """Execute P2: bind reflection axes for symmetric pairs, compute 1-WL mirror orbits, and anchor hints.flow."""
    motifs_list = list(snap.motifs)
    cktir_boxes = tuple(build_box_ir(module, motifs_list))

    seen_pairs: set[frozenset[str]] = set()
    sym_pairs: list[SymmetryPair] = []

    for m in motifs_list:
        if m.kind in ("diff_pair", "current_mirror", "cross_coupled") and len(m.devices) >= 2:
            left_ref, right_ref = m.devices[0], m.devices[1]
            key = frozenset((left_ref, right_ref))
            if key not in seen_pairs:
                seen_pairs.add(key)
                sym_pairs.append(SymmetryPair(left_ref=left_ref, right_ref=right_ref, kind=m.kind))

    for pair in module.constraints.get("match", []):
        if isinstance(pair, (list, tuple)) and len(pair) == 2:
            a, b = str(pair[0]), str(pair[1])
            if a in module.devices and b in module.devices:
                key = frozenset((a, b))
                if key not in seen_pairs:
                    seen_pairs.add(key)
                    sym_pairs.append(SymmetryPair(left_ref=a, right_ref=b, kind="match"))

    # Name-agnostic bipartite 1-WL color refinement for automatic mirror orbit discovery
    wl_res = run_bipartite_1wl_refinement(
        module,
        power_rails=snap.power_rails,
        ground_rails=snap.ground_rails,
    )
    if merge_wl_pairs:
        claimed_refs = {p.left_ref for p in sym_pairs} | {p.right_ref for p in sym_pairs}
        for sp in wl_res.symmetry_pairs:
            key = frozenset((sp.left_ref, sp.right_ref))
            if key not in seen_pairs and sp.left_ref not in claimed_refs and sp.right_ref not in claimed_refs:
                seen_pairs.add(key)
                claimed_refs.update((sp.left_ref, sp.right_ref))
                sym_pairs.append(sp)

    flow_spine = _extract_flow_spine(module)
    return snap.evolve(
        "P2",
        cktir_boxes=cktir_boxes,
        symmetry_pairs=tuple(sym_pairs),
        wl_mirror_orbits=wl_res.mirror_orbits,
        flow_spine=flow_spine,
    )
