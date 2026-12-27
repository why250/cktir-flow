"""Packaging metadata and documentation hygiene tests (M14 unified single-kernel ratchet)."""
from __future__ import annotations

import importlib.metadata
import re
import tomllib
from pathlib import Path

import pytest

import cktir_flow

REPO_ROOT = Path(__file__).resolve().parent.parent
_MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")

# Unified post-M14 single-kernel LOC ceilings (pure 10*Z^2 kernel).
MAX_SRC_RAW_LOC = 10_000
MAX_SKETCH_MODULE_RAW_LOC = 500

# Post-M18 Maintenance Mode freeze (docs/ROADMAP.md Section 1A).
FROZEN_POST_M18_SKETCH_MODULES = frozenset({
    "__init__.py",
    "agent_loop.py",
    "auto_sketch.py",
    "compact.py",
    "compiler.py",
    "corridor.py",
    "geom_export.py",
    "geom_table.py",
    "guard.py",
    "labels.py",
    "live_synth.py",
    "mcp_server.py",
    "metrics.py",
    "net_router.py",
    "pipeline.py",
    "priors.py",
    "render_svg.py",
    "semantic_ops.py",
    "style.py",
    "symbols.py",
    "types.py",
    "virtual_fold.py",
})
_POST_M18_PLAN_RE = re.compile(r"\bm(?:19|[2-9]\d)\b", re.IGNORECASE)

ALLOWED_EXPORT_MODULES = frozenset({
    "__init__",
    "static_html",
})


def test_package_version_matches_metadata_and_pyproject() -> None:
    try:
        dist_version = importlib.metadata.version("cktir-flow")
    except importlib.metadata.PackageNotFoundError:
        dist_version = None
    if dist_version is not None:
        assert cktir_flow.__version__ == dist_version

    pyproject_path = REPO_ROOT / "pyproject.toml"
    if not pyproject_path.is_file():
        return
    pyproject = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    assert cktir_flow.__version__ == pyproject["project"]["version"]


def test_readme_links_and_status_hygiene() -> None:
    readme_path = REPO_ROOT / "README.md"
    pyproject_path = REPO_ROOT / "pyproject.toml"
    if not (readme_path.is_file() and pyproject_path.is_file()):
        pytest.skip("Running outside source checkout (installed wheel)")

    readme = readme_path.read_text(encoding="utf-8")
    assert "remaining test failures on v2" not in readme.lower()

    stripped = re.sub(r"```.*?```", "", readme, flags=re.DOTALL)
    broken: list[str] = []
    for match in _MD_LINK_RE.finditer(stripped):
        raw_target = match.group(1).strip().split()[0]
        if raw_target.startswith(("http://", "https://", "mailto:")):
            continue
        path_part, _, _ = raw_target.partition("#")
        target = (readme_path.parent / path_part).resolve() if path_part else readme_path.resolve()
        if not target.exists():
            broken.append(raw_target)
    assert not broken, f"Broken relative links in README.md: {broken}"

    changelog_path = REPO_ROOT / "CHANGELOG.md"
    assert changelog_path.is_file(), "CHANGELOG.md is missing"
    changelog = changelog_path.read_text(encoding="utf-8")
    assert f"## [{cktir_flow.__version__}]" in changelog or "## [0.8.2]" in changelog


def test_host_compatibility_policy_matches_pyproject() -> None:
    """Prevent pyproject.toml cktir dependency spec and README compatibility policy from drifting."""
    readme_path = REPO_ROOT / "README.md"
    pyproject_path = REPO_ROOT / "pyproject.toml"
    if not (readme_path.is_file() and pyproject_path.is_file()):
        pytest.skip("Running outside source checkout (installed wheel)")

    pyproject = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    deps = pyproject["project"]["dependencies"]
    cktir_specs = [d.strip() for d in deps if re.match(r"^cktir\b", d.strip())]
    assert len(cktir_specs) == 1, f"Expected single cktir dependency spec, got: {cktir_specs}"
    cktir_spec = cktir_specs[0]
    assert deps == [cktir_spec], f"Expected zero heavy runtime deps beyond cktir, got: {deps}"

    readme = readme_path.read_text(encoding="utf-8")
    assert "## Host Compatibility Policy" in readme
    assert cktir_spec in readme, f"README.md does not mention declared host dependency {cktir_spec!r}"
    assert "API_VERSION" in readme


