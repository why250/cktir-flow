"""Tests for 10*Z^2 Sketch rendering upgrades across Golden Calibration & 20-Module Real-World Pages."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from _common.golden_sketch_specs import GOLDEN_SKETCH_SPECS  # noqa: E402
from _common.sg13g2_sketch_specs import SG13G2_HANDCRAFTED_SPECS  # noqa: E402
from _common.showcase_data import CURATED_CALIBRATION  # noqa: E402
from cktir_flow.sketch import SketchGeometryLock, sketch_spec_from_dict  # noqa: E402

EXPECTED_SG13G2_MODULES = (
    "BANDGAP_REF",
    "CHARGE_PUMP",
    "LC_VCO",
    "LC_VCO_FPLL",
    "LC_VCO_NOIND",
    "LOOP_FILTER",
    "PFD_CP_LF",
    "PHASE_FREQ_DET",
)


def test_golden_sketch_specs_cover_all_curated_circuits() -> None:
    curated_ids = {spec.circuit_id for spec in CURATED_CALIBRATION}
    assert curated_ids.issubset(set(GOLDEN_SKETCH_SPECS.keys()))


def test_sg13g2_sketch_lockfiles_valid_and_routed() -> None:
    lock_dir = ROOT / "benchmarks" / "sketch_sg13g2"
    assert set(EXPECTED_SG13G2_MODULES) <= set(SG13G2_HANDCRAFTED_SPECS.keys())
    for mod_name in EXPECTED_SG13G2_MODULES:
        spec_path = lock_dir / f"{mod_name}.sketch.json"
        assert spec_path.is_file(), f"Missing SG13G2 SketchSpec: {spec_path}"
        spec = sketch_spec_from_dict(json.loads(spec_path.read_text(encoding="utf-8")))
        assert spec.module_name == mod_name

        p = lock_dir / f"{mod_name}.geom.json"
        assert p.is_file(), f"Missing SG13G2 lockfile: {p}"
        data = json.loads(p.read_text(encoding="utf-8"))
        lock = SketchGeometryLock.from_dict(data)
        assert lock.module_name == mod_name
        assert len(lock.wires) >= 6, f"{mod_name} should have genuine routed signal wires"
        min_rails = 1 if mod_name == "LOOP_FILTER" else 2
        assert len(lock.rails) >= min_rails, f"{mod_name} must declare >= {min_rails} power/ground rail(s)"
        if mod_name == "BANDGAP_REF":
            assert len(lock.wires) >= 30, "BANDGAP_REF must use continuous routed signal/ladder wires"
            assert len(lock.stubs) <= 20, "BANDGAP_REF must not regress to legacy Tier-1 stub-soup"


def test_serdes_sketch_lockfiles_have_real_routed_wires() -> None:
    lock_dir = ROOT / "benchmarks" / "sketch_serdes_sky130"
    lockfiles = sorted(lock_dir.glob("*.geom.json"))
    specfiles = sorted(lock_dir.glob("*.sketch.json"))
    assert len(lockfiles) == 25
    assert len(specfiles) == 25
    routed_modules = 0
    powered_modules = 0
    for p in lockfiles:
        mod_name = p.name.removesuffix(".geom.json")
        spec = sketch_spec_from_dict(json.loads((lock_dir / f"{mod_name}.sketch.json").read_text(encoding="utf-8")))
        assert spec.module_name == mod_name
        lock = SketchGeometryLock.from_dict(json.loads(p.read_text(encoding="utf-8")))
        if len(lock.wires) > 0:
            routed_modules += 1
        if len(lock.rails) >= 1 or len(lock.markers) >= 1:
            powered_modules += 1
    assert routed_modules >= 24, f"Expected >= 24 routed SerDes modules, got {routed_modules}"
    assert powered_modules >= 23, f"Expected >= 23 powered SerDes modules, got {powered_modules}"


def test_all_committed_benchmark_lockfiles_satisfy_port_departure() -> None:
    """Guard Pages builds against TERMINAL_DEPARTURE_VIOLATION on committed benchmark lockfiles."""
    violations: list[str] = []
    for folder in ("sketch_sg13g2", "sketch_serdes_sky130"):
        for p in sorted((ROOT / "benchmarks" / folder).glob("*.geom.json")):
            data = json.loads(p.read_text(encoding="utf-8"))
            ports = {
                e["ref"]: (tuple(e["pins"][0][1]), e["orient"])
                for e in data.get("elements", [])
                if e.get("kind") == "port" and e.get("pins")
            }
            for _net, segs in data.get("wires", []):
                for x1, y1, x2, y2 in segs:
                    for pref, (pt, orient) in ports.items():
                        if (x1, y1) == pt or (x2, y2) == pt:
                            other = (x2, y2) if (x1, y1) == pt else (x1, y1)
                            dx, dy = other[0] - pt[0], other[1] - pt[1]
                            if orient == "R0" and not (dx > 0 and dy == 0):
                                violations.append(f"{folder}/{p.name}:{pref} R0 entered ({dx},{dy})")
                            elif orient == "MY" and not (dx < 0 and dy == 0):
                                violations.append(f"{folder}/{p.name}:{pref} MY entered ({dx},{dy})")
    assert not violations, f"Port departure violations found: {violations}"


def test_build_serdes_sketch_showcase_records_includes_inner_textbook_core_sheets(tmp_path: Path) -> None:
    """build_serdes_sketch_showcase_records discovers inner core lockfiles beyond the 12 sources.json top modules."""
    from cktir import parse_design_dict

    from cktir_flow import FlowSchematicCompiler
    from cktir_flow.sketch import (
        BranchSpec,
        MarkerSpec,
        PlaceSpec,
        RouteSpec,
        SketchSpec,
        compile_sketch,
    )
    from eval_sketch_serdes_sky130 import build_serdes_sketch_showcase_records

    cktir_repo = tmp_path / "cktir"
    serdes_repo = tmp_path / "serdes"
    lock_dir = tmp_path / "locks"
    (cktir_repo / "benchmarks" / "external_rf").mkdir(parents=True)
    (serdes_repo / "spice").mkdir(parents=True)
    lock_dir.mkdir(parents=True)

    spice_txt = (
        ".subckt inner_core_inv IN OUT VDD VSS\n"
        "MP1 OUT IN VDD VDD sky130_fd_pr__pfet_01v8 W=2u L=0.18u\n"
        "MN1 OUT IN VSS VSS sky130_fd_pr__nfet_01v8 W=1u L=0.18u\n"
        ".ends inner_core_inv\n"
        ".subckt top_wrapper IN OUT VDD VSS\n"
        "MP1 OUT IN VDD VDD sky130_fd_pr__pfet_01v8 W=2u L=0.18u\n"
        "MN1 OUT IN VSS VSS sky130_fd_pr__nfet_01v8 W=1u L=0.18u\n"
        ".ends top_wrapper\n"
    )
    (serdes_repo / "spice" / "demo.spice").write_text(spice_txt, encoding="utf-8")
    (cktir_repo / "benchmarks" / "external_rf" / "sources.json").write_text(
        json.dumps(
            {
                "sources": [
                    {
                        "id": "sky130_serdes_5g",
                        "lib_paths": [],
                        "tasks": [{"id": "sky130_serdes_demo", "top_module": "top_wrapper", "spice_path": "spice/demo.spice"}],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    for mod_name in ("top_wrapper", "inner_core_inv"):
        doc = {
            "$schema": "cktir/v0.2",
            "module": mod_name,
            "ports": {"IN": "in", "OUT": "out", "VDD": "inout", "VSS": "inout"},
            "devices": {
                "MP1": "pmos (OUT IN VDD B=VDD) w=2u l=180n",
                "MN1": "nmos (OUT IN VSS B=VSS) w=1u l=180n",
            },
        }
        mod = parse_design_dict(doc).root
        spec = SketchSpec(
            module_name=mod_name,
            branches=(BranchSpec(id="b1", items=("MP1", "MN1"), axis_x=100, top_y=60, gap=10),),
            places=(
                PlaceSpec(ref="IN", orient="R0", at=(40, 100)),
                PlaceSpec(ref="OUT", orient="MY", at=(160, 100)),
            ),
            markers=(
                MarkerSpec(ref="MP1", pin="S", net="VDD", role="power", direction="up", length=10),
                MarkerSpec(ref="MN1", pin="S", net="VSS", role="ground", direction="down", length=10),
            ),
            routes=(
                RouteSpec(net="IN", kind="trunk", axis="v", coord=60, taps=(("IN", "P"), ("MP1", "G"), ("MN1", "G"))),
                RouteSpec(net="OUT", kind="auto_net", taps=(("MP1", "D"), ("MN1", "D"), ("OUT", "P"))),
            ),
        )
        lock, viols = compile_sketch(mod, spec)
        assert viols == ()
        (lock_dir / f"{mod_name}.geom.json").write_text(json.dumps(lock.to_dict()), encoding="utf-8")

    recs = build_serdes_sketch_showcase_records(
        cktir_repo=cktir_repo,
        serdes_repo=serdes_repo,
        lock_dir=lock_dir,
        themes=("classic",),
        compilers={"classic": FlowSchematicCompiler()},
    )
    by_name = {r["name"]: r for r in recs}
    assert set(by_name) == {"sky130_serdes_demo", "inner_core_inv"}
    assert by_name["sky130_serdes_demo"]["suite"] == "sky130_serdes_5g"
    assert by_name["inner_core_inv"]["suite"] == "sky130_serdes_textbook_core"
    assert by_name["inner_core_inv"]["violations"] == 0
