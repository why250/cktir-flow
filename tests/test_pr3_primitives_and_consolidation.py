"""Regression tests for PR-3 shared primitives, circular-import removal, and split consolidation."""
from __future__ import annotations

from pathlib import Path

from cktir.model import Device, Module, Port

from cktir_flow.layer_a.primitives import render_device_symbol
from cktir_flow.layer_b.candidates import (
    CandidateResult,
    build_candidate_configs,
    choose_candidate,
    compute_combined_score,
    select_best_candidate,
)
from cktir_flow.layer_b.netlist_query import (
    UnionFind,
    collect_net_pins,
    device_touches_conducting,
    net_hpwl,
    other_conducting_net,
    snap_grid,
    total_signal_hpwl,
)
from cktir_flow.layer_b.p4_parallel_fold import resize_svg_canvas_frame


def test_netlist_query_primitives() -> None:
    """UnionFind, snap_grid, conducting-terminal helpers, and HPWL queries work deterministically."""
    uf = UnionFind(["M1", "M2", "M3", "M4"])
    uf.union("M2", "M1")
    uf.union("M4", "M3")
    assert uf.groups() == [["M1", "M2"], ["M3", "M4"]]
    assert snap_grid(47.0, 20.0) == 40.0
    assert snap_grid(52.0, 20.0) == 60.0

    m1 = Device(ref="M1", kind="nmos", variant="nmos", pins={"D": "out", "G": "in", "S": "VSS", "B": "VSS"})
    assert other_conducting_net(m1, "out") == "VSS"
    assert other_conducting_net(m1, "VSS") == "out"
    assert other_conducting_net(m1, "in") == ""
    assert device_touches_conducting(m1, "out")
    assert not device_touches_conducting(m1, "in")

    r1 = Device(ref="R1", kind="res", variant="res", pins={"P": "VDD", "N": "out"})
    mod = Module(
        name="qtest",
        ports={"in": Port(name="in", direction="in"), "out": Port(name="out", direction="out")},
        devices={"M1": m1, "R1": r1},
    )
    placed = {
        "M1": render_device_symbol(m1, 100.0, 200.0),
        "R1": render_device_symbol(r1, 100.0, 100.0),
    }
    nets = collect_net_pins(mod, placed, skip_nets={"VDD", "VSS"})
    assert set(nets.keys()) == {"in", "out"}
    assert net_hpwl(nets["out"]) > 0.0
    assert total_signal_hpwl(mod, placed, skip_nets={"VDD", "VSS"}) == net_hpwl(nets["out"])


def test_pr3_consolidated_modules_and_zero_e402_in_layers_b_and_c() -> None:
    """Merged modules stay deleted, candidate rankers live in candidates.py, and layer_b/c have zero E402."""
    root = Path(__file__).resolve().parents[1] / "src/cktir_flow"
    for removed in (
        "layer_b/p4_orient_passives.py",
        "layer_b/p6_closure_ops.py",
        "layer_b/candidate_select.py",
        "layer_c/router_detour.py",
    ):
        assert not (root / removed).exists(), f"Expected {removed} to be merged and removed"

    for layer in ("layer_b", "layer_c"):
        for py_file in (root / layer).glob("*.py"):
            text = py_file.read_text(encoding="utf-8")
            assert "noqa: E402" not in text, f"Unexpected E402 in {py_file}"

    assert callable(choose_candidate)
    assert callable(build_candidate_configs)
    assert callable(compute_combined_score)
    assert callable(select_best_candidate)
    assert CandidateResult is not None


def test_resize_svg_canvas_frame_updates_all_frame_elements() -> None:
    """Shared resize_svg_canvas_frame updates viewBox, dimensions, bg rect, divider, and meta x."""
    sample = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="300" viewBox="0 0 400 300">\n'
        '  <rect class="schematic-bg" x="0.5" y="0.5" width="399.0" height="299.0"/>\n'
        '  <line class="schematic-header-divider" x1="20.0" y1="68.0" x2="380.0" y2="68.0"/>\n'
        '  <text class="schematic-header-meta" x="376.0" y="34.0">meta</text>\n'
        "</svg>\n"
    )
    resized = resize_svg_canvas_frame(sample, -20.0, 0.0, 500.0, 420.0)
    assert 'viewBox="-20 0 500 420"' in resized
    assert 'width="500" height="420"' in resized
    assert 'x="-19.5" y="0.5" width="499.0" height="419.0"' in resized
    assert 'x2="460.0"' in resized
    assert 'x="456.0"' in resized
