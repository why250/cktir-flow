# PyPI Sync, Release Gate & Docs Hygiene Plan (`v0.8.1 -> v0.8.2`)

> **Baseline:** `main@38f13e3` (`38f13e3906b2802407ad00249cc9e14c285d03b0`, `43` Python files in `src/cktir_flow/`, `8,365` non-blank/non-comment LOC, largest module `src/cktir_flow/layer_c/grid_placer.py` at `585 / 600` LOC, `68` pytest passing with `0` skips against `cktir@5d044dd`, `ruff check src tests` clean, PyPI stuck at `0.5.0`, last tag `v0.5.0`, `0` GitHub topics).
> **Objective:** Synchronize PyPI (`0.5.0 -> 0.8.2`) once host `cktir==4.3.2` is published, remove stale `0.8.0`/v2-failure wording from `README.md`, add `CHANGELOG.md`, and harden `.github/workflows/publish.yml` with an isolated wheel smoke test and `0` added runtime LOC.
> **Related Docs:** [`docs/api-v2-regression-plan.md`](api-v2-regression-plan.md) · [`docs/v0.8-self-contained-renderer-plan.md`](v0.8-self-contained-renderer-plan.md) · Companion host plan `why250/cktir:docs/pypi-release-and-metadata-hygiene-plan.md`.

## 1. Code-Audited Gaps

| ID | Gap Area | Current Code Evidence (`file:symbol`) | Target Production Standard |
|---|---|---|---|
| **G1** | PyPI release lag & broken install path | `pyproject.toml:7` is `version = "0.8.1"`, but `https://pypi.org/pypi/cktir-flow/json` is stuck at `0.5.0` (last Git tag `v0.5.0`), and `dependencies = ["cktir>=3.8.0", ...]` cannot resolve on PyPI while `cktir` is `404`. | Live `cktir-flow==0.8.2` on PyPI and GitHub Release `v0.8.2` immediately after `cktir==4.3.2` is published, verified via clean-venv `pip install cktir-flow` and `pip install "cktir[schematic]"`. |
| **G2** | Stale README & missing CHANGELOG | `README.md:13` still says `"Flow 0.8.0 declares cktir>=3.8.0... The paired test plan tracks remaining test failures on v2"` and `README.md:106` still calls `api-v2-regression-plan.md` `"proposed"`, despite `v0.8.1` (`#32`, `#33`) closing all v2 test migrations (`68 passed, 0 skipped`); repository lacks `CHANGELOG.md`. | `README.md` synced to `v0.8.2` (accurate API v1/v2 status, clean `pip install "cktir[schematic]"` / `pip install cktir-flow` guidance); `CHANGELOG.md` added covering `v0.5.0 -> v0.8.2`; guarded by `tests/test_packaging_hygiene.py`. |
| **G3** | Release workflow lacks wheel smoke check & repo lacks topics | `.github/workflows/publish.yml:build` runs `python -m build` and `twine check dist/*` but does not test installing the built wheel in a clean environment or verifying entry points prior to upload; GitHub repo has `0` topics. | Add isolated wheel install + 5-entry-point smoke check before `pypi-publish` in `.github/workflows/publish.yml`, and configure GitHub topics on release. |

## 2. Execution Matrix (Dependencies, Risk & Budget)

| PR | Version | Fixes | Depends On | Parallelizable With | Runtime LOC | Test/CI LOC | Risk | CI Impact |
|---|---|---|---|---|---:|---:|---|---|
| **F1** | `v0.8.2` prep | G2 | None | Host `cktir` P1, P2 | `0` | `+45` | Low | `< 2s` (unit test) |
| **F2** | `v0.8.2` | G1, G3 | F1, Host `cktir` P3 (`cktir==4.3.2` on PyPI) | — | `0` | `+35` | Low | Release workflow only (`~45s`) |

## 3. Sequenced PR Specifications

### F1 (`v0.8.2` prep): Sync README, Add `CHANGELOG.md` & Packaging Hygiene Test
- **Fixes Gap:** `G2`
- **Target Files:**
  - `README.md`
  - `CHANGELOG.md`
  - `tests/test_packaging_hygiene.py`
- **Concrete Implementation Steps:**
  1. Update `README.md:13` to state that `cktir-flow>=0.8.1` supports both `cktir` API v1 (`3.8.x`) and API v2 (`4.x`) with paired CI verification, removing the stale `"tracks remaining test failures on v2"` sentence.
  2. Update `README.md:106` to mark `docs/api-v2-regression-plan.md` as completed (`v0.8.1`).
  3. Add `CHANGELOG.md` summarizing `v0.5.0`, `v0.7.0`, `v0.8.0` (self-contained renderer & `<= 600` LOC guardrail), `v0.8.1` (API v2 test migration & paired host CI), and `v0.8.2`.
  4. Add `tests/test_packaging_hygiene.py` asserting:
     - `cktir_flow.__version__` matches `pyproject.toml` `project.version`.
     - All relative `.md` links in `README.md` resolve to existing files.
     - `README.md` does not contain stale `"remaining test failures on v2"` text.
