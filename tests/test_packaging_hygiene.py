"""Packaging metadata and documentation hygiene tests (v0.8.2 plan F1, v0.10.0 plan F2)."""
from __future__ import annotations

import importlib.metadata
import re
import tomllib
from pathlib import Path

import pytest

import cktir_flow

REPO_ROOT = Path(__file__).resolve().parent.parent
_MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")

MAX_LEGACY_SRC_RAW_LOC = 26_250
MAX_SKETCH_RAW_LOC = 2_000
MAX_SKETCH_MODULE_RAW_LOC = 400

ALLOWED_P4_MODULES = frozenset({
    "p4_arrays",
    "p4_cmos_comb",
    "p4_digital",
    "p4_hierarchical",
    "p4_orient",
    "p4_parallel_fold",
    "p4_placement",
    "p4_semantic",
    "p4_side_dock",
})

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

    readme = readme_path.read_text(encoding="utf-8")
    assert "## Host Compatibility Policy" in readme
    assert cktir_spec in readme, f"README.md does not mention declared host dependency {cktir_spec!r}"
    assert "API_VERSION" in readme


def test_src_modules_raw_line_ceiling() -> None:
    """Every Python module in src/cktir_flow/ stays at or below 600 raw lines (v0.11.2 headroom)."""
    src_root = REPO_ROOT / "src" / "cktir_flow"
    if not src_root.is_dir():
        pytest.skip("Running outside source checkout")
    offenders = [
        (str(p.relative_to(src_root)), len(p.read_text(encoding="utf-8").splitlines()))
        for p in sorted(src_root.rglob("*.py"))
        if len(p.read_text(encoding="utf-8").splitlines()) > 600
    ]
    assert not offenders, f"Modules exceeding 600 raw lines: {offenders}"


def test_src_legacy_raw_loc_budget() -> None:
    """Enforce frozen legacy src/cktir_flow/ raw LOC ratchet (excluding isolated sketch/ bucket)."""
    src_root = REPO_ROOT / "src" / "cktir_flow"
    if not src_root.is_dir():
        pytest.skip("Running outside source checkout")
    legacy_loc = sum(
        len(p.read_text(encoding="utf-8").splitlines())
        for p in sorted(src_root.rglob("*.py"))
        if "sketch" not in p.relative_to(src_root).parts
    )
    assert legacy_loc <= MAX_LEGACY_SRC_RAW_LOC, (
        f"Legacy src/cktir_flow/ raw LOC {legacy_loc} exceeds budget {MAX_LEGACY_SRC_RAW_LOC}"
    )


def test_sketch_subpackage_loc_and_module_budget() -> None:
    """Enforce isolated sketch/ micro-kernel LOC budget (<= 2,000 total, <= 400 raw LOC/module)."""
    sketch_root = REPO_ROOT / "src" / "cktir_flow" / "sketch"
    if not sketch_root.is_dir():
        pytest.skip("Running outside source checkout")
    files = sorted(sketch_root.rglob("*.py"))
    per_mod = [(str(p.relative_to(sketch_root)), len(p.read_text(encoding="utf-8").splitlines())) for p in files]
    oversized = [(name, loc) for name, loc in per_mod if loc > MAX_SKETCH_MODULE_RAW_LOC]
    assert not oversized, f"sketch/ modules exceeding {MAX_SKETCH_MODULE_RAW_LOC} raw lines: {oversized}"
    total_sketch_loc = sum(loc for _, loc in per_mod)
    assert total_sketch_loc <= MAX_SKETCH_RAW_LOC, (
        f"Aggregate sketch/ raw LOC {total_sketch_loc} exceeds budget {MAX_SKETCH_RAW_LOC}"
    )


def test_layer_b_p4_module_allowlist() -> None:
    """Ring-2 vertical expansion freeze: no new topology-specific layer_b/p4_*.py modules."""
    src_root = REPO_ROOT / "src" / "cktir_flow"
    if not src_root.is_dir():
        pytest.skip("Running outside source checkout")
    actual = {p.stem for p in (src_root / "layer_b").glob("p4_*.py")}
    extra = sorted(actual - ALLOWED_P4_MODULES)
    assert not extra, f"Disallowed layer_b/p4_*.py modules outside Ring-2 allowlist: {extra}"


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
