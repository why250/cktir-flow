"""Tier 2 (12 multi-domain RF/BJT/Behavioral) & Tier 3 (PDK/PEX scale + parallel fold) benchmark gates."""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

import pytest
from cktir import load_design
from cktir.schematic import audit_svg_connectivity

from cktir_flow import FlowConfig, FlowSchematicCompiler

try:
    from cktir_eda import export_eda_source_v3
except ImportError:
    export_eda_source_v3 = None  # type: ignore[assignment]
from cktir_flow.cli import main as cli_main
from cktir_flow.layer_d import audit_page

TIER2_DIR = Path(__file__).parent / "fixtures" / "benchmarks_tier2"


def _maybe_load_eda_schema() -> dict | None:
    schema_path = os.environ.get("ANALOG_CANVAS_EDA_SOURCE_V3_SCHEMA")
    if not schema_path:
        repo = os.environ.get("ANALOG_CANVAS_REPO")
        if repo:
            cand = Path(repo) / "fixtures" / "eda-source" / "eda-source-v3.schema.json"
            if cand.exists():
                schema_path = str(cand)
    if not schema_path or not Path(schema_path).exists():
        return None
    return json.loads(Path(schema_path).read_text(encoding="utf-8"))


def test_tier2_12_multi_domain_benchmarks_pass_all_gates() -> None:
    files = sorted(TIER2_DIR.glob("*.ckt.json"))
    assert len(files) == 12, f"Expected 12 Tier 2 benchmarks, found {len(files)}"

    schema = _maybe_load_eda_schema()
    jsonschema = pytest.importorskip("jsonschema") if schema is not None else None
    compiler = FlowSchematicCompiler()

    covered_kinds: set[str] = set()
    for path in files:
        design = load_design(path)
        mod = design.root
        for dev in mod.devices.values():
            covered_kinds.add(dev.kind.lower())

        snap, res = compiler.compile_with_snapshot(mod, solver="flow")
        m = res.metrics
        audit = audit_page(res, mod)

        assert m.hard_gates_passed, f"{path.name}: failed hard gates ({audit})"
        assert audit["opens"] == 0, f"{path.name}: opens={audit['opens']}"
        assert audit["shorts"] == 0, f"{path.name}: shorts={audit['shorts']}"
        assert audit["floating_ports"] == 0, f"{path.name}: floating_ports={audit['floating_ports']}"
        assert audit["outside_points"] == 0, f"{path.name}: outside_points={audit['outside_points']}"
        assert audit["vdd_label_crossings"] == 0, f"{path.name}: vdd_label_crossings={audit['vdd_label_crossings']}"
        assert m.inverted_above_vdd == 0, f"{path.name}: inverted_above_vdd={m.inverted_above_vdd}"
        assert audit["missing_visible_pins"] == 0, f"{path.name}: missing_visible_pins={audit['missing_visible_pins']}"
        assert m.layout_score >= 70.0, f"{path.name}: score {m.layout_score:.1f} < 70.0"

        if export_eda_source_v3 is not None:
            eda = export_eda_source_v3(design, solver="flow", compiled_snapshots={mod.name: (mod, snap)})
            assert eda["schema"] == "analog-canvas-eda-source-v3"
            assert len(eda["circuits"]) == 1
            if schema is not None and jsonschema is not None:
                jsonschema.validate(instance=eda, schema=schema)

    required_kinds = {"nmos", "pmos", "res", "cap", "ind", "npn", "pnp", "diode", "isrc", "vcvs", "vccs", "vswitch"}
    assert required_kinds.issubset(covered_kinds), f"Missing device kinds: {required_kinds - covered_kinds}"