- **Non-Goals & Compatibility Guardrails:**
  - `0` changes to `src/cktir_flow/` (`8,365` LOC and `<= 600` LOC per-file ceiling unchanged).
  - Preserve all 5 entry points (`flow`, `flow-rnl`, `flow-canvas`, `sa`, `milp`), `cktir>=3.8.0` floor, and AST import boundary.
- **Risk & Mitigation:**
  - **Risk:** Breaking `test_packaging_hygiene.py` when tests run from an installed wheel outside the repo checkout (as in `ci.yml` pinned wheel jobs).
  - **Mitigation:** Skip repo-root `README.md` / `pyproject.toml` file assertions gracefully only when running from `site-packages` without a sibling `pyproject.toml`, while always asserting `cktir_flow.__version__` matches `importlib.metadata.version("cktir-flow")`.
- **Verification Commands & Definition of Done:**
  ```bash
  ruff check src tests
  CKTIR_BENCHMARKS_DIR=../cktir/benchmarks pytest -q -rs tests/test_packaging_hygiene.py
  CKTIR_BENCHMARKS_DIR=../cktir/benchmarks pytest -q -rs
  ```
  - `>= 70` passed, `0` failed, `0` skipped in source checkout; `0` failures in installed wheel CI jobs.

### F2 (`v0.8.2` release): Harden `publish.yml`, Publish `cktir-flow==0.8.2` & Verify End-to-End PyPI Install
- **Fixes Gaps:** `G1`, `G3`
- **Target Files:**
  - `.github/workflows/publish.yml`
  - `pyproject.toml` (`version = "0.8.2"`)
  - `src/cktir_flow/__init__.py` (`__version__ = "0.8.2"`, `0` net LOC delta)
  - `CHANGELOG.md` (`[0.8.2]` release date)
- **Workflow & Release Contract:**
  - In `.github/workflows/publish.yml`, add a `smoke-test-wheel` step inside `build` (or dependent job before `pypi-publish`) that installs the built `dist/*.whl` in a fresh venv (pulling `cktir` from PyPI once `cktir==4.3.2` is live), runs `pip check`, and verifies all 5 entry points (`flow`, `flow-rnl`, `flow-canvas`, `sa`, `milp`) and `cktir info | grep -q flow`.
  - Tag `v0.8.2` and publish GitHub Release `v0.8.2` (triggering Trusted Publishing to PyPI).
  - Set GitHub topics: `["eda", "cktir", "analog-ic", "schematic", "milp", "routing", "placement", "svg"]`.
- **Non-Goals & Compatibility Guardrails:**
  - Do NOT alter solver algorithms, scoring weights, or `highspy`/`scipy`/`numpy` version floors.
  - Never commit PyPI tokens or GitHub PATs to git history or workflow files.
- **Risk & Mitigation:**
  - **Risk:** `publish.yml` smoke test fails if triggered before `cktir==4.3.2` propagates on PyPI CDN.
  - **Mitigation:** Execute F2 release strictly after verifying `https://pypi.org/pypi/cktir/json` serves `4.3.2`.
- **Verification Commands & Definition of Done:**
  ```bash
  ruff check src tests
  python -m build && twine check dist/*
  # Post-publish clean-venv verification from PyPI only:
  python -m venv /tmp/flow_pypi_smoke && /tmp/flow_pypi_smoke/bin/pip install "cktir[schematic]==4.3.2"
  /tmp/flow_pypi_smoke/bin/python -c 'import cktir, cktir_flow; assert cktir.__version__ == "4.3.2" and cktir_flow.__version__ == "0.8.2"'
  /tmp/flow_pypi_smoke/bin/cktir info
  ```
  - `https://pypi.org/pypi/cktir-flow/json` returns `HTTP 200` with `info.version == "0.8.2"`.
  - Clean-venv `pip install cktir-flow` and `pip install "cktir[schematic]"` both succeed from PyPI with `0` errors.

## 4. Quantitative Acceptance Dashboard

| Metric / Gate | Current Baseline (`main@38f13e3`) | Target After Plan (`v0.8.2`) |
|---|---|---|
| `src/cktir_flow/` non-blank/comment LOC | `8,365` (max `585 / 600`) | `8,365` (`+0` runtime LOC) |
| `pytest` passing (paired with `cktir@main`) | `68 passed, 0 skipped` | `>= 70 passed, 0 skipped` |
| PyPI `cktir-flow` version | `0.5.0` (3 minor releases stale) | `0.8.2` |
| Clean-venv `pip install "cktir[schematic]"` | Fails (`cktir` 404, `flow` 0.5.0) | Passes end-to-end from PyPI |
| GitHub tags / topics | `v0.5.0` / `0` topics | `v0.8.2` Release + `8` topics |

## 5. Roadmap Handoff & LOC Budget Check

- **Downstream Unblock:** Restores single-command installation for both `cktir` and `cktir-flow`, establishing a clean release cadence ahead of Phase 2 (`cktir` CLI/core slimming) and Phase 3 (standalone SPICE-to-SVG / static HTML viewer CLI for `cktir-flow`).
- **LOC Budget:** Projected `src/cktir_flow/` LOC remains **`8,365 + 0 = 8,365`**, with max module size unchanged at `585 <= 600`.
