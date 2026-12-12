"""Tests for PR-F1 FlowRnlBackend (flow-rnl) and SPICE+RNL SVS roundtrip."""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from cktir import check_svs, import_spice_file, load_design

from cktir_flow import FlowRnlBackend, export_snapshot_rnl

_PLACE_RE = re.compile(r'^\*# @PLACE\("([^"]+)", x=(-?\d+), y=(-?\d+), orient="([^"]+)", role="([^"]+)"\)$')


@pytest.mark.parametrize(
    "rel_path",
    [
        "analog_ip/01_five_t_ota.ckt.json",
        "analog_ip/04_folded_cascode_ota.ckt.json",
        "analog_ip/08_bandgap_ref.ckt.json",
        "sar_adc/strongarm_comp.ckt.json",
        "sar_adc/cdac_array_8b.ckt.json",
        "sar_adc/sar_adc_top.ckt.json",
    ],
)
def test_flow_rnl_export_non_overlapping_places_and_svs_roundtrip(
    cktir_benchmarks_dir: Path,
    rel_path: str,
    tmp_path: Path,
) -> None:
    design = load_design(cktir_benchmarks_dir / rel_path)
    assert design.ok, design.diagnostics

    backend = FlowRnlBackend(solver="fast")
    written_rnl = backend.materialize(design, tmp_path / "rnl_out")
    assert len(written_rnl) == 1
    rnl_path = written_rnl[0]
    assert rnl_path.name == f"{design.root.name}.rnl.sp"

    text = rnl_path.read_text(encoding="utf-8")
    assert '*# @VERSION("0.4")' in text
    assert '*# @GENERATOR("cktir-flow")' in text
    assert f'*# @CELL("{design.root.name}")' in text

    # Parse @PLACE coordinates for root cell and verify every device/instance has a unique anchor
    in_root = False
    coords: dict[str, tuple[int, int]] = {}
    wire_count = 0
    for line in text.splitlines():
        if line.startswith("*# @CELL("):
            in_root = line == f'*# @CELL("{design.root.name}")'
            continue
        if not in_root:
            continue
        m = _PLACE_RE.match(line)
        if m:
            coords[m.group(1)] = (int(m.group(2)), int(m.group(3)))
        elif line.startswith("*# @WIRE("):
            wire_count += 1

    expected_refs = set(design.root.devices) | set(design.root.instances)
    assert set(coords) == expected_refs
    assert len(set(coords.values())) == len(coords), f"Duplicate @PLACE coords in {rel_path}: {coords}"
    assert wire_count > 0

    # Roundtrip re-import via cktir.import_spice_file -> 1-WL check_svs
    reimported_files = import_spice_file(rnl_path, tmp_path / "reimported")
    root_json = next(p for p in reimported_files if p.stem.upper() == f"{design.root.name}.CKT".upper())
    reimported = load_design(root_json)
    assert reimported.ok, reimported.diagnostics
    svs = check_svs(design, reimported)
    assert svs.equivalent is True, svs.to_dict()


def test_export_snapshot_rnl_invert_y_and_no_wires_options(cktir_benchmarks_dir: Path) -> None:
    design = load_design(cktir_benchmarks_dir / "analog_ip/01_five_t_ota.ckt.json")
    assert design.ok

    rnl_down = export_snapshot_rnl(design, solver="fast", include_wires=False, invert_y=False)
    rnl_up = export_snapshot_rnl(design, solver="fast", include_wires=False, invert_y=True)
    assert "*# @WIRE(" not in rnl_down
    assert "*# @WIRE(" not in rnl_up
    assert rnl_down != rnl_up


def test_q4_flow_rnl_export_and_svs_across_all_23_benchmarks(
    cktir_benchmarks_dir: Path | None,
    tmp_path: Path,
) -> None:
    """Q4: verify FlowRnlBackend non-overlapping @PLACE and full-Design SVS across all 23 benchmarks."""
    if cktir_benchmarks_dir is None:
        pytest.skip("cktir benchmarks directory not available in environment")

    files = sorted(
        [
            *(cktir_benchmarks_dir / "analog_ip").glob("*.ckt.json"),
            *(cktir_benchmarks_dir / "sar_adc").glob("*.ckt.json"),
        ]
    )
    assert len(files) == 23

    backend = FlowRnlBackend(solver="fast")
    for idx, path in enumerate(files):
        rel = path.relative_to(cktir_benchmarks_dir).as_posix()
        design = load_design(path)
        assert design.ok, f"{rel}: {design.diagnostics}"

        out_dir = tmp_path / f"rnl_{idx}"
        written = backend.materialize(design, out_dir)
        assert len(written) == 1
        rnl_path = written[0]

        reimp_files = import_spice_file(rnl_path, tmp_path / f"reimp_{idx}")
        # Use emitted deck stem for top-level testbench imports, declared root name for subcircuits/modules
        candidates = [
            p
            for p in reimp_files
            if p.stem.upper() in {f"{design.root.name}.CKT".upper(), f"{rnl_path.stem}.CKT".upper()}
        ]
        root_json = candidates[0] if candidates else reimp_files[0]
        reimported = load_design(root_json)
        assert reimported.ok, f"{rel}: reimported diagnostics {reimported.diagnostics}"
        svs = check_svs(design, reimported)
        assert svs.equivalent is True, f"{rel}: SVS failed {svs.to_dict()}"
