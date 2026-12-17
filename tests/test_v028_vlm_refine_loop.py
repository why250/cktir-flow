"""Mocked regression tests for v0.28.0 Level 3 VLM-in-the-Loop visual critique (G4)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from cktir.model import Module

# Allow importing scripts/vlm_refine_plan.py cleanly in pytest
SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import vlm_refine_plan as vlm  # noqa: E402


def _baseline_ota_plan() -> dict:
    return {
        "schema": "semantic-layout-plan-v2",
        "circuit_role": "five_t_ota",
        "symmetry_pairs": [["M1", "M2"], ["M3", "M4"]],
        "placements": [
            {"ref": "M3", "col": 0, "tier": 0, "flip_x": False},
            {"ref": "M4", "col": 1, "tier": 0, "flip_x": True},
            {"ref": "M1", "col": 0, "tier": 1, "flip_x": False},
            {"ref": "M2", "col": 1, "tier": 1, "flip_x": True},
            {"ref": "M5", "col": 0.5, "tier": 2, "flip_x": False},
        ],
    }


def test_g4_apply_vlm_patch_updates_fields_and_rejects_unknown_keys() -> None:
    base = _baseline_ota_plan()
    patched = vlm.apply_vlm_patch(
        base,
        {
            "set_placements": [{"ref": "M5", "grid_dy": 1}],
            "add_stub_nets": ["VBIAS"],
            "add_groups": [{"id": "tail", "refs": ["M5"], "order": 1}],
            "set_waypoints": [{"net": "N1", "points": [[2, 4]]}],
            "set_port_sides": {"right": ["VOUT"]},
            "rationale": "nudge tail current source down 1 grid unit",
        },
    )
    m5 = next(p for p in patched["placements"] if p["ref"] == "M5")
    assert m5["grid_dy"] == 1
    assert "VBIAS" in patched["net_hints"]["stub_nets"]
    assert patched["groups"][0]["id"] == "tail"
    assert patched["net_hints"]["waypoints"][0]["net"] == "N1"
    assert patched["port_sides"]["right"] == ["VOUT"]

    with pytest.raises(ValueError, match="Unknown VLM patch key"):
        vlm.apply_vlm_patch(base, {"raw_svg": "<svg/>"})


def test_g4_vlm_loop_accepts_valid_patch_and_rejects_broken_patch(five_t_ota_module: Module) -> None:
    calls: list[dict] = []

    def _mock_transport(img_bytes: bytes, img_mime: str, ctx: dict) -> str:
        assert img_bytes
        assert img_mime in ("image/png", "image/svg+xml")
        calls.append(ctx)
        if ctx["iteration"] == 1:
            # Valid bounded patch: declare VBIAS stub + explicit port_sides
            return json.dumps(
                {
                    "add_stub_nets": ["VBIAS"],
                    "set_port_sides": {"left": ["VINP", "VINN"], "right": ["VOUT"]},
                    "rationale": "clean bias stub and explicit I/O sides",
                }
            )
        # Iteration 2: invalid patch referencing non-existent device -> must be rejected cleanly
        return json.dumps({"set_placements": [{"ref": "M999", "grid_dx": 2}]})

    res = vlm.run_vlm_refine_loop(
        five_t_ota_module,
        _baseline_ota_plan(),
        transport=_mock_transport,
        max_iters=2,
        rasterizer=lambda svg: (svg.encode("utf-8"), "image/svg+xml"),
    )
    assert len(calls) == 2
    assert len(res.history) == 2
    assert res.history[1].accepted is False
    assert "gate_rejected" in res.history[1].reason
    # Final plan is still valid and never degraded below baseline hard-gate soundness
    assert res.final_defects <= res.initial_defects
    assert "<svg" in res.final_svg


def test_g4_vlm_loop_stops_early_on_noop_patch(five_t_ota_module: Module) -> None:
    call_count = 0

    def _noop_transport(_img: bytes, _mime: str, _ctx: dict) -> str:
        nonlocal call_count
        call_count += 1
        return "{}"

    res = vlm.run_vlm_refine_loop(
        five_t_ota_module,
        _baseline_ota_plan(),
        transport=_noop_transport,
        max_iters=3,
        rasterizer=lambda svg: (svg.encode("utf-8"), "image/svg+xml"),
    )
    assert call_count == 1
    assert res.accepted_count == 0
    assert res.history[0].reason == "no_op_patch"
