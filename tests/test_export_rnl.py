"""Tests for FlowRnlBackend (flow-rnl), strict RNL 0.4 compliance, legacy dialect, and SPICE+RNL SVS roundtrip."""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from cktir import check_svs, import_spice_file, load_design

from cktir_flow import FlowRnlBackend, export_snapshot_rnl

_RNL04_PLACE_RE = re.compile(r'^\*\s+#([^\s]+)\s+@PLACE\((-?\d+),\s*(-?\d+)\)\s*=>\s*@ORIENT\("(R0|MY|MX|R90|R180|R270)"\);$')
_RNL04_WIRE_RE = re.compile(r"^\*\s+&([^\s]+)\s+@WIRE\s*\{\s*(.+?)\s*\};$")
_RNL04_TERM_RE = re.compile(r"^#[^\s:]+:\d+$")
_LEGACY_PLACE_RE = re.compile(r'^\*# @PLACE\("([^"]+)", x=(-?\d+), y=(-?\d+), orient="([^"]+)", role="([^"]+)"\)$')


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
    assert '* @RNL(type="header") { @USE-PACKAGE(name="rnl-std-all", version="0.4"); @VERSION("0.4") }' in text
    assert f'* @RNL(cell="{design.root.name}") {{' in text

    in_root = False
    coords: dict[str, tuple[int, int]] = {}
    wire_count = 0
    for line in text.splitlines():
        if line.startswith("* @RNL(cell="):
            in_root = line == f'* @RNL(cell="{design.root.name}") {{'
            continue
        if line.strip() == "* }":
            in_root = False
            continue
        if not in_root:
            continue
        m = _RNL04_PLACE_RE.match(line)
        if m:
            coords[m.group(1)] = (int(m.group(2)), int(m.group(3)))
            continue
        mw = _RNL04_WIRE_RE.match(line)
        if mw:
            wire_count += 1
            for tok in mw.group(2).split():
                assert _RNL04_TERM_RE.match(tok), f"Expected numeric SPICE pin index in {rel_path}: {tok}"

    expected_refs = set(design.root.devices) | set(design.root.instances)
    assert set(coords) == expected_refs
    assert len(set(coords.values())) == len(coords), f"Duplicate @PLACE coords in {rel_path}: {coords}"
    assert wire_count > 0

    reimported_files = import_spice_file(rnl_path, tmp_path / "reimported")
    root_json = next(p for p in reimported_files if p.stem.upper() == f"{design.root.name}.CKT".upper())
    reimported = load_design(root_json)
    assert reimported.ok, reimported.diagnostics
    svs = check_svs(design, reimported)
    assert svs.equivalent is True, svs.to_dict()


def test_rnl04_strict_grammar_quoted_orient_grid_coords_pin_indices_and_rails(cktir_benchmarks_dir: Path) -> None:
    design = load_design(cktir_benchmarks_dir / "analog_ip/01_five_t_ota.ckt.json")
    assert design.ok

    rnl_grid = export_snapshot_rnl(design, solver="flow")
    rnl_raw_px = export_snapshot_rnl(design, solver="flow", grid_scale=1.0)

    # 1. Quoted orientations only
    assert '@ORIENT("R0")' in rnl_grid
    assert "@ORIENT(R0)" not in rnl_grid
    assert "@ORIENT(MY)" not in rnl_grid

    # 2. Logical grid coordinates are scaled down relative to raw pixel coordinates
    grid_coords = [
        (int(m.group(2)), int(m.group(3)))
        for ln in rnl_grid.splitlines()
        if (m := _RNL04_PLACE_RE.match(ln))
    ]
    px_coords = [
        (int(m.group(2)), int(m.group(3)))
        for ln in rnl_raw_px.splitlines()
        if (m := _RNL04_PLACE_RE.match(ln))
    ]
    assert grid_coords and max(max(abs(x), abs(y)) for x, y in grid_coords) < max(max(abs(x), abs(y)) for x, y in px_coords)

    # 3. Positional SPICE pin indices (no symbolic :D / :G / :S)
    assert ":D" not in rnl_grid and ":G" not in rnl_grid and ":S" not in rnl_grid
    assert re.search(r"#M\d+:[1234]", rnl_grid)

    # 4. Supply/ground rail attachments instead of monolithic rail @WIRE
    assert "@ADD-TO $SUPPLY_NET_SET;" in rnl_grid
    assert re.search(r"%s\d+ = \$SUPPLY @ATTACH #\w+:\d+::net => @PLACE\(-?\d+, -?\d+\); #\w+:\d+::net @WIRE \{#\w+:\d+ %s\d+:p\};", rnl_grid)
    assert re.search(r"%g\d+ = \$GROUND @ATTACH #\w+:\d+::net => @PLACE\(-?\d+, -?\d+\); #\w+:\d+::net @WIRE \{#\w+:\d+ %g\d+:p\};", rnl_grid)
    assert "&VDD @WIRE" not in rnl_grid
    assert "&VSS @WIRE" not in rnl_grid

    with pytest.raises(ValueError, match="grid_scale must be positive"):
        export_snapshot_rnl(design, grid_scale=0.0)


def test_export_snapshot_rnl_invert_y_no_wires_and_legacy_dialect(cktir_benchmarks_dir: Path) -> None:
    design = load_design(cktir_benchmarks_dir / "analog_ip/01_five_t_ota.ckt.json")
    assert design.ok

    rnl_down = export_snapshot_rnl(design, solver="fast", include_wires=False, invert_y=False)
    rnl_up = export_snapshot_rnl(design, solver="fast", include_wires=False, invert_y=True)
    assert "@WIRE {" not in rnl_down
    assert "@WIRE {" not in rnl_up
    assert "@ADD-TO $SUPPLY_NET_SET" not in rnl_up
    assert rnl_down != rnl_up

    legacy = export_snapshot_rnl(design, solver="fast", include_wires=True, invert_y=False, dialect="legacy")
    assert '*# @VERSION("0.4")' in legacy
    assert '*# @GENERATOR("cktir-flow")' in legacy
    assert any(_LEGACY_PLACE_RE.match(ln) for ln in legacy.splitlines())
    assert "*# @WIRE(" in legacy

    with pytest.raises(ValueError, match="Unknown RNL dialect"):
        export_snapshot_rnl(design, dialect="invalid")  # type: ignore[arg-type]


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
