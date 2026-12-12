# CktIR-Flow schematic quality and compatibility plan (v0.6)

**Status** — Proposed. This document defines follow-up PRs and their acceptance tests. No compiler behavior or published scores change here.

**Objective** — Preserve the gains on the internal SAR bus, improve a larger external SAR and make drawing defects visible to the host. The host owns electrical meaning and import fidelity. Flow owns placement, routing and editable geometry.

**Baseline** — [Flow main at d2f939d](https://github.com/why250/cktir-flow/tree/d2f939da2f2e1dd272fc951c2cfaa534a131b7b8) with [CktIR main at e914fce](https://github.com/why250/cktir/tree/e914fce905760ae3c6a131b520d48e1b185b09b1). Flow 0.5.1 contains 29 Python files in `src/cktir_flow`, 5,031 nonblank, non-comment LOC, and 42 passing tests with the host benchmarks available. Both compilers passed all 23 internal host gates. Python 3.12, NumPy 2.3.5, SciPy 1.17.0 and highspy 1.16.1 were used for the local measurements.

**Related work** — [Geometry bridge](analog-canvas-bridge-plan.md) · [Host planning standard](https://github.com/why250/cktir/blob/e914fce905760ae3c6a131b520d48e1b185b09b1/docs/improvement-plan-template.md) · [Host roadmap through v3.3](https://github.com/why250/cktir/blob/e914fce905760ae3c6a131b520d48e1b185b09b1/docs/roadmap-v3.1-v3.3.md) · [Earlier roadmap](https://github.com/why250/cktir/blob/e914fce905760ae3c6a131b520d48e1b185b09b1/docs/roadmap-v2.4-v3.0.md). H1–H4 below refer to the companion `why250/cktir` proposal `docs/roadmap-v3.4-v3.6.md`.

## 1. Code-audited gaps

| ID | Evidence at the pinned revisions | Target |
|---|---|---|
| F1 | `src/cktir_flow/layer_d/scorer.py:apply_score_to_metrics` drops `viewbox_clipping` and `inverted_above_vdd`. `src/cktir_flow/layer_b/p7_annotate.py:run_p7_annotate` projects the score and discards the detailed report. The host `src/cktir/schematic/_compiler.py:compile_schematic` scores bends per routed edge and exempts some numbered stubs. Flow scores per net. | Propagate hard failures independently of the aesthetic score. Compare compilers using common measurements. |
| F2 | `src/cktir_flow/layer_b/p4_placement.py:run_p4_placement` limits the small hierarchical placement to 2–12 instances. The external `SUNSAR_SAR9B_CV` has 14 and no local devices. `src/cktir_flow/layer_c/bus_corridor.py:route_multi_instance_bus_corridors` excludes ports. All nine `D_0` through `D_8` appear in the 34 stubbed nets. | Route more port bundles and reduce external SAR stubs to ≤22 with full pin coverage. |
| F3 | `src/cktir_flow/layer_b/p6_closure.py:run_p6_closure` routes before P7 creates header text. In `run_p7_annotate` the overlap count uses routing labels and DC boxes. On `sar_adc_top` a wire crosses the subtitle area and another runs through the XCDAC name. | Detect header and instance-name interference on emitted SVG. Preserve the actual electrical wire paths. |
| F4 | Five source files use eight direct imports from private `cktir.schematic.*` modules. Examples include `src/cktir_flow/solvers.py:SimulatedAnnealingPlacementSolver`, `src/cktir_flow/layer_c/router.py:_segment_is_clear` and the P4/P6/P7 functions above. `tests/test_export_rnl.py:test_flow_rnl_export_non_overlapping_places_and_svs_roundtrip` covers six selected cases. | Consume a public host API, keep older installations explicit and cover the testbench in the integration matrix. |

### Reproduce the baseline

Use sibling checkouts and an isolated Python environment. From the Flow root run the following commands. The local probe includes the SAR testbench. Host `bench --suite all` excludes that file and adds nine external cases, so the two totals differ.

```bash
python -m pip install -e ../cktir -e ".[dev]"
export CKTIR_BENCHMARKS_DIR="$(cd ../cktir/benchmarks && pwd)"
ruff check src tests
python -m pytest -q -rs
cktir info
cktir bench --suite external_pdk --compiler builtin --format json
cktir bench --suite external_pdk --compiler flow --format json
```

```bash
python - <<'PY'
import os
from pathlib import Path
from cktir import compile_schematic, load_design
from cktir_flow.layer_d import audit_svg_viewbox_clipping

root = Path(os.environ["CKTIR_BENCHMARKS_DIR"])
paths = sorted(p for s in ("analog_ip", "sar_adc") for p in (root / s).glob("*.ckt.json"))
assert len(paths) == 23
for compiler in ("builtin", "flow"):
    pages = [compile_schematic(load_design(p).root, compiler=compiler) for p in paths]
    print(compiler, "host gates", sum(s.metrics.hard_gates_passed for s in pages),
          "stubs", sum(s.metrics.distant_net_stubs for s in pages),
          "bends", sum(s.metrics.wire_bends for s in pages),
          "outside points", sum(audit_svg_viewbox_clipping(s.svg) for s in pages))
PY
```

## 2. Execution matrix

Net LOC estimates apply to `src/cktir_flow`. Timing estimates are incremental per CI job after setup. F1–F4 are gap IDs and Q1–Q4 are future implementation PRs.

| PR | Version | Fixes | Depends on | Can overlap | LOC | Risk | CI |
|---|---|---|---|---|---:|---|---|
| Q1 | 0.6.0 | F1 | H4 for host projection | Q4 | +110 | Medium | +4 s |
| Q2 | 0.6.0 | F2 | Q1 | Q3 | +180 | High | +8 s |
| Q3 | 0.6.0 | F3 | Q1 | Q2 | +130 | Medium | +4 s |
| Q4 | 0.6.0 | F4 | H4 for SDK, H1/H2 for full bridge | Q1–Q3 | +45 | Medium | +8 s |

## 3. Sequenced PR specifications

Each PR preserves coordinate-free v0.1/v0.2 input, deterministic output for fixed inputs, all 23 internal host gates, zero Flow clipping and VDD-label crossings, and the existing scoring thresholds. Keep the core dependency-free and Flow's current Python dependency set. Budget ≤120 s per regular test job after setup. Keep the existing clean-room file boundary. No editor code, model files or PDK libraries enter this repository.

Use the environment above. Commands referencing new tests are for the corresponding implementation PR.

### Q1 · Surface the full audit and compare both outputs

- **Scope and contract (F1)** — Add `audit_page(compiled: CompiledSchematic, module: Module) -> dict[str, int]` in `src/cktir_flow/layer_d/scorer.py`. Use one SVG reader on both outputs and return `opens`, `shorts`, `floating_ports`, `outside_points`, `vdd_label_crossings`, `inverted_above_vdd` and `missing_visible_pins`. Preserve `compile_with_snapshot` and its two-value return. Add `score_report: TieredScoreReport | None = None` to `layer_b/snapshot.py:PassSnapshot`, using a type-only import.
- **Steps** — Define expected visible terminals from the symbol contract, with explicit exclusions for implicit bulk pins. Count missing expected coordinates before connectivity reconstruction. In P7 retain the final report. Project both missing hard-gate counters through host H4 and identify the checks performed in `audited_metrics`. Report measured stubs and bends alongside the common audit, keeping native scores labeled by compiler and version.
- **Limits and risk** — Leave scoring weights unchanged. A soft penalty may reach zero with valid connectivity. Avoid counting a missing drawing as a clean page by testing a stripped pin, a clipped wire and a device above the supply rail separately.
- **Done** — Three mutations detected, both new host counters independently fail their gates, and all 23 Flow drawings pass the common audit. Keep baseline failures on builtin visible to the host.

```bash
ruff check src tests
python -m pytest -q tests/test_layer_d_scoring.py tests/test_plugin_contract.py tests/test_benchmarks_23.py
cktir bench --suite all --compiler flow
```

### Q2 · Route external hierarchical buses

- **Scope and contract (F2)** — In `src/cktir_flow/layer_c/bus_corridor.py` add `route_port_bundles(module: Module, placed_insts: dict[str, SymbolRender], port_anchors: dict[str, tuple[float, float]], *, min_bus_width: int = 4) -> BusCorridorResult`. Use existing routed-net IDs, segments, paths, length and bend fields.
- **Steps** — In P4 try a connectivity-based column assignment for the 14-instance case. In P6 classify indexed port nets after the final port positions are known. Reserve tracks in bit order, validate obstacles and all pin endpoints, then mark only completely connected nets as routed. Compare the current route with a bounded candidate, first rejecting hard failures and then minimizing stubs and length. Record the chosen strategy and unresolved nets.
- **Limits and risk** — Distinguish two-terminal bundles from multi-drop control and reference nets. Fall back to the existing router on blocked lanes. Never key on circuit names, hide stubs, relax gates or change the host decomposition threshold. Use fixed search limits.
- **Done** — External SAR ≤22 stubs, external cascode ≤1 across its decomposed pages, internal SAR logic 0 and SAR top ≤1. Test renamed buses, shuffled input order and two unseen fixtures under `tests/fixtures`. Require zero opens or shorts and byte-identical repeat renders on all four variations.

```bash
ruff check src tests
python -m pytest -q tests/test_layer_c_solvers.py tests/test_benchmarks_23.py tests/test_external_routing.py
cktir bench --suite external_pdk --compiler flow --format json
```

### Q3 · Protect the drawing header and symbol names

- **Scope and contract (F3)** — Add `audit_text_crossings(svg: str) -> dict[str, int]` in `src/cktir_flow/layer_d/defects.py` with `header`, `instance_name`, `device_value` and `dc_op` counts. Use stable SVG classes on P7 header text. Compute conservative text extents from font size and anchor.
- **Steps** — Reserve the header outside P6's routed extents. Pass instance-name and parameter bounds as obstacles before routing. Recheck the final SVG after DC annotations. Keep the current callout option for crowded nodes. Save before/after SVGs for human inspection of `sar_adc_top`, `04_folded_cascode_ota` and `05_rrio_opamp`.
- **Limits and risk** — Font estimates can overstate collisions. Separate badge leads from signal wires and retain all labels. Avoid shrinking text or hiding wires. Keep parameter proximity diagnostic until reviewed.
- **Done** — Zero header and instance-name wire intersections on the three fixtures, with and without DC overlays. A synthetic wire through each text class must be detected. Preserve all existing geometric gates.

```bash
ruff check src tests
python -m pytest -q tests/test_layer_b_pipeline.py tests/test_layer_d_scoring.py tests/test_benchmarks_23.py
cktir render "$CKTIR_BENCHMARKS_DIR/sar_adc/sar_adc_top.ckt.json" --compiler flow -o "$(mktemp -d)/top.svg"
```

### Q4 · Adopt the host SDK and test real interchange

- **Scope and contract (F4)** — Import the H4 `cktir.schematic.api` v1 surface. Register `sa = "cktir_flow.solvers:SimulatedAnnealingPlacementSolver"` and `milp = "cktir_flow.solvers:HighsMilpPlacementSolver"` under `[project.entry-points."cktir.placement_solvers"]` in `pyproject.toml`. Keep the `flow`, `flow-rnl` and `flow-canvas` registrations and public compiler signatures.
- **Steps** — Migrate P4, P6, P7, router and solver imports together. Report structured paths separately from actual optimizer execution via `CompiledSchematic.solver_used` and `fallback_reason`. Exercise `tests/test_export_rnl.py` and `tests/test_export_canvas_json.py` across all 23 files. Use the emitted deck stem for top-level TB imports, the declared module for subcircuits and full Design objects for SVS. Compare each cell's `components[].pins` with device and instance bindings.
- **Limits and risk** — Release H4 before requiring its version in Flow. Test the minimum SDK host, current release pair and both main branches in `.github/workflows/ci.yml`. Keep the previous Flow release available for older hosts. Never silently bind a different plugin or treat a missing fixture directory as success in CI. Electrical SVS does not verify editor geometry.
- **Done** — Zero private host imports on the new path, two solver entry points and 23/23 electrical and Canvas binding checks on supported hosts. Preserve deterministic byte output. Both host bridge tests must execute in the paired development job.

```bash
ruff check src tests
python -m pytest -q -rs tests/test_solvers.py tests/test_export_rnl.py tests/test_export_canvas_json.py
python -m pytest -q -rs ../cktir/tests/test_flow_bridge_integration.py
cktir info
```

## 4. Quantitative acceptance dashboard

| Measure | Builtin at e914fce | Flow at d2f939d | Flow target |
|---|---:|---:|---:|
| Existing 31 host tasks passing | 31 | 31 | 31 |
| Internal pages passing host gates, including TB | 23 | 23 | 23 |
| Internal stubs / bends, summed | 77 / 798 | 1 / 556 | ≤1 stub, review bend changes per page |
| Out-of-viewBox point observations on 23 pages | 113 | 0 | 0 |
| SAR top stubs / bends | 7 / 148 | 1 / 48 | ≤1 stub |
| External SKY130 9-bit SAR stubs | 22 | 34 | ≤22 |
| External SKY130 cascode stubs | 21 | 1 | ≤1 |
| Private host import statements in Flow | — | 8 in 5 files | 0 |

The 9-bit SAR has a Tier 2 wire penalty of 105.737 and zero hard violations. The 34 stubs alone cost 102 points. Investigate routing first. The adapter's 0.0 score cannot diagnose an open circuit. The cascode uses host decomposition at 40 devices, so compare totals with the same partition. Outside points may include repeated endpoints.

## 5. Roadmap handoff and LOC budget

Q1 provides audit evidence for Q2 and Q3. Q4 completes the host migration. Keep Flow's current thresholds in `tests/test_benchmarks_23.py` (each ≥85, analog mean ≥94 and overall mean ≥92.5). The measured Flow means are 94.32 and 92.90. Store both revision hashes, environment and fixture identities with the next published comparison.

Estimated steady state is **5,031 + 465 = 5,496 Flow LOC**. These PRs add zero host lines. H4 is budgeted once in the host plan. Keep new placement strategies separate from the existing 902-line P4 module. Recheck scope and job duration before promoting a new case to a release gate.
