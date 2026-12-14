# API v2 test migration and paired host CI (proposed v0.8.1)

**Objective** — Run the same Flow quality checks with both supported host APIs. Catch a host change that breaks the plugin's own tests even when the host's smaller plugin job passes.

**Measured baseline** — [Flow 0.8.0 at 8b69637](https://github.com/why250/cktir-flow/tree/8b69637ab99610194577dfe6e65426bc79c4c4c0), 43 Python files in `src/cktir_flow`, 8,365 nonblank, non-comment lines, largest module 585 lines. Python 3.12 source-pair runs used the host revisions below. No production changes were made for these measurements.

| Host checkout | API | Flow test result |
|---|---:|---|
| [3.8.1 at 2b83151](https://github.com/why250/cktir/tree/2b83151bcc71feec9999a1ffd90fd26a81ce4410) | 1 | 68 passed |
| [4.1.0 at baf0c41](https://github.com/why250/cktir/tree/baf0c41b1d46405c7f9c4927d84d5a5acd272483) | 2 | Collection stops in `test_solvers.py`. Continuing after collection errors yields 63 passed, 3 failed, 1 collection error. |

The [last green Flow Python 3.12 job](https://github.com/why250/cktir-flow/actions/runs/49098116066/job/151029724107) installed CktIR 3.8.1. The [CktIR plugin job](https://github.com/why250/cktir/actions/runs/49193527836/job/151334044757) exercises host tests. With host 4.1.0 and Flow, the rendered suite still passes 37/37. The strict 11-instance SAR12 top has zero opens, shorts or floating ports and 53 stubs.

**Related work** — [Renderer migration D1–D4](v0.8-self-contained-renderer-plan.md) · [SAR12 routing](sar12-routing-and-compatibility-plan.md) · [Geometry bridge](analog-canvas-bridge-plan.md) · [Host standard](https://github.com/why250/cktir/blob/baf0c41b1d46405c7f9c4927d84d5a5acd272483/docs/improvement-plan-template.md) · [Earlier roadmap](https://github.com/why250/cktir/blob/baf0c41b1d46405c7f9c4927d84d5a5acd272483/docs/roadmap-v2.4-v3.0.md) · [API v2 handoff](https://github.com/why250/cktir/blob/baf0c41b1d46405c7f9c4927d84d5a5acd272483/docs/v4-schematic-handoff-and-core-slimming-plan.md). The companion host plan `docs/pex-serdes-verification-plan.md` covers PEX binding, SerDes and how skipped checks are reported.

## 1. Code-audited gaps

| ID | Code evidence | Target |
|---|---|---|
| G1 | `tests/test_solvers.py:test_sa_and_milp_solvers_place_all_devices` imports `build_box_ir` from `cktir.motifs` at collection time. `test_q4_zero_private_host_imports_and_placement_solver_entry_points` imports `discover_placement_solvers` and requires API 1. `tests/test_layer_d_scoring.py:test_all_eight_defect_dimensions_respond_monotonically_to_planted_defects` still imports `cktir.symbols.SymbolRender`. | Load Flow geometry locally and exercise real solver registrations with either host. |
| G2 | `tests/test_benchmarks_23.py:test_all_23_benchmarks_pass_hard_gates_and_outperform_builtin` calls the removed builtin compiler and collects unused comparison scores. `test_q1_common_audit_surfaces_builtin_clipping` depends on that renderer producing a defect. | Keep absolute Flow quality checks. Use controlled defects for the audit negative control. |
| G3 | `.github/workflows/ci.yml:test` and `wheel-install-check` both check out a moving host with no revision matrix. `tests/test_plugin_contract.py:test_ast_import_boundary_against_cktir_api_v2` scans production imports. The offending imports in G1 are in tests. | Run pinned v1 and v2 jobs plus a latest-main integration check. Detect retired test imports at collection time. |

### Reproduce without changing either package

Use sibling checkouts, a clean virtual environment per host revision and the Flow root as the working directory. The last command is a diagnostic for the baseline only. Ordinary CI must fail on collection errors.

```bash
python -m pip install -e ../cktir -e ".[dev]"
export CKTIR_BENCHMARKS_DIR="$(cd ../cktir/benchmarks && pwd)"
python -c 'import cktir, cktir_flow; from cktir.schematic.api import API_VERSION; print(cktir.__version__, cktir_flow.__version__, API_VERSION)'
ruff check src tests
python -m pytest -q --continue-on-collection-errors -ra --tb=short
```

The following probe exercises all 23 original pages on v2 without requesting a second renderer. Local output was `23 86.5 94.36 92.88` (count, minimum, analog mean, overall mean).

```bash
python - <<'PY'
from pathlib import Path
from statistics import mean
from cktir import load_design
from cktir.schematic import compile_schematic
from cktir_flow.layer_d import audit_page

root = Path("../cktir/benchmarks")
pages = [p for group in ("analog_ip", "sar_adc") for p in sorted((root / group).glob("*.ckt.json"))]
assert len(pages) == 23
scores = []
for p in pages:
    design = load_design(p)
    assert design.ok
    page = compile_schematic(design.root, compiler="flow", solver="flow")
    assert page.metrics.hard_gates_passed and not any(audit_page(page, design.root).values()), p
    scores.append(page.metrics.layout_score)
print(len(scores), min(scores), round(mean(scores[:12]), 2), round(mean(scores), 2))
PY
```

## 2. Execution matrix

| PR | Target | Gaps | Depends on | Parallel work | Runtime LOC | Test / CI LOC | Risk | CI estimate |
|---|---|---|---|---|---:|---:|---|---|
| T1 | 0.8.1 | G1, G2 | — | Host E1–E4 | 0 | +55 | Medium | ≤5 s incremental |
| T2 | 0.8.1 | G3 | T1 | Prepare fixtures alongside T1 | 0 | +85 | Medium | Two parallel compatibility jobs, ≤5 min each |

## 3. Sequenced PR specifications

Keep coordinate-free v0.1/v0.2 inputs, API v1/v2 runtime compatibility, the five entry points, deterministic rendering and the clean-room boundary. Both PRs retain the 37 rendered cases, the strict SAR12 top and 23-page RNL and Canvas checks. No production algorithm, dependency floor or scoring weight changes. Use the fixture environment above. The proposed timeout is five minutes per test job after setup.

### T1 · Migrate test imports and replace the builtin comparison

- **Contract (G1, G2)** — Import `build_box_ir` from `cktir_flow.layer_a.boxes` and `SymbolRender` from `cktir_flow.layer_a.primitives`. Keep `detect_motifs` in the host. In `tests/test_solvers.py` use `importlib.metadata.entry_points(group="cktir.placement_solvers")`, filter to the installed Flow distribution, require exactly one `sa` and one `milp` and compare their loaded classes with `SimulatedAnnealingPlacementSolver` and `HighsMilpPlacementSolver`. Preserve independent placement assertions on all four ladder devices.
- **Steps** — Assert `API_VERSION in (1, 2)` with the exact expected value additionally checked by T2. Retain host dispatch through `compile_schematic(module, compiler="flow", solver="flow")`. In `tests/test_benchmarks_23.py` remove the unused builtin score collection. Replace the builtin clipping test with a clean Flow page and a copy with one known path endpoint outside its viewBox. Use `dataclasses.replace` so the reference stays unchanged. Assert zero then positive `audit_page(...)["outside_points"]` and preserve VDD-crossing detection with a separate planted fault.
- **Limits and risk** — Removing the reference renderer can hide a lost assertion. Keep the clip control, eight defect dimensions, private-import checks, DC instance isolation and deterministic renders. Do not skip a case based on host version, reinstate retired host APIs or require accidental defects in a second compiler.
- **Done** — Each supported pair collects and passes at least the original 68 tests, with zero skips, failures and collection errors. All 23 pages pass seven shared checks. Retain the existing score floors (85 per page, 94 analog mean, 92.5 overall), zero analog stubs, the CDAC and logic aspect limits and the SAR top stub limit. Review any drop below the measured minimum of 86.5.

```bash
ruff check src tests
python -m pytest -q -rs tests/test_solvers.py tests/test_layer_d_scoring.py tests/test_benchmarks_23.py
python -m pytest -q -rs
cktir bench --suite all --compiler flow --benchmarks-root "$CKTIR_BENCHMARKS_DIR"
python ../cktir/benchmarks/external_pdk/audit_sar12_top.py --compiler flow --strict --out "$(mktemp -d)"
```

### T2 · Test both API generations and refresh the moving pair

- **Contract (G3)** — Extend `.github/workflows/ci.yml` with matrix fields `host_ref`, `expected_api` and `install_mode`. Pin the declared minimum [3.8.0 at d5a817b](https://github.com/why250/cktir/tree/d5a817bd3e90d8f793872375a9d34e2d09b18fda) and [4.1.0 at baf0c41](https://github.com/why250/cktir/tree/baf0c41b1d46405c7f9c4927d84d5a5acd272483) as wheel pairs on Python 3.12. Keep a separate host-main source pair on Python 3.11–3.13. Record both resolved SHAs, interpreter, package versions and actual API in every job.
- **Steps** — Test the pins on pushes and PRs. Add scheduled and manual triggers for current host main so host-only changes become visible. Resolve the host commit once per run. Build both wheels per pair and install in a fresh environment. Outside both checkouts unset `PYTHONPATH`, assert imports come from site-packages and run `pip check`. Point `CKTIR_BENCHMARKS_DIR` to the matching host fixtures. Run the full plugin suite, explicit bridge tests, 37 rendered tasks and strict top audit. Require the requested compiler and check missing fixtures before pytest.
- **Limits and risk** — A green historical pair cannot substitute for a failed current pair. Keep each result separately visible and preserve the unsupported-host negative installation test. Never use `--continue-on-collection-errors`, `continue-on-error` or `--skip-render` to qualify a pair. Distinguish a fetch failure from an assertion failure. No credentials or write access are needed.
- **Done** — Two pinned wheel pairs and three main-source pairs pass. Each reports the expected API and all five registrations. The two host bridges must execute with zero skips. Test a missing fixture directory and an intentionally mismatched API expectation. Both must fail before reporting success. Run the block below for each installed wheel pair with the Flow and host checkouts side by side, setting `EXPECTED_API` to 1 or 2.

```bash
set -e
ruff check src tests
flow_root=$PWD
host_root=$(cd ../cktir && pwd)
export CKTIR_BENCHMARKS_DIR="$host_root/benchmarks"
test -d "$CKTIR_BENCHMARKS_DIR/analog_ip"
test -d "$CKTIR_BENCHMARKS_DIR/sar_adc"
(
  set -e
  cd "$(mktemp -d)"
  unset PYTHONPATH
  python -m pip check
  python -c 'import os, cktir, cktir_flow; from cktir.schematic.api import API_VERSION; assert API_VERSION == int(os.environ["EXPECTED_API"]); assert all("site-packages" in m.__file__ for m in (cktir, cktir_flow))'
  python -m pytest -q -rs "$flow_root/tests"
  CKTIR_REQUIRE_FLOW_BRIDGES=1 python -m pytest -q -rs "$host_root/tests/test_flow_bridge_integration.py"
  cktir bench --suite all --compiler flow --benchmarks-root "$CKTIR_BENCHMARKS_DIR"
  python "$host_root/benchmarks/external_pdk/audit_sar12_top.py" --compiler flow --strict --out "$PWD/top"
)
```

## 4. Quantitative acceptance dashboard

| Measurement | Baseline | Required |
|---|---|---|
| Flow 0.8.0 with host 3.8.1 | 68 passes | Retain coverage and test the actual 3.8.0 floor |
| Same plugin with 4.1.0 | 63 passes, 3 failures, 1 collection error | ≥68 passes, no skips or errors |
| Independent Flow-only audit | 23/23 | Preserve 23/23 in the full suite |
| Rendered host tasks / SAR12 connectivity | 37/37 and 0 opens, shorts or floating ports | Preserve both on each pair |
| Fixed API generations tested in CI | 0 pinned pairs | 2 pinned pairs plus host main |

## 5. Roadmap handoff and LOC budget

Land T1 before enabling the T2 matrix. Keep the host free to evolve behind its public contract. Runtime impact is **8,365 + 0 = 8,365 Flow LOC** and **0 added host lines**. Preserve the 600-line Flow module cap and the existing AST boundary. Revisit compatibility before adding another API generation.
