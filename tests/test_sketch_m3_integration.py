"""Wave 3 integration test: top-level M3 exports and hierarchical MCP E2E round-trip."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from cktir.parser import load_design

from cktir_flow.layer_a.bus import fold_module_arrays
from cktir_flow.sketch import (
    PlaceSpec,
    SketchSpec,
    StubSpec,
    compile_sketch,
    resolve_subckt_geometry,
    serve_stdio,
)


def _has_pr0a_svg_audit() -> bool:
    from cktir.schematic import _audit

    return hasattr(_audit, "_vis_label")


def _rpc(mid: int, method: str, params: dict[str, Any] | None = None) -> str:
    msg: dict[str, Any] = {"jsonrpc": "2.0", "id": mid, "method": method}
    if params is not None:
        msg["params"] = params
    return json.dumps(msg)


def _sar8_path() -> Path | None:
    env_root = os.environ.get("CKTIR_BENCHMARKS_DIR")
    roots = [Path(env_root)] if env_root else []
    roots.append(Path(__file__).resolve().parents[2] / "cktir" / "benchmarks")
    for root in roots:
        cand = root / "sar_adc" / "sar_adc_top.ckt.json"
        if cand.is_file():
            return cand
    return None


def _build_hierarchical_sketch_dict(mod_path: Path) -> dict[str, Any]:
    mod = fold_module_arrays(load_design(mod_path).root)
    names = sorted(mod.instances)
    cols = max(1, min(3, len(names)))
    places = [
        {"ref": name, "orient": "R0", "at": [200 + (i % cols) * 420, 200 + (i // cols) * 720]}
        for i, name in enumerate(names)
    ]
    tmp_lock, _ = compile_sketch(
        mod,
        SketchSpec(mod.name, places=tuple(PlaceSpec(p["ref"], "R0", at=tuple(p["at"])) for p in places)),
    )
    stubs: list[dict[str, Any]] = []
    for el in tmp_lock.elements:
        if not el.is_instance:
            continue
        inst = mod.instances[el.ref]
        sides = dict(el.pin_sides)
        for pname, _ in el.pins:
            net = inst.pin_bindings.get(pname, "")
            if net:
                direction = {"left": "left", "right": "right", "top": "up", "bottom": "down"}[sides.get(pname, "left")]
                stubs.append({"ref": el.ref, "pin": pname, "net": net, "direction": direction, "length": 20})
    _ = StubSpec
    return {"module_name": mod.name, "places": places, "stubs": stubs}


def test_m3_top_level_exports() -> None:
    assert callable(serve_stdio)
    assert callable(resolve_subckt_geometry)


def test_hierarchical_sar_adc_mcp_e2e_roundtrip(tmp_path: Path) -> None:
    sar_path = _sar8_path()
    if sar_path is None:
        pytest.skip("SAR_ADC_8B_TOP benchmark not available")

    lock_path = tmp_path / "sar8.geom.json"
    svg_path = tmp_path / "sar8.svg"
    cli_svg = tmp_path / "sar8_cli.svg"
    sketch_dict = _build_hierarchical_sketch_dict(sar_path)

    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([str(Path("src").resolve()), str(Path("../cktir/src").resolve()), env.get("PYTHONPATH", "")])

    proc = subprocess.Popen(
        [sys.executable, "-m", "cktir_flow.cli", "mcp"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env,
    )
    assert proc.stdin is not None and proc.stdout is not None

    def _call(mid: int, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        proc.stdin.write(_rpc(mid, "tools/call", {"name": name, "arguments": arguments}) + "\n")
        proc.stdin.flush()
        resp = json.loads(proc.stdout.readline())
        assert resp["result"]["isError"] is False, resp
        return json.loads(resp["result"]["content"][0]["text"])

    loaded = _call(1, "load_circuit", {"path": str(sar_path)})
    sid = loaded["session_id"]
    assert len(loaded["priors"]["instances"]) == 7

    comp = _call(2, "compile_and_guard", {"session_id": sid, "sketch": sketch_dict})
    assert comp["ok"] is True and comp["svs_equal"] is True and comp["violations"] == [], comp

    ren = _call(3, "render_svg", {"session_id": sid})
    assert ren["svg"].count('class="subckt"') == 7
    if _has_pr0a_svg_audit():
        assert ren["audit"]["passed"] is True, ren["audit"]

    _call(4, "save_lockfile", {"session_id": sid, "lock_path": str(lock_path), "svg_path": str(svg_path)})
    proc.stdin.close()
    assert proc.wait(timeout=10) == 0

    rc = subprocess.run(
        [sys.executable, "-m", "cktir_flow.cli", "render", str(sar_path), "--geom", str(lock_path), "-o", str(cli_svg)],
        env=env, check=False, capture_output=True, text=True,
    )
    assert rc.returncode == 0, rc.stderr
    assert cli_svg.is_file() and cli_svg.read_text(encoding="utf-8").count('class="subckt"') == 7
