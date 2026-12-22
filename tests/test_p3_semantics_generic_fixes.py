"""Regression tests for P3 generic semantics_bridge & Ring-1 fixes (G3, G4, G5)."""
from __future__ import annotations

from dataclasses import replace

from cktir import parse_design_dict

from cktir_flow import FlowSchematicCompiler
from cktir_flow.layer_b.p4_semantic import _compute_group_col_offsets
from cktir_flow.layer_b.semantic_plan import SemanticDeviceSlot, SemanticGroup, SemanticLayoutPlan
from cktir_flow.layer_b.semantics_bridge import project_plan_to_core_module, seed_plan_from_semantics


def _with_semantics(mod: object, sem: dict) -> object:
    """Attach a semantics dict across both cktir>=6.0 (Module.semantics) and legacy cktir 4.x/5.x."""
    if hasattr(mod, "semantics"):
        return replace(mod, semantics=sem)  # type: ignore[arg-type]
    object.__setattr__(mod, "semantics", sem)
    return mod


def test_g3_auxiliary_rail_tie_block_omitted_and_core_projection_filters_refs() -> None:
    """Rail-only passive tie blocks must not enter ordered stage groups; core projection drops dock refs."""
    raw = {
        "$schema": "cktir/v0.2",
        "module": "VCO_WITH_TIES",
        "ports": {"OUTP": "out", "OUTN": "out", "VDD": "inout power", "VSS": "inout power"},
        "devices": {
            "M1": "nmos (OUTP OUTN VSS B=VSS) w=4u l=180n",
            "M2": "nmos (OUTN OUTP VSS B=VSS) w=4u l=180n",
            "RTIE1": "res (VDD VSS) 10k",
            "RTIE2": "res (VSS VSS) 1k",
        },
    }
    sem = {
        "schema": "cktir-semantics/v0.2",
        "rails": {"power": ["VDD"], "ground": ["VSS"]},
        "blocks": [
            {"id": "active_core", "devices": ["M1", "M2"]},
            {"id": "well_ties", "devices": ["RTIE1", "RTIE2"]},
        ],
        "matching": [{"devices": ["M1", "M2"]}],
    }
    mod = _with_semantics(parse_design_dict(raw).root, sem)
    seed = seed_plan_from_semantics(mod)
    assert seed is not None
    assert [g["id"] for g in seed.get("groups", [])] == ["active_core"]
    assert seed.get("symmetry_pairs") == [["M1", "M2"]]

    # Core projection cleanly filters refs removed by tap/dummy docks
    plan = SemanticLayoutPlan(
        placements=(),
        partial=True,
        symmetry_pairs=(("M1", "M2"), ("M1", "RTIE1")),
        groups=(SemanticGroup(id="active_core", refs=("M1", "M2", "RTIE1"), order=0),),
    )
    core_only = parse_design_dict(
        {
            "$schema": "cktir/v0.2",
            "module": "CORE",
            "ports": {"OUTP": "out", "OUTN": "out", "VSS": "inout power"},
            "devices": {
                "M1": "nmos (OUTP OUTN VSS B=VSS) w=4u l=180n",
                "M2": "nmos (OUTN OUTP VSS B=VSS) w=4u l=180n",
            },
        }
    ).root
    proj = project_plan_to_core_module(plan, core_only)
    assert proj.symmetry_pairs == (("M1", "M2"),)
    assert proj.groups == (SemanticGroup(id="active_core", refs=("M1", "M2"), order=0),)


def test_g4_purely_passive_module_omits_groups_and_non_active_matching_not_mirrored() -> None:
    """Purely passive networks keep native vertical shunt alignment; non-active matching never mirror-folds."""
    passive_raw = {
        "$schema": "cktir/v0.2",
        "module": "TCOIL_RC",
        "ports": {"IN": "in", "OUT": "out", "VSS": "inout power"},
        "devices": {
            "L1": "ind (IN MID) 1n",
            "L2": "ind (MID OUT) 1n",
            "C1": "cap (MID VSS) 100f",
            "R1": "res (OUT VSS) 50",
        },
    }
    passive_sem = {
        "schema": "cktir-semantics/v0.2",
        "rails": {"ground": ["VSS"]},
        "blocks": [
            {"id": "coil", "devices": ["L1", "L2"]},
            {"id": "shunt", "devices": ["C1", "R1"]},
        ],
        "matching": [{"devices": ["L1", "L2"]}],
        "signal_paths": [{"id": "main", "path": ["IN", "L1", "MID", "L2", "OUT"]}],
    }
    mod = _with_semantics(parse_design_dict(passive_raw).root, passive_sem)
    seed = seed_plan_from_semantics(mod)
    assert seed is not None
    assert "groups" not in seed
    assert "symmetry_pairs" not in seed
    assert seed.get("signal_paths") == [["L1", "L2"]]
    assert seed.get("port_sides") == {"left": ["IN"], "right": ["OUT"]}

    res = FlowSchematicCompiler().compile(mod, solver="flow", use_cktir_semantics=True)
    assert res.metrics.hard_gates_passed is True

    # Subcircuit instance matching must also not emit mirror symmetry_pairs
    inst_raw = {
        "$schema": "cktir/v0.2",
        "module": "PFD_INST",
        "ports": {"CLK": "in", "UP": "out", "DN": "out", "VDD": "inout power", "VSS": "inout power"},
        "instances": {
            "XUP": "DFF (D=VDD CLK=CLK Q=UP VDD=VDD VSS=VSS)",
            "XDN": "DFF (D=VDD CLK=CLK Q=DN VDD=VDD VSS=VSS)",
        },
    }
    inst_sem = {
        "schema": "cktir-semantics/v0.2",
        "rails": {"power": ["VDD"], "ground": ["VSS"]},
        "matching": [{"devices": ["XUP", "XDN"]}],
    }
    inst_mod = _with_semantics(parse_design_dict(inst_raw).root, inst_sem)
    inst_seed = seed_plan_from_semantics(inst_mod)
    assert inst_seed is not None
    assert "symmetry_pairs" not in inst_seed


def test_g5_dense_block_group_band_offset_compacts_horizontal_span() -> None:
    """Dense >=25-element semantic plans use compact 0.25 inter-stage band step instead of 0.6."""
    small_slots = [SemanticDeviceSlot(ref=f"M{i}", col=float(i // 2), tier=float(i % 2)) for i in range(6)]
    small_plan = SemanticLayoutPlan(
        placements=tuple(small_slots),
        groups=(
            SemanticGroup(id="g0", refs=("M0", "M1"), order=0),
            SemanticGroup(id="g1", refs=("M4", "M5"), order=1),
        ),
    )
    small_off = _compute_group_col_offsets(small_plan, {s.ref: s for s in small_slots})
    assert small_off["M4"] == 0.6

    dense_slots = [SemanticDeviceSlot(ref=f"M{i}", col=float(i // 5), tier=float(i % 5)) for i in range(30)]
    dense_plan = SemanticLayoutPlan(
        placements=tuple(dense_slots),
        groups=(
            SemanticGroup(id="g0", refs=tuple(f"M{i}" for i in range(10)), order=0),
            SemanticGroup(id="g1", refs=tuple(f"M{i}" for i in range(20, 30)), order=1),
        ),
    )
    dense_off = _compute_group_col_offsets(dense_plan, {s.ref: s for s in dense_slots})
    assert dense_off["M20"] == 0.25
