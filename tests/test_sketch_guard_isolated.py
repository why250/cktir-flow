"""Unit tests for isolated-device and oversized-flat-sheet guards (Wave 1C / PR-1C)."""
from __future__ import annotations

import json
from pathlib import Path

from cktir.model import Device, Module, Port

from cktir_flow.sketch.guard import (
    audit_sketch_aesthetics,
    audit_sketch_lock,
    find_isolated_unwired_devices,
    find_oversized_flat_sheet,
)
from cktir_flow.sketch.types import PlacedSketchElement, SketchGeometryLock


def _make_dev(ref: str, x: int, y: int, kind: str = "resistor") -> PlacedSketchElement:
    return PlacedSketchElement(
        ref=ref,
        kind=kind,
        x=x,
        y=y,
        orient="R0",
        pins=(("p", (x, y - 16)), ("n", (x, y + 16))),
        keepout=(x - 16, y - 16, x + 16, y + 16),
    )


def _make_port(ref: str, x: int, y: int) -> PlacedSketchElement:
    return PlacedSketchElement(
        ref=ref,
        kind="port",
        x=x,
        y=y,
        orient="R0",
        pins=(("p", (x, y)),),
        keepout=(x - 8, y - 8, x + 8, y + 8),
    )


def _make_module(refs: list[str]) -> Module:
    return Module(
        name="top",
        ports={"in": Port("in", "in"), "out": Port("out", "out")},
        devices={r: Device(ref=r, kind="resistor", variant="res", pins={"p": "in", "n": "out"}) for r in refs},
    )


def test_single_device_sheet_not_flagged_isolated() -> None:
    lock = SketchGeometryLock(
        module_name="wrap",
        elements=(_make_dev("R1", 80, 80),),
        wires=(),
        stubs=(("in", (80, 64), (48, 64)), ("out", (80, 96), (112, 96))),
    )
    assert find_isolated_unwired_devices(lock) == ()
    mod = _make_module(["R1"])
    assert not any(v.code == "ISOLATED_UNWIRED_DEVICE" for v in audit_sketch_aesthetics(mod, lock))
    assert not any(v.code == "ISOLATED_UNWIRED_DEVICE" for v in audit_sketch_lock(mod, lock, check_isolated_devices=True))


def test_two_device_sheet_detects_stub_only_isolated_device() -> None:
    d1 = _make_dev("R1", 80, 80)
    d2 = _make_dev("R2", 200, 80)
    lock = SketchGeometryLock(
        module_name="top",
        elements=(d1, d2),
        wires=(("in", ((48, 64, 80, 64),)),),
        stubs=(("in", (200, 64), (176, 64)), ("out", (200, 96), (224, 96))),
    )
    iso = find_isolated_unwired_devices(lock)
    assert len(iso) == 1
    assert iso[0].code == "ISOLATED_UNWIRED_DEVICE"
    assert iso[0].refs == ("R2",)

    mod = _make_module(["R1", "R2"])
    # Default audit_sketch_lock remains backward-compatible
    assert not any(v.code == "ISOLATED_UNWIRED_DEVICE" for v in audit_sketch_lock(mod, lock))
    # Opt-in check_isolated_devices flags R2
    strict = audit_sketch_lock(mod, lock, check_isolated_devices=True)
    assert any(v.code == "ISOLATED_UNWIRED_DEVICE" and v.refs == ("R2",) for v in strict)
    # Non-blocking aesthetics always surfaces it
    aes = audit_sketch_aesthetics(mod, lock)
    assert any(v.code == "ISOLATED_UNWIRED_DEVICE" and v.refs == ("R2",) for v in aes)


def test_two_device_sheet_both_wired_is_clean() -> None:
    d1 = _make_dev("R1", 80, 80)
    d2 = _make_dev("R2", 200, 80)
    lock = SketchGeometryLock(
        module_name="top",
        elements=(d1, d2),
        wires=(("in", ((80, 64, 200, 64),)),),
    )
    assert find_isolated_unwired_devices(lock) == ()


def test_ports_excluded_from_device_counts() -> None:
    lock_one = SketchGeometryLock(
        module_name="one_with_ports",
        elements=(_make_dev("R1", 80, 80), _make_port("in", 32, 64), _make_port("out", 128, 96)),
        wires=(),
    )
    assert find_isolated_unwired_devices(lock_one) == ()

    elems_40 = tuple(_make_dev(f"R{i}", 80 + i * 48, 80) for i in range(40))
    ports = tuple(_make_port(f"p{i}", 16, 32 + i * 16) for i in range(5))
    lock_40 = SketchGeometryLock(module_name="flat40", elements=elems_40 + ports)
    assert find_oversized_flat_sheet(lock_40) == ()


def test_oversized_flat_sheet_advisory_threshold_and_non_fatal() -> None:
    elems_41 = tuple(_make_dev(f"R{i}", 80 + (i % 10) * 64, 80 + (i // 10) * 64) for i in range(41))
    lock_41 = SketchGeometryLock(module_name="big_flat", elements=elems_41)
    advisories = find_oversized_flat_sheet(lock_41)
    assert len(advisories) == 1
    assert advisories[0].code == "OVERSIZED_FLAT_SHEET"
    assert "cktir refactor-hierarchy" in advisories[0].hint

    mod = _make_module([f"R{i}" for i in range(41)])
    assert any(v.code == "OVERSIZED_FLAT_SHEET" for v in audit_sketch_aesthetics(mod, lock_41))
    assert not any(v.code == "OVERSIZED_FLAT_SHEET" for v in audit_sketch_lock(mod, lock_41))


def test_pfd_5g_benchmark_lockfile_triggers_both_diagnostics() -> None:
    geom_path = Path(__file__).resolve().parents[1] / "benchmarks" / "sketch_serdes_sky130" / "pfd_5g_prog_pdk.geom.json"
    if not geom_path.is_file():
        return
    lock = SketchGeometryLock.from_dict(json.loads(geom_path.read_text(encoding="utf-8")))
    iso = find_isolated_unwired_devices(lock)
    oversized = find_oversized_flat_sheet(lock)
    assert len(iso) >= 1
    assert len(oversized) == 1 and oversized[0].code == "OVERSIZED_FLAT_SHEET"
