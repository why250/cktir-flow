"""Wave 2B tests: zero-dependency JSON-RPC 2.0 Stdio MCP server (`cktir-flow mcp`)."""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from cktir_flow.sketch.mcp_server import PROTOCOL_VERSION, serve_stdio
from conftest import subprocess_pythonpath

_INV_CKT = {
    "$schema": "cktir/v0.2",
    "module": "INV_MCP",
    "ports": {"vin": "in", "vout": "out", "VDD": "inout", "VSS": "inout"},
    "devices": {
        "MP1": "pmos (vout vin VDD B=VDD) w=4u l=180n",
        "MN1": "nmos (vout vin VSS B=VSS) w=2u l=180n",
    },
}
_INV_SKETCH = {
    "module_name": "INV_MCP",
    "branches": [{"id": "inv", "items": ["MP1", "MN1"], "axis_x": 100, "top_y": 60, "gap": 20}],
    "rails": [
        {"net": "VDD", "role": "power", "y": 40, "x_span": [80, 120], "marker_x": 100},
        {"net": "VSS", "role": "ground", "y": 200, "x_span": [80, 120], "marker_x": 100},
    ],
    "routes": [
        {"net": "vin", "kind": "trunk", "axis": "v", "coord": 70, "taps": [["MP1", "G"], ["MN1", "G"]]},
        {"net": "vout", "kind": "direct", "a": ["MP1", "D"], "b": ["MN1", "D"]},
    ],
    "stubs": [
        {"ref": "MP1", "pin": "G", "net": "vin", "direction": "left", "length": 20},
        {"ref": "MP1", "pin": "D", "net": "vout", "direction": "right", "length": 20},
    ],
}


def _rpc(mid: int | None, method: str, params: dict[str, Any] | None = None) -> str:
    msg: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
    if mid is not None:
        msg["id"] = mid
    if params is not None:
        msg["params"] = params
    return json.dumps(msg)


def _tool_payload(resp: dict[str, Any]) -> dict[str, Any]:
    assert resp["result"]["isError"] is False, resp
    return json.loads(resp["result"]["content"][0]["text"])


def _has_single_ground_svg_audit() -> bool:
    import inspect

    from cktir.schematic import _audit

    return hasattr(_audit, "_vis_label") and "sole_gnd" in inspect.getsource(
        _audit.audit_svg_connectivity
    )


def test_mcp_all_six_tools_in_memory_stdio(tmp_path: Path) -> None:
    ckt_path = tmp_path / "inv.ckt.json"
    ckt_path.write_text(json.dumps(_INV_CKT), encoding="utf-8")

    # Phase 1: initialize, notify, list, prompt contract, load
    inp = "\n".join([
        _rpc(1, "initialize", {"protocolVersion": PROTOCOL_VERSION}),
        _rpc(None, "notifications/initialized"),
        _rpc(2, "tools/list"),
        _rpc(3, "tools/call", {"name": "get_prompt_contract", "arguments": {}}),
        _rpc(4, "tools/call", {"name": "load_circuit", "arguments": {"path": str(ckt_path)}}),
    ]) + "\n"
    out = io.StringIO()
    assert serve_stdio(io.StringIO(inp), out) == 0
    resps = [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]
    assert len(resps) == 4  # notification emits no response
    assert resps[0]["result"]["protocolVersion"] == PROTOCOL_VERSION
    tool_names = {t["name"] for t in resps[1]["result"]["tools"]}
    assert tool_names == {"load_circuit", "compile_and_guard", "patch_sketch", "inspect_pins", "fold_virtual_cells", "compact_sketch", "apply_semantic_action", "move_labels", "render_svg", "save_lockfile", "get_prompt_contract"}
    assert "10*Z^2" in _tool_payload(resps[2])["contract"]
    loaded = _tool_payload(resps[3])
    assert loaded["module_name"] == "INV_MCP" and loaded["priors"]["device_count"] == 2


