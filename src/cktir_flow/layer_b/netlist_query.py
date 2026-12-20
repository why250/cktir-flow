"""Shared netlist, Union-Find, grid-snap, and HPWL query helpers across Layer B and Layer C."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence

from cktir.model import Device, Module

from ..config import GRID_UNIT
from ..layer_a.device_catalog import conducting_pin_pair
from ..layer_a.primitives import SymbolRender


class UnionFind:
    """Path-compressing disjoint-set structure over string keys."""

    def __init__(self, items: Iterable[str] = ()) -> None:
        self._parent: dict[str, str] = {x: x for x in items}

    def add(self, x: str) -> None:
        if x not in self._parent:
            self._parent[x] = x

    def find(self, x: str) -> str:
        root = x
        while self._parent.get(root, root) != root:
            root = self._parent[root]
        cur = x
        while self._parent.get(cur, cur) != root:
            nxt = self._parent[cur]
            self._parent[cur] = root
            cur = nxt
        return root

    def union(self, a: str, b: str) -> None:
        if a not in self._parent:
            self._parent[a] = a
        if b not in self._parent:
            self._parent[b] = b
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if ra <= rb:
                self._parent[rb] = ra
            else:
                self._parent[ra] = rb

    def groups(self) -> list[list[str]]:
        buckets: dict[str, list[str]] = defaultdict(list)
        for key in sorted(self._parent):
            buckets[self.find(key)].append(key)
        return [sorted(mems) for mems in buckets.values()]


def snap_grid(val: float, grid: float = GRID_UNIT) -> float:
    """Snap a coordinate to the nearest multiple of ``grid``."""
    return float(round(val / grid) * grid)


def other_conducting_net(dev: Device, entry_net: str) -> str:
    """Return the opposite conducting terminal net for ``dev`` given one terminal net."""
    p1, p2 = conducting_pin_pair(dev.kind)
    n1, n2 = dev.pins.get(p1, ""), dev.pins.get(p2, "")
    return n2 if n1 == entry_net else (n1 if n2 == entry_net else "")


def device_touches_conducting(dev: Device, net: str) -> bool:
    """Return True if ``dev``'s conducting terminals connect to ``net``."""
    p1, p2 = conducting_pin_pair(dev.kind)
    return net in (dev.pins.get(p1, ""), dev.pins.get(p2, ""))


def collect_net_pins(
    module: Module,
    placed_devs: Mapping[str, SymbolRender],
    placed_insts: Mapping[str, SymbolRender] | None = None,
    *,
    skip_nets: Collection[str] = (),
) -> dict[str, list[tuple[float, float]]]:
    """Map each signal net name to its list of placed world pin coordinates."""
    nets: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for ref, sym in placed_devs.items():
        dev = module.devices.get(ref)
        if dev is None:
            continue
        for pname, pt in sym.pins.items():
            net = dev.pins.get(pname, "")
            if net and net not in skip_nets:
                nets[net].append(pt)
    if placed_insts:
        for iname, sym in placed_insts.items():
            inst = module.instances.get(iname)
            if inst is None:
                continue
            for pname, pt in sym.pins.items():
                net = inst.pin_bindings.get(pname, "")
                if net and net not in skip_nets:
                    nets[net].append(pt)
    return nets


def net_hpwl(pts: Sequence[tuple[float, float]]) -> float:
    """Return half-perimeter wirelength for a sequence of (x, y) pin coordinates."""
    if len(pts) < 2:
        return 0.0
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (max(xs) - min(xs)) + (max(ys) - min(ys))


def total_signal_hpwl(
    module: Module,
    placed_devs: Mapping[str, SymbolRender],
    placed_insts: Mapping[str, SymbolRender] | None = None,
    *,
    skip_nets: Collection[str] = (),
) -> float:
    """Sum half-perimeter wirelength across all non-skipped nets."""
    net_map = collect_net_pins(module, placed_devs, placed_insts, skip_nets=skip_nets)
    return sum(net_hpwl(pts) for pts in net_map.values() if len(pts) >= 2)


__all__ = [
    "UnionFind",
    "collect_net_pins",
    "device_touches_conducting",
    "net_hpwl",
    "other_conducting_net",
    "snap_grid",
    "total_signal_hpwl",
]
