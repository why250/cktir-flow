"""Guardrail tests for PR-5 tooling consolidation, shared viewer JS, and docs/demo hygiene."""
from __future__ import annotations

import json
from pathlib import Path

from _common import extract_json_object, git_sha, load_root_module, load_target_module
from _common.showcase_template import render_golden_vs_flow_html
from cktir_flow.viewer_js import NET_HIGHLIGHT_JS_CORE, PAN_ZOOM_JS_CORE

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_scripts_have_zero_sys_path_or_spec_hacks_and_bounded_showcase_loc() -> None:
    scripts_dir = REPO_ROOT / "scripts"
    for py_file in sorted(scripts_dir.rglob("*.py")):
        txt = py_file.read_text(encoding="utf-8")
        assert "sys.path" not in txt, f"Found sys.path hack in {py_file.relative_to(REPO_ROOT)}"
        assert "spec_from_file_location" not in txt, f"Found spec_from_file_location hack in {py_file.relative_to(REPO_ROOT)}"

    showcase_loc = len((scripts_dir / "build_pages_showcase.py").read_text(encoding="utf-8").splitlines())
    assert showcase_loc <= 450, f"build_pages_showcase.py exceeded 450 LOC ({showcase_loc})"


def test_scripts_common_helpers_work_end_to_end(tmp_path: Path) -> None:
    assert extract_json_object('Here is JSON:\n```json\n{"ok": true, "n": 3}\n```') == {"ok": True, "n": 3}
    assert isinstance(git_sha(REPO_ROOT), str) and len(git_sha(REPO_ROOT)) >= 4

    ckt_json = tmp_path / "tiny.ckt.json"
    ckt_json.write_text(
        json.dumps(
            {
                "$schema": "cktir/v0.2",
                "module": "tiny",
                "kind": "module",
                "ports": {"A": "in signal", "B": "out signal"},
                "devices": {"R1": "res (A B) r=1k"},
            }
        ),
        encoding="utf-8",
    )
    mod_root = load_root_module(ckt_json)
    mod_target = load_target_module(ckt_json)
    assert mod_root is not None and mod_root.name == "tiny"
    assert mod_target.name == "tiny"


def test_shared_viewer_js_core_used_by_showcase_and_viewers() -> None:
    assert "cktirCreatePanZoom" in PAN_ZOOM_JS_CORE
    assert "cktirCreateNetHighlighter" in NET_HIGHLIGHT_JS_CORE
    html = render_golden_vs_flow_html([], version="0.28.0")
    assert "cktirCreatePanZoom(" in html


def test_docs_archival_living_docs_and_no_orphaned_demo_html() -> None:
    docs_root = REPO_ROOT / "docs"
    assert (docs_root / "architecture.md").is_file()
    assert (docs_root / "cli-and-exports.md").is_file()
    archived = list((docs_root / "plans" / "archive").glob("*.md"))
    assert len(archived) >= 30, f"Expected archived historical plans in docs/plans/archive/, found {len(archived)}"
    root_md = {p.name for p in docs_root.glob("*.md")}
    assert root_md == {
        "ROADMAP.md",
        "architecture.md",
        "cli-and-exports.md",
        "codebase-audit-and-refactoring-plan.md",
        "sketch-synthesis-prompt.md",
    }
    demo_dir = REPO_ROOT / "demo"
    assert not demo_dir.exists() or not list(demo_dir.glob("*.html"))


def test_readme_and_active_plans_have_zero_retired_plan_or_ring3_refs() -> None:
    for rel in ("README.md", "docs/architecture.md", "docs/cli-and-exports.md"):
        doc_txt = (REPO_ROOT / rel).read_text(encoding="utf-8")
        for banned in (
            "--strict-plan",
            "--no-auto-plan",
            "--plan-dir",
            "generate_semantic_plan.py",
            "p4_semantic.py",
            "semantic_plan.py",
            "staged for migration",
        ):
            assert banned not in doc_txt, f"Found retired reference {banned!r} in {rel}"

    active_plans = sorted(p.name for p in (REPO_ROOT / "docs" / "plans").glob("*.md"))
    for retired in (
        "architecture-boundary-freeze-and-slimming-plan.md",
        "pr-triptych-visual-diff-and-vlm-critic-plan.md",
        "real-world-semantics-closed-loop-plan.md",
        "relational-sketch-microkernel-plan.md",
        "sketch-m2-live-llm-and-cli-plan.md",
        "sketch-m3-hierarchy-retirement-and-mcp-plan.md",
    ):
        assert retired not in active_plans, f"Completed plan {retired} should be in docs/plans/archive/"
