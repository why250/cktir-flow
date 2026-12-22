"""Contract tests for tiered fast PR CI workflow (.github/workflows/ci.yml)."""
from __future__ import annotations

from pathlib import Path


def test_ci_workflow_enforces_tiered_fast_pr_gate_and_full_matrix() -> None:
    ci_path = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "ci.yml"
    wf = ci_path.read_text(encoding="utf-8")

    # Fast PR gate + cancellation + uv acceleration + parallel pytest
    assert "cancel-in-progress: true" in wf
    assert "astral-sh/setup-uv@v5" in wf
    assert "pytest -n auto" in wf

    # Tiered full_matrix trigger (main push / schedule / workflow_dispatch / full-ci label / workflow+packaging PRs)
    assert "full_matrix:" in wf
    assert "full-ci" in wf
    assert r"^(\.github/workflows/ci\.yml|pyproject\.toml)$" in wf
    assert "wheel-smoke:" in wf
    assert "test-compat:" in wf
    assert "wheel-install-check:" in wf

    # Legacy host wheel legs do not install cktir-eda, so bridge checks must stay gated to IS_CURRENT_PAIR.
    wheel_section = wf.split("  wheel-install-check:", 1)[1]
    bridge_idx = wheel_section.index("CKTIR_REQUIRE_FLOW_BRIDGES=1")
    pair_guard_idx = wheel_section.rindex('if [ "$IS_CURRENT_PAIR" = "true" ]; then', 0, bridge_idx)
    assert pair_guard_idx < bridge_idx
    assert "benchmarks/run_bench.py" in wheel_section
    assert '"$tmp/env/bin/cktir" bench' in wheel_section
