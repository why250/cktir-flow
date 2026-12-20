"""v0.19.x golden-driven algorithm optimization tests (PR-1 through PR-4)."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest
from cktir.model import Device, Module, Port

from cktir_flow import FlowConfig, FlowSchematicCompiler
from cktir_flow.cli import build_parser
from cktir_flow.layer_a.primitives import render_device_symbol
from cktir_flow.layer_b.candidate_select import (
    build_candidate_configs,
    compute_combined_score,
    select_best_candidate,
)
from cktir_flow.layer_c.pin_orientation import optimize_device_orientations, refine_band_x_order
from cktir_flow.layer_c.route_polish import should_promote_signal_stub, try_direct_or_l_route


def _load_script_module(rel_path: str, name: str):
    path = Path(__file__).resolve().parents[1] / rel_path
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _make_sample_analog_module() -> Module:
    """Build a compact 8-device analog module for deterministic unit tests."""
    devs = {
        "M1": Device(ref="M1", kind="nmos", variant="lv", pins={"D": "n1", "G": "in_a", "S": "gnd", "B": "gnd"}),
        "M2": Device(ref="M2", kind="nmos", variant="lv", pins={"D": "n2", "G": "n1", "S": "gnd", "B": "gnd"}),
        "M3": Device(ref="M3", kind="nmos", variant="lv", pins={"D": "n3", "G": "n2", "S": "gnd", "B": "gnd"}),
        "M4": Device(ref="M4", kind="pmos", variant="lv", pins={"D": "n1", "G": "vbias", "S": "vdd", "B": "vdd"}),
        "M5": Device(ref="M5", kind="pmos", variant="lv", pins={"D": "n2", "G": "vbias", "S": "vdd", "B": "vdd"}),
        "M6": Device(ref="M6", kind="pmos", variant="lv", pins={"D": "n3", "G": "vbias", "S": "vdd", "B": "vdd"}),
        "R1": Device(ref="R1", kind="res", variant="poly", pins={"P": "n3", "N": "out"}),
        "C1": Device(ref="C1", kind="cap", variant="mim", pins={"P": "out", "N": "gnd"}),
    }
    return Module(name="sample_chain", ports={p: Port(name=p, direction="inout") for p in ("in_a", "vbias", "out", "vdd", "gnd")}, devices=devs, instances={})


# ---------------------------------------------------------------------------
# PR-1: publish_calibration_loop.py telemetry & dashboard fixes
# ---------------------------------------------------------------------------


def test_pr1_publish_calibration_loop_dashboard_and_bt_weights() -> None:
    pub = _load_script_module("scripts/publish_calibration_loop.py", "publish_calibration_loop_v019")
    cal_json = {
        "pair_count": 10,
        "pairwise_accuracy": 0.9,
        "inversion_rate": 0.1,
        "mean_gap": 18.0,
        "weights": {
            "wire_len_per_net": 1.2,
            "wire_bends_per_net": 1.5,
            "wire_crossings_per_net": 2.0,
            "local_stub_excess": 1.1,
            "util_deficit": 1.0,
            "aspect_excess": 0.9,
            "text_overlaps": 2.5,
            "text_clipping": 2.5,
            "terminal_departures": 1.4,
            "symmetry_deficit": 0.8,
        },
        "mean_feature_deltas": {"wire_len_per_net": 320.0, "wire_bends_per_net": 1.2},
        "top_inversions": [],
        "entries": [],
    }
    held_json = {
        "pair_count": 5,
        "pairwise_accuracy": 0.92,
        "inversion_rate": 0.15,
        "mean_gap": 20.0,
        "mean_feature_deltas": {"wire_len_per_net": 310.0, "wire_bends_per_net": 1.1},
        "top_inversions": [{"circuit_id": "c1", "golden_score": 80.0, "flow_score": 78.0, "gap": 2.0}],
        "entries": [
            {
                "circuit_id": "offender_a",
                "feature_deltas": {
                    "wire_len_per_net": 950.5,
                    "wire_bends_per_net": 3.1,
                    "wire_crossings_per_net": 2.2,
                },
            },
            {
                "circuit_id": "offender_b",
                "feature_deltas": {
                    "wire_len_per_net": 420.0,
                    "wire_bends_per_net": 1.4,
                    "wire_crossings_per_net": 0.9,
                },
            },
        ],
    }
    rec = {
        "timestamp": "2026-12-16T00:00:00Z",
        "cktir_flow_version": "0.19.3",
        "corpus_sha": "abcdef1",
        "accepted_circuits": 15,
        "cal_n": 10,
        "heldout_n": 5,
        "cal_acc": 0.9,
        "heldout_acc": 0.92,
        "cal_inv": 0.1,
        "heldout_inv": 0.15,
        "cal_gap": 18.0,
        "heldout_gap": 20.0,
        "bt_weights": cal_json.get("weights", {}),
        "heldout_deltas": held_json["mean_feature_deltas"],
    }
    assert len(rec["bt_weights"]) == 10
    triggers = {
        "any_alert": False,
        "corpus_growth": False,
        "delta_accepted_circuits": 0,
        "inversion_alert": False,
        "regression_alert": False,
        "heldout_acc_drop": 0.0,
        "heldout_gap_worsen": 0.0,
        "reasons": [],
    }
    md = pub._render_dashboard(rec, None, triggers, held_json)
    assert "## Split Summary" in md
    assert "## Held-Out Mean Feature Deltas" in md
    assert "92.0%" in md
    # Blind-set isolation: never leak individual held-out circuit IDs or rows
    assert "Top Held-Out" not in md
    assert "offender_a" not in md
    assert "offender_b" not in md
    assert "`c1`" not in md


# ---------------------------------------------------------------------------
# PR-2: Post-wrap pin-facing orientation & intra-band swap refinement
# ---------------------------------------------------------------------------


def test_pr2_pin_orientation_flips_unlocked_and_respects_locked_refs() -> None:
    d1 = Device(ref="M1", kind="nmos", variant="lv", pins={"D": "n1", "G": "sig", "S": "gnd", "B": "gnd"})
    d2 = Device(ref="M2", kind="nmos", variant="lv", pins={"D": "sig", "G": "in2", "S": "gnd", "B": "gnd"})
    mod = Module(name="orient_test", ports={p: Port(name=p, direction="inout") for p in ("in2", "n1", "gnd")}, devices={"M1": d1, "M2": d2}, instances={})
    # Place M1 on the left and M2 on the right; M1's Gate faces left by default, opposite M2 on the right.
    placed = {
        "M1": render_device_symbol(d1, 120.0, 240.0, flip_x=False),
        "M2": render_device_symbol(d2, 340.0, 240.0, flip_x=False),
    }
    # Locked M1 must remain completely unchanged
    locked_res = optimize_device_orientations(
        mod, placed, {}, locked_refs=frozenset({"M1"}), rails={"gnd"}, min_hpwl_gain=10.0
    )
    assert locked_res["M1"].pins == placed["M1"].pins

    # Unlocked M1 should flip so Gate faces right toward M2 (strictly reducing HPWL)
    unlocked_res = optimize_device_orientations(
        mod, placed, {}, locked_refs=frozenset(), rails={"gnd"}, min_hpwl_gain=10.0
    )
    assert unlocked_res["M1"].pins["G"][0] > placed["M1"].pins["G"][0]
    # Determinism check
    unlocked_res2 = optimize_device_orientations(
        mod, placed, {}, locked_refs=frozenset(), rails={"gnd"}, min_hpwl_gain=10.0
    )
    assert unlocked_res["M1"].pins == unlocked_res2["M1"].pins


def test_pr2_band_x_order_opt_out_and_determinism() -> None:
    mod = _make_sample_analog_module()
    r1 = FlowSchematicCompiler(FlowConfig(optimize_pin_orientation=True)).compile(mod, solver="flow")
    r2 = FlowSchematicCompiler(FlowConfig(optimize_pin_orientation=True)).compile(mod, solver="flow")
    r_off = FlowSchematicCompiler(FlowConfig(optimize_pin_orientation=False)).compile(mod, solver="flow")
    assert r1.svg == r2.svg
    assert r1.metrics.hard_gates_passed
    assert r_off.metrics.hard_gates_passed

    # Locked refs must never move under refine_band_x_order
    devs = {ref: render_device_symbol(d, 120.0 + i * 140.0, 220.0) for i, (ref, d) in enumerate(mod.devices.items())}
    locked = frozenset(mod.devices.keys())
    out = refine_band_x_order(mod, devs, {}, locked_refs=locked, rails={"vdd", "gnd"})
    for ref in locked:
        assert out[ref].bbox == devs[ref].bbox


# ---------------------------------------------------------------------------
# PR-3: Direct-shot 0/1-bend routing polish & stub restraint
# ---------------------------------------------------------------------------


def test_pr3_try_direct_or_l_route_and_stub_restraint() -> None:
    # 2-pin collinear straight shot (0 bends)
    direct = try_direct_or_l_route([(100.0, 200.0), (260.0, 200.0)], [], ([], []), [])
    assert direct == [(100.0, 200.0, 260.0, 200.0)]

    # 2-pin L-route with obstacle on diagonal (legacy hits_direct would reject; new L-route picks clear elbow)
    diag_obs = [(160.0, 230.0, 200.0, 270.0)]
    l_route = try_direct_or_l_route([(100.0, 200.0), (260.0, 300.0)], diag_obs, ([], []), [])
    assert l_route is not None and len(l_route) == 2

    # Obstacles blocking midpoints of both L-elbows -> returns None cleanly
    both_obs = [(80.0, 230.0, 120.0, 270.0), (160.0, 180.0, 200.0, 220.0)]
    assert try_direct_or_l_route([(100.0, 200.0), (260.0, 300.0)], both_obs, ([], []), []) is None

    # 3-pin collinear horizontal spine fast path
    t_route = try_direct_or_l_route([(100.0, 200.0), (260.0, 200.0), (180.0, 280.0)], [], ([], []), [])
    assert t_route is not None and len(t_route) == 2

    # Stub restraint: regular signal nets & short low-fanout nets are restrained
    assert not should_promote_signal_stub("n_mid", [(0.0, 0.0), (120.0, 0.0)], 120.0, 4, span_threshold=520.0)
    assert not should_promote_signal_stub("vbias", [(0.0, 0.0), (120.0, 0.0)], 120.0, 4, span_threshold=520.0)
    assert should_promote_signal_stub("vbias", [(0.0, 0.0), (200.0, 0.0), (420.0, 0.0)], 420.0, 5, span_threshold=520.0)
    assert not should_promote_signal_stub("vbias", [(0.0, 0.0), (600.0, 0.0)], 600.0, 6, span_threshold=0.0)


# ---------------------------------------------------------------------------
# PR-4: Multi-candidate layout selection, CLI --candidates, & offline tuner
# ---------------------------------------------------------------------------


def test_pr4_candidate_search_k_determinism_monotonicity_and_cli() -> None:
    mod = _make_sample_analog_module()

    # k=1 must be byte-for-byte identical to default FlowConfig()
    r_def = FlowSchematicCompiler(FlowConfig()).compile(mod, solver="flow")
    r_k1 = FlowSchematicCompiler(FlowConfig(candidate_search_k=1)).compile(mod, solver="flow")
    assert r_def.svg == r_k1.svg

    # k=3 must be deterministic and score >= k=1 combined score
    r_k3_a = FlowSchematicCompiler(FlowConfig(candidate_search_k=3)).compile(mod, solver="flow")
    r_k3_b = FlowSchematicCompiler(FlowConfig(candidate_search_k=3)).compile(mod, solver="flow")
    assert r_k3_a.svg == r_k3_b.svg
    assert r_k3_a.metrics.hard_gates_passed
    assert compute_combined_score(r_k3_a) >= compute_combined_score(r_k1)

    # Roster & validation checks
    assert len(build_candidate_configs(FlowConfig(), 4)) == 4
    with pytest.raises(ValueError, match="candidate_search_k"):
        FlowConfig(candidate_search_k=5)
    with pytest.raises(ValueError, match="at least one candidate"):
        select_best_candidate([])

    # CLI --candidates argument parsing
    parser = build_parser()
    args = parser.parse_args(["render", "in.ckt.json", "--candidates", "3"])
    assert args.candidates == 3


def test_pr4_tune_layout_hyperparams_smoke(tmp_path: Path) -> None:
    tuner = _load_script_module("scripts/tune_layout_hyperparams.py", "tune_layout_hyperparams_v019")
    svg_stub = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300">'
        '<g class="symbol"><rect x="40" y="40" width="40" height="40"/></g>'
        '<g class="wires"><path data-net="n1" d="M 80 60 L 200 60"/></g>'
        "</svg>"
    )
    svg_p = tmp_path / "c1.svg"
    svg_p.write_text(svg_stub, encoding="utf-8")
    ckt_p = tmp_path / "c1.ckt.json"
    ckt_p.write_text(
        json.dumps(
            {
                "ir_version": "2.0",
                "root": "rc_test",
                "modules": {
                    "rc_test": {
                        "name": "rc_test",
                        "ports": {"in": {"direction": "in"}, "out": {"direction": "out"}, "gnd": {"direction": "gnd"}},
                        "devices": {
                            "R1": {"ref": "R1", "kind": "res", "variant": "poly", "pins": {"P": "in", "N": "out"}},
                            "C1": {"ref": "C1", "kind": "cap", "variant": "mim", "pins": {"P": "out", "N": "gnd"}},
                        },
                        "instances": {},
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    manifest_p = tmp_path / "manifest.json"
    manifest_p.write_text(
        json.dumps(
            {
                "entries": [
                    {
                        "id": "rc_test",
                        "split": "calibration",
                        "svg_path": str(svg_p),
                        "netlist_path": str(ckt_p),
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    out_p = tmp_path / "tuned.json"
    res = tuner.tune_hyperparameters(manifest_p, out_p, max_circuits=1, verify_heldout=False)
    assert out_p.exists()
    assert "best_params" in res
    assert set(res["best_params"].keys()) == {
        "crossing_penalty_weight",
        "signal_stub_span_threshold",
        "local_rail_span_threshold",
    }
