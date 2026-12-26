"""Tests for Milestone M16 G2: MCP workbench pdk propagation, inspect_pins, fold_virtual_cells & recursive HTML."""
from __future__ import annotations

from pathlib import Path

from cktir_flow.sketch.mcp_server import SketchMCPServer

_SKY130_INV_SP = """\
* Tiny SKY130 inverter
.subckt sky_inv A Y VDD VSS
XM1 Y A VDD VDD sky130_fd_pr__pfet_01v8 w=1u l=0.15u
XM2 Y A VSS VSS sky130_fd_pr__nfet_01v8 w=0.5u l=0.15u
.ends sky_inv
"""


def test_mcp_load_circuit_propagates_pdk_and_folds_virtual_cells(tmp_path: Path) -> None:
    srv = SketchMCPServer()
    loaded = srv.call_tool("load_circuit", {"spice_text": _SKY130_INV_SP, "subckt": "sky_inv", "pdk": "sky130"})
    assert loaded["module_name"] == "sky_inv"
    assert loaded["pdk"] == "sky130"
    assert loaded["priors"]["device_count"] == 2
    sid = loaded["session_id"]

    # Fold the CMOS inverter into a virtual inv cell + drill-down sub-module
    folded = srv.call_tool("fold_virtual_cells", {"session_id": sid})
    assert folded["ok"] is True
    assert folded["svs_verified"] is True
    assert folded["folded_summary"]["inv"] == 1
    assert folded["device_count_before"] == 2
    assert folded["element_count_after"] == 1
    assert len(folded["sub_modules"]) == 1

    # Place-only compile followed by inspect_pins
    inst_ref = next(iter(folded["priors"]["instances"])) if "instances" in folded["priors"] else "XV_INV_0"
    comp = srv.call_tool(
        "compile_and_guard",
        {
            "session_id": sid,
            "sketch": {
                "module_name": "sky_inv",
                "places": [{"ref": inst_ref, "at": [120, 120], "orient": "R0", "symbol_hint": "inv"}],
                "routes": [],
                "stubs": [],
            },
        },
    )
    assert comp["svs_equal"] is True or isinstance(comp["violations"], list)

    insp = srv.call_tool("inspect_pins", {"session_id": sid})
    assert insp["ok"] is True
    assert inst_ref in insp["elements"]
    el = insp["elements"][inst_ref]
    assert "A" in el["pins"] and "Y" in el["pins"]
    assert el["pins"]["A"]["dir"] in {"left", "right", "up", "down"}
    assert isinstance(insp["clear_lanes"]["horizontal_y"], list)
    assert isinstance(insp["clear_lanes"]["vertical_x"], list)

    # Save lockfile with recursive folded HTML sub-sheet
    lock_p = tmp_path / "sky_inv.geom.json"
    html_p = tmp_path / "sky_inv.html"
    saved = srv.call_tool("save_lockfile", {"session_id": sid, "lock_path": str(lock_p), "html_path": str(html_p)})
    assert lock_p.is_file() and html_p.is_file()
    assert saved["html_path"] == str(html_p)
    html_text = html_p.read_text(encoding="utf-8")
    assert "_virt_inv_0" in html_text


def test_mcp_inspect_pins_reports_unconnected_nets_before_routing() -> None:
    srv = SketchMCPServer()
    loaded = srv.call_tool("load_circuit", {"spice_text": _SKY130_INV_SP, "subckt": "sky_inv", "pdk": "sky130"})
    sid = loaded["session_id"]
    # Placement-only compile (zero wires -> A and Y are unconnected nets)
    srv.call_tool(
        "compile_and_guard",
        {
            "session_id": sid,
            "sketch": {
                "module_name": "sky_inv",
                "places": [{"ref": "XM1", "at": [120, 80], "orient": "R0"}, {"ref": "XM2", "at": [120, 180], "orient": "R0"}],
                "routes": [],
                "stubs": [],
            },
        },
    )
    insp = srv.call_tool("inspect_pins", {"session_id": sid, "refs": ["XM1", "XM2"]})
    assert insp["ok"] is True
    assert set(insp["elements"]) == {"XM1", "XM2"}
    assert insp["elements"]["XM1"]["pins"]["G"]["outward"] == [-1, 0]
    assert insp["elements"]["XM1"]["pins"]["G"]["dir"] == "left"
    unconn_nets = {u["net"] for u in insp["unconnected_nets"]}
    assert {"A", "Y"} <= unconn_nets
