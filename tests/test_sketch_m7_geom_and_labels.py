"""Tests for Milestone M7 Track PR-M7-1 (geom_export dedup/is_instance & label breathing gap)."""
from __future__ import annotations

from pathlib import Path

from cktir import parse_design_dict

from cktir_flow.layer_a.primitives import SymbolRender, symbol_center_xy
from cktir_flow.sketch import (
    BranchSpec,
    PlacedSketchElement,
    RailSpec,
    SketchGeometryLock,
    SketchSpec,
    compile_sketch,
    lock_to_geometry_plan,
    solve_cohort_labels,
)
from cktir_flow.sketch.labels import count_label_collisions


def test_lock_to_geometry_plan_dedups_rail_segments_and_classifies_instance_arrays() -> None:
    doc = {
        "$schema": "cktir/v0.2",
        "module": "RAIL_AND_ARRAY_TEST",
        "ports": {"in0": "in signal", "out0": "out signal", "VDD": "inout power", "VSS": "inout power"},
        "devices": {
            "M1": "nmos (out0 in0 VSS B=VSS) w=2u l=180n",
            "M2": "pmos (out0 in0 VDD B=VDD) w=4u l=180n",
        },
    }
    mod = parse_design_dict(doc).root
    spec = SketchSpec(
        module_name="RAIL_AND_ARRAY_TEST",
        branches=(BranchSpec("b0", ("M2", "M1"), axis_x=100, top_y=80, gap=20),),
        rails=(
            RailSpec("VDD", "power", y=40, x_span=(60, 140), marker_x=100, taps=(("M2", "S"),)),
            RailSpec("VSS", "ground", y=200, x_span=(60, 140), marker_x=100, taps=(("M1", "S"),)),
        ),
    )
    lock, viols = compile_sketch(mod, spec)
    assert viols == ()

    # Add a synthetic folded InstanceArray element whose ref is absent from scalar mod.instances
    folded_inst = PlacedSketchElement(
        ref="XSW[0:7]", kind="subckt", x=240, y=120, orient="R0",
        pins=(("A", (200, 120)), ("Y", (280, 120))), keepout=(200, 100, 280, 140),
        is_instance=True, module_name="TGATE",
    )
    lock_with_arr = SketchGeometryLock(
        module_name=lock.module_name, grid_step=lock.grid_step,
        elements=(*lock.elements, folded_inst),
        wires=lock.wires, stubs=lock.stubs, rails=lock.rails,
        markers=lock.markers, junctions=lock.junctions,
        implicit_ties=lock.implicit_ties, labels=lock.labels,
    )
    plan = lock_to_geometry_plan(mod, lock_with_arr)
    assert plan.geometry_plan_version == 2
    assert plan.placements["XSW[0:7]"].role == "instance"
    assert plan.placements["M1"].role == "general"

    # Rail bus segments must appear at most once per net (no duplicate (60,40,140,40) from lock.wires + lock.rails)
    for net in ("VDD", "VSS"):
        segs = plan.wires[net]
        canon = [((s[0], s[1], s[2], s[3]) if (s[0], s[1]) <= (s[2], s[3]) else (s[2], s[3], s[0], s[1])) for s in segs]
        assert len(canon) == len(set(canon)), f"Duplicate segments on {net}: {segs}"


def test_label_solver_enforces_breathing_gap_on_mirrored_diff_pair() -> None:
    from scripts.eval_sketch_live_benchmark import _build_ahuja_ota_24dev

    mod, spec = _build_ahuja_ota_24dev()
    lock, viols = compile_sketch(mod, spec)
    assert viols == ()
    labels = solve_cohort_labels(lock, port_nets=frozenset(mod.ports))
    ll_strict, lw_hits = count_label_collisions(lock, labels, port_nets=frozenset(mod.ports), min_gap=0)
    ll_gap, _ = count_label_collisions(lock, labels, port_nets=frozenset(mod.ports), min_gap=2)
    assert ll_strict == 0
    assert lw_hits == 0
    assert ll_gap == 0


def test_symbol_center_xy_matches_bbox_midpoint() -> None:
    sym = SymbolRender(svg="", pins={}, bbox=(10.0, 20.0, 50.0, 80.0))
    assert symbol_center_xy(sym) == (30.0, 50.0)


