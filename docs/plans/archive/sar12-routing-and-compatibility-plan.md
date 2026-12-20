# SAR12 routing and host compatibility (proposed v0.7 series)

**Objective** — Render the complete SKY130 SAR12 top with every terminal correctly connected. Make layout choices on the evidence of the final drawing. Keep names, electrical bindings and exported geometry intact.

**Measured baseline** — [Flow main at 8a29600](https://github.com/why250/cktir-flow/tree/8a296007d41c43840f89ff9daa22716e540c381b) with [host main at 9f98602](https://github.com/why250/cktir/tree/9f98602274cc82eca113ba4a1c364ea3af73a7d9). Python 3.12, 30 Python files, 5,877 nonblank, non-comment lines in `src/cktir_flow`. The largest module is P4 at 924 lines. All 54 Flow tests and both isolated host bridge tests passed. Both compilers passed all 37 host tasks with zero reported hard-gate failures. Flow passed the seven shared audit checks on all 23 internal pages, including the 8-bit testbench.

**Related work** — [Geometry bridge](analog-canvas-bridge-plan.md) · [Host planning standard](https://github.com/why250/cktir/blob/9f98602274cc82eca113ba4a1c364ea3af73a7d9/docs/improvement-plan-template.md) · [Earlier roadmap](https://github.com/why250/cktir/blob/9f98602274cc82eca113ba4a1c364ea3af73a7d9/docs/roadmap-v2.4-v3.0.md) · [Host SAR12 corpus](https://github.com/why250/cktir/blob/9f98602274cc82eca113ba4a1c364ea3af73a7d9/docs/sar-adc-12bit-benchmark-plan.md). V3–V5 refer to the companion proposal `why250/cktir/docs/sar12-verification-and-interface-plan.md`. All changes below are proposed.

## 1. Code-audited gaps

| ID | Code evidence | Target |
|---|---|---|
| G1 | `src/cktir_flow/layer_b/p4_hierarchical.py:_indexed_bus_nets` and `src/cktir_flow/layer_c/bus_corridor.py:route_port_bundles` use separate trailing-digit patterns. Neither recognizes `DATA[5]`. The current P4 detector finds zero of 83 bracket-indexed nets in eight families at the SAR12 root. | One parser for bit grouping with all original strings retained. |
| G2 | `src/cktir_flow/layer_b/p4_placement.py:run_p4_placement` sends 11 instances to `_place_hierarchical_top_chip`. Connectivity columns start at 13. `src/cktir_flow/layer_b/p6_closure.py:run_p6_closure` compares candidate crossings, stubs and length before the final SVG audit. | Reject unsafe candidates regardless of their stub count. |
| G3 | `src/cktir_flow/layer_d/defects.py:audit_text_crossings` flagged 27 device-value intersections across eight of 23 internal pages without DC overlays. `tests/test_layer_d_scoring.py:test_q3_three_key_fixtures_have_zero_header_and_instance_name_crossings` guards two text categories on three fixtures. | Review actual overlaps separately from conservative bounding-box hits and keep zero title/name crossings. |
| G4 | `pyproject.toml:project.dependencies` accepts `cktir>=3.0.0`. `src/cktir_flow/layer_b/p4_placement.py:GridSlotPlacementSolver` imports from `cktir.schematic.api`. Host e914fce raises `ModuleNotFoundError` with this Flow. Both it and 9f98602 report 3.3.0. `.github/workflows/ci.yml:test` checks out the host source tree. | A tested minimum wheel version and an explicit unsupported-pair failure. |

### Reproduce the top-level failure

Use sibling checkouts with the above revisions. From the Flow root in a disposable environment run the following. The 37-task suite includes six SAR12 components. The full top below is an independent check.

```bash
python -m pip install -e ../cktir -e ".[dev]"
export CKTIR_BENCHMARKS_DIR="$(cd ../cktir/benchmarks && pwd)"
ruff check src tests
python -m pytest -q -rs
python -m pytest -q -rs ../cktir/tests/test_flow_bridge_integration.py
cktir bench --suite all --compiler flow --benchmarks-root "$CKTIR_BENCHMARKS_DIR"
```

```bash
python - <<'PY'
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from cktir import import_spice_file, load_design
from cktir.schematic import audit_svg_connectivity
from cktir_flow import FlowSchematicCompiler
from cktir_flow.layer_b.p4_hierarchical import _indexed_bus_nets
from cktir_flow.layer_d import audit_page

src = Path(os.environ["CKTIR_BENCHMARKS_DIR"]) / "external_pdk/netlists/sky130_sar12_top_sch.spice"
with TemporaryDirectory() as tmp:
    import_spice_file(src, Path(tmp), pdk_profile="sky130")
    design = load_design(Path(tmp) / "sar_adc_12bit.ckt.json")
    m = design.root
    assert design.ok and len(m.instances) == 11
    snap, page = FlowSchematicCompiler().compile_with_snapshot(m, solver="grid")
    report = audit_svg_connectivity(page, m)
    print(len({n for x in m.instances.values() for n in x.pin_bindings.values()}))
    print(len(_indexed_bus_nets(m, set())), snap.placement_strategy, snap.routing_strategy)
    print(page.metrics.distant_net_stubs, audit_page(page, m))
    print(report.opens, report.shorts, report.floating_ports)
PY
```

Expected input SHA-256 is `49e6028805277e51dffdd118fcc8e280876f89012483367c0c9b20ea5e46a0bd`. The top has 138 distinct instance-bound nets. The drawing audit reports opens on `EN_REF_Z_P[9]`, `EN_VIN_BSTR_P`, `EN_VSS_N[9]` and `VDAC_N`. Inspect the following short pairs in the emitted geometry.

- `C2_N_btm` and `VDAC_N`
- `EN_REF_Z_P[9]` and `EN_VIN_BSTR_P`
- `EN_VIN_BSTR_P` and `VIN_P`
- `EN_VSS_N[10]` and `EN_VSS_N[9]`

### Controlled routing experiments

These are temporary Python substitutions on the pinned revisions. To reproduce the placement alternative, replace the small-top helper in `p4_placement` with a call to `place_connectivity_hierarchical(module, power_rails, ground_rails, cfg, _classify_instance_ports)`. For the naming alternative, make both `_BUS_NET_RE.match` calls try `re.fullmatch(r"([A-Za-z_]+?)\[(\d+)\]", name)` before the original expression. Leave all other choices unchanged. Count findings from `audit_page`, independently of any score.

| Placement | Bracket parsing | Stubs | Bends | Opens | Short pairs | VDD label crossings |
|---|---|---:|---:|---:|---:|---:|
| Current small top | Off | 105 | 105 | 4 | 4 | 0 |
| Connectivity columns | Off | 84 | 116 | 6 | 7 | 0 |
| Current small top | On | 55 | 57 | 0 | 43 | 2 |
| Connectivity columns | On | 46 | 54 | 0 | 11 | 0 |

All four candidates fail. A lower stub count alone would select an invalid drawing. These findings concern SVG connectivity. The source netlist still requires independent electrical tests.

## 2. Execution matrix

| PR | Milestone | Gaps | Depends on | Can overlap | Net Flow LOC | Risk | CI estimate |
|---|---|---|---|---|---:|---|---|
| F1 | 0.7.0 | G1 | Pinned input only | V3, F3 | +45 | Medium | +3 s |
| F2 | 0.7.0 | G2 | F1, V3 for shared CLI | V4, F3 | +175 | High | +15 s |
| F3 | 0.7.0 | G3 | — | F1, F2 | +70 | Medium | +6 s |
| F4 | 0.7.0 | G4 | V5 published host | F1–F3 development | +10 | Medium | separate wheel job +45 s |

## 3. Sequenced PR specifications

Keep v0.1/v0.2 input coordinate-free and deterministic. Every implementation PR must retain 54 existing tests, 23 clean internal drawings, both bridge tests and all 37 host tasks. Preserve `FlowSchematicCompiler.compile_with_snapshot` and the plugin entry points. Keep the clean-room boundary and current third-party dependency set. Target ≤120 s per ordinary test job after setup. Use the exported benchmark directory above. New tests and flags below belong to the indicated implementation PRs.

### F1 · Recognize indexed nets without changing connectivity

- **Contract (G1)** — Add `src/cktir_flow/layer_a/bus.py:split_bus_bit(name: str) -> tuple[str, int, str] | None`. Return stem, decimal index and one of `suffix`, `bracket` or `angle` for names such as `D_7`, `EN_VSS_N[9]` and `Q<2>`. Keep the input net string as the only electrical key.
- **Steps** — Use the helper in the P4 detector and both Layer C corridor functions. Group by stem and syntax. Require four distinct indices by default. Preserve sparse buses and sort indices numerically. Add a fixture loader to `tests/test_external_routing.py` using the pinned host input.
- **Limits and risk** — Never merge `D1`, `D[1]`, `D[01]` or `D<1>`. Ambiguous numeric duplicates, malformed brackets and rails stay on the ordinary path. Keep new routing candidates diagnostic until F2 can reject failures.
- **Done** — Detect all 83 bracket nets (seven groups of 11 and six DATA bits) and preserve 138 unique net identities. Test indices 9/10, sparse ordering, alias collisions and shuffled instance order. No extra stubs on the nine-bit SAR.

```bash
ruff check src tests
python -m pytest -q tests/test_external_routing.py tests/test_layer_c_solvers.py
cktir bench --suite external_pdk --compiler flow --benchmarks-root "$CKTIR_BENCHMARKS_DIR"
```

### F2 · Check the final geometry before selecting a route

- **Contract (G2)** — Add `src/cktir_flow/layer_b/candidates.py:choose_candidate(module: Module, pages: Sequence[tuple[PassSnapshot, CompiledSchematic]]) -> tuple[PassSnapshot, CompiledSchematic]`. In `layer_b/__init__.py:run_layer_b_pipeline` evaluate at most four deterministic P4–P7 candidates for dense hierarchical pages. Keep placement and routing strategy IDs in `PassSnapshot`.
- **Steps** — Retain the current placement. Also try connectivity columns based on bundle width and fanout. Separate two-terminal lanes, multi-drop references, port escapes and rails. Recheck all pin endpoints and reserve previous paths before committing a corridor. Validate the final SVG with `layer_d/scorer.py:audit_page` and `metrics.hard_gates_passed`. Rank clean candidates by stubs, bends and stable strategy ID.
- **Limits and risk** — Never select a failing candidate over a clean one. If all fail, return the most informative failed drawing with failure status intact and sorted unresolved nets. Keep the failed SVG and report. No name-specific layout rules, pin removal or relaxed tolerances. Confirm a suspected audit error with a minimal example and a true-short control in the host.
- **Done** — Require all seven audit counts to be zero, host gates true, repeated SVG bytes identical and all 11 instances present. Add renamed-bus and shuffled-order variants. After correctness, target fewer than 105 stubs. Preserve ≤7 on SAR9 and ≤1 on the internal SAR8 top. Use the V3 CLI in the paired job once available.

```bash
ruff check src tests
python -m pytest -q tests/test_external_routing.py tests/test_layer_b_pipeline.py tests/test_benchmarks_23.py
cktir bench --suite all --compiler flow --benchmarks-root "$CKTIR_BENCHMARKS_DIR"
python ../cktir/benchmarks/external_pdk/audit_sar12_top.py --compiler flow --strict --out "$(mktemp -d)"
```

### F3 · Review value labels at their actual wire intersections

- **Contract (G3)** — In `src/cktir_flow/layer_d/defects.py` add `text_crossing_details(svg: str) -> list[dict[str, object]]`. Each finding contains `category`, `text`, `bbox`, `wire_segment` and `element_index`. Derive the existing four `audit_text_crossings` counters from the same findings.
- **Steps** — Record the 23-page baseline and inspect the highest counts first. The SAR sequence stage, bit slice and testbench account for 9, 6 and 5 hits respectively. Try alternate text anchors or callouts in `layer_b/p7_annotate.py:run_p7_annotate`. Feed confirmed obstacles back to P6. Save before/after SVG fixtures with and without DC overlays.
- **Limits and risk** — A bounding-box edge contact can be a false positive. Review every residual finding. Do not shrink fonts, drop labels or change electrical paths merely to satisfy the counter. Preserve existing thresholds and both negative and near-miss controls for each text category.
- **Done** — No title or instance-name hits on the 23 unannotated pages. Set an initial target of ≤13 value candidates with zero confirmed overlaps and no unreviewed residuals. The three existing DC fixtures still pass. Keep this diagnostic separate from connectivity.

```bash
ruff check src tests
python -m pytest -q tests/test_layer_d_scoring.py tests/test_benchmarks_23.py
cktir render "$CKTIR_BENCHMARKS_DIR/sar_adc/sar_seq_stage.ckt.json" --compiler flow -o "$(mktemp -d)/seq.svg"
```

### F4 · Qualify installed packages and the editor bridges

- **Contract (G4)** — After V5 publishes the host, set `project.dependencies` in `pyproject.toml` to the first verified host release containing `cktir.schematic.api.API_VERSION == 1` (proposed `cktir>=3.7.0`). Keep `flow`, `flow-rnl`, `flow-canvas`, `sa` and `milp` entry points. State the same minimum in the README.
- **Steps** — In `.github/workflows/ci.yml` retain the two-main job and add isolated wheel tests with the minimum and latest supported releases. Install wheels outside either checkout, unset `PYTHONPATH`, use the explicit benchmark directory and require both bridges. Test that the previous unsupported host and new plugin cannot resolve together. Keep the last compatible plugin available for older hosts.
- **Limits and risk** — Do not publish an unsatisfiable version constraint or silently fall back to private APIs. Verify the exact candidate pair before tagging. Keep build-only packages outside runtime dependencies.
- **Done** — Both installed pairs discover five registrations, pass 23 RNL and 23 Canvas binding checks and execute both host bridge tests with zero skips. Test missing fixtures explicitly in CI. Run the following in each wheel environment with both checkouts available for tests only.

```bash
ruff check src tests
python -m pip check
python -m pytest -q -rs tests/test_plugin_contract.py tests/test_solvers.py tests/test_export_rnl.py tests/test_export_canvas_json.py
CKTIR_REQUIRE_FLOW_BRIDGES=1 python -m pytest -q -rs ../cktir/tests/test_flow_bridge_integration.py
(cd "$(mktemp -d)" && env -u PYTHONPATH python -c 'from cktir.schematic.api import API_VERSION; import cktir_flow; assert API_VERSION == 1')
cktir info
```

## 4. Quantitative acceptance dashboard

| Check | Pinned Flow baseline | Target |
|---|---|---|
| SAR12 bracket-indexed nets detected by P4 | 0/83 | 83/83 with 138 distinct bound net names |
| SAR12 top opens / shorts / floating ports | 4 / 4 / 0 | 0 / 0 / 0 with zero other audit errors |
| SAR12 top stubs | 105 | <105 after connectivity passes |
| Six SAR12 components | 51 stubs, including 15 in the preamp and 19 in switches | ≤51 overall without moving errors between pages |
| External SAR9 stubs | 7, down from 34 at d2f939d | ≤7 |
| Internal 23 pages | 1 stub, 550 bends, zero shared audit errors | ≤1 stub, zero shared errors, review bend deltas |
| Device-value candidates without overlays | 27 on eight pages | ≤13, every remaining hit reviewed |
| Internal score minimum / analog mean / overall mean | 87.1 / 94.32 / 92.92 | ≥85 / ≥94 / ≥92.5 |

## 5. Roadmap handoff and LOC budget

Start F1 against the pinned fixture. Use the host V3 report for the paired F2 check. Coordinate F2 with the builtin repair in V4, keeping each implementation independent. F3 can proceed separately. V5 determines the F4 dependency floor. The host owns physical simulation, phase fidelity and DUT binding.

Estimated steady state is **5,877 + 300 = 6,177 Flow LOC** with **zero** additional host lines from these PRs. Keep candidate evaluation outside the 924-line P4 module. Measure time on the largest fixture before widening the search. Retain a bounded candidate count and the existing fast path for simple pages.
