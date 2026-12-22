"""Regression tests for v0.20.3 CI hard-gate fixes (dummy dock SVS stub pills & local port badge collision guard)."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest
from cktir.import_spice import import_spice_file
from cktir.model import Device, Module, Port
from cktir.parser import load_design
from cktir.schematic import compile_schematic

from cktir_flow.layer_d.scorer import audit_svg_connectivity


def test_dummy_dock_shorted_ds_signal_net_emits_svs_pill_without_opens_or_shorts() -> None:
    """Multi-column dummy dock with D==S tied to active signal nets must close SVS with 0 opens and 0 shorts."""
    mod = Module(
        name="DUMMY_DOCK_SVS_REGR",
        kind="subckt",
        ports={
            "INP": Port(name="INP", direction="in"),
            "INN": Port(name="INN", direction="in"),
            "OUT": Port(name="OUT", direction="out"),
            "VDD": Port(name="VDD", direction="inout"),
            "VSS": Port(name="VSS", direction="inout"),
        },
        devices={
            "M1": Device(ref="M1", kind="nmos", variant="nmos", pins={"G": "INP", "D": "OUT", "S": "TAIL", "B": "VSS"}),
            "M2": Device(ref="M2", kind="nmos", variant="nmos", pins={"G": "INN", "D": "OUT", "S": "TAIL", "B": "VSS"}),
            "M3": Device(ref="M3", kind="nmos", variant="nmos", pins={"G": "INP", "D": "TAIL", "S": "VSS", "B": "VSS"}),
            "MD1": Device(ref="MD1", kind="nmos", variant="nmos", pins={"G": "INP", "D": "TAIL", "S": "TAIL", "B": "VSS"}),
            "MD2": Device(ref="MD2", kind="nmos", variant="nmos", pins={"G": "INN", "D": "OUT", "S": "OUT", "B": "VSS"}),
            "MD3": Device(ref="MD3", kind="nmos", variant="nmos", pins={"G": "INP", "D": "INP", "S": "INP", "B": "VSS"}),
        },
    )
    compiled = compile_schematic(mod, compiler="flow", solver="grid")
    audit = audit_svg_connectivity(compiled, mod)
    assert audit.opens == ()
    assert audit.shorts == ()
    assert audit.floating_ports == ()
    assert compiled.metrics.hard_gates_passed


@pytest.mark.parametrize(
    "circuit_id",
    [
        "external_pdk/sky130_por_comparator",
        "external_pdk/sky130_isolated_switch",
        "external_pdk/sky130_sar12_bootstrap",
        "external_pdk/sky130_sar12_comp",
    ],
)
def test_external_pdk_four_hard_gate_regressions(cktir_benchmarks_dir: Path | None, circuit_id: str) -> None:
    """All 4 SKY130 external_pdk benchmarks must pass every hard gate with 0 opens, 0 shorts, 0 crossings."""
    if cktir_benchmarks_dir is None:
        pytest.skip("cktir benchmarks directory not available in environment")
    ext_root = cktir_benchmarks_dir / "external_pdk"
    manifest = json.loads((ext_root / "manifest.json").read_text())
    item = next(c for c in manifest["circuits"] if c["id"] == circuit_id)
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / circuit_id.replace("/", "_")
        written = import_spice_file(ext_root / item["spice_path"], out)
        target_file = next(
            (p for p in written if Path(p).stem.lower() == item["top_module"].lower()),
            written[0],
        )
        design = load_design(target_file)
        mod = design.modules[item["top_module"]]
        res = compile_schematic(mod, compiler="flow", solver="grid")
        assert res.metrics.hard_gates_passed
        assert res.metrics.connectivity_opens == 0
        assert res.metrics.connectivity_shorts == 0
        assert res.metrics.wire_device_crossings == 0
