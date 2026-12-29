"""Typed relational sketch DSL and bidirectional lockfile contracts (Lambda = 10*Z^2)."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from ..compiler import ModuleGeometryPlan

GRID_STEP: int = 10
Orient = Literal["R0", "MY", "R90", "R180", "R270", "MX"]
SymbolHint = Literal["box", "inv", "buf", "opamp", "ota", "comp", "gm", "gm_diff"]
MarkerRole = Literal["power", "ground", "no_connect"]
Point = tuple[int, int]
Segment = tuple[int, int, int, int]
BBox = tuple[int, int, int, int]
ViolationCode = Literal[
    "OFF_LATTICE_COORD",
    "KEEP_OUT_COLLISION",
    "FOREIGN_BODY_OR_PIN_CROSSING",
    "UNDECLARED_WIRE_SHORT_OR_TAP",
    "SVS_NET_DIFF",
    "CORRIDOR_UNROUTABLE",
    "SCHEMA_ERROR",
    "MISSING_PORT_TERMINAL",
    "TIER1_SIGNAL_STUB_ABUSE",
    "TERMINAL_DEPARTURE_VIOLATION",
    "DANGLING_WIRE_ENDPOINT",
]

def _pt(v: Any) -> Point:
    return (int(v[0]), int(v[1]))

def _box(v: Any) -> BBox:
    return (int(v[0]), int(v[1]), int(v[2]), int(v[3]))
@dataclass(frozen=True)
class PlacedSketchElement:
    ref: str
    kind: str
    x: int
    y: int
    orient: Orient = "R0"
    pins: tuple[tuple[str, Point], ...] = ()
    keepout: BBox = (0, 0, 0, 0)
    cohort: str = ""
    explicit_bulk: bool = False
    is_instance: bool = False
    module_name: str = ""
    pin_sides: tuple[tuple[str, str], ...] = ()
    symbol_hint: SymbolHint = "box"
@dataclass(frozen=True)
class BranchSpec:
    id: str
    items: tuple[str, ...]
    axis_x: int
    top_y: int
    gap: int = 20
    orients: tuple[Orient, ...] = ()
@dataclass(frozen=True)
class MirrorSpec:
    id: str
    source_id: str
    symmetry_x: int
    ref_map: tuple[tuple[str, str], ...] = ()
@dataclass(frozen=True)
class PlaceSpec:
    ref: str
    orient: Orient = "R0"
    at: Point | None = None
    align_pin: tuple[str, str, str, int, int] | None = None
    explicit_bulk: bool = False
    symbol_hint: SymbolHint = "box"
@dataclass(frozen=True)
class RepeatSpec:
    id: str
    refs: tuple[str, ...]
    start_x: int
    start_y: int
    dx: int = 80
    dy: int = 0
    orient: Orient = "R0"
    symbol_hint: SymbolHint = "box"
@dataclass(frozen=True)
class RailSpec:
    net: str
    role: Literal["power", "ground"]
    y: int
    x_span: tuple[int, int]
    marker_x: int
    taps: tuple[tuple[str, str], ...] = ()
@dataclass(frozen=True)
class MarkerSpec:
    ref: str
    pin: str
    net: str
    role: MarkerRole
    direction: Literal["up", "down", "left", "right"] = "down"
    length: int = 10
@dataclass(frozen=True)
class PlacedMarker:
    net: str
    role: MarkerRole
    anchor: Point
    tip: Point
@dataclass(frozen=True)
class RouteSpec:
    net: str
    kind: Literal["direct", "ortho", "trunk", "diode", "corridor", "auto_net"]
    a: tuple[str, str] | Point | None = None
    b: tuple[str, str] | Point | None = None
    via: tuple[Point, ...] = ()
    axis: Literal["h", "v"] = "h"
    coord: int = 0
    taps: tuple[tuple[str, str] | Point, ...] = ()
    diode_ref: str = ""
    diode_side: Literal["above", "below", "inner"] = "inner"
    side: Literal["auto", "top", "bottom", "left", "right"] = "auto"
    pad_grids: int = 4
    max_bends: int = 4
    label: bool = False
@dataclass(frozen=True)
class StubSpec:
    ref: str
    pin: str
    net: str
    direction: Literal["left", "right", "up", "down"] = "left"
    length: int = 20
    show_port_circle: bool | None = None
@dataclass(frozen=True)
class SketchSpec:
    module_name: str
    branches: tuple[BranchSpec, ...] = ()
    mirrors: tuple[MirrorSpec, ...] = ()
    places: tuple[PlaceSpec, ...] = ()
    rails: tuple[RailSpec, ...] = ()
    routes: tuple[RouteSpec, ...] = ()
    stubs: tuple[StubSpec, ...] = ()
    markers: tuple[MarkerSpec, ...] = ()
    repeats: tuple[RepeatSpec, ...] = ()
@dataclass(frozen=True)
class GuardViolation:
    code: ViolationCode
    message: str
    refs: tuple[str, ...] = ()
    coords: tuple[int, ...] = ()
    hint: str = ""
@dataclass(frozen=True)
class LabelPlacement:
    owner: str
    text: str
    role: Literal["device", "net", "power", "port"] = "device"
    x: int = 0
    y: int = 0
    anchor: Literal["start", "middle", "end"] = "start"
    bbox: BBox = (0, 0, 0, 0)
@dataclass(frozen=True)
class SketchGeometryLock:
    module_name: str
    grid_step: int = GRID_STEP
    geometry_plan_version: int = 2
    elements: tuple[PlacedSketchElement, ...] = ()
    wires: tuple[tuple[str, tuple[Segment, ...]], ...] = ()
    junctions: tuple[tuple[str, Point], ...] = ()
    stubs: tuple[tuple[str, Point, Point], ...] = ()
    rails: tuple[RailSpec, ...] = ()
    labels: tuple[LabelPlacement, ...] = ()
    implicit_ties: tuple[tuple[str, str, str], ...] = ()
    viewbox: BBox = (0, 0, 0, 0)
    markers: tuple[PlacedMarker, ...] = ()
    route_labels: tuple[tuple[str, Point], ...] = ()
    stub_port_circles: tuple[bool | None, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> SketchGeometryLock:
        return cls(
            module_name=str(d["module_name"]), grid_step=int(d.get("grid_step", GRID_STEP)),
            geometry_plan_version=int(d.get("geometry_plan_version", 2)), viewbox=_box(d.get("viewbox", (0, 0, 0, 0))),
            elements=tuple(PlacedSketchElement(str(e["ref"]), str(e["kind"]), int(e["x"]), int(e["y"]), e.get("orient", "R0"), tuple((str(p), _pt(pt)) for p, pt in e.get("pins", ())), _box(e.get("keepout", (0, 0, 0, 0))), str(e.get("cohort", "")), bool(e.get("explicit_bulk", False)), bool(e.get("is_instance", False)), str(e.get("module_name", "")), tuple((str(ps[0]), str(ps[1])) for ps in e.get("pin_sides", ())), e.get("symbol_hint", "box")) for e in d.get("elements", ())),
            wires=tuple((str(n), tuple(_box(s) for s in segs)) for n, segs in d.get("wires", ())),
            junctions=tuple((str(n), _pt(p)) for n, p in d.get("junctions", ())),
            stubs=tuple((str(n), _pt(a), _pt(b)) for n, a, b in d.get("stubs", ())),
            rails=tuple(RailSpec(str(r["net"]), r["role"], int(r["y"]), _pt(r["x_span"]), int(r["marker_x"]), tuple((str(t[0]), str(t[1])) for t in r.get("taps", ()))) for r in d.get("rails", ())),
            labels=tuple(LabelPlacement(str(lb["owner"]), str(lb["text"]), lb.get("role", "device"), int(lb.get("x", 0)), int(lb.get("y", 0)), lb.get("anchor", "start"), _box(lb.get("bbox", (0, 0, 0, 0)))) for lb in d.get("labels", ())),
            implicit_ties=tuple((str(a), str(b), str(c)) for a, b, c in d.get("implicit_ties", ())),
            markers=tuple(PlacedMarker(str(m["net"]), m["role"], _pt(m["anchor"]), _pt(m["tip"])) for m in d.get("markers", ())),
            route_labels=tuple((str(n), _pt(p)) for n, p in d.get("route_labels", ())),
            stub_port_circles=tuple((None if v is None else bool(v)) for v in d.get("stub_port_circles", ())),
        )

    def to_v1_geometry_plan(self) -> ModuleGeometryPlan:
        from ..compiler import ModuleGeometryPlan, PlacedSymbolPlan
        pl = {e.ref: PlacedSymbolPlan(e.ref, float(e.x), float(e.y), e.orient, e.kind, tuple(float(v) for v in e.keepout), tuple((p, (float(pt[0]), float(pt[1]))) for p, pt in e.pins)) for e in self.elements}  # type: ignore[arg-type]
        ws = {n: tuple((float(s[0]), float(s[1]), float(s[2]), float(s[3])) for s in segs) for n, segs in self.wires}
        pr = frozenset(r.net for r in self.rails if r.role == "power") | frozenset(m.net for m in self.markers if m.role == "power")
        gr = frozenset(r.net for r in self.rails if r.role == "ground") | frozenset(m.net for m in self.markers if m.role == "ground")
        return ModuleGeometryPlan(self.module_name, float(self.grid_step), pl, ws, viewbox=tuple(float(v) for v in self.viewbox), power_rails=pr, ground_rails=gr, geometry_plan_version=1)  # type: ignore[arg-type]
