"""Unit tests for the offline single-file HTML schematic exporter (v0.9.0 C1)."""
from __future__ import annotations

import json
import re
from pathlib import Path

from cktir.parser import load_design
from cktir.schematic import compile_schematic

from cktir_flow.export import build_static_html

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
