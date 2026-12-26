"""Wave 2 end-to-end tests: priors, headless repair loop, <20ms lockfile re-render, and 12 touchstones."""
from __future__ import annotations

import inspect
import json
import statistics
from pathlib import Path
from typing import Any

import pytest
from cktir import audit_svg_connectivity, parse_design_dict

from cktir_flow.sketch import (
    BranchSpec,
    RailSpec,
    SketchSpec,
    extract_synthesis_priors,
    render_from_lockfile,
    synthesize_sketch_loop,
)
from eval_sketch_touchstones import TOUCHSTONE_NAMES, evaluate_touchstones


def _make_inverter_stage():
    doc = {
        "$schema": "cktir/v0.2",
        "module": "INV_STAGE",
        "ports": {"vin": "in", "vout": "out", "VDD": "inout", "VSS": "inout"},
        "devices": {
            "MP1": "pmos (vout vin VDD B=VDD) w=4u l=180n",
            "MN1": "nmos (vout vin VSS B=VSS) w=2u l=180n",
        },
    }
    return parse_design_dict(doc).root


def test_extract_synthesis_priors_structure() -> None:
    mod = _make_inverter_stage()
    priors = extract_synthesis_priors(mod)
    assert priors["module_name"] == "INV_STAGE"
    assert priors["device_count"] == 2
    assert "VDD" in priors["rails"]["power"] and "VSS" in priors["rails"]["ground"]
    assert priors["ports"]["vin"] == "signal_in" and priors["ports"]["vout"] == "signal_out"
    assert "vout" in priors["visual_tiers"]["tier1_signal"]


def _has_single_ground_svg_audit() -> bool:
    from cktir.schematic import _audit

    return hasattr(_audit, "_vis_label") and "sole_gnd" in inspect.getsource(
        _audit.audit_svg_connectivity
    )


_REQUIRES_SINGLE_GROUND_AUDIT = pytest.mark.skipif(
    not _has_single_ground_svg_audit(),
    reason="Requires cktir PR #157 (<tspan>, theme-neutral & unmarked single-ground SVG audit)",
)


@_REQUIRES_SINGLE_GROUND_AUDIT
def test_synthesize_sketch_loop_repairs_violation_and_preserves_strict_locality(tmp_path: Path) -> None:
    mod = _make_inverter_stage()
    attempts: list[int] = []

    def _transport(payload: dict[str, Any]) -> dict[str, Any]:
        attempts.append(payload["attempt"])
        if payload["attempt"] == 0:
            # Deliberate open: omit vin trunk route so guard returns SVS_NET_DIFF
            return {
                "module_name": "INV_STAGE",
                "branches": [{"id": "inv", "items": ["MP1", "MN1"], "axis_x": 100, "top_y": 60, "gap": 20}],
                "rails": [
                    {"net": "VDD", "role": "power", "y": 40, "x_span": [80, 120], "marker_x": 100},
                    {"net": "VSS", "role": "ground", "y": 200, "x_span": [80, 120], "marker_x": 100},
                ],
            }
        # Attempt 1 receives constructive SVS_NET_DIFF feedback and repairs vin
        assert any(v["code"] == "SVS_NET_DIFF" for v in payload["violations"])
        return {
            "module_name": "INV_STAGE",
            "branches": [{"id": "inv", "items": ["MP1", "MN1"], "axis_x": 100, "top_y": 60, "gap": 20}],
            "rails": [
                {"net": "VDD", "role": "power", "y": 40, "x_span": [80, 120], "marker_x": 100},
                {"net": "VSS", "role": "ground", "y": 200, "x_span": [80, 120], "marker_x": 100},
            ],
            "routes": [
                {"net": "vin", "kind": "trunk", "axis": "v", "coord": 70, "taps": [["MP1", "G"], ["MN1", "G"]]},
                {"net": "vout", "kind": "direct", "a": ["MP1", "D"], "b": ["MN1", "D"]},
            ],
        }

    lock, compiled, viols = synthesize_sketch_loop(mod, _transport, max_repairs=2)
    assert attempts == [0, 1]
    assert viols == ()
    assert len([lb for lb in lock.labels if lb.role == "device"]) == 2
    assert len(lock.labels) == 3  # MP1, MN1, VDD (single-ground VSS omits text under Option B)
    assert audit_svg_connectivity(compiled, mod).passed is True

    # Deterministic lockfile re-render round-trip
    lock_file = tmp_path / "inv.geom.json"
    lock_file.write_text(json.dumps(lock.to_dict()), encoding="utf-8")
    rr = render_from_lockfile(mod, lock_file, dc_op={"MP1": 5e-5})
    assert audit_svg_connectivity(rr, mod).passed is True

    # Invalid lockfile rejected before render
    bad_spec = SketchSpec("INV_STAGE", branches=(BranchSpec("inv", ("MP1", "MN1"), 100, 60),), rails=(RailSpec("VDD", "power", 40, (80, 120), 100),))
    bad_lock, _, bad_v = synthesize_sketch_loop(mod, lambda _p: bad_spec, max_repairs=0)
    assert bad_v
    bad_file = tmp_path / "bad.geom.json"
    bad_file.write_text(json.dumps(bad_lock.to_dict()), encoding="utf-8")
    with pytest.raises(ValueError, match="failed sketch guard audit"):
        render_from_lockfile(mod, bad_file)


@_REQUIRES_SINGLE_GROUND_AUDIT
def test_all_12_canonical_touchstones_pass_zero_trust_audit_and_sub_20ms_rerender(tmp_path: Path) -> None:
    rows = evaluate_touchstones(tmp_path)
    assert len(rows) == 12
    assert tuple(r["name"] for r in rows) == TOUCHSTONE_NAMES
    # Minimal topological crossings for continuous non-planar feedback/cross-coupled touchstones;
    # all 9 planar touchstones remain at 0 crossings.
    max_crossings = {"ahuja_ota": 1, "strongarm_comp": 2, "sg13g2_lc_vco": 1}
    for r in rows:
        assert r["guard_violations"] == 0, r
        assert r["crossings"] <= max_crossings.get(r["name"], 0), r
        assert r["label_label_overlaps"] == 0, r
        assert r["label_wire_hits"] == 0, r
        assert r["svg_audit_passed"] is True, r
        assert r["opens"] == () and r["shorts"] == () and r["floating_ports"] == (), r
    med_ms = statistics.median(r["rerender_ms"] for r in rows)
    assert med_ms < 20.0, f"Median lockfile re-render {med_ms:.2f} ms >= 20 ms"