def test_mcp_subprocess_roundtrip_and_cli_render(tmp_path: Path) -> None:
    ckt_path = tmp_path / "inv.ckt.json"
    lock_path = tmp_path / "inv.geom.json"
    svg_path = tmp_path / "inv.svg"
    sketch_path = tmp_path / "inv.sketch.json"
    cli_svg = tmp_path / "inv_cli.svg"
    ckt_path.write_text(json.dumps(_INV_CKT), encoding="utf-8")

    env = dict(os.environ)
    env["PYTHONPATH"] = subprocess_pythonpath(env.get("PYTHONPATH"))

    proc = subprocess.Popen(
        [sys.executable, "-m", "cktir_flow.cli", "mcp"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env,
    )
    assert proc.stdin is not None and proc.stdout is not None

    def _send(msg: str) -> dict[str, Any]:
        proc.stdin.write(msg + "\n")
        proc.stdin.flush()
        return json.loads(proc.stdout.readline())

    assert _send(_rpc(1, "initialize"))["result"]["protocolVersion"] == PROTOCOL_VERSION
    sid = _tool_payload(_send(_rpc(2, "tools/call", {"name": "load_circuit", "arguments": {"path": str(ckt_path)}})))["session_id"]

    # Bad schema returns SCHEMA_ERROR cleanly
    bad = _tool_payload(_send(_rpc(3, "tools/call", {"name": "compile_and_guard", "arguments": {"session_id": sid, "sketch": {"bad": 1}}})))
    assert bad["ok"] is False and bad["violations"][0]["code"] == "SCHEMA_ERROR"

    # Valid sketch compiles clean with solved labels, port-terminal check, and aesthetic_warnings
    comp = _tool_payload(_send(_rpc(4, "tools/call", {"name": "compile_and_guard", "arguments": {"session_id": sid, "sketch": _INV_SKETCH}})))
    assert comp["ok"] is True and comp["svs_equal"] is True and comp["violations"] == []
    assert "aesthetic_warnings" in comp and isinstance(comp["aesthetic_warnings"], list)
    assert comp["label_count"] > 0 and comp["label_collisions"] == [0, 0]

    # patch_sketch applies incremental upsert cleanly and returns SCHEMA_ERROR on invalid patch
    bad_p = _tool_payload(_send(_rpc(40, "tools/call", {"name": "patch_sketch", "arguments": {"session_id": sid, "patch": {"bogus": 1}}})))
    assert bad_p["ok"] is False and bad_p["violations"][0]["code"] == "SCHEMA_ERROR"
    patched = _tool_payload(_send(_rpc(401, "tools/call", {"name": "patch_sketch", "arguments": {"session_id": sid, "patch": {"upsert": {"stubs": [{"ref": "MP1", "pin": "D", "net": "vout", "direction": "right", "length": 30}]}}}})))
    assert patched["ok"] is True and patched["svs_equal"] is True and "aesthetic_warnings" in patched

    # Save pre-move lockfile to verify exact (+10, -10) shift and bit-identical wires
    pre_lock = tmp_path / "inv_pre.geom.json"
    _tool_payload(_send(_rpc(41, "tools/call", {"name": "save_lockfile", "arguments": {"session_id": sid, "lock_path": str(pre_lock)}})))
    pre_data = json.loads(pre_lock.read_text(encoding="utf-8"))
    mp1_before = next(lb for lb in pre_data["labels"] if lb["owner"] == "MP1")

    # move_labels shifts MP1 by (+10, -10) while preserving topology bit-identically
    mv = _tool_payload(_send(_rpc(5, "tools/call", {"name": "move_labels", "arguments": {"session_id": sid, "label_overrides": {"MP1": {"dx": 10, "dy": -10}}}})))
    assert mv["ok"] is True and mv["label_count"] == comp["label_count"]
    assert "label_collisions" in mv

    # render_svg emits SVG (+ optional PNG/PDF rasterization & connectivity audit)
    png_path = tmp_path / "inv.png"
    pdf_path = tmp_path / "inv.pdf"
    ren = _tool_payload(_send(_rpc(6, "tools/call", {"name": "render_svg", "arguments": {"session_id": sid, "png_path": str(png_path), "pdf_path": str(pdf_path), "scale": 2.0}})))
    ren_dark = _tool_payload(_send(_rpc(61, "tools/call", {"name": "render_svg", "arguments": {"session_id": sid, "theme": "dark"}})))
    assert "#0f172a" in ren_dark["svg"]
    assert "<svg" in ren["svg"] and "raster_backend" in ren
    if ren["raster_backend"] != "unavailable":
        assert ren["png_path"] == str(png_path) and png_path.is_file() and png_path.stat().st_size > 100
        assert ren["pdf_path"] == str(pdf_path) and pdf_path.is_file() and pdf_path.stat().st_size > 100
    if _has_single_ground_svg_audit():
        assert ren["audit"]["passed"] is True, ren["audit"]

    # save_lockfile writes non-empty labels with exact (+10, -10) shift and bit-identical wires
    html_path = tmp_path / "inv.html"
    saved = _tool_payload(_send(_rpc(7, "tools/call", {"name": "save_lockfile", "arguments": {"session_id": sid, "lock_path": str(lock_path), "svg_path": str(svg_path), "html_path": str(html_path), "sketch_path": str(sketch_path), "theme": "dark", "show_values": True}})))
    assert saved["html_path"] == str(html_path) and html_path.is_file() and "<svg" in html_path.read_text(encoding="utf-8")
    assert "#0f172a" in svg_path.read_text(encoding="utf-8") and "w=4u" in svg_path.read_text(encoding="utf-8")
    assert lock_path.is_file() and svg_path.is_file() and sketch_path.is_file()
    assert saved["reload_ms"] < 200.0
    post_data = json.loads(lock_path.read_text(encoding="utf-8"))
    assert len(post_data["labels"]) == comp["label_count"]
    mp1_after = next(lb for lb in post_data["labels"] if lb["owner"] == "MP1")
    assert (mp1_after["x"], mp1_after["y"]) == (mp1_before["x"] + 10, mp1_before["y"] - 10)
    assert post_data["wires"] == pre_data["wires"]

    proc.stdin.close()
    assert proc.wait(timeout=10) == 0

    # Render directly from saved lockfile via CLI
    rc = subprocess.run(
        [sys.executable, "-m", "cktir_flow.cli", "render", str(ckt_path), "--geom", str(lock_path), "-o", str(cli_svg)],
        env=env, check=False, capture_output=True, text=True,
    )
    assert rc.returncode == 0, rc.stderr
    assert cli_svg.is_file() and "<svg" in cli_svg.read_text(encoding="utf-8")
