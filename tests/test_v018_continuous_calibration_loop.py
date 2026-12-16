"""Tests for v0.18.x Continuous Golden Calibration Loop (PR-1 through PR-4)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from cktir.model import Device, Module, Port

from cktir_flow import FlowSchematicCompiler
from cktir_flow.layer_d.golden_metrics import extract_layout_features

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SCRIPTS_DIR = _REPO_ROOT / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from calibrate_scorer import run_calibration  # noqa: E402
from publish_calibration_loop import evaluate_triggers, publish_calibration_loop  # noqa: E402

_GOLDEN_STYLE_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300">
  <g>
    <g>
      <path data-role="conductor-ink" d="M 80 100 L 180 100 M 180 100 L 180 200 M 220 100 L 320 100" fill="none" stroke="#000"/>
      <polyline data-object-id="r1" data-net-id="net-1" points="80,100 180,100 180,200" fill="none" stroke="none"/>
      <polyline data-object-id="r2" data-net-id="net-2" points="220,100 320,100" fill="none" stroke="none"/>
    </g>
    <g>
      <g data-object-id="R1" data-symbol-id="resistor">
        <g transform="translate(80 100) rotate(0)">
          <g fill="none" stroke="#000"><path d="M -20 0 L -10 -6 L 0 6 L 10 -6 L 20 0"/></g>
        </g>
      </g>
      <g data-object-id="M1" data-symbol-id="nmos">
        <g transform="translate(200 100) scale(-1 1)">
          <g fill="none" stroke="#000">
            <line x1="-10" y1="-20" x2="-10" y2="20"/>
            <line x1="-4" y1="-15" x2="-4" y2="15"/>
            <line x1="-4" y1="-12" x2="10" y2="-12"/>
            <line x1="-4" y1="12" x2="10" y2="12"/>
          </g>
        </g>
      </g>
      <g data-object-id="C1" data-symbol-id="capacitor">
        <g transform="translate(320 100) rotate(90)">
          <g fill="none" stroke="#000">
            <line x1="-4" y1="-14" x2="-4" y2="14"/>
            <line x1="4" y1="-14" x2="4" y2="14"/>
          </g>
        </g>
      </g>
      <g data-object-id="M2" data-symbol-id="pmos">
        <g transform="translate(200 220) rotate(0)">
          <g fill="none" stroke="#000">
            <line x1="-10" y1="-20" x2="-10" y2="20"/>
            <line x1="-4" y1="-15" x2="-4" y2="15"/>
            <line x1="-4" y1="-12" x2="10" y2="-12"/>
            <line x1="-4" y1="12" x2="10" y2="12"/>
          </g>
        </g>
      </g>
    </g>
  </g>
</svg>"""

_SIMPLE_SPICE = """* Simple test amplifier
V1 in 0 DC 1
R1 in mid 1k
R2 mid out 2k
C1 out 0 1p
.end
"""


def test_pr1_transformed_golden_svg_util_and_zero_false_departures() -> None:
    """PR-1: 2D affine transforms, union area, and conductor-ink dedup eliminate G_util/departure inflation."""
    fv = extract_layout_features(_GOLDEN_STYLE_SVG)
    assert 0.15 <= fv.area_utilization <= 0.65, f"Unexpected G_util={fv.area_utilization}"
    assert fv.terminal_departures == 0, f"False symbol-stroke departures={fv.terminal_departures}"
    # conductor-ink is deduplicated when data-net-id polylines exist (2 nets: len 200 + 100 => avg 150)
    assert 140.0 <= fv.wire_len_per_net <= 160.0, f"Unexpected wire_len_per_net={fv.wire_len_per_net}"


def test_pr1_relative_manifest_paths_from_different_cwd(tmp_path: Path, monkeypatch) -> None:
    """PR-1: calibrate_scorer resolves relative manifest paths against manifest_path.parent."""
    corpus_dir = tmp_path / "external_corpus"
    (corpus_dir / "circuits" / "demo1").mkdir(parents=True)
    (corpus_dir / "circuits" / "demo1" / "golden.svg").write_text(_GOLDEN_STYLE_SVG, encoding="utf-8")
    (corpus_dir / "circuits" / "demo1" / "netlist.cir").write_text(_SIMPLE_SPICE, encoding="utf-8")
    manifest = {
        "schema": "cktir-golden-schematics/v1",
        "summary": {"accepted": 1, "calibration": 0, "heldout": 1},
        "entries": [{
            "id": "demo1",
            "split": "heldout",
            "svg_path": "circuits/demo1/golden.svg",
            "netlist_path": "circuits/demo1/netlist.cir",
        }],
    }
    mpath = corpus_dir / "manifest.json"
    mpath.write_text(json.dumps(manifest), encoding="utf-8")

    other_cwd = tmp_path / "unrelated_cwd"
    other_cwd.mkdir()
    monkeypatch.chdir(other_cwd)

    res = run_calibration(mpath, tmp_path / "out", split="heldout", render_png=False)
    assert res["pair_count"] == 1
    assert res["failed_compile_count"] == 0


