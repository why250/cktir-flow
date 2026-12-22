"""Tests for scripts/eval_real_world_semantics.py and Real-World Semantics Pages dashboard integration."""
from __future__ import annotations

import copy
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest


def _load_script(name: str, rel_path: str):
    scripts_dir = Path(__file__).resolve().parents[1] / "scripts"
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    script_path = Path(__file__).resolve().parents[1] / rel_path
    spec = importlib.util.spec_from_file_location(name, script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _build_synthetic_external_repos(tmp_path: Path) -> tuple[Path, Path, Path]:
    cktir_repo = tmp_path / "cktir"
    serdes_repo = tmp_path / "serdes_sky130"
    sg13g2_repo = tmp_path / "sg13g2_pll"

    (cktir_repo / "benchmarks/external_rf/semantics_overlays").mkdir(parents=True)
    (serdes_repo / "spice").mkdir(parents=True)
    (sg13g2_repo / "spice").mkdir(parents=True)

    inv_spice = (
        ".subckt DEMO_INV IN OUT VDD VSS\n"
        "MP1 OUT IN VDD VDD sky130_fd_pr__pfet_01v8 W=2u L=0.18u\n"
        "MN1 OUT IN VSS VSS sky130_fd_pr__nfet_01v8 W=1u L=0.18u\n"
        ".ends DEMO_INV\n"
    )
    rc_spice = (
        ".subckt DEMO_RC IN OUT VSS\n"
        "R1 IN OUT 1k\n"
        "C1 OUT VSS 1p\n"
        ".ends DEMO_RC\n"
    )
    (serdes_repo / "spice/demo_inv.spice").write_text(inv_spice, encoding="utf-8")
    (sg13g2_repo / "spice/demo_rc.spice").write_text(rc_spice, encoding="utf-8")

    sources = {
        "$schema": "cktir/external_sources/v1",
        "sources": [
            {
                "id": "sky130_serdes_5g",
                "pdk": "sky130",
                "tasks": [
                    {"id": "sky130_serdes_demo_inv", "spice_path": "spice/demo_inv.spice", "top_module": "DEMO_INV"},
                ],
            },
            {
                "id": "sg13g2_2p4ghz_lc_vco_fpll",
                "pdk": "ihp_sg13g2",
                "tasks": [
                    {"id": "sg13g2_demo_rc", "spice_path": "spice/demo_rc.spice", "top_module": "DEMO_RC"},
                ],
            },
        ],
    }
    (cktir_repo / "benchmarks/external_rf/sources.json").write_text(json.dumps(sources), encoding="utf-8")

    inv_ov = {
        "schema": "cktir-semantics/v0.2",
        "rails": {"power": ["VDD"], "ground": ["VSS"]},
        "blocks": {"inv_stage": ["MP1", "MN1"]},
        "signal_paths": [{"id": "main", "path": ["IN", "MN1", "OUT"]}],
    }
    rc_ov = {
        "schema": "cktir-semantics/v0.2",
        "rails": {"ground": ["VSS"]},
        "blocks": {"rc_filter": ["R1", "C1"]},
        "signal_paths": [{"id": "main", "path": ["IN", "R1", "OUT"]}],
    }
    (cktir_repo / "benchmarks/external_rf/semantics_overlays/sky130_serdes_demo_inv.semantics.json").write_text(
        json.dumps(inv_ov), encoding="utf-8"
    )
    (cktir_repo / "benchmarks/external_rf/semantics_overlays/sg13g2_demo_rc.semantics.json").write_text(
        json.dumps(rc_ov), encoding="utf-8"
    )
    return cktir_repo, serdes_repo, sg13g2_repo


def test_validate_coordinate_free_overlay_rejects_coordinates_and_bad_schema() -> None:
    ev = _load_script("eval_real_world_semantics", "scripts/eval_real_world_semantics.py")
    ev.validate_coordinate_free_overlay({"schema": "cktir-semantics/v0.2", "blocks": {"a": ["M1"]}}, "ok.json")

    with pytest.raises(ValueError, match="expected schema"):
        ev.validate_coordinate_free_overlay({"schema": "cktir-semantics/v0.1"}, "old.json")

    with pytest.raises(ValueError, match="forbidden coordinate/layout keys"):
        ev.validate_coordinate_free_overlay(
            {"schema": "cktir-semantics/v0.2", "blocks": [{"id": "a", "col": 2}]},
            "bad_col.json",
        )


def test_eval_real_world_semantics_cli_and_ratchet(tmp_path: Path) -> None:
    ev = _load_script("eval_real_world_semantics", "scripts/eval_real_world_semantics.py")
    cktir_repo, serdes_repo, sg13g2_repo = _build_synthetic_external_repos(tmp_path)
    out_dir = tmp_path / "out"

    rc = ev.main(
        [
            "--cktir-repo",
            str(cktir_repo),
            "--serdes-repo",
            str(serdes_repo),
            "--sg13g2-repo",
            str(sg13g2_repo),
            "--out-dir",
            str(out_dir),
            "--save-svgs",
            "--fail-on-hard-gate",
        ]
    )
    assert rc == 0

    summary_path = out_dir / "real_world_semantics_summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assert summary["schema"] == "cktir-flow-real-world-semantics/v1"
    agg = summary["aggregates"]
    assert agg["total_modules"] == 2
    assert agg["hard_gates_passed"] == 2
    assert agg["audit_clean_count"] == 2
    assert agg["serdes_count"] == 1
    assert agg["sg13g2_count"] == 1
    assert (out_dir / "svgs/sky130_serdes_demo_inv.auto.svg").is_file()
    assert (out_dir / "svgs/sky130_serdes_demo_inv.semantics.svg").is_file()

    # Ratchet passes against itself
    ratchet_ok = ev.check_ratchet(summary, summary)
    assert ratchet_ok["passed"] is True
    assert ratchet_ok["violations"] == []

    # Ratchet catches hard-gate regression and score drop
    regressed = copy.deepcopy(summary)
    regressed["aggregates"]["hard_gates_passed"] = 1
    regressed["aggregates"]["avg_semantics_score"] -= 5.0
    regressed["modules"][0]["semantics"]["hard_gates_passed"] = False
    regressed["modules"][0]["semantics"]["layout_score"] -= 10.0
    ratchet_fail = ev.check_ratchet(regressed, summary)
    assert ratchet_fail["passed"] is False
    assert len(ratchet_fail["violations"]) >= 3


def test_build_showcase_emits_real_world_semantics_page_and_pill(tmp_path: Path) -> None:
    bps = _load_script("build_pages_showcase", "scripts/build_pages_showcase.py")
    cktir_repo, serdes_repo, sg13g2_repo = _build_synthetic_external_repos(tmp_path)

    corpus_dir = tmp_path / "corpus"
    (corpus_dir / "circuits/cal_inv").mkdir(parents=True)
    spice_txt = (
        ".subckt DEMO_INV IN OUT VDD VSS\n"
        "MP1 OUT IN VDD VDD sky130_fd_pr__pfet_01v8 W=2u L=0.18u\n"
        "MN1 OUT IN VSS VSS sky130_fd_pr__nfet_01v8 W=1u L=0.18u\n"
        ".ends DEMO_INV\n"
    )
    svg_txt = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200" width="200" height="200"></svg>'
    (corpus_dir / "circuits/cal_inv/cal_inv.spice").write_text(spice_txt, encoding="utf-8")
    (corpus_dir / "circuits/cal_inv/cal_inv.svg").write_text(svg_txt, encoding="utf-8")
    manifest = corpus_dir / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "entries": [
                    {
                        "id": "efx8jakksk",
                        "name": "Demo Inv",
                        "license": "CC0-1.0",
                        "split": "calibration",
                        "svg_path": "circuits/cal_inv/cal_inv.svg",
                        "netlist_path": "circuits/cal_inv/cal_inv.spice",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    site_dir = tmp_path / "_site"
    bps.build_showcase(
        manifest,
        site_dir,
        include_heldout_aggregate=False,
        cktir_repo=cktir_repo,
        serdes_repo=serdes_repo,
        sg13g2_repo=sg13g2_repo,
    )

    index_html = (site_dir / "index.html").read_text(encoding="utf-8")
    rw_html = (site_dir / "real_world_semantics.html").read_text(encoding="utf-8")
    rw_json = json.loads((site_dir / "real_world_semantics_summary.json").read_text(encoding="utf-8"))

    assert 'href="real_world_semantics.html"' in index_html
    assert "Real-World 2-Module Semantics: 2/2 SVS" in index_html
    assert "sky130_serdes_demo_inv" in rw_html
    assert "sg13g2_demo_rc" in rw_html
    assert rw_json["aggregates"]["total_modules"] == 2


def test_pages_workflow_wires_external_rf_repos_without_vendoring() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    wf_dir = repo_root / ".github/workflows"
    wf = (wf_dir / "pages.yml").read_text(encoding="utf-8")
    assert "why250/serdes_sky130" in wf
    assert "why250/SG13G2_2.4GHz_LC_VCO_FPLL" in wf
    assert "--cktir-repo cktir-host" in wf
    assert "--serdes-repo serdes-sky130" in wf
    assert "--sg13g2-repo sg13g2-pll" in wf
    assert "https://api.github.com/repos/why250/cktir-eda/dispatches" in wf
    assert "cktir-flow-updated" in wf
    assert "PAGES_DISPATCH_TOKEN" in wf
    for yml in sorted(wf_dir.glob("*.yml")):
        txt = yml.read_text(encoding="utf-8")
        assert not re.search(r"^\s*if:.*\bsecrets\.", txt, re.MULTILINE), (
            f"{yml.name} must not reference secrets.* inside a step/job if: expression"
        )
