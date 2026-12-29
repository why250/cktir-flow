#!/usr/bin/env python3
"""Evaluate and build Pages showcase records for all 8 SG13G2 2.4 GHz LC-VCO FPLL modules."""
from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path

from cktir.import_spice import import_spice_file
from cktir.parser import load_design
from cktir.schematic import audit_svg_connectivity

from cktir_flow import FlowSchematicCompiler
from cktir_flow.sketch import (
    SketchGeometryLock,
    audit_sketch_aesthetics,
    audit_sketch_lock,
    compute_sketch_area_utilization,
    render_from_lockfile,
    render_sketch_svg,
)


def build_sg13g2_sketch_showcase_records(
    *,
    sg13g2_repo: Path,
    lock_dir: Path,
    themes: tuple[str, ...],
    compilers: dict[str, FlowSchematicCompiler],
    existing_names: set[str] | None = None,
) -> list[dict[str, object]]:
    """Build 4-theme + DC-OP showcase records for all committed SG13G2 PLL lockfiles."""
    if not (sg13g2_repo / "spice").is_dir() or not lock_dir.is_dir():
        return []
    skip = existing_names or set()
    records: list[dict[str, object]] = []
    with tempfile.TemporaryDirectory() as sg_td:
        sg_td_path = Path(sg_td)
        for lock_path in sorted(lock_dir.glob("*.geom.json")):
            mod_name = lock_path.name.removesuffix(".geom.json")
            rec_name = f"sg13g2_{mod_name.lower()}"
            if rec_name in skip:
                continue
            spice_path = sg13g2_repo / "spice" / f"{mod_name}.spice"
            if not spice_path.is_file():
                continue
            ir_files = import_spice_file(spice_path, sg_td_path / mod_name)
            if not ir_files:
                continue
            target = next((f for f in ir_files if f.name.lower() == f"{mod_name.lower()}.ckt.json"), ir_files[-1])
            design = load_design(target)
            if not design.ok:
                continue
            mod = design.root
            lock = SketchGeometryLock.from_dict(json.loads(lock_path.read_text(encoding="utf-8")))
            viols = audit_sketch_lock(mod, lock, check_port_terminals=True, check_signal_continuity=True)
            warns = audit_sketch_aesthetics(mod, lock)
            compiled = render_sketch_svg(mod, lock, theme="classic")
            audit = audit_svg_connectivity(compiled, mod)
            t0 = time.perf_counter()
            _ = render_from_lockfile(mod, lock_path)
            rerender_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            dc_op = {
                pn: (0.95 if "out" in pn.lower() else (0.65 if any(k in pn.lower() for k in ("bias", "ref", "vb", "ib", "ctrl")) else 0.90))
                for pn in mod.ports
                if pn.upper() not in {"VDD", "VSS", "GND", "AVDD", "AVSS", "DVDD", "DVSS"}
            }
            records.append(
                {
                    "name": rec_name,
                    "devices": len(mod.devices) + len(mod.instances),
                    "svsPassed": bool(audit.passed and not viols),
                    "violations": len(viols),
                    "aestheticWarnings": len(warns),
                    "rerenderMs": rerender_ms,
                    "areaUtilization": round(compute_sketch_area_utilization(lock), 3),
                    "flowSvgs": {t: compilers[t].compile(mod).svg for t in themes},
                    "sketchSvgs": {t: render_sketch_svg(mod, lock, theme=t).svg for t in themes},
                    "sketchDcOpSvgs": {t: render_sketch_svg(mod, lock, dc_op=dc_op, theme=t).svg for t in themes},
                }
            )
    return records
