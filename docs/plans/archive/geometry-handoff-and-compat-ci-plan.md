# Geometry handoff completeness and version-compat CI (proposed v0.9.2/v0.10.0)

**Objective** — Make `compile_geometry` a complete, trustworthy handoff for EDA backends (devices **and** hierarchical instances, with routed wires), and make the version-compatibility CI prove what it claims, so a designer materializing a hierarchical top into xschem/KiCad/LTspice gets Flow placement instead of an empty plan.

**Measured baseline** — [Flow 0.9.1 at 27b21fe](https://github.com/why250/cktir-flow/tree/27b21fe0ed8db4d1891e35d1efe586f19a78ca90), 45 Python files in `src/cktir_flow`, 8,688 nonblank/non-comment lines, largest module `layer_c/grid_placer.py` at 585 lines. 2026-12-15 joint review (host `cktir@a52cf53`, since advanced to `6da88ba`/v5.2.0 with no geometry changes): Flow pytest **79 passed / 0 skipped**, ruff clean, host bench with `--compiler flow` **37/37** rendered hard gates, standalone CLI strict render of `SAR_ADC_8B_TOP` score 91.2 with hard gates passed. Flow CI on `main` is green — the gaps below are cases CI does not currently exercise, not regressions in what it covers.

**Related work** — Companion host plan: [`docs/ci-geometry-evidence-plan.md` in why250/cktir](https://github.com/why250/cktir/blob/docs/ci-geometry-evidence-plan/docs/ci-geometry-evidence-plan.md) (Draft PR linked from this PR; host R1 restores CI, R2 enforces the contract) · [API v2 regression plan](api-v2-regression-plan.md) · [Geometry bridge plan](analog-canvas-bridge-plan.md) · [Host plan standard](https://github.com/why250/cktir/blob/6da88ba98a6ead1570c675bdcc0ffdd9458aed29/docs/improvement-plan-template.md).

This is a plan-only PR. No runtime code changes; implementation PRs follow after approval.

## 1. Code-audited gaps

| ID | Code evidence | Target |
|---|---|---|
| **G1 (P0)** | `src/cktir_flow/compiler.py:FlowSchematicCompiler.compile_geometry` builds placements only from `snap.placed_devs` and returns `wires={}` with a hardcoded `grid_step=20.0` in an untyped `SimpleNamespace`. Reproduced: `SAR_ADC_8B_TOP` (0 devices, 7 instances) ⇒ `placements == {}` even though `snap.placed_insts` holds all 7 instances and the SVG audit passes; 5T OTA ⇒ 5 placements. The 0.9.1 changelog claims the handoff lets EDA backends "reuse deterministic Flow placement and routing" — for hierarchical tops it currently reuses neither. | Placements cover devices **and** instances; wires carry the routed orthogonal segments per net; return type is the documented contract (below); `grid_step` comes from compiler config, not a literal. |
| **G2 (P0)** | No Flow-side test calls `compile_geometry` on a hierarchical module. The only geometry-handoff tests live in the host repo and skip when `cktir_eda` is absent (host plan G3), so this producer path is ungated in both repos. | Flow CI gates `compile_geometry` directly: flat OTA, hierarchical SAR top, and a mixed device+instance module, with coverage and determinism assertions (0 skipped). |
| **G3 (P1)** | `.github/workflows/ci.yml` unsupported-host check installs `cktir-flow==0.8.1` from locally built wheels, but the package version is now 0.9.1 — the install fails because that version is not in `--find-links`, so the step passes without proving `cktir>=3.8.0` rejects `cktir==3.3.0`. The step name and success message also still say 0.8.1. | The negative check derives the current version from `pyproject.toml`, asserts the resolver error names the `cktir>=3.8.0` requirement, and fails if installation succeeds **or** fails for an unrelated reason. |
| **G4 (P1)** | Compatibility matrix pins old hosts (3.8.0/API v1, 4.1.0/API v2) plus moving host `main`, but never the current released pair as built wheels; `pyproject.toml` declares `cktir>=3.8.0` with no upper bound and no stated policy for a future API v3. (At review time PyPI served `cktir 5.0.0` / `cktir-flow 0.9.1` while host `main` was already 5.2.0, so "latest on PyPI" is not a stable pair definition.) | Add a current-pair wheel job built from pinned SHAs of both repos; state the compat policy in README + `pyproject.toml`: supported host range, what happens on `API_VERSION` bump, and when the floor moves. |

### Reproduce G1 without changing either package

Sibling checkouts, Flow root as working directory, both packages installed editable:

```bash
python - <<'PY'
from cktir import load_design
from cktir_flow import FlowSchematicCompiler

for path in ("../cktir/benchmarks/analog_ip/01_five_t_ota.ckt.json",
             "../cktir/benchmarks/sar_adc/sar_adc_top.ckt.json"):
    design = load_design(path)
    root = design.root
    plan = FlowSchematicCompiler().compile_geometry(root)
    print(root.name, "devices", len(root.devices), "instances", len(root.instances),
          "placements", len(plan.placements), "wires", len(plan.wires))
# FIVE_T_OTA devices 5 instances 0 placements 5 wires 0
# SAR_ADC_8B_TOP devices 0 instances 7 placements 0 wires 0
PY
```

## 2. Execution matrix

| PR | Target | Gaps | Depends on | Parallel work | Runtime LOC | Test / CI LOC | Risk | CI estimate |
|---|---|---|---|---|---:|---:|---|---|
| F1 | 0.9.2 | G1, G2 | — | Host R1 | +70 | +90 | Medium (contract shape) | ≤10 s incremental |
| F2 | 0.10.0 | G3, G4 | F1 (pair job exercises geometry) | Host R2 | 0–10 | +80 | Low | One extra wheel job ≤5 min |

F1 should land before/with host R2: R2 makes the host reject incomplete plans, which is only shippable once Flow produces complete ones.

## 3. Sequenced PR specifications

Keep API v1/v2 runtime compatibility, the five entry points, deterministic rendering, the AST import boundary (`tests/test_plugin_contract.py:test_ast_import_boundary_against_cktir_api_v2`), ≤600 LOC per module, and the 37-case hard-gate bench. No placement/routing algorithm or scoring changes — F1 exports geometry the pipeline already computes.

### F1 (`v0.9.2`): Complete the geometry handoff (instances + wires)

- **Fixes gaps:** G1, G2
- **Target files:** `src/cktir_flow/compiler.py`, new `tests/test_compile_geometry.py`, `CHANGELOG.md`
- **Interface contract** (mirrors host plan R2; structural/duck-typed on the host side):
  - `compile_geometry(module: Module, *, solver: str = "default") -> ModuleGeometryPlan`
  - `PlacedSymbolPlan(ref: str, x: float, y: float, orient: str = "R0")` — `ref` is the device ref or instance name, exactly as in the IR.
  - `ModuleGeometryPlan(module_name: str, grid_step: float, placements: dict[str, PlacedSymbolPlan], wires: dict[str, tuple[tuple[float, float, float, float], ...]], geometry_plan_version: int = 1)`
  - `wires` maps net name → orthogonal segments `(x1, y1, x2, y2)` in the same coordinate space as placements, sourced from `PassSnapshot.wire_segments`; label/stub nets are included with their stub segments, never silently dropped.
  - Orientation: keep the existing `R0`/`MY` derivation for devices; instances report `R0` unless pin geometry proves a mirror, and the rule is documented in the docstring.
  - Backward compatibility: attribute names `module_name`, `grid_step`, `placements`, `wires` are unchanged from the current `SimpleNamespace`, so existing consumers keep working; only coverage and typing change.
- **Implementation steps:**
  1. Iterate `snap.placed_devs` **and** `snap.placed_insts` when building placements (shared bbox-center computation).
  2. Serialize `snap.wire_segments` into the per-net `wires` mapping; take `grid_step` from `FlowConfig`.
  3. Return the contract dataclasses (defined in `compiler.py` or a small `geometry.py` if LOC requires); keep `SimpleNamespace`-style attribute access working via the dataclass fields.
  4. Tests: OTA (5/5 devices), SAR top (7/7 instances), one mixed module; wires non-empty and every segment axis-aligned; two runs byte-identical placement dicts; placements exactly equal `set(devices) | set(instances)`.
- **Non-goals:** No new solver modes, no coordinate-space change, no host-side validation (host R2), no EDA-specific pin re-anchoring (stays in `cktir-eda`).
- **Risk & mitigation:**
  - **Risk:** Instance bbox centers don't match the anchor convention EDA backends expect, shifting symbols vs. device placements.
  - **Mitigation:** Same center-of-bbox rule as devices, asserted in tests; host/eda re-anchoring already solves pin offsets per symbol. Document the convention in the contract docstring.
  - **Risk:** Wire segment volume bloats the plan for large tops.
  - **Mitigation:** Segments are plain float tuples; measure SAR top plan size in the PR and report it. If needed, add an opt-in `include_wires: bool = True` keyword later — not preemptively.
- **Verification & definition of done:**
  ```bash
  ruff check src tests
  python -m pytest -q -rs tests/test_compile_geometry.py tests/test_plugin_contract.py
  CKTIR_BENCHMARKS_DIR="$(cd ../cktir/benchmarks && pwd)" python -m pytest -q -rs
  ```
  - SAR top: `len(placements) == 7`, `len(wires) > 0`, all segments axis-aligned; OTA: `len(placements) == 5`.
  - Full Flow suite 0 failed / 0 skipped; 37-case bench hard gates unchanged (host-side check).

### F2 (`v0.10.0`): Make version-compat CI prove its claims

- **Fixes gaps:** G3, G4
- **Target files:** `.github/workflows/ci.yml`, `pyproject.toml`, `README.md`, `tests/test_packaging_hygiene.py` (or plugin-contract tests)
- **Interface/policy contract:**
  - Supported host range stated once, in `pyproject.toml` dependency spec and README, and asserted by a packaging test so the two cannot drift.
  - Policy text covers: current floor (`cktir>=3.8.0`, API v1+v2), upper-bound decision (explicit bound vs. deliberate none + `API_VERSION` runtime check), and the trigger for raising the floor.
  - Current-pair job: wheels built from pinned SHAs (host + Flow) recorded in the workflow, installed into a clean venv with `pip check`, entry-point assertions, `compile_geometry` hierarchical probe, and the bridge-relevant test subset.
- **Implementation steps:**
  1. Derive Flow version from `pyproject.toml` in the unsupported-host step; assert pip's error output contains the `cktir>=3.8.0` requirement; rename step/messages to be version-agnostic.
  2. Add the current-pair wheel job; update its pinned SHAs as part of each release checklist (documented in the workflow comment).
  3. Write the compat policy; add the drift-guard test.
- **Non-goals:** No dependency floor raise in this PR; no PyPI publishing changes; old-host pinned jobs stay.
- **Risk & mitigation:**
  - **Risk:** Pinned-SHA pair job goes stale and stops representing "current".
  - **Mitigation:** Release checklist comment + the job prints both SHAs/versions; staleness is visible in every CI log. Alternatively resolve host `main` SHA at runtime and record it — decide in implementation, but record whichever was tested.
- **Verification & definition of done:**
  ```bash
  ruff check src tests
  python -m pytest -q -rs tests/test_packaging_hygiene.py tests/test_plugin_contract.py
  ```
  - Negative check demonstrably fails for the dependency reason: temporarily pointing it at a satisfiable host makes the step fail (shown in PR description).
  - Current-pair job green with both SHAs printed; `pip check` clean; hierarchical `compile_geometry` probe returns 7/7 placements from installed wheels.

## 4. Quantitative acceptance dashboard

| Metric / circuit | Current baseline (`main@27b21fe`) | Target after plan |
|---|---|---|
| SAR_ADC_8B_TOP geometry placements | 0 / 7 instances | 7 / 7 |
| 5T OTA geometry placements | 5 / 5 devices | 5 / 5 (unchanged) |
| Geometry wires | `{}` always | per-net orthogonal segments, >0 nets on SAR top |
| `compile_geometry` test coverage in Flow CI | none | flat + hierarchical + mixed, 0 skipped |
| Unsupported-host CI check | passes vacuously (stale `==0.8.1`) | fails/succeeds for the stated dependency reason |
| Current released pair wheel verification | none | pinned-SHA pair job green |
| Flow suite / bench hard gates | 79 passed / 37 of 37 | no regression, 0 skipped |

## 5. Roadmap handoff and budget check

- F1 unblocks host R2 (strict host validation) and the `cktir-eda` materialize path for hierarchical designs. F2 makes future host API bumps a deliberate, tested event instead of a resolver surprise.
- Projected runtime growth +70 LOC ⇒ ≈8,758 total, largest module unchanged ≤600. On completion, fold the contract into README's plugin section and archive this plan alongside the other completed plans.
