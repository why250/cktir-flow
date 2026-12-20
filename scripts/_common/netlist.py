"""Unified SPICE / .ckt.json netlist and golden manifest loaders for scripts."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from cktir.import_spice import import_spice_file
from cktir.model import Module
from cktir.parser import load_design

SPICE_SUFFIXES: frozenset[str] = frozenset({".sp", ".spice", ".cir", ".net", ".cdl"})


def load_target_module(input_path: Path, *, subckt: str | None = None) -> Module:
    """Load a target ``Module`` from a ``.ckt.json`` or SPICE netlist file."""
    if input_path.suffix.lower() in SPICE_SUFFIXES:
        with tempfile.TemporaryDirectory(prefix="cktir_script_mod_") as tmp:
            written = import_spice_file(input_path, Path(tmp))
            if not written:
                raise ValueError(f"No modules imported from SPICE file: {input_path}")
            all_mods: dict[str, Module] = {}
            root_mod: Module | None = None
            for ckt_file in written:
                design = load_design(ckt_file)
                all_mods.update(design.modules)
                root_mod = design.root
            assert root_mod is not None
            return all_mods.get(subckt, root_mod) if subckt else root_mod
    design = load_design(input_path)
    return design.modules.get(subckt, design.root) if subckt else design.root


def load_root_module(netlist_path: Path) -> Module | None:
    """Load the first non-empty root ``Module`` from a ``.ckt.json`` or SPICE file, or ``None``."""
    if netlist_path.suffix.lower() == ".json":
        design = load_design(netlist_path)
        mod = design.root
        return mod if (mod.devices or mod.instances) else None
    with tempfile.TemporaryDirectory(prefix="cktir_script_root_") as tmp:
        written = import_spice_file(netlist_path, Path(tmp))
        for ckt_file in written:
            design = load_design(ckt_file)
            mod = design.root
            if mod.devices or mod.instances:
                return mod
    return None


def load_manifest_entries(
    manifest_path: Path,
    *,
    split: str | None = None,
) -> tuple[Path, list[dict[str, Any]]]:
    """Load golden corpus manifest entries, optionally filtered by ``split``."""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = list(manifest.get("entries", []))
    if split is not None:
        entries = [e for e in entries if str(e.get("split") or "") == split]
    return manifest_path.parent, entries