def test_src_modules_raw_line_ceiling() -> None:
    """Every Python module in src/cktir_flow/ stays at or below 600 raw lines."""
    src_root = REPO_ROOT / "src" / "cktir_flow"
    if not src_root.is_dir():
        pytest.skip("Running outside source checkout")
    offenders = [
        (str(p.relative_to(src_root)), len(p.read_text(encoding="utf-8").splitlines()))
        for p in sorted(src_root.rglob("*.py"))
        if len(p.read_text(encoding="utf-8").splitlines()) > 600
    ]
    assert not offenders, f"Modules exceeding 600 raw lines: {offenders}"


def test_src_unified_raw_loc_budget() -> None:
    """Enforce unified post-M14 raw LOC ceiling (<= 10,000 total, <= 500 per sketch/ module)."""
    src_root = REPO_ROOT / "src" / "cktir_flow"
    if not src_root.is_dir():
        pytest.skip("Running outside source checkout")
    all_files = sorted(src_root.rglob("*.py"))
    total_loc = sum(len(p.read_text(encoding="utf-8").splitlines()) for p in all_files)
    assert total_loc <= MAX_SRC_RAW_LOC, (
        f"Total src/cktir_flow/ raw LOC {total_loc} exceeds unified ceiling {MAX_SRC_RAW_LOC}"
    )

    sketch_root = src_root / "sketch"
    sketch_files = sorted(sketch_root.rglob("*.py")) if sketch_root.is_dir() else []
    oversized = [
        (str(p.relative_to(sketch_root)), len(p.read_text(encoding="utf-8").splitlines()))
        for p in sketch_files
        if len(p.read_text(encoding="utf-8").splitlines()) > MAX_SKETCH_MODULE_RAW_LOC
    ]
    assert not oversized, f"sketch/ modules exceeding {MAX_SKETCH_MODULE_RAW_LOC} raw lines: {oversized}"


def test_post_m18_maintenance_mode_sketch_module_and_plan_freeze() -> None:
    """Block accidental M19+ expansion in Maintenance Mode (see docs/ROADMAP.md Section 1A)."""
    sketch_root = REPO_ROOT / "src" / "cktir_flow" / "sketch"
    if not sketch_root.is_dir():
        pytest.skip("Running outside source checkout")
    actual_modules = {p.name for p in sketch_root.glob("*.py")}
    assert actual_modules == FROZEN_POST_M18_SKETCH_MODULES, (
        "src/cktir_flow/sketch/ module set is frozen in Post-M18 Maintenance Mode "
        "(docs/ROADMAP.md Section 1A). Route Xschem usability and external geometry "
        "adapters to why250/cktir-eda, and IR folding/semantics to why250/cktir. "
        f"Added={sorted(actual_modules - FROZEN_POST_M18_SKETCH_MODULES)}, "
        f"Removed={sorted(FROZEN_POST_M18_SKETCH_MODULES - actual_modules)}"
    )

    plans_dir = REPO_ROOT / "docs" / "plans"
    if plans_dir.is_dir():
        forbidden_plans = [p.name for p in sorted(plans_dir.glob("*.md")) if _POST_M18_PLAN_RE.search(p.name)]
        assert not forbidden_plans, (
            "Active M19+ plan gate(s) detected in Post-M18 Maintenance Mode "
            "(docs/ROADMAP.md Section 1A). Route new feature plans to why250/cktir-eda "
            f"or why250/cktir: {forbidden_plans}"
        )


def test_legacy_layer_b_and_layer_c_retired() -> None:
    """Milestone M14 permanent retirement guard: layer_b/ and layer_c/ must not exist."""
    src_root = REPO_ROOT / "src" / "cktir_flow"
    if not src_root.is_dir():
        pytest.skip("Running outside source checkout")
    assert not (src_root / "layer_b").exists(), "Legacy layer_b/ directory must remain retired"
    assert not (src_root / "layer_c").exists(), "Legacy layer_c/ directory must remain retired"


def test_export_module_allowlist() -> None:
    """Ring-3 format expansion freeze: no new external editor exporters in src/cktir_flow/export/."""
    src_root = REPO_ROOT / "src" / "cktir_flow"
    if not src_root.is_dir():
        pytest.skip("Running outside source checkout")
    actual = {p.stem for p in (src_root / "export").glob("*.py")}
    extra = sorted(actual - ALLOWED_EXPORT_MODULES)
    assert not extra, f"Disallowed export/*.py modules outside Ring-3 allowlist: {extra}"


