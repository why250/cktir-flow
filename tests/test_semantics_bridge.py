"""Tests for cktir.semantics -> semantic-layout-plan-v3 deterministic bridge (PR-2)."""
from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

from cktir import parse_design_dict

from cktir_flow.compiler import FlowSchematicCompiler
from cktir_flow.layer_b.semantic_plan import SEMANTIC_PLAN_V3_SCHEMA, parse_semantic_plan
from cktir_flow.layer_b.semantics_bridge import seed_plan_from_semantics

CKTIR_REPO = Path(__file__).resolve().parent.parent.parent / "cktir"


def _sample_diff_stage_dict() -> dict:
    return {
        "$schema": "cktir/v0.2",
        "module": "DIFF_STAGE_TEST",
        "ports": {
            "INP": "in",
            "INM": "in",
            "OUT": "out",
            "VBIAS": "in bias",
            "VDD": "inout power v=1.8",
            "VSS": "inout power v=0",
        },
        "devices": {
            "M1": "nmos (N1 INM TAIL B=VSS) w=4u l=180n",
            "M2": "nmos (OUT INP TAIL B=VSS) w=4u l=180n",
            "M3": "pmos (N1 N1 VDD B=VDD) w=8u l=180n",
            "M4": "pmos (OUT N1 VDD B=VDD) w=8u l=180n",
            "M5": "nmos (TAIL VBIAS VSS B=VSS) w=6u l=360n",
        },
    }


def test_graceful_noop_when_semantics_absent_or_older_cktir() -> None:
    # Simulate an older cktir>=4.1.0 Module without a semantics attribute
    legacy_mod = SimpleNamespace(
        name="LEGACY",
        ports={"VDD": SimpleNamespace(name="VDD")},
        devices={"M1": SimpleNamespace(ref="M1", kind="nmos", pins={"D": "OUT", "G": "IN", "S": "VSS", "B": "VSS"})},
        instances={},
    )
    assert seed_plan_from_semantics(legacy_mod) is None

    # Empty semantics also returns None
    design = parse_design_dict(_sample_diff_stage_dict())
    assert design.ok
    assert seed_plan_from_semantics(design.root) is None


def test_seed_plan_from_semantics_valid_v3_and_compiles_cleanly() -> None:
    raw = _sample_diff_stage_dict()
    raw["semantics"] = {
        "schema": "cktir-semantics/v0.1",
        "rails": {"power": ["VDD"], "ground": ["VSS"]},
        "motifs": [
            {"id": "dp1", "kind": "diff_pair", "devices": ["M1", "M2"], "source": "deterministic", "confidence": "fact"},
            {"id": "cm1", "kind": "current_mirror", "devices": ["M3", "M4"], "source": "deterministic", "confidence": "fact"},
        ],
        "blocks": [
            {"id": "input_pair", "role": "diff_input", "devices": ["M1", "M2"], "source": "llm", "confidence": "high"},
            {"id": "active_load", "role": "load", "devices": ["M3", "M4"], "source": "llm", "confidence": "high"},
        ],
        "signal_paths": [
            {"id": "main", "path": ["INP", "M2", "OUT"], "source": "human", "confidence": "fact"},
            {"id": "chain", "path": ["M1", "M3", "M4"], "source": "human", "confidence": "fact"},
        ],
        "feedback_nets": [
            {"net": "N1", "kind": "diode_mirror", "devices": ["M3"], "source": "llm", "confidence": "high"},
        ],
    }
    design = parse_design_dict(raw)
    assert design.ok
    # Attach semantics explicitly in case host cktir is older than PR-1
    if not getattr(design.root, "semantics", None):
        design.root.semantics = raw["semantics"]  # type: ignore[attr-defined]

    plan_dict = seed_plan_from_semantics(design.root)
    assert plan_dict is not None
    assert plan_dict["schema"] == SEMANTIC_PLAN_V3_SCHEMA
    assert plan_dict["partial"] is True
    assert plan_dict["rails"] == {"power": ["VDD"], "ground": ["VSS"]}
    assert ["M1", "M2"] in plan_dict["symmetry_pairs"]
    assert ["M3", "M4"] in plan_dict["symmetry_pairs"]
    assert plan_dict["signal_paths"] == [["M1", "M3", "M4"]]
    assert plan_dict["net_hints"]["feedback_nets"] == ["N1"]

    parsed = parse_semantic_plan(plan_dict, design.root.devices.keys(), design.root.instances.keys(), module=design.root)
    assert parsed.partial is True
    assert parsed.rails.power == ("VDD",)

    # End-to-end compile with use_cktir_semantics=True passes all hard gates with zero stubs
    compiler = FlowSchematicCompiler()
    snap, compiled = compiler.compile_with_snapshot(design.root, use_cktir_semantics=True)
    assert compiled.metrics.hard_gates_passed is True
    assert compiled.metrics.device_overlaps == 0
    assert snap.stubbed_nets == ()


