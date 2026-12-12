"""Q2 external hierarchical bus routing, invariance, and unseen fixture acceptance tests."""
from __future__ import annotations

import random
from dataclasses import replace
from pathlib import Path

import pytest
from cktir import import_spice_file, load_design
from cktir.model import Module
from cktir.schematic import compile_schematic

from cktir_flow import FlowSchematicCompiler
from cktir_flow.layer_c import route_port_bundles
from cktir_flow.layer_d import audit_page

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def _load_external_sar9b(cktir_benchmarks_dir: Path, tmp_path: Path) -> Module:
    spice_path = cktir_benchmarks_dir / "external_pdk" / "netlists" / "sky130_sar9b.spice"
    if not spice_path.is_file():
        pytest.skip("sky130_sar9b.spice not available in benchmarks directory")
    outs = import_spice_file(spice_path, tmp_path / "sar9b_imp")
    for out in outs:
        mod = load_design(out).root
        if mod.name == "SUNSAR_SAR9B_CV":
            return mod
    pytest.fail("SUNSAR_SAR9B_CV not found after importing sky130_sar9b.spice")


def _rename_buses(mod: Module) -> Module:
    def _map(net: str) -> str:
        if net.startswith("D_") and net[2:].isdigit():
            return f"OUTBIT_{net[2:]}"
        if net.startswith("CN_") and net[3:].isdigit():
            return f"NEG_{net[3:]}"
        if net.startswith("CP_") and net[3:].isdigit():
            return f"POS_{net[3:]}"
        return net

    new_ports = {_map(pname): replace(p, name=_map(p.name)) for pname, p in mod.ports.items()}
    new_insts = {
        iname: replace(inst, pin_bindings={pk: _map(nv) for pk, nv in inst.pin_bindings.items()})
        for iname, inst in mod.instances.items()
    }
    return Module(name=f"{mod.name}_RENAMED", kind=mod.kind, ports=new_ports, instances=new_insts)


def _shuffle_module_order(mod: Module, seed: int = 42) -> Module:
    rng = random.Random(seed)
    p_keys = list(mod.ports.keys())
    i_keys = list(mod.instances.keys())
    rng.shuffle(p_keys)
    rng.shuffle(i_keys)
    return Module(
        name=f"{mod.name}_SHUFFLED",
        kind=mod.kind,
        ports={k: mod.ports[k] for k in p_keys},
        instances={k: mod.instances[k] for k in i_keys},
    )


def test_q2_route_port_bundles_unit_contract() -> None:
    """route_port_bundles routes indexed >=4-bit port bundles and skips global control nets."""
    mod = load_design(FIXTURES_DIR / "unseen_14inst_mux_bus.ckt.json").root
    snap, comp = FlowSchematicCompiler().compile_with_snapshot(mod, solver="flow")
    placed_insts = dict(snap.placed_insts)
    port_anchors = {f"Y_{i}": (1600.0, 140.0 + i * 24.0) for i in range(8)}
    port_anchors["CLK"] = (82.0, 140.0)
    res = route_port_bundles(mod, placed_insts, port_anchors, min_bus_width=4)
    assert len(res.routed_nets) >= 4
    assert "CLK" not in res.routed_nets
    assert res.total_length > 0.0
    assert len(res.segments) >= len(res.routed_nets) * 2
    assert comp.metrics.hard_gates_passed


def test_q2_external_sar9b_and_invariance_variations(
    cktir_benchmarks_dir: Path | None,
    tmp_path: Path,
) -> None:
    """External SAR9B, renamed buses, and shuffled input order all achieve <=22 stubs, 0 opens/shorts, deterministic SVG."""
    if cktir_benchmarks_dir is None:
        pytest.skip("cktir benchmarks directory not available in environment")

    base_mod = _load_external_sar9b(cktir_benchmarks_dir, tmp_path)
    renamed_mod = _rename_buses(base_mod)
    shuffled_mod = _shuffle_module_order(base_mod, seed=1337)

    compiler = FlowSchematicCompiler()
    for label, mod in (
        ("base", base_mod),
        ("renamed", renamed_mod),
        ("shuffled", shuffled_mod),
    ):
        snap1, comp1 = compiler.compile_with_snapshot(mod, solver="flow")
        _, comp2 = compiler.compile_with_snapshot(mod, solver="flow")
        assert comp1.svg == comp2.svg, f"{label}: non-deterministic SVG"
        pa = audit_page(comp1, mod)
        assert pa["opens"] == 0 and pa["shorts"] == 0 and pa["floating_ports"] == 0, f"{label}: {pa}"
        assert comp1.metrics.hard_gates_passed, f"{label}: hard gates failed {comp1.metrics}"
        assert comp1.metrics.distant_net_stubs <= 22, (
            f"{label}: stubs={comp1.metrics.distant_net_stubs} > 22 (unresolved={snap1.stubbed_nets})"
        )
        assert snap1.routing_strategy


