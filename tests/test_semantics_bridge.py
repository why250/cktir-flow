"""Tests for cktir.semantics -> zero-coordinate SemanticHints deterministic bridge."""
from __future__ import annotations

import copy
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from cktir import parse_design_dict
from cktir.model import Design, Device, Instance, Module, Port

from cktir_flow.cli import main as cli_main
from cktir_flow.compiler import FlowSchematicCompiler
from cktir_flow.layer_b.semantics_bridge import SemanticHints, seed_hints_from_semantics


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


def _attach_semantics(module: object, sem: dict) -> None:
    if not getattr(module, "semantics", None):
        module.semantics = sem  # type: ignore[attr-defined]


def test_graceful_noop_when_semantics_absent_or_older_cktir() -> None:
    legacy_mod = SimpleNamespace(
        name="LEGACY",
        ports={"VDD": SimpleNamespace(name="VDD")},
        devices={"M1": SimpleNamespace(ref="M1", kind="nmos", pins={"D": "OUT", "G": "IN", "S": "VSS", "B": "VSS"})},
        instances={},
    )
    assert seed_hints_from_semantics(legacy_mod) is None

    design = parse_design_dict(_sample_diff_stage_dict())
    assert design.ok
    assert seed_hints_from_semantics(design.root) is None


def test_seed_hints_from_semantics_and_compiles_cleanly() -> None:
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
    _attach_semantics(design.root, raw["semantics"])

    hints = seed_hints_from_semantics(design.root)
    assert isinstance(hints, SemanticHints)
    assert hints.rails.power == ("VDD",)
    assert hints.rails.ground == ("VSS",)
    assert ("M1", "M2") in hints.symmetry_pairs
    assert ("M3", "M4") in hints.symmetry_pairs
    assert hints.signal_paths == (("M1", "M3", "M4"),)
    assert hints.port_sides_map() == {"left": ("INP",), "right": ("OUT",)}
    assert hints.feedback_nets == ("N1",)

    compiler = FlowSchematicCompiler()
    snap, compiled = compiler.compile_with_snapshot(design.root, use_cktir_semantics=True)
    assert compiled.metrics.hard_gates_passed is True
    assert compiled.metrics.device_overlaps == 0
    assert snap.stubbed_nets == ()
    assert "N1" in snap.feedback_cuts


def test_single_device_signal_path_extracts_port_sides() -> None:
    mod = Module(
        name="CS_STAGE",
        ports={
            "VIN": Port("VIN", "in", "signal"),
            "VOUT": Port("VOUT", "out", "signal"),
            "VDD": Port("VDD", "inout", "power"),
            "VSS": Port("VSS", "inout", "ground"),
        },
        devices={
            "M1": Device("M1", "nmos", "svt", {"D": "VOUT", "G": "VIN", "S": "VSS", "B": "VSS"}),
            "R1": Device("R1", "res", "poly", {"P": "VDD", "N": "VOUT"}),
        },
    )
    _attach_semantics(
        mod,
        {
            "schema": "cktir-semantics/v0.1",
            "signal_paths": [{"id": "main", "path": ["VIN", "M1", "VOUT"], "source": "human", "confidence": "fact"}],
        },
    )
    hints = seed_hints_from_semantics(mod)
    assert hints is not None
    assert hints.port_sides_map() == {"left": ("VIN",), "right": ("VOUT",)}
    assert hints.signal_paths == ()

    _, compiled = FlowSchematicCompiler().compile_with_snapshot(mod, use_cktir_semantics=True)
    assert compiled.metrics.hard_gates_passed is True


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
    _attach_semantics(design.root, copy.deepcopy(raw["semantics"]))

    hints = seed_hints_from_semantics(design.root)
    assert hints is not None
    assert hints.rails.power == ("VDD",)
    assert hints.rails.ground == ("VSS",)
    assert all("M_DELETED" not in pair for pair in hints.symmetry_pairs)
    assert hints.feedback_nets == ()


def test_compile_geometry_forwards_use_cktir_semantics() -> None:
    raw = _sample_diff_stage_dict()
    raw["semantics"] = {
        "schema": "cktir-semantics/v0.1",
        "rails": {"power": ["VDD"], "ground": ["VSS"]},
        "motifs": [{"id": "dp1", "kind": "diff_pair", "devices": ["M1", "M2"], "source": "deterministic", "confidence": "fact"}],
        "signal_paths": [{"id": "main", "path": ["INP", "M2", "OUT"], "source": "human", "confidence": "fact"}],
    }
    design = parse_design_dict(raw)
    _attach_semantics(design.root, raw["semantics"])

    from cktir_flow.config import FlowConfig
    compiler = FlowSchematicCompiler(FlowConfig(engine="p1p7"))
    geom = compiler.compile_geometry(design.root, use_cktir_semantics=True)
    snap, _ = compiler.compile_with_snapshot(design.root, use_cktir_semantics=True)
    assert set(geom.placements.keys()) == set(design.root.devices.keys())
    for ref, sr in snap.placed_devs:
        x1, y1, x2, y2 = sr.bbox
        assert geom.placements[ref].x == pytest.approx(round((x1 + x2) * 0.5, 4))
        assert geom.placements[ref].y == pytest.approx(round((y1 + y2) * 0.5, 4))


