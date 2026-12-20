"""Shared pytest fixtures for cktir-flow tests."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest
from cktir import load_design
from cktir.model import Device, Module, Port

from cktir_flow import FlowSchematicCompiler


@pytest.fixture
def five_t_ota_module() -> Module:
    """Self-contained 5-transistor OTA Module for deterministic unit and CLI tests."""
    return Module(
        name="five_t_ota",
        kind="module",
        desc="5T OTA test fixture",
        ports={
            "VINP": Port("VINP", "in"),
            "VINN": Port("VINN", "in"),
            "VOUT": Port("VOUT", "out"),
            "VBIAS": Port("VBIAS", "in"),
            "VDD": Port("VDD", "inout", category="power"),
            "VSS": Port("VSS", "inout", category="ground"),
        },
        devices={
            "M1": Device("M1", "nmos", "nmos_1v8", {"D": "N1", "G": "VINP", "S": "TAIL", "B": "VSS"}, params={"w": "4u", "l": "0.5u"}),
            "M2": Device("M2", "nmos", "nmos_1v8", {"D": "VOUT", "G": "VINN", "S": "TAIL", "B": "VSS"}, params={"w": "4u", "l": "0.5u"}),
            "M3": Device("M3", "pmos", "pmos_1v8", {"D": "N1", "G": "N1", "S": "VDD", "B": "VDD"}, params={"w": "8u", "l": "0.5u"}),
            "M4": Device("M4", "pmos", "pmos_1v8", {"D": "VOUT", "G": "N1", "S": "VDD", "B": "VDD"}, params={"w": "8u", "l": "0.5u"}),
            "M5": Device("M5", "nmos", "nmos_1v8", {"D": "TAIL", "G": "VBIAS", "S": "VSS", "B": "VSS"}, params={"w": "8u", "l": "1u"}),
        },
    )


@pytest.fixture(scope="session")
def cktir_benchmarks_dir() -> Path | None:
    """Optional path to the cktir 23-benchmark directory if available in the environment."""
    env_dir = os.environ.get("CKTIR_BENCHMARKS_DIR")
    if env_dir and Path(env_dir).is_dir():
        return Path(env_dir)
    sibling = Path(__file__).resolve().parents[2] / "cktir" / "benchmarks"
    if sibling.is_dir():
        return sibling
    return None


@pytest.fixture(scope="session")
def compiled_benchmarks_23(cktir_benchmarks_dir: Path | None) -> dict[str, tuple[Any, dict[str, tuple[Module, Any]]]]:
    """Session-cached fast-solver compilation of all 23 core benchmarks (rel_path -> (design, precompiled_map))."""
    if cktir_benchmarks_dir is None:
        return {}
    files = sorted(
        [
            *(cktir_benchmarks_dir / "analog_ip").glob("*.ckt.json"),
            *(cktir_benchmarks_dir / "sar_adc").glob("*.ckt.json"),
        ]
    )
    compiler = FlowSchematicCompiler()
    cache: dict[str, tuple[Any, dict[str, tuple[Module, Any]]]] = {}
    for path in files:
        rel = path.relative_to(cktir_benchmarks_dir).as_posix()
        design = load_design(path)
        assert design.ok, f"{rel}: {design.diagnostics}"
        precompiled: dict[str, tuple[Module, Any]] = {}
        for mod_name, mod in design.modules.items():
            snap, _compiled = compiler.compile_with_snapshot(mod, solver="fast")
            precompiled[mod_name] = (mod, snap)
        cache[rel] = (design, precompiled)
    return cache


@pytest.fixture(scope="session")
def compiled_sar_adc_top(
    compiled_benchmarks_23: dict[str, tuple[Any, dict[str, tuple[Module, Any]]]],
) -> tuple[Any, dict[str, tuple[Module, Any]]] | None:
    """Session-cached compiled ``sar_adc/sar_adc_top.ckt.json`` design and per-module snapshots."""
    return compiled_benchmarks_23.get("sar_adc/sar_adc_top.ckt.json")
