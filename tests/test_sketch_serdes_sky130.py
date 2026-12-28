"""Schema, hygiene, paired SketchSpec, and lockfile integrity tests for benchmarks/sketch_serdes_sky130."""
from __future__ import annotations

import json
from pathlib import Path

from cktir_flow.sketch import SketchGeometryLock, sketch_spec_from_dict

LOCK_DIR = Path(__file__).resolve().parents[1] / "benchmarks" / "sketch_serdes_sky130"

TEXTBOOK_CORE_MODULES = frozenset(
    {
        "cp_5g_prog_pdk",
        "divab2_diff_latch",
        "divab2_saff_dff",
        "hbm_source_2kv",
        "hs_tcoil_m5m4_em",
        "lf_5g_prog_pdk",
        "pfd_5g_prog_pdk",
        "pi4_diff_rec",
        "pi4_slice_r",
        "rx_ctle_ind_6n5_pdk",
        "serdes_ldo_hv18_core_v2",
        "serdes_rx_ctle_shunt_5g_pdk",
        "serdes_rx_sa_comp_5g",
        "serdes_rx_sr_latch_5g",
        "sspd_5g_pdk",
        "vco5g_lc_core_oct_pdk",
        "vco5g_oct_bank_unit",
        "vco5g_oct_cml_latch_5g",
        "vco5g_oct_div2_quad",
    }
)

LEGACY_WRAPPER_MODULES = frozenset(
    {
        "pll_div_ab_5g_v2",
        "serdes_pll_supply_hv18_v2_cur_probe",
        "serdes_rx_ctle_shunt_5g_w3_pdk",
        "serdes_rx_dt_slicer_5g",
        "serdes_rx_pi_4ph_iq_8ph",
        "vco5g_lc_div2_oct_pdk",
    }
)

EXPECTED_MODULES = TEXTBOOK_CORE_MODULES | LEGACY_WRAPPER_MODULES


def test_all_sky130_serdes_lockfiles_present_and_valid_schema() -> None:
    lock_files = sorted(LOCK_DIR.glob("*.geom.json"))
    spec_files = sorted(LOCK_DIR.glob("*.sketch.json"))
    found = {p.name.removesuffix(".geom.json") for p in lock_files}
    found_specs = {p.name.removesuffix(".sketch.json") for p in spec_files}
    assert found == EXPECTED_MODULES
    assert found_specs == EXPECTED_MODULES

    # Strict Apache-2.0 hygiene: zero external SPICE netlists or third-party canvas exports
    for bad_glob in ("*.spice", "*.sp", "*.cir", "*.icproj.json", "*.svg", "*.png"):
        assert list(LOCK_DIR.glob(bad_glob)) == [], f"Disallowed file matching {bad_glob}"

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
        if mod_name in LEGACY_WRAPPER_MODULES:
            assert lock.labels, f"{lf.name} must include pre-solved cohort labels"
        # Every element coordinate must lie on the 10*Z^2 lattice
        for el in lock.elements:
            assert el.x % 10 == 0 and el.y % 10 == 0, f"{lf.name}:{el.ref} off 10*Z^2 grid"
        if mod_name in TEXTBOOK_CORE_MODULES:
            assert len(lock.wires) >= 1, f"{mod_name} textbook sheet must have routed signal wires"
            assert (
                len(lock.rails) >= 1 or len(lock.markers) >= 1
            ), f"{mod_name} textbook sheet must declare power/ground rails or markers"