def test_tier3_pdk_pex_scale_and_parallel_folding_gates(cktir_benchmarks_dir: Path | None) -> None:
    if cktir_benchmarks_dir is None:
        pytest.skip("cktir benchmarks directory not available in environment")

    specs = [
        ("engineering/ota_cmfb_tb.ckt.json", 80.0, 4.0, 3, 0),
        ("external_pdk/testbenches/inverter_pex.ckt.json", 65.0, 4.0, 3, 6),
        ("external_pdk/testbenches/opamp_cascode.ckt.json", 84.0, 4.0, 3, 17),
        ("external_pdk/testbenches/sar12/preamplifier.ckt.json", 41.0, 4.0, 3, 0),
    ]
    available = [(rel, min_sc, max_ar, max_stubs, exp_groups) for rel, min_sc, max_ar, max_stubs, exp_groups in specs if (cktir_benchmarks_dir / rel).exists()]
    if not available:
        pytest.skip("Tier 3 PDK/PEX benchmarks not found in cktir_benchmarks_dir")

    schema = _maybe_load_eda_schema()
    jsonschema = pytest.importorskip("jsonschema") if schema is not None else None
    compiler = FlowSchematicCompiler()

    for rel, min_score, max_ar, max_stubs, expected_groups in available:
        path = cktir_benchmarks_dir / rel
        design = load_design(path)
        mod = design.root

        t0 = time.perf_counter()
        snap, res = compiler.compile_with_snapshot(mod, solver="flow")
        elapsed = time.perf_counter() - t0
        m = res.metrics
        audit = audit_page(res, mod)
        conn = audit_svg_connectivity(res, mod)

        # 5.0s ceiling: preamplifier compiles in ~1.0-2.4s standalone but spikes to
        # ~3.4-3.9s under pytest-xdist contention on shared GitHub CI runners.
        assert elapsed < 5.0, f"{rel}: compile time {elapsed:.2f}s >= 5.0s"
        assert m.hard_gates_passed, f"{rel}: failed hard gates ({audit})"
        assert conn.passed, f"{rel}: connectivity audit failed (opens={len(conn.opens)}, shorts={len(conn.shorts)})"
        assert audit["missing_visible_pins"] == 0, f"{rel}: missing_visible_pins={audit['missing_visible_pins']}"
        assert m.layout_score >= min_score, f"{rel}: score {m.layout_score:.1f} < {min_score:.1f}"
        assert m.aspect_ratio <= max_ar, f"{rel}: aspect_ratio {m.aspect_ratio:.2f} > {max_ar:.2f}"
        assert m.distant_net_stubs <= max_stubs, f"{rel}: distant_net_stubs {m.distant_net_stubs} > {max_stubs}"

        if expected_groups > 0:
            assert "data-folded-refs=" in res.svg, f"{rel}: expected data-folded-refs in folded SVG"
            assert "(×" in res.svg, f"{rel}: expected (×M) multiplicity badge in folded SVG"
        if export_eda_source_v3 is not None:
            eda = export_eda_source_v3(design, solver="flow", compiled_snapshots={mod.name: (mod, snap)})
            assert len(eda["circuits"]) == 1
            if expected_groups > 0:
                groups = eda["circuits"][0].get("instanceGroups", [])
                assert len(groups) == expected_groups, f"{rel}: expected {expected_groups} instanceGroups, got {len(groups)}"
            if schema is not None and jsonschema is not None:
                jsonschema.validate(instance=eda, schema=schema)


def test_parallel_fold_opt_out_renders_all_physical_fingers(cktir_benchmarks_dir: Path | None) -> None:
    if cktir_benchmarks_dir is None:
        pytest.skip("cktir benchmarks directory not available in environment")
    path = cktir_benchmarks_dir / "external_pdk/testbenches/inverter_pex.ckt.json"
    if not path.exists():
        pytest.skip("inverter_pex.ckt.json not available")

    mod = load_design(path).root
    compiler = FlowSchematicCompiler(config=FlowConfig(fold_parallel_fingers=False))
    res = compiler.compile(mod, solver="flow")
    conn = audit_svg_connectivity(res, mod)

    assert "data-folded-refs=" not in res.svg
    assert conn.passed, f"Un-folded opt-out connectivity failed: opens={len(conn.opens)}, shorts={len(conn.shorts)}"
    for ref in mod.devices:
        assert f'data-ref="{ref}"' in res.svg


