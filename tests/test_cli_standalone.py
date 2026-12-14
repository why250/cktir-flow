"""Unit & end-to-end tests for the standalone cktir-flow CLI (v0.9.0 C2)."""
from __future__ import annotations

import json
from pathlib import Path

from cktir_flow.cli import main as cli_main

_CKT_JSON = {
    "$schema": "cktir/v0.2",
    "module": "DIFF_STAGE",
    "kind": "module",
    "ports": {
        "VDD": "inout power v=1.8",
        "VSS": "inout power v=0",
        "INP": "in signal",
        "INM": "in signal",
        "VBIAS": "in bias",
        "OUT": "out signal",
    },
    "devices": {
        "M1": "nmos.svt (N1 INM TAIL B=VSS) w=12u l=300n",
        "M2": "nmos.svt (OUT INP TAIL B=VSS) w=12u l=300n",
        "M3": "pmos.svt (N1 N1 VDD B=VDD) w=10u l=300n",
        "M4": "pmos.svt (OUT N1 VDD B=VDD) w=10u l=300n",
        "M5": "nmos.svt (TAIL VBIAS VSS B=VSS) w=30u l=500n",
    },
}

_SPICE_MULTI = """* Multi-subckt SPICE netlist for standalone CLI test
.subckt INV IN OUT VDD VSS
M1 OUT IN VDD VDD pmos W=2u L=180n
M2 OUT IN VSS VSS nmos W=1u L=180n
.ends INV

.subckt DIFF_AMP INP INM OUT VDD VSS VBIAS
M1 N1 INM TAIL VSS nmos W=12u L=300n
M2 OUT INP TAIL VSS nmos W=12u L=300n
M3 N1 N1 VDD VDD pmos W=10u L=300n
M4 OUT N1 VDD VDD pmos W=10u L=300n
M5 TAIL VBIAS VSS VSS nmos W=30u L=500n
.ends DIFF_AMP
"""


def test_cli_render_ckt_json_to_svg_and_html(tmp_path: Path, capsys) -> None:
    ckt_file = tmp_path / "diff_stage.ckt.json"
    ckt_file.write_text(json.dumps(_CKT_JSON), encoding="utf-8")
    svg_out = tmp_path / "out" / "diff.svg"
    html_out = tmp_path / "out" / "diff.html"

    rc = cli_main(["render", str(ckt_file), "-o", str(svg_out), "--html", str(html_out), "--strict", "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["module"] == "DIFF_STAGE"
    assert payload["hard_gates_passed"] is True
    assert svg_out.exists() and "<svg" in svg_out.read_text(encoding="utf-8")
    assert html_out.exists() and "<!DOCTYPE html>" in html_out.read_text(encoding="utf-8")


def test_cli_render_spice_direct_and_subckt_selection(tmp_path: Path, capsys) -> None:
    sp_file = tmp_path / "amp.sp"
    sp_file.write_text(_SPICE_MULTI, encoding="utf-8")
    svg_out = tmp_path / "inv.svg"
    html_out = tmp_path / "inv.html"

    rc = cli_main(["render", str(sp_file), "--subckt", "INV", "-o", str(svg_out), "--html", str(html_out), "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["module"] == "INV"
    assert payload["hard_gates_passed"] is True
    assert svg_out.exists() and "<svg" in svg_out.read_text(encoding="utf-8")
    assert html_out.exists() and "INV" in html_out.read_text(encoding="utf-8")


def test_cli_render_missing_subckt_exits_2_with_available_list(tmp_path: Path, capsys) -> None:
    sp_file = tmp_path / "amp.sp"
    sp_file.write_text(_SPICE_MULTI, encoding="utf-8")

    rc = cli_main(["render", str(sp_file), "--subckt", "DOES_NOT_EXIST"])
    assert rc == 2
    err = capsys.readouterr().err
    assert "DOES_NOT_EXIST" in err
    assert "DIFF_AMP" in err
    assert "INV" in err


def test_cli_render_html_only_does_not_write_default_svg(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    ckt_file = tmp_path / "diff_stage.ckt.json"
    ckt_file.write_text(json.dumps(_CKT_JSON), encoding="utf-8")
    html_out = tmp_path / "only.html"

    rc = cli_main(["render", str(ckt_file), "--html", str(html_out)])
    assert rc == 0
    assert html_out.exists()
    assert not (tmp_path / "diff_stage.ckt.svg").exists()


def test_cli_render_with_dc_op_and_instance(tmp_path: Path, capsys) -> None:
    ckt_file = tmp_path / "diff_stage.ckt.json"
    ckt_file.write_text(json.dumps(_CKT_JSON), encoding="utf-8")
    dc_op_file = tmp_path / "op.dc_op.json"
    dc_op_file.write_text(json.dumps({"nodes": {"XT.X1.OUT": 0.912, "VDD": 1.8}}), encoding="utf-8")
    svg_out = tmp_path / "annotated.svg"

    rc = cli_main([
        "render", str(ckt_file), "-o", str(svg_out),
        "--dc-op", str(dc_op_file), "--instance", "XT.X1", "--json",
    ])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["hard_gates_passed"] is True
    assert "912" in svg_out.read_text(encoding="utf-8") or "0.91" in svg_out.read_text(encoding="utf-8")


def test_cli_render_missing_input_exits_2(tmp_path: Path, capsys) -> None:
    rc = cli_main(["render", str(tmp_path / "missing.sp")])
    assert rc == 2
    assert "not found" in capsys.readouterr().err
