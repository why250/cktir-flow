"""Unit tests for the offline single-file HTML schematic exporter (v0.9.0 C1, v0.10.1 S3, L2)."""
from __future__ import annotations

import json
import re
from pathlib import Path

from cktir.parser import load_design
from cktir.schematic import compile_schematic

from cktir_flow.export import build_static_html

REPO_ROOT = Path(__file__).resolve().parent.parent

_SAMPLE_DIFF_STAGE = {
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


def _sample_module_and_page(tmp_path: Path):
    ckt_path = tmp_path / "diff_stage.ckt.json"
    ckt_path.write_text(json.dumps(_SAMPLE_DIFF_STAGE), encoding="utf-8")
    design = load_design(ckt_path)
    module = design.root
    page = compile_schematic(module, compiler="flow")
    return module, page


def test_static_html_is_offline_and_embeds_svg_and_metrics(tmp_path: Path) -> None:
    module, page = _sample_module_and_page(tmp_path)
    doc = build_static_html(module, page, source_label="diff_stage.ckt.json")

    assert doc.lstrip().startswith("<!DOCTYPE html>")
    assert "<svg" in doc
    assert module.name in doc
    assert 'data-metric="hard_gates_passed"' in doc
    assert "Hard Gates: PASS" in doc
    assert f"Score: {page.metrics.layout_score:.1f}" in doc
    assert "filter-input" in doc
    assert "reset-view" in doc

    # Strictly 100% offline: no external HTTP(S) URLs (except SVG xmlns) and no API fetches.
    doc_without_xmlns = doc.replace("http://www.w3.org/2000/svg", "")
    assert "http://" not in doc_without_xmlns
    assert "https://" not in doc_without_xmlns
    assert 'fetch("/api/' not in doc
    assert "fetch('/api/" not in doc

    # Embedded JSON metadata is valid and lists devices + nets.
    m = re.search(r'<script id="cktir-meta" type="application/json">(.*?)</script>', doc, re.DOTALL)
    assert m is not None
    meta = json.loads(m.group(1))
    assert meta["module"] == module.name
    assert meta["hard_gates_passed"] is True
    assert "M1" in meta["devices"]
    assert "OUT" in meta["nets"]


def test_static_html_escapes_xss_in_title_and_source_label(tmp_path: Path) -> None:
    module, page = _sample_module_and_page(tmp_path)
    payload = '</script><script>alert("xss")</script>&\'<>'
    doc = build_static_html(module, page, title=payload, source_label=payload)

    assert '<script>alert("xss")</script>' not in doc
    assert "&lt;/script&gt;&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;&amp;&#x27;&lt;&gt;" in doc
    # Ensure JSON script tag cannot be prematurely closed by </script>.
    m = re.search(r'<script id="cktir-meta" type="application/json">(.*?)</script>', doc, re.DOTALL)
    assert m is not None
    meta = json.loads(m.group(1).replace("<\\/", "</"))
    assert meta["source_label"] == payload


def test_static_html_supports_hierarchical_instances() -> None:
    from cktir.model import Instance, Module, Port
    from cktir.schematic import compile_schematic

    top = Module(
        name="HIER_TOP",
        ports={
            "VIN": Port(name="VIN", direction="in"),
            "VOUT": Port(name="VOUT", direction="out"),
            "VDD": Port(name="VDD", direction="power"),
            "VSS": Port(name="VSS", direction="ground"),
        },
        instances={
            "X1": Instance(
                name="X1",
                module_name="AMP_STAGE",
                pin_bindings={"IN": "VIN", "OUT": "VOUT", "VDD": "VDD", "VSS": "VSS"},
            ),
        },
    )
    page = compile_schematic(top, compiler="flow", solver="flow")
    doc = build_static_html(top, page, source_label="hier_top.ckt.json")
    m = re.search(r'<script id="cktir-meta" type="application/json">(.*?)</script>', doc, re.DOTALL)
    assert m is not None
    meta = json.loads(m.group(1))
    assert "X1" in meta["devices"]
    assert {"VIN", "VOUT", "VDD", "VSS"} <= set(meta["nets"])


def test_demo_index_references_all_offline_pages() -> None:
    demo_dir = REPO_ROOT / "demo"
    index_path = demo_dir / "index.html"
    if not index_path.is_file():
        return
    index_html = index_path.read_text(encoding="utf-8")
    expected_pages = [
        "serdes_xschem_12x12.html",
        "strongarm_comp.html",
        "rrio_opamp.html",
        "sar_adc_top.html",
        "cross_eda_migration.html",
    ]
    for page_name in expected_pages:
        assert f'data-src="{page_name}"' in index_html, f"Missing card for {page_name} in demo/index.html"
        page_file = demo_dir / page_name
        assert page_file.is_file(), f"Referenced demo page missing: {page_file}"

    mig_html = (demo_dir / "cross_eda_migration.html").read_text(encoding="utf-8")
    mig_no_xmlns = mig_html.replace("http://www.w3.org/2000/svg", "")
    assert "http://" not in mig_no_xmlns and "https://" not in mig_no_xmlns
    assert "Cross-EDA Migration Waveform Parity" in mig_html
    assert "16/16" in mig_html
    assert "SERDES_TCOIL_CTLE_TOP" in mig_html
    assert "CTLE_STAGE" in mig_html

    serdes_html = (demo_dir / "serdes_xschem_12x12.html").read_text(encoding="utf-8")
    assert serdes_html.lstrip().startswith("<!DOCTYPE html>")
    assert "<svg" in serdes_html
    assert "12/12" in serdes_html
    assert "2,043" in serdes_html
    assert "serdes_sky130_xschem.zip" in serdes_html
    assert "filter-input" in serdes_html
    assert "hs_tcoil_m5m4_em" in serdes_html
    assert "serdes_rx_ctle_shunt_5g_w3_pdk" in serdes_html
    assert "vco5g_lc_div2_oct_pdk" in serdes_html
    # Zero external CDN scripts, stylesheets, or font imports.
    assert re.search(r'<script[^>]+src=["\']https?://', serdes_html, re.IGNORECASE) is None
    assert re.search(r'<link[^>]+href=["\']https?://', serdes_html, re.IGNORECASE) is None
    assert "@import" not in serdes_html


def test_static_html_recursive_submodules_and_readonly_controls(
    tmp_path: Path, cktir_benchmarks_dir: Path | None
) -> None:
    import subprocess
    import sys

    if cktir_benchmarks_dir is None:
        return
    src = cktir_benchmarks_dir / "sar_adc/sar_adc_top.ckt.json"
    out_html = tmp_path / "sar_top_recursive.html"
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "cktir_flow.cli",
            "render",
            str(src),
            "--html",
            str(out_html),
            "--recursive",
            "--strict",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.returncode == 0
    doc = out_html.read_text(encoding="utf-8")
    assert 'id="breadcrumbs"' in doc
    assert 'id="theme-toggle"' in doc
    assert 'id="download-svg"' in doc
    assert "highlightNet" in doc

    doc_no_xmlns = doc.replace("http://www.w3.org/2000/svg", "")
    assert "http://" not in doc_no_xmlns and "https://" not in doc_no_xmlns
    assert 'fetch("/api/' not in doc and "fetch('/api/" not in doc

    m_meta = re.search(r'<script id="cktir-meta" type="application/json">(.*?)</script>', doc, re.DOTALL)
    m_mods = re.search(r'<script id="cktir-modules" type="application/json">(.*?)</script>', doc, re.DOTALL)
    assert m_meta is not None and m_mods is not None
    meta = json.loads(m_meta.group(1))
    mods = json.loads(m_mods.group(1))
    assert "SAR_ADC_8B_TOP" in mods
    assert len(meta["submodules"]) >= 1
    assert len(mods) == 1 + len(meta["submodules"])
    # Deduplicated by canonical module name (no duplicate keys)
    for sub in meta["submodules"]:
        assert sub in mods and "<svg" in mods[sub]["svg"]


def test_viewer_html_has_wheel_zoom_pan_and_net_highlight(tmp_path: Path) -> None:
    from cktir_flow.viewer import build_viewer_html

    ckt_path = tmp_path / "diff_stage.ckt.json"
    ckt_path.write_text(json.dumps(_SAMPLE_DIFF_STAGE), encoding="utf-8")
    html_doc = build_viewer_html(ckt_path)
    assert "zoomAt(" in html_doc
    assert "pointerdown" in html_doc
    assert "data-net" in html_doc
    assert "net-hl" in html_doc
