"""Schema, hygiene, paired SketchSpec, and lockfile integrity tests for benchmarks/sketch_serdes_sky130."""
from __future__ import annotations

import json
from pathlib import Path

from cktir_flow.sketch import SketchGeometryLock, sketch_spec_from_dict

LOCK_DIR = Path(__file__).resolve().parents[1] / "benchmarks" / "sketch_serdes_sky130"

EXPECTED_MODULES = frozenset(
    {
        "cp_5g_prog_pdk",
        "hbm_source_2kv",
        "hs_tcoil_m5m4_em",
        "lf_5g_prog_pdk",
        "pfd_5g_prog_pdk",
        "pll_div_ab_5g_v2",
        "serdes_pll_supply_hv18_v2_cur_probe",
        "serdes_rx_ctle_shunt_5g_w3_pdk",
        "serdes_rx_dt_slicer_5g",
        "serdes_rx_pi_4ph_iq_8ph",
        "sspd_5g_pdk",
        "vco5g_lc_div2_oct_pdk",
    }
)

DUAL_RAIL_POWERED_MODULES = frozenset(
    {
        "cp_5g_prog_pdk",
        "lf_5g_prog_pdk",
        "pfd_5g_prog_pdk",
        "pll_div_ab_5g_v2",
        "serdes_pll_supply_hv18_v2_cur_probe",
        "serdes_rx_dt_slicer_5g",
        "serdes_rx_pi_4ph_iq_8ph",
        "sspd_5g_pdk",
        "vco5g_lc_div2_oct_pdk",
    }
)

VIRTUAL_FOLDED_MODULES = frozenset(
    {
        "cp_5g_prog_pdk",
        "lf_5g_prog_pdk",
        "pfd_5g_prog_pdk",
    }
)


def test_all_12_sky130_serdes_lockfiles_present_and_valid_schema() -> None:
    lock_files = sorted(LOCK_DIR.glob("*.geom.json"))
    spec_files = sorted(LOCK_DIR.glob("*.sketch.json"))
    found = {p.name.removesuffix(".geom.json") for p in lock_files}
    found_specs = {p.name.removesuffix(".sketch.json") for p in spec_files}
    assert found == EXPECTED_MODULES
    assert found_specs == EXPECTED_MODULES

    # Ensure zero external SPICE netlists were vendored alongside lockfiles
    assert list(LOCK_DIR.glob("*.spice")) == []
    assert list(LOCK_DIR.glob("*.sp")) == []
    assert list(LOCK_DIR.glob("*.cir")) == []

    for lf in lock_files:
        mod_name = lf.name.removesuffix(".geom.json")
        spec_raw = json.loads((LOCK_DIR / f"{mod_name}.sketch.json").read_text(encoding="utf-8"))
        spec = sketch_spec_from_dict(spec_raw)
        assert spec.module_name == mod_name

        raw = json.loads(lf.read_text(encoding="utf-8"))
        assert raw.get("geometry_plan_version") == 2 and raw.get("grid_step") == 10, lf.name
        lock = SketchGeometryLock.from_dict(raw)
        assert lock.module_name == mod_name
        assert len(lock.elements) >= 1
        assert lock.labels, f"{lf.name} must include pre-solved cohort labels"
        # Every element coordinate must lie on the 10*Z^2 lattice
        for el in lock.elements:
            assert el.x % 10 == 0 and el.y % 10 == 0, f"{lf.name}:{el.ref} off 10*Z^2 grid"
        if mod_name in DUAL_RAIL_POWERED_MODULES:
            assert len(lock.rails) >= 2, f"{mod_name} must declare dual power/ground rails"
        if mod_name == "hs_tcoil_m5m4_em":
            assert len(lock.rails) >= 1, f"{mod_name} must declare substrate ground rail"
        if mod_name in VIRTUAL_FOLDED_MODULES:
            assert any(
                e.is_instance and e.ref.startswith("XV_") for e in lock.elements
            ), f"{mod_name} must use virtual-folded CMOS sub-cells"
