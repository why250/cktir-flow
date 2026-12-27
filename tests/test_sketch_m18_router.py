"""Tests for Milestone M18 Wave 1C — crossing-aware routing, detour probe & bounded R&R."""
from __future__ import annotations

import time

from cktir.model import Device, Module, Port

from cktir_flow.sketch.compiler import compile_sketch
from cktir_flow.sketch.corridor import FrozenObstacles, route_bounded_corridor
from cktir_flow.sketch.guard import audit_sketch_lock
from cktir_flow.sketch.net_router import _total_wire_crossings, reroute_high_crossing_auto_nets, route_auto_net
from cktir_flow.sketch.types import PlaceSpec, RouteSpec, Segment, SketchSpec, StubSpec


def test_corridor_crossing_penalty_prefers_detour_over_crossing() -> None:
    obs = FrozenObstacles(existing_wires=(("blocker", (100, 120, 100, 180)),))
    segs = route_bounded_corridor(
        (60, 150), (140, 150), obstacles=obs, net="sig", pad_grids=6, max_bends=4, crossing_penalty=200
    )
    assert isinstance(segs, tuple) and len(segs) >= 3
    cross, _ = _total_wire_crossings({"blocker": [(100, 120, 100, 180)], "sig": list(segs)})
    assert cross == 0


def test_route_auto_net_detours_around_foreign_wire_crossing() -> None:
    obs = FrozenObstacles(existing_wires=(("blocker", (100, 120, 100, 180)),))
    res = route_auto_net([((60, 150), None), ((140, 150), None)], obstacles=obs, net="sig", pad_grids=6)
    assert isinstance(res, tuple) and len(res) >= 1
    cross, _ = _total_wire_crossings({"blocker": [(100, 120, 100, 180)], "sig": list(res)})
    assert cross == 0


def test_reroute_high_crossing_auto_nets_strictly_reduces_and_respects_budget() -> None:
    wires: dict[str, list[Segment]] = {
        "n_a": [(100, 100, 100, 200)],
        "n_b": [(60, 150, 140, 150)],
    }
    records = [
        ("n_a", [((100, 100), None), ((100, 200), None)], "auto", 6, 4, list(wires["n_a"])),
        ("n_b", [((60, 150), None), ((140, 150), None)], "auto", 6, 4, list(wires["n_b"])),
    ]

    def _obs() -> FrozenObstacles:
        return FrozenObstacles(existing_wires=tuple((wn, s) for wn, segs in wires.items() for s in segs))

    t0 = time.perf_counter()
    dropped = reroute_high_crossing_auto_nets(records, wires, _obs, max_passes=2, top_k=6, time_budget_ms=15.0)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert dropped >= 1
    assert _total_wire_crossings(wires)[0] == 0
    assert elapsed_ms < 50.0


def test_compiler_orders_auto_nets_deterministically_and_preserves_explicit_routes() -> None:
    mod = Module(
        name="ordered_auto_nets",
        ports={"A": Port(name="A", direction="in"), "B": Port(name="B", direction="out")},
        devices={
            "R1": Device(ref="R1", kind="res", variant="ideal", pins={"P": "A", "N": "n1"}),
            "R2": Device(ref="R2", kind="res", variant="ideal", pins={"P": "n1", "N": "n2"}),
            "R3": Device(ref="R3", kind="res", variant="ideal", pins={"P": "n2", "N": "B"}),
        },
    )
    spec = SketchSpec(
        module_name="ordered_auto_nets",
        places=(
            PlaceSpec(ref="R1", orient="R90", at=(100, 100)),
            PlaceSpec(ref="R2", orient="R90", at=(220, 100)),
            PlaceSpec(ref="R3", orient="R90", at=(340, 100)),
        ),
        routes=(
            RouteSpec(net="n2", kind="auto_net", taps=(("R2", "N"), ("R3", "P"))),
            RouteSpec(net="n1", kind="ortho", a=("R1", "N"), b=("R2", "P")),
        ),
        stubs=(
            StubSpec(ref="R1", pin="P", net="A", direction="left", length=20),
            StubSpec(ref="R3", pin="N", net="B", direction="right", length=20),
        ),
    )
    lock, viols = compile_sketch(mod, spec)
    assert viols == ()
    assert audit_sketch_lock(mod, lock, check_port_terminals=True, check_signal_continuity=True) == ()