def test_m9_multi_theme_style_profiles_and_lockfile_replay(tmp_path: Path) -> None:
    """PR-M9-1: resolve_style_profile + render_sketch_svg/render_from_lockfile support classic/paper/dark/xschem."""
    import json

    import pytest
    from cktir import parse_design_dict
    from cktir.schematic import audit_svg_connectivity

    from cktir_flow.sketch import (
        BranchSpec,
        MarkerSpec,
        RailSpec,
        RouteSpec,
        SketchSpec,
        StubSpec,
        compile_sketch,
        render_from_lockfile,
        render_sketch_svg,
    )
    from cktir_flow.sketch.style import SKETCH_THEMES, TEXTBOOK_STYLE, resolve_style_profile

    assert resolve_style_profile(None) == TEXTBOOK_STYLE
    assert resolve_style_profile("classic") == TEXTBOOK_STYLE
    assert resolve_style_profile(TEXTBOOK_STYLE) == TEXTBOOK_STYLE
    with pytest.raises(ValueError, match="Unknown sketch theme"):
        resolve_style_profile("neon-invalid")

    mod = parse_design_dict({
        "$schema": "cktir/v0.2",
        "module": "THEME_CS",
        "ports": {"vin": "in signal", "vout": "out signal", "VDD": "inout power", "VSS": "inout power"},
        "devices": {"R1": "res (VDD vout) value=10k", "M1": "nmos (vout vin VSS B=VSS) w=2u l=180n"},
    }).root
    assert mod is not None
    spec = SketchSpec(
        "THEME_CS",
        branches=(BranchSpec("main", ("R1", "M1"), axis_x=100, top_y=60, gap=20),),
        rails=(RailSpec("VDD", "power", 20, (60, 140), 100, (("R1", "P"),)),),
        routes=(RouteSpec("vout", "direct", a=("R1", "N"), b=("M1", "D")),),
        stubs=(StubSpec("M1", "G", "vin", "left", 20), StubSpec("M1", "D", "vout", "right", 20)),
        markers=(MarkerSpec("M1", "S", "VSS", "ground", "down", 10),),
    )
    lock, viols = compile_sketch(mod, spec)
    assert viols == ()
    lock_p = tmp_path / "theme_cs.geom.json"
    lock_p.write_text(json.dumps(lock.to_dict()), encoding="utf-8")

    for tname in ("classic", "paper", "dark", "xschem"):
        st = SKETCH_THEMES[tname]
        comp = render_sketch_svg(mod, lock, theme=tname)
        assert f'fill="{st.bg}"' in comp.svg
        assert f'stroke="{st.fg}"' in comp.svg
        assert audit_svg_connectivity(comp, mod).passed is True
        comp_rr = render_from_lockfile(mod, lock_p, theme=tname)
        assert f'fill="{st.bg}"' in comp_rr.svg and f'stroke="{st.fg}"' in comp_rr.svg


def test_m10_dc_op_badges_and_synthesize_loop_theme() -> None:
    """PR-M10-1: dc_op emits themed node-voltage pills passing audit_svg_connectivity; synthesize_sketch_loop forwards theme."""
    from cktir import parse_design_dict
    from cktir.schematic import audit_svg_connectivity

    from cktir_flow.sketch import (
        SKETCH_THEMES,
        BranchSpec,
        MarkerSpec,
        RailSpec,
        RouteSpec,
        SketchSpec,
        StubSpec,
        compile_sketch,
        render_sketch_svg,
        synthesize_sketch_loop,
    )

    mod = parse_design_dict({
        "$schema": "cktir/v0.2",
        "module": "DCOP_CS",
        "ports": {"vin": "in signal", "vout": "out signal", "VDD": "inout power", "VSS": "inout power"},
        "devices": {"R1": "res (VDD vout) value=10k", "M1": "nmos (vout vin VSS B=VSS) w=2u l=180n"},
    }).root
    assert mod is not None
    spec = SketchSpec(
        "DCOP_CS",
        branches=(BranchSpec("main", ("R1", "M1"), axis_x=100, top_y=60, gap=20),),
        rails=(RailSpec("VDD", "power", 20, (60, 140), 100, (("R1", "P"),)),),
        routes=(RouteSpec("vout", "direct", a=("R1", "N"), b=("M1", "D")),),
        stubs=(StubSpec("M1", "G", "vin", "left", 20), StubSpec("M1", "D", "vout", "right", 20)),
        markers=(MarkerSpec("M1", "S", "VSS", "ground", "down", 10),),
    )
    lock, viols = compile_sketch(mod, spec)
    assert viols == ()

    # Default dc_op=None emits zero badges
    base = render_sketch_svg(mod, lock)
    assert "dc-op-badges" not in base.svg
    assert '<g class="net-stub" data-net="vin">' in base.svg
    assert '<g class="power-rail" data-net="VDD">' in base.svg
    assert '<g class="ground-flag" data-net="VSS">' in base.svg

    # Non-empty dc_op renders themed voltage pills passing connectivity audit
    dc_op = {"vout": 1.25, "vin": 0.45}
    for tname in ("classic", "paper", "dark", "xschem"):
        st = SKETCH_THEMES[tname]
        comp = render_sketch_svg(mod, lock, dc_op=dc_op, theme=tname)
        assert 'class="dc-op-badges"' in comp.svg
        assert 'data-dc-net="vout"' in comp.svg and "1.25V" in comp.svg
        assert 'data-dc-net="vin"' in comp.svg and "450mV" in comp.svg
        assert f'fill="{st.badge_bg}"' in comp.svg and f'fill="{st.badge_fg}"' in comp.svg
        assert audit_svg_connectivity(comp, mod).passed is True

    # synthesize_sketch_loop forwards theme
    _, loop_dark, lviols = synthesize_sketch_loop(mod, lambda _p: spec, max_repairs=0, theme="dark")
    assert lviols == () and "#0f172a" in loop_dark.svg