@pytest.mark.parametrize(
    "fixture_name",
    ["unseen_14inst_mux_bus.ckt.json", "unseen_16inst_dac_bank.ckt.json"],
)
def test_q2_unseen_hierarchical_fixtures_clean_and_deterministic(fixture_name: str) -> None:
    """Unseen multi-instance fixtures pass full audit with zero opens/shorts and byte-identical repeat renders."""
    mod = load_design(FIXTURES_DIR / fixture_name).root
    c1 = compile_schematic(mod, compiler="flow", solver="flow")
    c2 = compile_schematic(mod, compiler="flow", solver="flow")
    assert c1.svg == c2.svg, f"{fixture_name}: non-deterministic SVG"
    pa = audit_page(c1, mod)
    assert all(v == 0 for v in pa.values()), f"{fixture_name}: audit_page failed {pa}"
    assert c1.metrics.hard_gates_passed, f"{fixture_name}: hard gates failed {c1.metrics}"


def test_high_port_count_long_names_zero_floating_ports() -> None:
    """High-port-count hierarchical modules with long port names reserve a clear left stub corridor."""
    from cktir.model import Instance, Module, Port

    ports: dict[str, Port] = {
        "VDD": Port(name="VDD", direction="inout", category="power"),
        "VSS": Port(name="VSS", direction="inout", category="ground"),
        "VCM": Port(name="VCM", direction="inout", category="signal"),
        "VIN": Port(name="VIN", direction="inout", category="signal"),
        "EN_VIN": Port(name="EN_VIN", direction="inout", category="signal"),
        "EN_VCM_DUMMY": Port(name="EN_VCM_DUMMY", direction="inout", category="signal"),
        "Cbtm_0_dummy": Port(name="Cbtm_0_dummy", direction="inout", category="signal"),
    }
    instances: dict[str, Instance] = {
        "Xdummy": Instance(
            name="Xdummy",
            module_name="sw_dummy",
            pin_bindings={
                "VCM": "VCM",
                "VIN": "VIN",
                "EN_VCM": "EN_VCM_DUMMY",
                "Cbtm": "Cbtm_0_dummy",
                "EN_VIN": "EN_VIN",
                "VDD": "VDD",
                "VSS": "VSS",
            },
        )
    }
    for i in range(12):
        for pfx in ("EN_VCM", "EN_VREF_Z", "EN_VSS", "Cbtm"):
            pname = f"{pfx}[{i}]"
            ports[pname] = Port(name=pname, direction="inout", category="signal")
        instances[f"Xsw_{i}"] = Instance(
            name=f"Xsw_{i}",
            module_name="sw_unit",
            pin_bindings={
                "VCM": "VCM",
                "VIN": "VIN",
                "EN_VCM": f"EN_VCM[{i}]",
                "EN_VREF_Z": f"EN_VREF_Z[{i}]",
                "EN_VSS": f"EN_VSS[{i}]",
                "Cbtm": f"Cbtm[{i}]",
                "EN_VIN": "EN_VIN",
                "VDD": "VDD",
                "VSS": "VSS",
            },
        )

    mod = Module(name="high_port_switches", ports=ports, devices={}, instances=instances)
    comp = compile_schematic(mod, compiler="flow", solver="flow")
    pa = audit_page(comp, mod)
    assert pa["opens"] == 0 and pa["shorts"] == 0 and pa["floating_ports"] == 0, f"audit failed: {pa}"
    assert comp.metrics.hard_gates_passed, f"hard gates failed: {comp.metrics}"
