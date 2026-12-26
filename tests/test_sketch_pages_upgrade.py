"""Tests for 10*Z^2 Sketch rendering upgrades across Golden Calibration & 20-Module Real-World Pages."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from _common.golden_sketch_specs import GOLDEN_SKETCH_SPECS  # noqa: E402
from _common.showcase_data import CURATED_CALIBRATION  # noqa: E402
from cktir_flow.sketch import SketchGeometryLock  # noqa: E402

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
    for mod_name in EXPECTED_SG13G2_MODULES:
        p = lock_dir / f"{mod_name}.geom.json"
        assert p.is_file(), f"Missing SG13G2 lockfile: {p}"
        data = json.loads(p.read_text(encoding="utf-8"))
        lock = SketchGeometryLock.from_dict(data)
        assert lock.module_name == mod_name
        assert len(lock.wires) >= 6, f"{mod_name} should have genuine routed signal wires"


def test_serdes_sketch_lockfiles_have_real_routed_wires() -> None:
    lock_dir = ROOT / "benchmarks" / "sketch_serdes_sky130"
    lockfiles = sorted(lock_dir.glob("*.geom.json"))
    assert len(lockfiles) == 12
    routed_modules = 0
    for p in lockfiles:
        lock = SketchGeometryLock.from_dict(json.loads(p.read_text(encoding="utf-8")))
        if len(lock.wires) > 0:
            routed_modules += 1
    assert routed_modules >= 11, f"Expected >= 11 routed SerDes modules, got {routed_modules}"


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