def test_cli_propagates_use_cktir_semantics_to_submodules(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sub_mod = Module(
        name="SUB_STAGE",
        ports={
            "IN": Port("IN", "in", "signal"),
            "OUT": Port("OUT", "out", "signal"),
            "VP": Port("VP", "inout", "signal"),
            "VN": Port("VN", "inout", "signal"),
        },
        devices={
            "M1": Device("M1", "nmos", "svt", {"D": "OUT", "G": "IN", "S": "VN", "B": "VN"}),
            "M2": Device("M2", "pmos", "svt", {"D": "OUT", "G": "IN", "S": "VP", "B": "VP"}),
        },
    )
    _attach_semantics(
        sub_mod,
        {
            "schema": "cktir-semantics/v0.1",
            "rails": {"power": ["VP"], "ground": ["VN"]},
            "signal_paths": [{"id": "s", "path": ["IN", "M1", "OUT"], "source": "human", "confidence": "fact"}],
        },
    )
    top_mod = Module(
        name="TOP_HIER",
        ports={
            "VIN": Port("VIN", "in", "signal"),
            "VOUT": Port("VOUT", "out", "signal"),
            "VP": Port("VP", "inout", "signal"),
            "VN": Port("VN", "inout", "signal"),
        },
        instances={
            "X1": Instance("X1", "SUB_STAGE", {"IN": "VIN", "OUT": "VOUT", "VP": "VP", "VN": "VN"}),
        },
    )
    all_mods = {"TOP_HIER": top_mod, "SUB_STAGE": sub_mod}
    dummy_in = tmp_path / "top.ckt.json"
    dummy_in.write_text("{}", encoding="utf-8")

    monkeypatch.setattr(
        "cktir_flow.cli._load_modules",
        lambda _p, *, subckt, pdk: (Design(root=top_mod, modules=all_mods), top_mod, all_mods),
    )

    seen_calls: list[tuple[str, bool]] = []
    orig_compile = FlowSchematicCompiler.compile_with_geometry

    def _spy_compile(self, mod, *args, **kwargs):
        seen_calls.append((mod.name, bool(kwargs.get("use_cktir_semantics", False))))
        return orig_compile(self, mod, *args, **kwargs)

    pytest.importorskip("cktir_eda")
    monkeypatch.setattr(FlowSchematicCompiler, "compile_with_geometry", _spy_compile)

    html_out = tmp_path / "top.html"
    rnl_out = tmp_path / "top.rnl.sp"
    eda_dir = tmp_path / "eda_cells"
    rc = cli_main(
        [
            "render",
            str(dummy_in),
            "--recursive",
            "--html",
            str(html_out),
            "--rnl",
            str(rnl_out),
            "--eda-source-dir",
            str(eda_dir),
            "--use-cktir-semantics",
            "--json",
        ]
    )
    assert rc == 0
    assert html_out.is_file() and rnl_out.is_file()
    assert (eda_dir / "SUB_STAGE.eda.json").is_file()
    assert ("TOP_HIER", True) in seen_calls
    assert ("SUB_STAGE", True) in seen_calls
    assert all(flag for _, flag in seen_calls)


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


@pytest.mark.skipif(
    importlib.util.find_spec("cktir.semantics") is None,
    reason="requires host cktir with cktir.semantics module",
)
def test_cli_real_disk_submodule_semantics_roundtrip(tmp_path: Path) -> None:
    sub_path = tmp_path / "sub_stage.ckt.json"
    top_path = tmp_path / "top_sem.ckt.json"
    sub_dict = {
        "$schema": "cktir/v0.2",
        "module": "SUB_STAGE_DISK",
        "ports": {"IN": "in", "OUT": "out", "VDD": "inout power v=1.8", "VSS": "inout power v=0"},
        "devices": {
            "M1": "nmos (OUT IN VSS B=VSS) w=2u l=180n",
            "M2": "pmos (OUT IN VDD B=VDD) w=4u l=180n",
        },
        "semantics": {
            "schema": "cktir-semantics/v0.1",
            "rails": {"power": ["VDD"], "ground": ["VSS"]},
            "signal_paths": [{"id": "sig", "path": ["IN", "M1", "OUT"], "source": "human", "confidence": "fact"}],
        },
    }
    top_dict = {
        "$schema": "cktir/v0.2",
        "module": "TOP_DISK",
        "imports": {"SUB_STAGE_DISK": "./sub_stage.ckt.json"},
        "ports": {"VIN": "in", "VOUT": "out", "VDD": "inout power v=1.8", "VSS": "inout power v=0"},
        "instances": {"X1": "SUB_STAGE_DISK (IN=VIN OUT=VOUT VDD=VDD VSS=VSS)"},
    }
    sub_path.write_text(json.dumps(sub_dict, indent=2), encoding="utf-8")
    top_path.write_text(json.dumps(top_dict, indent=2), encoding="utf-8")

    html_out = tmp_path / "top_disk.html"
    res = subprocess.run(
        [
            sys.executable,
            "-m",
            "cktir_flow.cli",
            "render",
            str(top_path),
            "--recursive",
            "--html",
            str(html_out),
            "--use-cktir-semantics",
            "--strict",
            "--json",
        ],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stderr
    assert html_out.is_file()
    summary = json.loads(res.stdout.strip())
    assert summary["hard_gates_passed"] is True


def _has_synthesize_semantics() -> bool:
    try:
        import cktir.semantics as _sem
        return callable(getattr(_sem, "synthesize_semantics", None))
    except ImportError:
        return False


@pytest.mark.skipif(not _has_synthesize_semantics(), reason="requires cktir synthesize_semantics (v0.2)")
def test_auto_synthesize_from_constraints_and_hints_without_semantics_block() -> None:
    raw = _sample_diff_stage_dict()
    raw["constraints"] = {"match": [["M1", "M2"], ["M3", "M4"]]}
    raw["hints"] = {"flow": [["INP", "M2", "OUT"]]}
    design = parse_design_dict(raw)
    assert design.ok and design.root.semantics == {}

    hints = seed_hints_from_semantics(design.root)
    assert hints is not None
    assert ("M1", "M2") in hints.symmetry_pairs
    assert ("M3", "M4") in hints.symmetry_pairs
    assert hints.port_sides_map() == {"left": ("INP",), "right": ("OUT",)}
    assert hints.rails.power == ("VDD",)
    assert hints.rails.ground == ("VSS",)


@pytest.mark.skipif(not _has_synthesize_semantics(), reason="requires cktir synthesize_semantics (v0.2)")
def test_compact_v02_zero_hash_semantics_fuses_live_motifs() -> None:
    raw = _sample_diff_stage_dict()
    raw["semantics"] = {
        "blocks": {"input_pair": ["M1", "M2"], "active_load": ["M3", "M4"]},
        "signal_paths": [["INP", "M2", "OUT"]],
        "feedback_nets": ["N1"],
    }
    design = parse_design_dict(raw)
    assert design.ok

    hints = seed_hints_from_semantics(design.root)
    assert hints is not None
    assert ("M1", "M2") in hints.symmetry_pairs
    assert ("M3", "M4") in hints.symmetry_pairs
    assert [g.id for g in hints.groups] == ["input_pair", "active_load"]
    assert hints.port_sides_map() == {"left": ("INP",), "right": ("OUT",)}
    assert hints.feedback_nets == ("N1",)

    _, compiled = FlowSchematicCompiler().compile_with_snapshot(design.root, use_cktir_semantics=True)
    assert compiled.metrics.hard_gates_passed is True
    assert compiled.metrics.device_overlaps == 0


def test_apply_group_band_offsets_shifts_real_symbol_render_without_attr_error() -> None:
    from cktir_flow.layer_a.primitives import SymbolRender
    from cktir_flow.layer_b.semantics_bridge import (
        SemanticGroup,
        SemanticHints,
        apply_group_band_offsets,
    )
    from cktir_flow.layer_b.snapshot import PassSnapshot

    s_a = SymbolRender(
        svg='<g data-ref="M1"/>',
        pins={"D": (100.0, 66.0), "G": (66.0, 100.0), "S": (100.0, 134.0)},
        bbox=(66.0, 66.0, 134.0, 134.0),
        cx=100.0,
        cy=100.0,
        flip_x=True,
    )
    s_b = SymbolRender(
        svg='<g data-ref="M2"/>',
        pins={"D": (380.0, 66.0), "G": (346.0, 100.0), "S": (380.0, 134.0)},
        bbox=(346.0, 66.0, 414.0, 134.0),
        cx=380.0,
        cy=100.0,
    )
    snap = PassSnapshot(
        stage="P4",
        module_name="BAND_SHIFT_TEST",
        placed_devs=(("M1", s_a), ("M2", s_b)),
    )
    hints = SemanticHints(
        groups=(
            SemanticGroup(id="in_stage", refs=("M1",), order=0),
            SemanticGroup(id="out_stage", refs=("M2",), order=1),
        )
    )
    out = apply_group_band_offsets(snap, hints, col_pitch=140.0, grid_unit=20)
    devs = dict(out.placed_devs)
    assert devs["M1"].cx == 100.0 and devs["M1"].flip_x is True
    assert devs["M2"].cx > 380.0
    assert devs["M2"].pins["D"][0] == 380.0 + (devs["M2"].cx - 380.0)