def test_explicit_plan_precedence_over_cktir_semantics() -> None:
    raw = _sample_diff_stage_dict()
    raw["semantics"] = {
        "schema": "cktir-semantics/v0.1",
        "rails": {"power": ["VDD"], "ground": ["VSS"]},
        "motifs": [{"id": "dp1", "kind": "diff_pair", "devices": ["M1", "M2"], "source": "llm", "confidence": "high"}],
    }
    design = parse_design_dict(raw)
    if not getattr(design.root, "semantics", None):
        design.root.semantics = raw["semantics"]  # type: ignore[attr-defined]

    explicit_plan = {
        "schema": SEMANTIC_PLAN_V3_SCHEMA,
        "partial": True,
        "placements": [{"ref": "M5", "col": 2.0, "tier": 2.0}],
        "rails": {"power": ["VDD"], "ground": ["VSS"]},
    }
    compiler = FlowSchematicCompiler()
    snap_exp, comp_exp = compiler.compile_with_snapshot(design.root, semantic_plan=explicit_plan, use_cktir_semantics=True)
    snap_only, comp_only = compiler.compile_with_snapshot(design.root, semantic_plan=explicit_plan, use_cktir_semantics=False)
    assert comp_exp.metrics.hard_gates_passed is True
    assert comp_exp.svg == comp_only.svg
    assert snap_exp.stubbed_nets == snap_only.stubbed_nets


def test_stale_and_dangling_entries_filtered_before_seeding() -> None:
    raw = _sample_diff_stage_dict()
    raw["semantics"] = {
        "schema": "cktir-semantics/v0.1",
        "rails": {"power": ["VDD", "GHOST_VDD"], "ground": ["VSS"]},
        "motifs": [
            {"id": "bad", "kind": "diff_pair", "devices": ["M1", "M_DELETED"], "source": "llm", "confidence": "high"},
        ],
        "feedback_nets": [{"net": "NON_EXISTENT", "source": "llm", "confidence": "low"}],
    }
    design = parse_design_dict(raw)
    if not getattr(design.root, "semantics", None):
        design.root.semantics = copy.deepcopy(raw["semantics"])  # type: ignore[attr-defined]

    plan_dict = seed_plan_from_semantics(design.root)
    assert plan_dict is not None
    assert plan_dict["rails"] == {"power": ["VDD"], "ground": ["VSS"]}
    assert "symmetry_pairs" not in plan_dict
    assert "net_hints" not in plan_dict


def test_cli_use_cktir_semantics_smoke(tmp_path: Path) -> None:
    ckt_path = tmp_path / "diff_sem.ckt.json"
    svg_path = tmp_path / "diff_sem.svg"
    raw = _sample_diff_stage_dict()
    raw["semantics"] = {
        "schema": "cktir-semantics/v0.1",
        "rails": {"power": ["VDD"], "ground": ["VSS"]},
        "motifs": [{"id": "dp1", "kind": "diff_pair", "devices": ["M1", "M2"], "source": "deterministic", "confidence": "fact"}],
    }
    ckt_path.write_text(json.dumps(raw, indent=2), encoding="utf-8")

    res = subprocess.run(
        [sys.executable, "-m", "cktir_flow.cli", "render", str(ckt_path), "-o", str(svg_path), "--use-cktir-semantics", "--strict", "--json"],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stderr
    assert svg_path.exists()
    summary = json.loads(res.stdout.strip())
    assert summary["hard_gates_passed"] is True