def test_cli_module_and_eda_source_dir_batch_export(tmp_path: Path, cktir_benchmarks_dir: Path | None) -> None:
    pytest.importorskip("cktir_eda")
    if cktir_benchmarks_dir is None:
        pytest.skip("cktir benchmarks directory not available in environment")
    multi_path = cktir_benchmarks_dir / "sar_adc/sar_adc_top.ckt.json"
    if not multi_path.exists():
        pytest.skip("sar_adc_top.ckt.json not available")

    design = load_design(multi_path)
    assert len(design.modules) >= 2
    sub_name = next(name for name in sorted(design.modules) if name != design.root.name)

    # 1. --module targets a specific cell for --eda-source
    single_out = tmp_path / "single.eda.json"
    rc = cli_main(["render", str(multi_path), "--eda-source", str(single_out), "--module", sub_name, "--json"])
    assert rc == 0
    payload = json.loads(single_out.read_text(encoding="utf-8"))
    assert len(payload["circuits"]) == 1
    assert payload["circuits"][0]["cellName"] == sub_name

    # 2. Unknown --module returns exit code 2
    rc_bad = cli_main(["render", str(multi_path), "--eda-source", str(tmp_path / "bad.eda.json"), "--module", "NO_SUCH_MOD"])
    assert rc_bad == 2

    # 3. --eda-source-dir batch-exports every module as <DIR>/<cellName>.eda.json (maxItems: 1 each)
    batch_dir = tmp_path / "eda_cells"
    rc_batch = cli_main(["render", str(multi_path), "--eda-source-dir", str(batch_dir), "--json"])
    assert rc_batch == 0
    exported_files = sorted(batch_dir.glob("*.eda.json"))
    assert len(exported_files) == len(design.modules)
    for f in exported_files:
        cell_doc = json.loads(f.read_text(encoding="utf-8"))
        assert cell_doc["schema"] == "analog-canvas-eda-source-v3"
        assert len(cell_doc["circuits"]) == 1


def test_cross_repo_analog_canvas_importer_smoke(tmp_path: Path) -> None:
    """Env-gated cross-repo smoke test against analog-canvas schema and importer when ANALOG_CANVAS_REPO is set."""
    repo_env = os.environ.get("ANALOG_CANVAS_REPO")
    if not repo_env:
        pytest.skip("ANALOG_CANVAS_REPO not set")
    repo = Path(repo_env)
    schema_path = repo / "fixtures" / "eda-source" / "eda-source-v3.schema.json"
    if not schema_path.exists():
        pytest.skip(f"eda-source-v3 schema not found at {schema_path}")

    pytest.importorskip("cktir_eda")
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads(schema_path.read_text(encoding="utf-8"))

    sample = TIER2_DIR / "rf_lna_ind_degen.ckt.json"
    eda_out = tmp_path / "rf_lna.eda.json"
    rnl_out = tmp_path / "rf_lna.rnl.sp"
    rc = cli_main(["render", str(sample), "--eda-source", str(eda_out), "--rnl", str(rnl_out)])
    assert rc == 0
    payload = json.loads(eda_out.read_text(encoding="utf-8"))
    jsonschema.validate(instance=payload, schema=schema)
    assert rnl_out.read_text(encoding="utf-8").strip()

    # Optional Node/importer smoke if package.json and node are available
    pkg_json = repo / "package.json"
    if pkg_json.exists() and (repo / "node_modules").exists():
        proc = subprocess.run(
            ["node", "-e", "const fs=require('fs'); const d=JSON.parse(fs.readFileSync(process.argv[1],'utf8')); if(d.schema!=='analog-canvas-eda-source-v3'||d.circuits.length!==1) process.exit(1);", str(eda_out)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
