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

MAX_SRC_RAW_LOC = 27_000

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
    "rnl",
    "canvas_json",
    "eda_source_v3",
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


def test_src_total_raw_loc_budget() -> None:
    """Enforce aggregate src/cktir_flow/ raw LOC ratchet (Three-Ring boundary freeze)."""
    src_root = REPO_ROOT / "src" / "cktir_flow"
    if not src_root.is_dir():
        pytest.skip("Running outside source checkout")
    total_loc = sum(
        len(p.read_text(encoding="utf-8").splitlines())
        for p in sorted(src_root.rglob("*.py"))
    )
    assert total_loc <= MAX_SRC_RAW_LOC, (
        f"Aggregate src/cktir_flow/ raw LOC {total_loc} exceeds budget {MAX_SRC_RAW_LOC}"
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


def test_ring3_exporters_consume_geometry_plan_not_pass_snapshot() -> None:
    """Ring-3 boundary: export/{rnl,canvas_json,eda_source_v3}.py must not import PassSnapshot."""
    export_root = REPO_ROOT / "src" / "cktir_flow" / "export"
    if not export_root.is_dir():
        pytest.skip("Running outside source checkout")
    for name in ("rnl.py", "canvas_json.py", "eda_source_v3.py"):
        text = (export_root / name).read_text(encoding="utf-8")
        assert "from ..layer_b.snapshot import" not in text, f"{name} directly imports layer_b.snapshot"
        assert "compile_with_snapshot" not in text, f"{name} calls compile_with_snapshot instead of compile_geometry"
