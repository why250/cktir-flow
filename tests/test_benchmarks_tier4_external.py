"""Tier 4 env-gated external SPICE stress suite (runs only when ANALOG_CANVAS_REPO is set)."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import pytest
from cktir.import_spice import import_spice_file
from cktir.parser import load_design

from cktir_flow import FlowSchematicCompiler

try:
    from cktir_eda import export_eda_source_v3
except ImportError:
    export_eda_source_v3 = None  # type: ignore[assignment]
from cktir_flow.layer_d import audit_svg_text_clipping


def _load_optional_schema(repo_dir: Path) -> dict | None:
    schema_path = os.environ.get("ANALOG_CANVAS_EDA_SOURCE_V3_SCHEMA")
    if not schema_path:
        cand = repo_dir / "fixtures" / "eda-source" / "eda-source-v3.schema.json"
        if cand.exists():
            schema_path = str(cand)
    if not schema_path or not Path(schema_path).exists():
        return None
    return json.loads(Path(schema_path).read_text(encoding="utf-8"))


def test_tier4_external_spice_netlists_clean_compile() -> None:
    repo = os.environ.get("ANALOG_CANVAS_REPO")
    if not repo:
        pytest.skip("ANALOG_CANVAS_REPO not set")
    repo_dir = Path(repo)
    netlists_dir = repo_dir / "netlists"
    if not netlists_dir.is_dir():
        pytest.skip(f"No netlists directory found under {repo_dir}")

    spice_files = sorted(
        p for p in netlists_dir.rglob("*") if p.is_file() and p.suffix.lower() in {".sp", ".spice", ".cir", ".net"}
    )
    if not spice_files:
        pytest.skip(f"No SPICE files found under {netlists_dir}")

    schema = _load_optional_schema(repo_dir)
    jsonschema = pytest.importorskip("jsonschema") if schema is not None else None
    compiler = FlowSchematicCompiler()

    compiled_count = 0
    for sp_file in spice_files:
        with tempfile.TemporaryDirectory(prefix="cktir_tier4_") as tmp:
            try:
                written = import_spice_file(sp_file, Path(tmp))
            except Exception:
                continue
            for ckt_file in written:
                try:
                    design = load_design(ckt_file)
                except Exception:
                    continue
                mod = design.root
                if not mod.devices and not mod.instances:
                    continue
                res = compiler.compile(mod, solver="flow")
                assert res.metrics.hard_gates_passed, f"{sp_file.name}/{mod.name}: hard gates failed ({res.metrics})"
                assert audit_svg_text_clipping(res.svg) == 0, f"{sp_file.name}/{mod.name}: text viewBox clipping > 0"
                if design.ok and export_eda_source_v3 is not None:
                    eda = export_eda_source_v3(design, solver="flow")
                    assert eda["schema"] == "analog-canvas-eda-source-v3"
                    if schema is not None and jsonschema is not None:
                        jsonschema.validate(instance=eda, schema=schema)
                compiled_count += 1

    assert compiled_count > 0, f"No parseable SPICE subcircuits compiled from {netlists_dir}"