def test_anti_patch_guardrails_no_benchmark_special_cases() -> None:
    """Enforce v0.25 anti-patch guardrail: no held-out IDs or narrow device-count hacks in src/."""
    src_root = REPO_ROOT / "src" / "cktir_flow"
    if not src_root.is_dir():
        pytest.skip("Running outside source checkout")

    forbidden_ids = (
        "ss2hsg8c7j",
        "mqqfbj7x4j",
        "849btky2jj",
        "es22ayzew3",
        "xbgk9x4qcy",
        "gw67crty84",
        "gx36d3sre9",
        "9snpnsxfw5",
    )
    exact_dev_count_re = re.compile(
        r"len\(\s*(?:\w+\.devices|placed_devs)\s*\)\s*==\s*([2-9]|[1-9][0-9]+)"
    )
    corpus_id_cmp_re = re.compile(
        r"(?:circuit_id|module\.name)\s*(?:==|!=|in)\s*[{\[\(]?\s*['\"][a-z0-9]{10}['\"]"
    )
    violations: list[str] = []
    for py_file in sorted(src_root.rglob("*.py")):
        rel = str(py_file.relative_to(src_root))
        text = py_file.read_text(encoding="utf-8")
        low = text.lower()
        for cid in forbidden_ids:
            if cid in low:
                violations.append(f"{rel}: hardcoded held-out circuit ID {cid!r}")
        for m in exact_dev_count_re.finditer(text):
            violations.append(f"{rel}: narrow exact device-count branch {m.group(0)!r}")
        for m in corpus_id_cmp_re.finditer(text):
            violations.append(f"{rel}: hardcoded corpus ID branch {m.group(0)!r}")
    assert not violations, f"Anti-patch guardrail violations: {violations}"


def test_ring3_exporters_migrated_to_cktir_eda_with_lazy_shims() -> None:
    """Ring-3 boundary: external EDA exporters live in cktir-eda; export/ keeps lazy shims only."""
    export_root = REPO_ROOT / "src" / "cktir_flow" / "export"
    if export_root.is_dir():
        actual = {p.name for p in export_root.glob("*.py")}
        assert actual == {"__init__.py", "static_html.py"}, f"Unexpected export modules: {actual}"

    pytest.importorskip("cktir_eda")
    import cktir_flow.export as export_mod

    with pytest.warns(DeprecationWarning, match="cktir-eda"):
        fn = export_mod.export_snapshot_rnl
    assert callable(fn)
    with pytest.warns(DeprecationWarning, match="cktir-eda"):
        cls = cktir_flow.FlowCanvasJsonBackend
    assert cls is not None


def test_every_src_module_is_imported_somewhere() -> None:
    """AST import-graph guard: fail if any non-entry-point module under src/cktir_flow/ has zero importers."""
    import ast
    import tomllib

    src_root = REPO_ROOT / "src" / "cktir_flow"
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = pyproject.get("project", {})

    entry_modules: set[str] = {"cktir_flow.cli"}
    for target in project.get("scripts", {}).values():
        entry_modules.add(str(target).split(":", 1)[0])
    for group in project.get("entry-points", {}).values():
        if isinstance(group, dict):
            for target in group.values():
                entry_modules.add(str(target).split(":", 1)[0])

    all_modules: dict[str, Path] = {}
    imported: set[str] = set()

    for py_file in sorted(src_root.rglob("*.py")):
        rel = py_file.relative_to(REPO_ROOT / "src").with_suffix("")
        parts = list(rel.parts)
        is_pkg = parts[-1] == "__init__"
        pkg_parts = parts[:-1]
        if not is_pkg:
            mod_name = ".".join(parts)
            all_modules[mod_name] = py_file

        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("cktir_flow"):
                        imported.add(alias.name)
            elif isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    up = node.level - 1
                    base = pkg_parts if up == 0 else pkg_parts[:-up]
                    mod_parts = base + (node.module.split(".") if node.module else [])
                else:
                    mod_parts = node.module.split(".") if node.module else []
                if not mod_parts or mod_parts[0] != "cktir_flow":
                    continue
                pkg = ".".join(mod_parts)
                imported.add(pkg)
                for alias in node.names:
                    if alias.name != "*":
                        imported.add(f"{pkg}.{alias.name}")

    unreferenced = sorted(
        (mod, len(path.read_text(encoding="utf-8").splitlines()))
        for mod, path in all_modules.items()
        if mod not in imported and mod not in entry_modules
    )
    assert not unreferenced, (
        "Unreferenced src/cktir_flow modules (not imported anywhere and not declared as an entry point): "
        + ", ".join(f"{mod} ({loc} LOC)" for mod, loc in unreferenced)
    )
