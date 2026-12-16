"""Layer C: DC-potential stratification and placement solver result dataclasses."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from cktir.model import Module
from cktir.motifs import Motif

from ..layer_a.boxes import SchematicBox
from ..layer_a.primitives import SymbolRender


@dataclass
class PlacementResult:
    """Output of a P3-P4 PlacementSolver."""

    placed_devs: dict[str, SymbolRender] = field(default_factory=dict)
    placed_insts: dict[str, SymbolRender] = field(default_factory=dict)
    local_right_ports: dict[str, tuple[float, float]] = field(default_factory=dict)
    local_left_ports: dict[str, tuple[float, float]] = field(default_factory=dict)
    box_internal_svg: list[str] = field(default_factory=list)
    box_routed_pairs: set[tuple[str, str, str]] = field(default_factory=set)


class PlacementSolver(Protocol):
    """Pluggable placement solver protocol."""

    def solve(
        self,
        module: Module,
        motifs: list[Motif],
        boxes: list[SchematicBox],
        power_rails: set[str],
        ground_rails: set[str],
        *,
        col_map: Mapping[str, int] | None = None,
        quotient_boxes: Sequence[Any] = (),
        enable_general_flow_backbone: bool = True,
    ) -> PlacementResult: ...


def _compute_dc_potential_rows(
    module: Module, motifs: list[Motif], power_rails: set[str], ground_rails: set[str],
) -> dict[str, int]:
    """Stratify devices into vertical DC-potential rows: 0 (VDD/pull-up), 1 (mid/signal), 2 (VSS/sink)."""
    adj: dict[str, set[str]] = defaultdict(set)
    for dev in module.devices.values():
        if dev.kind in ("nmos", "pmos"):
            a, b = dev.pins.get("D", ""), dev.pins.get("S", "")
        elif dev.kind in ("npn", "pnp"):
            a, b = dev.pins.get("C", ""), dev.pins.get("E", "")
        elif dev.kind == "diode":
            a, b = dev.pins.get("A", ""), dev.pins.get("K", "")
        else:
            a, b = dev.pins.get("P", ""), dev.pins.get("N", "")
        if a and b and a != b:
            adj[a].add(b)
            adj[b].add(a)

    def _bfs(seeds: set[str]) -> dict[str, int]:
        dist: dict[str, int] = {s: 0 for s in seeds}
        queue = list(seeds)
        idx = 0
        while idx < len(queue):
            cur = queue[idx]
            idx += 1
            nd = dist[cur] + 1
            for nxt in adj.get(cur, ()):
                if nxt not in dist:
                    dist[nxt] = nd
                    queue.append(nxt)
        return dist

    d_vdd = _bfs(power_rails)
    d_vss = _bfs(ground_rails)

    net_pot: dict[str, float] = {}
    all_nets = set(adj.keys()) | power_rails | ground_rails
    for n in all_nets:
        if n in power_rails:
            net_pot[n] = 1.0
        elif n in ground_rails:
            net_pot[n] = 0.0
        elif n in d_vdd and n in d_vss:
            net_pot[n] = d_vss[n] / float(d_vdd[n] + d_vss[n])
        elif n in d_vdd:
            net_pot[n] = max(0.55, 1.0 - 0.15 * d_vdd[n])
        elif n in d_vss:
            net_pot[n] = min(0.45, 0.15 * d_vss[n])
        else:
            net_pot[n] = 0.5

    motif_row_hint: dict[str, int] = {}
    for m in motifs:
        if m.kind == "diff_pair":
            for r in m.devices:
                motif_row_hint[r] = 1
        elif m.kind == "tail_source":
            for r in m.devices:
                d = module.devices.get(r)
                if d is not None:
                    motif_row_hint[r] = 0 if d.kind == "pmos" else 2

    rows: dict[str, int] = {}
    for ref, dev in module.devices.items():
        if dev.kind == "pmos" and dev.pins.get("S") in power_rails:
            rows[ref] = 0
            continue
        if dev.kind == "nmos" and dev.pins.get("S") in ground_rails:
            rows[ref] = 2
            continue
        if dev.kind in ("npn", "pnp") and any(dev.pins.get(pn) in ground_rails for pn in ("C", "E")):
            rows[ref] = 2
            continue
        if ref in motif_row_hint:
            rows[ref] = motif_row_hint[ref]
            continue
        if dev.kind in ("nmos", "pmos"):
            terms = [dev.pins.get("D", ""), dev.pins.get("S", "")]
        elif dev.kind in ("npn", "pnp"):
            terms = [dev.pins.get("C", ""), dev.pins.get("E", "")]
        elif dev.kind == "diode":
            terms = [dev.pins.get("A", ""), dev.pins.get("K", "")]
        else:
            terms = [dev.pins.get("P", ""), dev.pins.get("N", "")]
        pots = [net_pot.get(t, 0.5) for t in terms if t]
        avg_p = sum(pots) / len(pots) if pots else 0.5
        if avg_p >= 0.67:
            rows[ref] = 0
        elif avg_p <= 0.33:
            rows[ref] = 2
        else:
            rows[ref] = 1
    return rows


