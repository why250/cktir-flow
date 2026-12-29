"""Sidecar discovery and SketchGeometryLock -> ModuleGeometryPlan v2 bridge."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from cktir.model import Module
from cktir.motifs import classify_rails

from .types import SketchGeometryLock

if TYPE_CHECKING:
    from ..compiler import ModuleGeometryPlan

_COMPOUND_SUFFIXES = (".ckt.jsonc", ".ckt.json", ".ckt.yaml", ".ckt.yml")
_NON_DEV = frozenset({"port", "power", "ground", "vdd", "vss", "gnd"})


def discover_sketch_sidecar(
    source_path: Path | str | None,
    *,
    module_name: str | None = None,
    sketch_dir: Path | str | None = None,
) -> tuple[Literal["geom", "sketch"], Path] | None:
    """Return ``("geom", *.geom.json)`` or ``("sketch", *.sketch.json)`` from sibling or ``sketch_dir``."""
    bases: list[Path] = []
    if source_path is not None:
        p = Path(source_path)
        low = p.name.lower()
        bases.append(next((p.with_name(p.name[: -len(s)]) for s in _COMPOUND_SUFFIXES if low.endswith(s)), p.with_suffix("")))
    if sketch_dir is not None and module_name:
        bases.append(Path(sketch_dir) / module_name)
    for base in bases:
        for kind, ext in (("geom", ".geom.json"), ("sketch", ".sketch.json")):
            if (cand := Path(f"{base}{ext}")).is_file():
                return (kind, cand)  # type: ignore[return-value]
    return None


def lock_to_geometry_plan(module: Module, lock: SketchGeometryLock) -> ModuleGeometryPlan:
    """Convert a verified 10*Z^2 SketchGeometryLock into a v2 ModuleGeometryPlan."""
    from ..compiler import (
        GeometryImplicitTie,
        GeometryMarker,
        GeometryRail,
        GeometryStub,
        ModuleGeometryPlan,
        PlacedSymbolPlan,
    )

    placements: dict[str, PlacedSymbolPlan] = {}
    xs: list[float] = []
    ys: list[float] = []
    for el in lock.elements:
        if el.kind.lower() in _NON_DEV:
            continue
        b = (float(el.keepout[0]), float(el.keepout[1]), float(el.keepout[2]), float(el.keepout[3]))
        xs.extend((b[0], b[2]))
        ys.extend((b[1], b[3]))
        placements[el.ref] = PlacedSymbolPlan(
            ref=el.ref, x=float(el.x), y=float(el.y), orient=str(el.orient),
            role="instance" if el.is_instance else "general", bbox=b,
            pins=tuple((pn, (float(px), float(py))) for pn, (px, py) in el.pins),
        )
    wires_by_net: dict[str, list[tuple[float, float, float, float]]] = defaultdict(list)
    seen_segs: dict[str, set[tuple[float, float, float, float]]] = defaultdict(set)
    for net, (x1, y1, x2, y2) in (
        [(n, s) for n, segs in lock.wires for s in segs]
        + [(r.net, (r.x_span[0], r.y, r.x_span[1], r.y)) for r in lock.rails]
        + [(n, (a[0], a[1], t[0], t[1])) for n, a, t in lock.stubs]
        + [(m.net, (m.anchor[0], m.anchor[1], m.tip[0], m.tip[1])) for m in lock.markers if m.role != "no_connect"]
    ):
        p1, p2 = (float(x1), float(y1)), (float(x2), float(y2))
        canon = (p1[0], p1[1], p2[0], p2[1]) if p1 <= p2 else (p2[0], p2[1], p1[0], p1[1])
        if canon in seen_segs[net]:
            continue
        seen_segs[net].add(canon)
        wires_by_net[net].append((p1[0], p1[1], p2[0], p2[1]))
        xs.extend((p1[0], p2[0]))
        ys.extend((p1[1], p2[1]))
    vb = (min(xs) - 40.0, min(ys) - 40.0, max(xs) - min(xs) + 80.0, max(ys) - min(ys) + 80.0) if xs and ys else (0.0, 0.0, 0.0, 0.0)
    pwr, gnd = classify_rails(module)
    stubs = tuple(
        GeometryStub(net=n, anchor=(float(a[0]), float(a[1])), tip=(float(t[0]), float(t[1])))
        for n, a, t in lock.stubs
    )
    rails = tuple(
        GeometryRail(
            net=r.net,
            role=str(r.role),
            y=float(r.y),
            x_span=(float(r.x_span[0]), float(r.x_span[1])),
            marker_x=float(r.marker_x),
            taps=tuple((str(ref), str(pin)) for ref, pin in r.taps),
        )
        for r in lock.rails
    )
    markers = tuple(
        GeometryMarker(
            net=m.net,
            role=str(m.role),
            anchor=(float(m.anchor[0]), float(m.anchor[1])),
            tip=(float(m.tip[0]), float(m.tip[1])),
        )
        for m in lock.markers
    )
    implicit_ties = tuple(
        GeometryImplicitTie(ref=str(ref), pin=str(pin), net=str(net))
        for ref, pin, net in lock.implicit_ties
    )
    return ModuleGeometryPlan(
        module_name=module.name, grid_step=float(lock.grid_step), placements=placements,
        wires={n: tuple(s) for n, s in sorted(wires_by_net.items())}, geometry_plan_version=2,
        viewbox=vb, power_rails=frozenset(pwr), ground_rails=frozenset(gnd),
        stubs=stubs, rails=rails, markers=markers, implicit_ties=implicit_ties,
    )
