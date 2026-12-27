"""Tests for Milestone M18 Wave 1D — Turn-0 seed_skeleton prior & 6 semantic VLM actions."""
from __future__ import annotations

from dataclasses import dataclass

from cktir.model import Device, Module, Port

from cktir_flow.sketch.guard import audit_sketch_lock
from cktir_flow.sketch.priors import build_seed_sketch_prior
from cktir_flow.sketch.semantic_ops import (
    SUPPORTED_SEMANTIC_ACTIONS,
    apply_semantic_action,
)
from cktir_flow.sketch.types import PlaceSpec, RouteSpec, SketchGeometryLock, SketchSpec, StubSpec


def _make_two_res_module() -> tuple[Module, SketchSpec]:
    mod = Module(
        name="two_res",
        ports={"IN": Port(name="IN", direction="in"), "OUT": Port(name="OUT", direction="out")},
        devices={
            "R1": Device(ref="R1", kind="res", variant="ideal", pins={"P": "IN", "N": "mid"}),
            "R2": Device(ref="R2", kind="res", variant="ideal", pins={"P": "mid", "N": "OUT"}),
        },
    )
    spec = SketchSpec(
        module_name="two_res",
        places=(
            PlaceSpec(ref="R1", orient="R90", at=(100, 120)),
            PlaceSpec(ref="R2", orient="R90", at=(260, 160)),
        ),
        routes=(RouteSpec(net="mid", kind="auto_net", taps=(("R1", "N"), ("R2", "P"))),),
        stubs=(
            StubSpec(ref="R1", pin="P", net="IN", direction="left", length=20),
            StubSpec(ref="R2", pin="N", net="OUT", direction="right", length=20),
        ),
    )
    return mod, spec


def _make_8dev_module() -> Module:
    devs = {
        f"R{i}": Device(ref=f"R{i}", kind="res", variant="ideal", pins={"P": f"n{i}", "N": f"n{i + 1}"})
        for i in range(8)
    }
    return Module(
        name="chain8",
        ports={"n0": Port(name="n0", direction="in"), "n8": Port(name="n8", direction="out")},
        devices=devs,
    )


def test_build_seed_sketch_prior_threshold_and_ablation_toggle() -> None:
    small_mod, _ = _make_two_res_module()
    assert build_seed_sketch_prior(small_mod, use_seed_skeleton=True, min_elements=8) is None

    big_mod = _make_8dev_module()
    assert build_seed_sketch_prior(big_mod, use_seed_skeleton=False) is None
    seed = build_seed_sketch_prior(big_mod, use_seed_skeleton=True)
    assert seed is not None
    assert seed["module_name"] == "chain8"
    assert seed["_seed_meta"]["element_count"] == 8
    assert tuple(seed["_seed_meta"]["supported_semantic_actions"]) == SUPPORTED_SEMANTIC_ACTIONS
    assert "places" in seed and "routes" in seed


def test_semantic_actions_align_shift_flip_swap_and_rollback() -> None:
    mod, spec = _make_two_res_module()

    # 1. align_row
    r1 = apply_semantic_action(mod, spec, {"action": "align_row", "refs": ["R1", "R2"], "anchor": "top"})
    assert r1.committed is True
    elems1 = {e.ref: e for e in r1.lock.elements}
    assert elems1["R1"].y == elems1["R2"].y == 120
    assert audit_sketch_lock(mod, r1.lock, check_port_terminals=True, check_signal_continuity=True) == ()

    # 2. shift_group on 10*Z^2 + reject off-lattice shift
    r_bad = apply_semantic_action(mod, r1.spec, {"action": "shift_group", "refs": ["R2"], "dx": 5, "dy": 0})
    assert r_bad.committed is False and r_bad.reason == "off_lattice_shift"

    r2 = apply_semantic_action(mod, r1.spec, {"action": "shift_group", "refs": ["R2"], "dx": 40, "dy": 0})
    assert r2.committed is True
    assert {e.ref: e for e in r2.lock.elements}["R2"].x == 300

    # 3. flip_device
    r3 = apply_semantic_action(mod, r2.spec, {"action": "flip_device", "ref": "R1", "axis": "h"})
    assert r3.committed is True
    assert {e.ref: e for e in r3.lock.elements}["R1"].orient == "R270"

    # 4. swap_columns
    r4 = apply_semantic_action(mod, r2.spec, {"action": "swap_columns", "ref_a": "R1", "ref_b": "R2"})
    assert r4.committed is True
    elems4 = {e.ref: e for e in r4.lock.elements}
    assert elems4["R1"].x == 300 and elems4["R2"].x == 100

    # 5. align_column rollback when collision occurs (moving R2 onto R1)
    r_col = apply_semantic_action(mod, r1.spec, {"action": "align_column", "refs": ["R1", "R2"], "anchor": "R1"})
    assert r_col.committed is False and r_col.spec == r1.spec


def test_compact_layout_uses_injectable_compact_fn_without_importing_compact() -> None:
    mod, spec = _make_two_res_module()
    r_none = apply_semantic_action(mod, spec, {"action": "compact_layout"})
    assert r_none.committed is False and r_none.reason == "compact_fn_unavailable"

    @dataclass(frozen=True)
    class _FakeCompact:
        spec: SketchSpec
        lock: SketchGeometryLock
        committed: bool
        reason: str

    called = {}

    def _fake_compact(m: Module, s: SketchSpec, *, min_col_gap: int, min_row_gap: int, max_aspect_ratio: float) -> _FakeCompact:
        called["args"] = (min_col_gap, min_row_gap, max_aspect_ratio)
        return _FakeCompact(s, r_none.lock, True, "mock_compacted")

    r_ok = apply_semantic_action(
        mod, spec, {"action": "compact_layout", "min_col_gap": 40, "min_row_gap": 20, "max_aspect_ratio": 2.5},
        compact_fn=_fake_compact,
    )
    assert r_ok.committed is True and r_ok.reason == "mock_compacted"
    assert called["args"] == (40, 20, 2.5)
