"""Tests for scripts/build_pages_showcase.py and GitHub Pages Golden vs cktir-flow workflow."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path


def _load_showcase_module():
    script_path = Path(__file__).resolve().parents[1] / "scripts/build_pages_showcase.py"
    spec = importlib.util.spec_from_file_location("build_pages_showcase", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["build_pages_showcase"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_build_pages_showcase_generates_self_contained_comparison(tmp_path: Path) -> None:
    """build_showcase compiles a synthetic SPICE + Golden SVG manifest into an offline comparison HTML."""
    mod = _load_showcase_module()
    corpus_dir = tmp_path / "corpus"
    (corpus_dir / "circuits/demo_inv").mkdir(parents=True)

    spice_path = corpus_dir / "circuits/demo_inv/demo_inv.spice"
    spice_path.write_text(
        ".subckt DEMO_INV IN OUT VDD VSS\n"
        "MP1 OUT IN VDD VDD pmos W=2u L=0.18u\n"
        "MN1 OUT IN VSS VSS nmos W=1u L=0.18u\n"
        ".ends DEMO_INV\n",
        encoding="utf-8",
    )
    svg_path = corpus_dir / "circuits/demo_inv/demo_inv.svg"
    svg_path.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200" width="200" height="200">'
        '<rect x="40" y="40" width="40" height="40" fill="none" stroke="#000"/>'
        '<line x1="10" y1="60" x2="40" y2="60" stroke="#000"/>'
        "</svg>",
        encoding="utf-8",
    )
    manifest_path = corpus_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "entries": [
                    {
                        "id": "demo_inv",
                        "name": "Demo CMOS Inverter",
                        "license": "CC0-1.0",
                        "split": "heldout",
                        "svg_path": "circuits/demo_inv/demo_inv.svg",
                        "netlist_path": "circuits/demo_inv/demo_inv.spice",
                        "componentCount": 2,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    repo_root = Path(__file__).resolve().parents[1]
    out_dir = tmp_path / "_site"
    out_html = mod.build_showcase(manifest_path, out_dir, copy_demo_dir=repo_root / "demo")

    assert out_html.exists()
    content = out_html.read_text(encoding="utf-8")
    assert "Demo CMOS Inverter" in content
    assert "Sync Pan/Zoom" in content
    assert "Split Slider" in content
    assert "CC0-1.0" in content
    for theme in ("classic", "paper", "dark", "xschem"):
        assert f'"{theme}"' in content

    index_html = (out_dir / "index.html").read_text(encoding="utf-8")
    assert "__CKTIR_FLOW_VERSION__" not in index_html
    assert "golden_vs_flow.html" in index_html


def test_pages_workflow_builds_from_golden_corpus_without_vendoring() -> None:
    """pages.yml shallow-clones why250/cktir-golden-schematics at CI time and builds into _site."""
    repo_root = Path(__file__).resolve().parents[1]
    wf = (repo_root / ".github/workflows/pages.yml").read_text(encoding="utf-8")
    assert "why250/cktir-golden-schematics" in wf
    assert "scripts/build_pages_showcase.py" in wf
    assert "path: _site" in wf