def test_pr2_publish_calibration_loop_ledger_dashboard_and_triggers(tmp_path: Path) -> None:
    """PR-2: publish_calibration_loop appends JSONL ledger, emits dashboard.md & trigger_status.json."""
    corpus_dir = tmp_path / "corpus"
    entries = []
    for cid, split in (("c_cal", "calibration"), ("c_held", "heldout")):
        d = corpus_dir / "circuits" / cid
        d.mkdir(parents=True)
        (d / "golden.svg").write_text(_GOLDEN_STYLE_SVG, encoding="utf-8")
        (d / "netlist.cir").write_text(_SIMPLE_SPICE, encoding="utf-8")
        entries.append({
            "id": cid,
            "split": split,
            "svg_path": f"circuits/{cid}/golden.svg",
            "netlist_path": f"circuits/{cid}/netlist.cir",
        })
    mpath = corpus_dir / "manifest.json"
    mpath.write_text(json.dumps({"summary": {"accepted": 2, "calibration": 1, "heldout": 1}, "entries": entries}), encoding="utf-8")

    history = tmp_path / "reports" / "metrics_history.jsonl"
    out_dir = tmp_path / "reports" / "latest"
    res = publish_calibration_loop(mpath, history, out_dir, render_top_k=0, corpus_sha="abc1234")
    assert history.exists() and len(history.read_text(encoding="utf-8").splitlines()) == 1
    assert (out_dir / "dashboard.md").exists()
    assert (out_dir / "trigger_status.json").exists()
    assert res["record"]["corpus_sha"] == "abc1234"
    assert res["record"]["cal_n"] == 1 and res["record"]["heldout_n"] == 1

    # Verify all 3 alert triggers explicitly
    prev = {"accepted_circuits": 165, "heldout_acc": 0.92, "heldout_inv": 0.14, "heldout_gap": 22.0}
    curr = {
        "timestamp": "2026-12-16T00:00:00Z",
        "cktir_flow_version": "0.18.3",
        "corpus_sha": "def5678",
        "accepted_circuits": 178,
        "heldout_acc": 0.87,
        "heldout_inv": 0.24,
        "heldout_gap": 18.5,
    }
    trig = evaluate_triggers(curr, prev)
    assert trig["corpus_growth"] is True
    assert trig["inversion_alert"] is True
    assert trig["regression_alert"] is True
    assert trig["any_alert"] is True
    assert len(trig["reasons"]) == 3


def test_pr3_golden_calibration_workflow_contract() -> None:
    """PR-3: cktir-flow GitHub Actions workflow exists and follows clean-room artifact-only contract."""
    wf = _REPO_ROOT / ".github" / "workflows" / "golden-calibration-loop.yml"
    assert wf.exists()
    text = wf.read_text(encoding="utf-8")
    assert "release:" in text and "workflow_dispatch:" in text
    assert "why250/cktir-golden-schematics" in text
    assert "publish_calibration_loop.py" in text
    assert "GITHUB_STEP_SUMMARY" in text
    assert "actions/upload-artifact@v4" in text


def test_pr4_wide_analog_multi_band_compaction_keeps_compact_ar_and_zero_overlaps() -> None:
    """PR-4: Multi-stage wide analog chain (N >= 14) wraps into balanced bands with 0 device overlaps."""
    devices: dict[str, Device] = {}
    prev_net = "IN"
    for stage in range(1, 9):
        nxt = "OUT" if stage == 8 else f"N{stage}"
        devices[f"MP{stage}"] = Device(ref=f"MP{stage}", kind="pmos", variant="4t", pins={"D": nxt, "G": prev_net, "S": "VDD", "B": "VDD"})
        devices[f"MN{stage}"] = Device(ref=f"MN{stage}", kind="nmos", variant="4t", pins={"D": nxt, "G": prev_net, "S": "VSS", "B": "VSS"})
        prev_net = nxt
    mod = Module(
        name="WIDE_CHAIN_8STAGE",
        ports={
            "VDD": Port(name="VDD", direction="inout"),
            "VSS": Port(name="VSS", direction="inout"),
            "IN": Port(name="IN", direction="in"),
            "OUT": Port(name="OUT", direction="out"),
        },
        devices=devices,
    )
    res = FlowSchematicCompiler().compile(mod, solver="flow")
    assert res.metrics.device_overlaps == 0
    assert res.metrics.connectivity_opens == 0
    assert res.metrics.connectivity_shorts == 0
    fv = extract_layout_features(res.svg)
    assert fv.aspect_ratio <= 4.0, f"Expected multi-band wrapped AR <= 4.0, got {fv.aspect_ratio}"
