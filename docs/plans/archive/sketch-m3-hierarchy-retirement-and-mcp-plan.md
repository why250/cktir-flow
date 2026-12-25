# Milestone M3 Plan: Ordinal Plan Retirement, Hierarchical/Array Sketch Parity & Local Stdio MCP Server

- **Status:** `Draft (Plan Gate)`
- **Target Repository & Compatibility:** `why250/cktir-flow` (`v0.28.0` → post-M3 release bump to `v0.29.0` / `v0.30.0`, `cktir>=4.1.0`, `API_VERSION == 2`; zero changes required in `why250/cktir` or `why250/cktir-eda`)
- **Pinned Baselines (verified `2026-12-24`):**
  - `why250/cktir-flow`: `origin/main@5060b49952fe` (`v0.28.0`, post-PRs `#157`–`#161`; legacy bucket `96` modules = `25,946 / 26,250` raw LOC; `sketch/` bucket `12` modules = `1,959 / 2,000` raw LOC; combined `108` modules = `27,905` raw LOC).
  - `why250/cktir`: `origin/main@071eb0d81aa0` (`v6.0.0`, `API_VERSION == 2`).
- **Workflow Revision:** `why250/cktir@071eb0d81aa0` (`docs/development-workflow.md`, `docs/improvement-plan-template.md`)
- **Related Docs:** [`docs/papers/relational-schematic-sketch-and-microkernel-charter.md`](../papers/relational-schematic-sketch-and-microkernel-charter.md), [`docs/plans/relational-sketch-microkernel-plan.md`](relational-sketch-microkernel-plan.md), [`docs/plans/sketch-m2-live-llm-and-cli-plan.md`](sketch-m2-live-llm-and-cli-plan.md), [`docs/specs/textbook-visual-contract.md`](../specs/textbook-visual-contract.md).

> **Objective:** Retire all 9 legacy ordinal `semantic-layout-plan-v1..v3` modules (`~ -2,280` raw LOC net while preserving zero-coordinate `use_cktir_semantics=True` via a slim `SemanticHints` bridge), collapse `tests/test_packaging_hygiene.py` back to the single unified `MAX_SRC_RAW_LOC = 26,250` ceiling, then fan out in parallel to implement hierarchical `module.instances` + folded `DeviceArray`/`InstanceArray`/`PortBus` parity in `sketch/` and a zero-dependency Apache-2.0 local offline Stdio MCP server (`cktir-flow mcp`).

---

## 1. Code-Audited Gaps, Confirmed Policy Decisions, and Non-Goals

### 1.1 Code-Audited Gaps (Verified on `origin/main@5060b49952fe`)

| ID | Gap Area | Current Code Evidence (`file:symbol`) | Target Production Standard |
| :--- | :--- | :--- | :--- |
| **G1** | Dual-stack bloat & exhausted `sketch/` bucket headroom | Combined `src/cktir_flow/` is `27,905` raw LOC (`25,946` legacy + `1,959` `sketch/`), leaving only `41` LOC in `MAX_SKETCH_RAW_LOC = 2,000`. The 9 ordinal-plan modules (`semantic_plan.py` `551`, `semantic_plan_io.py` `92`, `p4_semantic.py` `367`, `plan_overrides.py` `339`, `plan_flows.py` `110`, `rulebook.py` `164`, `plan_complete.py` `161`, `plan_export.py` `150`, `legalizer.py` `166` = `2,100` LOC) plus caller glue (`~220` LOC) duplicate intent now owned by `sketch/`. Removing only 6 files (`-1,623` LOC) leaves `26,282 > 26,250` before any M3 work. | Retire all 9 ordinal-plan modules while refactoring `semantics_bridge.py` (`162` LOC) into a zero-coordinate `SemanticHints` bridge (`~ -2,280` net LOC), preserving `use_cktir_semantics=True`, `eval_real_world_semantics.py`, and CI `wheel-smoke`. |
| **G2** | Missing hierarchical `module.instances` & folded-array parity in `sketch/` | `src/cktir_flow/sketch/compiler.py:_infer_kind` (L32–34), `geom_table.py:resolve_symbol_geometry`, `priors.py:extract_synthesis_priors`, `guard.py:audit_sketch_lock`, and `render_svg.py:render_sketch_svg` handle `module.devices` only and ignore `module.instances`, `DeviceArray`, `InstanceArray`, and `PortBus`. | Reuse `layer_a/subckt_symbol.py:classify_subckt_pins` and `layer_a/bus.py:fold_module_arrays` inside `sketch/` on exact $\Lambda = 10\mathbb{Z}^2$ subcircuit boxes, emitting `("inst:" + name, pin)` `pin_coords` keys for host `audit_svg_connectivity` parity. |
| **G3** | No local offline Stdio MCP server for coding agents | `sketch/` runs headlessly via `scripts/synthesize_sketch.py`, but IDE/CLI agents cannot drive stateful placement, guard repair, label moves, SVG audits, and lockfile saves offline over MCP. | Zero-dependency stdlib JSON-RPC 2.0 server (`sketch/mcp_server.py`) exposed as `cktir-flow mcp` with 6 stateful canvas tools. |
| **G4** | Post-retirement docs, CLI, and hygiene drift | `README.md`, `docs/architecture.md`, `docs/cli-and-exports.md`, `AGENTS.md`, `pyproject.toml` (`package-data`), and the architectural charter still reference `semantic-layout-plan-v1..v3`, `semantic_rules.json`, and `build_semantic_prompt.py`. | Sync all docs, hygiene checks, and packaging metadata after ordinal-plan retirement and M3 feature landing. |

### 1.2 Confirmed Maintainer Policy Decisions (Approved `2026-12-24`)

1. **Full Ordinal-Plan Retirement with `SemanticHints` Preservation:** Retire all 9 ordinal-plan modules (`~ -2,280` raw LOC net), `src/cktir_flow/data/semantic_rules.json`, `docs/semantic-layout-plan-prompt.md`, obsolete `scripts/{build_semantic_prompt,eval_semantic_prompt,generate_semantic_plan,vlm_refine_plan}.py`, and obsolete ordinal-plan test suites, while refactoring `semantics_bridge.py` to zero-coordinate `SemanticHints` so `use_cktir_semantics=True` and 20-module `eval_real_world_semantics.py` remain `100%` green.
2. **Clean API Removal (No Hollow Shims):** Remove public ordinal-plan APIs (`SemanticLayoutPlan`, `parse_semantic_plan`, `SEMANTIC_PLAN_*`, `--plan`, `--export-plan`, `--strict-plan`, `--plan-dir`, `--no-auto-plan`) cleanly with zero deprecation stubs during pre-1.0 development. Version bump to `v0.29.0` / `v0.30.0` happens in the separate Release PR per `development-workflow.md` Section 9.

### 1.3 Non-Goals

- Zero changes in `why250/cktir` or `why250/cktir-eda`.
- Zero new third-party runtime dependencies (`mcp_server.py` uses Python stdlib `json`, `sys.stdin`, `sys.stdout` only).
- Zero Ring-2 `layer_b/p4_*.py` topology-heuristic expansion.
- Zero premature version bump inside M3 feature PRs.

---

## 2. Hard Invariants & Unified LOC Budget (`>= 20%` Safety Buffer)

1. **Apache-2.0 Clean-Room & Anti-Patch Discipline:** Zero code copied from non-Apache-2.0 sources; zero held-out circuit IDs (`heldout=49`); zero hardcoded circuit-ID or exact device-count branches.
2. **Host Compatibility (`API_VERSION == 2`, `cktir>=4.1.0`):** Guard `DeviceArray` / `InstanceArray` / `PortBus` and `fold_module_arrays` cleanly when running against legacy `cktir 4.1.0` wheels in CI `wheel-install-check`.
3. **Exact Lattice & Audit Key Parity:** Every subcircuit box pin lands strictly on $\Lambda = 10\mathbb{Z}^2$; `render_sketch_svg` emits `pin_coords` keyed by `(f"inst:{ref}", pin)` for instances/instance arrays and `(ref, pin)` for devices/device arrays, matching `why250/cktir:src/cktir/schematic/_audit.py:audit_svg_connectivity` verbatim.
4. **Unified LOC Budget Table (Verified `>= 20%` Safety Buffer):**

| Budget Phase / Track | Raw LOC Delta | Resulting Unified `src/cktir_flow/` Raw LOC | Budget Ceiling | Headroom / Buffer |
| :--- | :---: | :---: | :---: | :---: |
| Pre-M3 Combined (`5060b49952fe`) | — | `27,905` (`25,946` legacy + `1,959` `sketch/`) | dual-bucket | `41` (`sketch/` exhausted) |
| **Wave 1 (`PR-M3-1`)** Retire 9 modules + glue + `SemanticHints` | **`~ -2,280`** | **`~25,625`** | **`26,250`** (unified) | **`~625`** unlocked |
| **Wave 2A (`PR-M3-2A`)** Hierarchy + folded arrays | `<= +240` | `~25,865` | `26,250` | `~385` |
| **Wave 2B (`PR-M3-2B`)** Stdio MCP server + CLI | `<= +220` | `~26,085` | `26,250` | `~165` |
| **Wave 3 (`PR-M3-3`)** `__init__.py` join & E2E | `<= +20` | **`~26,105`** | **`26,250`** | **`>= 145` (`23.2%` of `625`)** |

> Every module inside `src/cktir_flow/sketch/` remains `<= 400` raw LOC, and every module across `src/cktir_flow/` remains `<= 600` raw LOC.

---

## 3. Parallel-First Wave DAG & Disjoint Write-Set Matrix

```mermaid
flowchart TD
    W1["Wave 1: PR-M3-1<br/>Retire 9 ordinal-plan modules (~-2,280 LOC)<br/>Decouple SemanticHints · Unified MAX_SRC_RAW_LOC = 26,250"]
    W2A["Wave 2A: PR-M3-2A<br/>Hierarchy (module.instances) & folded arrays<br/>SAR_ADC_8B_TOP + SAR_ADC_12bit (<= +240 LOC)"]
    W2B["Wave 2B: PR-M3-2B<br/>Zero-dep Stdio MCP server (sketch/mcp_server.py)<br/>cktir-flow mcp CLI subcommand (<= +220 LOC)"]
    W3["Wave 3: PR-M3-3<br/>__init__.py exports · docs/charter sync<br/>End-to-end hierarchical MCP test (<= +20 LOC)"]

    W1 --> W2A
    W1 --> W2B
    W2A --> W3
    W2B --> W3
```

| Wave | PR | Branch | Fixes | Depends On | Parallel With | Allowed Write-Set (Disjoint Within Wave) | `src/` LOC Delta | Risk | CI Impact |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: | :---: | :--- |
| **Wave 1** | **PR-M3-1** | `refactor/m3-retire-ordinal-semantic-plan` | `G1` | `origin/main@5060b49952fe` | None (unlocks headroom) | 9 deleted `layer_b/` modules + `data/semantic_rules.json` + `semantics_bridge.py` + caller cleanup (`__init__.py`, `compiler.py`, `cli.py`, `config.py`, `layer_b/__init__.py`, `p4_placement.py`, `p6_closure.py`) + obsolete docs/scripts/tests + `pyproject.toml`, `AGENTS.md`, `tests/test_packaging_hygiene.py` | **`~ -2,280`** | Medium | `-15s` |
| **Wave 2A** | **PR-M3-2A** | `feat/sketch-m3-hierarchy-and-arrays` | `G2` | `PR-M3-1` | `PR-M3-2B` | `src/cktir_flow/sketch/{types.py,geom_table.py,symbols.py,compiler.py,guard.py,priors.py,render_svg.py}`, `tests/test_sketch_hierarchy_and_arrays.py` | `<= +240` | Medium | `+10s` |
| **Wave 2B** | **PR-M3-2B** | `feat/sketch-m3-stdio-mcp-server` | `G3` | `PR-M3-1` | `PR-M3-2A` | `src/cktir_flow/sketch/mcp_server.py`, `src/cktir_flow/cli.py`, `tests/test_sketch_mcp_server.py` | `<= +220` | Low | `+8s` |
| **Wave 3** | **PR-M3-3** | `feat/sketch-m3-join-docs-and-e2e` | `G4` | `PR-M3-2A`, `PR-M3-2B` | None | `src/cktir_flow/sketch/__init__.py`, `README.md`, `docs/architecture.md`, `docs/cli-and-exports.md`, `docs/papers/relational-schematic-sketch-and-microkernel-charter.md`, `tests/test_sketch_m3_integration.py` | `<= +20` | Low | `+8s` |

---

## 4. Detailed Track Specifications & Exact Interface Contracts

### PR-M3-1 (`Wave 1`): Retire Legacy Ordinal Plan Stack & Restore Unified LOC Ceiling
- **Fixes Gap:** `G1`
- **Branch & Base:** `refactor/m3-retire-ordinal-semantic-plan` from `origin/main@5060b49952fe`
- **Note:** Touches contract-bearing files (`pyproject.toml`, `docs/semantic-layout-plan-prompt.md`, `src/cktir_flow/data/semantic_rules.json`) — execute under full `Milestone` verification (`L1`–`L3` + full CI wheel matrix).
- **Concrete Steps:**
  1. **Delete 9 ordinal-plan modules (`-2,100` raw LOC) & rulebook JSON:**
     - `src/cktir_flow/layer_b/{semantic_plan,semantic_plan_io,p4_semantic,plan_overrides,plan_flows,rulebook,plan_complete,plan_export,legalizer}.py`
     - `src/cktir_flow/data/semantic_rules.json`
  2. **Refactor `src/cktir_flow/layer_b/semantics_bridge.py` into zero-coordinate `SemanticHints`:**
     - Frozen dataclass `SemanticHints(rails, symmetry_pairs, groups, signal_paths, feedback_nets, port_sides, stub_nets)` and `seed_hints_from_semantics(module) -> SemanticHints | None`.
     - Move the compact ~35-line group-band horizontal offset helper directly into `semantics_bridge.py` (invoked on `base_snap` inside `p4_placement.py` when `use_cktir_semantics=True`), preserving `20/20` real-world semantics behavior without any `(col, tier)` slot JSON.
  3. **Clean callers:**
     - Remove `semantic_plan`, `strict_semantic_plan`, `SemanticLayoutPlan`, `parse_semantic_plan`, `SEMANTIC_PLAN_*`, `--plan`, `--export-plan`, `--strict-plan`, `--plan-dir`, and `--no-auto-plan` from `src/cktir_flow/{__init__.py,compiler.py,cli.py,config.py,layer_b/__init__.py,layer_b/p4_placement.py,layer_b/p6_closure.py}` while preserving `use_cktir_semantics: bool = False`.
  4. **Clean obsolete docs, scripts, tests, and packaging metadata:**
     - Delete `docs/semantic-layout-plan-prompt.md` and `scripts/{build_semantic_prompt,eval_semantic_prompt,generate_semantic_plan,vlm_refine_plan}.py`.
     - Update `scripts/{run_vlm_compiler_loop,golden_diff_critic,build_pages_showcase}.py` to drop ordinal `--plan` dependencies.
     - Retire obsolete ordinal-plan tests: `test_semantic_group_bands.py`, `test_v022_semantic_plan.py`, `test_v023_sidecar_llm_and_hierarchy.py`, `test_v024_semantic_contract_and_audit.py`, `test_v025_semantic_milp_and_audits.py`, `test_v026_rulebook_and_plan_v2.py`, `test_v027_progressive_override.py`, `test_v030_plan_v3_flows.py`, `test_v030_semantic_plan_bandwidth.py`, `test_v031_compactness_and_smart_stub.py` (porting any non-plan auto-flow or anti-patch assertions before deletion).
     - Update `tests/{test_semantics_bridge,test_p3_semantics_generic_fixes,test_real_world_semantics_eval,test_golden_diff_critic_plan_mode,test_pr5_tooling_and_docs_hygiene}.py`.
     - Update `pyproject.toml` (remove `data/*.json` `package-data`), `AGENTS.md` (remove `build_semantic_prompt.py --check` & `data/*.json` contract bullet), and collapse `tests/test_packaging_hygiene.py` back to a single unified `MAX_SRC_RAW_LOC = 26_250` (retaining `MAX_SKETCH_MODULE_RAW_LOC = 400`).
- **Verification Commands & DoD:**
  ```bash
  ruff check src tests scripts
  pytest -n auto -q -rs
  pytest -q tests/test_semantics_bridge.py tests/test_p3_semantics_generic_fixes.py tests/test_real_world_semantics_eval.py tests/test_packaging_hygiene.py
  ```
  - Unified `src/cktir_flow/` raw LOC `<= 25,750 / 26,250`; full CI matrix (`test (3.12)`, `wheel-smoke`, `wheel-install-check` `4.1.0` & `6.0.0`, `test_flow_bridge_integration.py`) green.

### PR-M3-2A (`Wave 2A`, parallel with `PR-M3-2B`): Hierarchical `module.instances` & Folded Arrays in `sketch/`
- **Fixes Gap:** `G2`
- **Branch & Base:** `feat/sketch-m3-hierarchy-and-arrays` from post-`PR-M3-1` `origin/main`
- **Allowed Write-Set:** `src/cktir_flow/sketch/{types.py,geom_table.py,symbols.py,compiler.py,guard.py,priors.py,render_svg.py}`, `tests/test_sketch_hierarchy_and_arrays.py`
- **Forbidden Shared Files:** `src/cktir_flow/sketch/mcp_server.py`, `src/cktir_flow/sketch/__init__.py`, `src/cktir_flow/cli.py`, all legacy `src/cktir_flow/{layer_a,layer_b,layer_c,layer_d}/**`.
- **`+LOC` Quota:** `<= +240` raw LOC (`sketch/` modules each `<= 400`).
- **Interface Contracts:**
  1. `types.py`: add optional fields on `PlacedSketchElement`: `is_instance: bool = False`, `module_name: str = ""`, `pin_sides: tuple[tuple[str, str], ...] = ()`, serialized/deserialized cleanly in `SketchGeometryLock`.
  2. `geom_table.py`: add `resolve_subckt_geometry(pin_layout: SubcktPinLayout, orient: Orient = "R0") -> SymbolGeometry`:
     - Left input/control pins at `x = -half_w`, right output pins at `x = +half_w`, spaced by `20` vertically.
     - Top power pins at `y = -half_h`, bottom ground pins at `y = +half_h`, spaced by `20` horizontally.
     - `half_w, half_h ∈ 10*Z` (`half_w >= 40`, `half_h >= 30`), guaranteeing `100%` of subcircuit pins on $\Lambda = 10\mathbb{Z}^2$.
  3. `symbols.py`: add `_subckt_glyph(el)` emitting monochrome rectangular block, module-name header, inner pin labels, and thickened bus lead strokes when `is_vector_bus_name(net)` is True.
  4. `priors.py`, `compiler.py`, `guard.py`, `render_svg.py`:
     - Call `fold_module_arrays(module)` (guarded for `cktir 4.1.0` where `DeviceArray` may be absent) so `DeviceArray` / `InstanceArray` / `PortBus` collapse cleanly into single compact anchors.
     - `priors.py` emits `"instances": {name: {"module_name": ..., "pins": dict(inst.pin_bindings)}}` and `"arrays"` metadata alongside `"devices"`.
     - `compiler.py` resolves `module.instances` via `layer_a/subckt_symbol.py:classify_subckt_pins` + `resolve_subckt_geometry` (usable in `PlaceSpec`, `BranchSpec`, and `RouteSpec` endpoints such as `("XCOMP", "INP")`).
     - `guard.py` validates instance pin bindings in crossing and Union-Find `SVS_NET_DIFF` checks.
     - `render_svg.py` populates `compiled.pin_coords[(f"inst:{e.ref}", pname)] = pt` for `e.is_instance` (and `(e.ref, pname)` for devices / `DeviceArray`s), matching `audit_svg_connectivity` verbatim; `to_v1_geometry_plan()` exports all instances and folded arrays intact.
- **Verification Commands & DoD:**
  ```bash
  ruff check src tests scripts
  pytest -q tests/test_sketch_hierarchy_and_arrays.py tests/test_sketch_symbols_and_svg.py tests/test_sketch_guard.py tests/test_packaging_hygiene.py
  ```
  - `SAR_ADC_8B_TOP` (7 instances) and `SAR_ADC_12bit` (24 folded caps + 26 folded/scalar instances + `DOUT<0:11>` bus) pass `audit_sketch_lock == ()`, `audit_svg_connectivity.passed == True` (`0/0/0`), `0` off-lattice pins, and valid `to_v1_geometry_plan()`.

### PR-M3-2B (`Wave 2B`, parallel with `PR-M3-2A`): Zero-Dependency Local Stdio MCP Server (`cktir-flow mcp`)
- **Fixes Gap:** `G3`
- **Branch & Base:** `feat/sketch-m3-stdio-mcp-server` from post-`PR-M3-1` `origin/main`
- **Allowed Write-Set:** `src/cktir_flow/sketch/mcp_server.py`, `src/cktir_flow/cli.py`, `tests/test_sketch_mcp_server.py`
- **Forbidden Shared Files:** `src/cktir_flow/sketch/{types,geom_table,symbols,compiler,guard,priors,render_svg,__init__}.py`, all legacy `src/cktir_flow/{layer_a,layer_b,layer_c,layer_d}/**`.
- **`+LOC` Quota:** `<= +220` raw LOC (`mcp_server.py <= 200`, `cli.py <= +20`).
- **Interface Contracts:**
  - Pure Python stdlib newline-delimited JSON-RPC 2.0 over `sys.stdin` / `sys.stdout` (`serve_stdio(in_stream=None, out_stream=None) -> int`): supports `initialize` (`protocolVersion: "2024-11-05"`), `notifications/initialized`, `tools/list`, and `tools/call`.
  - Stateful in-memory session registry exposing **6 tools**:
    1. `load_circuit({"path" | "spice_text", "subckt"?, "pdk"?})` → `session_id`, `module_name`, `priors` (`extract_synthesis_priors`).
    2. `compile_and_guard({"session_id", "sketch"})` → `ok`, `svs_equal`, `violations` (incl. `SCHEMA_ERROR`), `area_utilization`, `label_count`.
    3. `move_labels({"session_id", "label_overrides"})` → frozen-topology `apply_label_overrides` (`0` wire/device churn), updated `label_count` & `violations`.
    4. `render_svg({"session_id", "dc_op"?, "show_values"?})` → `svg`, `audit: {passed, opens, shorts, floating_ports}`.
    5. `save_lockfile({"session_id", "lock_path", "svg_path"?, "sketch_path"?})` → writes `*.geom.json` (+ optional `.svg`/`.sketch.json`), verifies `< 20 ms` reload.
    6. `get_prompt_contract({})` → returns concise $10\mathbb{Z}^2$ rules + `docs/sketch-synthesis-prompt.md` content.
  - `cli.py`: add `mcp` subcommand (`cktir-flow mcp`) calling `serve_stdio()`.
- **Verification Commands & DoD:**
  ```bash
  ruff check src tests scripts
  pytest -q tests/test_sketch_mcp_server.py tests/test_sketch_cli_and_lockfile.py tests/test_packaging_hygiene.py
  ```
  - Covers all 6 tools via in-memory `io.StringIO` streams plus a live `python -m cktir_flow.cli mcp` subprocess round-trip (`initialize` → `tools/list` → `load_circuit` → `compile_and_guard` → `move_labels` → `render_svg` `audit.passed == True` → `save_lockfile` → `cktir-flow render --geom`).

### PR-M3-3 (`Wave 3`): Exports Join, Docs/Charter Sync & Hierarchical MCP E2E Test
- **Fixes Gap:** `G4`
- **Branch & Base:** `feat/sketch-m3-join-docs-and-e2e` from post-Wave-2 `origin/main`
- **Allowed Write-Set:** `src/cktir_flow/sketch/__init__.py`, `README.md`, `docs/architecture.md`, `docs/cli-and-exports.md`, `docs/papers/relational-schematic-sketch-and-microkernel-charter.md`, `tests/test_sketch_m3_integration.py`
- **`+LOC` Quota:** `<= +20` `src/` raw LOC.
- **Concrete Steps:** Export `serve_stdio` & `resolve_subckt_geometry` from `sketch/__init__.py`; update docs and charter with retired ordinal-plan status, hierarchical/array parity, and `cktir-flow mcp` quickstart snippet; add `test_sketch_m3_integration.py` running `SAR_ADC_12bit` end-to-end through `cktir-flow mcp` → `save_lockfile` → `cktir-flow render --geom` with `0/0/0` audit.
- **Verification Commands:**
  ```bash
  ruff check src tests scripts
  pytest -n auto -q -rs
  ```

---

## 5. Quantitative Acceptance Dashboard, Risks, Rollback & Stop Conditions

| Metric | Baseline (`5060b49952fe`) | Target After `PR-M3-1`–`PR-M3-3` | Layer |
| :--- | :---: | :---: | :--- |
| Unified `src/cktir_flow/` raw LOC | `27,905` (dual-bucket) | **`<= 26,150 / 26,250`** (single ceiling) | L1 (`test_packaging_hygiene.py`) |
| Ordinal-plan modules remaining | `9` (`2,100` LOC) | **`0`** (all retired) | L1 (`PR-M3-1`) |
| 20-module `use_cktir_semantics=True` parity | `20/20` hard gates | **`20/20` hard gates** (non-regressing via `SemanticHints`) | L2/L3 (`PR-M3-1`) |
| Hierarchical & folded-array audit (`SAR_ADC_8B_TOP`, `SAR_ADC_12bit`) | Unsupported in `sketch/` | **`0` opens / `0` shorts / `0` floating / `0` off-lattice** | L1/L2 (`PR-M3-2A`, `PR-M3-3`) |
| Local Stdio MCP server (`cktir-flow mcp`) | Absent | **`6/6` tools**, `0` extra runtime deps, subprocess pass | L1/L2 (`PR-M3-2B`, `PR-M3-3`) |
| CI matrix (`test`, `wheel-smoke`, `wheel-install-check` `4.1.0`/`6.0.0`) | Green | **`100%` green** | CI |

- **Risks & Mitigations:**
  - *Risk 1 (`use_cktir_semantics=True` regression after deleting `p4_semantic.py`/`plan_complete.py`):* **Mitigation:** Preserve the ~35-line group-band offset in `semantics_bridge.py` and gate `PR-M3-1` on `test_semantics_bridge.py`, `test_p3_semantics_generic_fixes.py`, and `test_real_world_semantics_eval.py`.
  - *Risk 2 (`cktir 4.1.0` wheel leg lacking `DeviceArray`):* **Mitigation:** Guard `fold_module_arrays` and array tests via `hasattr(cktir.model, "DeviceArray")`.
  - *Risk 3 (`pin_coords` key mismatch in `audit_svg_connectivity`):* **Mitigation:** Enforce `(f"inst:{ref}", pin)` for instances explicitly and test both `SAR_ADC_8B_TOP` and `SAR_ADC_12bit`.
- **Rollback Order:** Reverse DAG revert (`PR-M3-3` → `{PR-M3-2A, PR-M3-2B}` → `PR-M3-1`).
- **Stop Conditions (Return to Plan Gate):** Post-Wave-1 unified `src/cktir_flow/` exceeds `25,750` LOC; final unified total exceeds `26,250` LOC; any `sketch/` module exceeds `400` LOC; `20/20` real-world semantics tests regress; or `host-4.1.0-api-v2` CI fails.

---

## 6. Per-Track Handoff Packets (Copy-Paste for Parallel Sessions)

```text
Track / Wave: PR-M3-1 (Wave 1 — unlocks unified LOC headroom for Wave 2)
Repository & branch: why250/cktir-flow, refactor/m3-retire-ordinal-semantic-plan, base origin/main@5060b49952fe
Plan path & approved SHA: docs/plans/sketch-m3-hierarchy-retirement-and-mcp-plan.md, <approved_sha>
Allowed write-set: delete 9 layer_b plan modules + data/semantic_rules.json + docs/semantic-layout-plan-prompt.md + 4 obsolete scripts + 10 obsolete test files; refactor semantics_bridge.py; clean callers (__init__.py, compiler.py, cli.py, config.py, layer_b/__init__.py, p4_placement.py, p6_closure.py), remaining scripts/tests, pyproject.toml, AGENTS.md, tests/test_packaging_hygiene.py
Forbidden shared files: src/cktir_flow/sketch/** (keep untouched in Wave 1), src/cktir_flow/layer_c/**, src/cktir_flow/layer_d/**
LOC target & stop conditions: ~ -2,280 net src LOC (unified <= 25,750 / 26,250); stop if 20/20 semantics parity or wheel-smoke regresses
Verification commands: ruff check src tests scripts && pytest -n auto -q -rs && pytest -q tests/test_semantics_bridge.py tests/test_p3_semantics_generic_fixes.py tests/test_real_world_semantics_eval.py tests/test_packaging_hygiene.py
```

```text
Track / Wave: PR-M3-2A (Wave 2A — parallel with PR-M3-2B; after PR-M3-1)
Repository & branch: why250/cktir-flow, feat/sketch-m3-hierarchy-and-arrays, base origin/main@<post_m3_1_sha>
Plan path & approved SHA: docs/plans/sketch-m3-hierarchy-retirement-and-mcp-plan.md, <approved_sha>
Allowed write-set: src/cktir_flow/sketch/{types.py,geom_table.py,symbols.py,compiler.py,guard.py,priors.py,render_svg.py}, tests/test_sketch_hierarchy_and_arrays.py
Forbidden shared files: src/cktir_flow/sketch/mcp_server.py, src/cktir_flow/sketch/__init__.py, src/cktir_flow/cli.py, all legacy src/cktir_flow/{layer_a,layer_b,layer_c,layer_d}/**
+LOC quota & stop conditions: <= +240 raw LOC (every sketch module <= 400); stop if any subckt pin lands off 10*Z^2 or SAR12 audit_svg_connectivity fails
Verification commands: ruff check src tests scripts && pytest -q tests/test_sketch_hierarchy_and_arrays.py tests/test_sketch_symbols_and_svg.py tests/test_sketch_guard.py tests/test_packaging_hygiene.py
```

```text
Track / Wave: PR-M3-2B (Wave 2B — parallel with PR-M3-2A; after PR-M3-1)
Repository & branch: why250/cktir-flow, feat/sketch-m3-stdio-mcp-server, base origin/main@<post_m3_1_sha>
Plan path & approved SHA: docs/plans/sketch-m3-hierarchy-retirement-and-mcp-plan.md, <approved_sha>
Allowed write-set: src/cktir_flow/sketch/mcp_server.py, src/cktir_flow/cli.py, tests/test_sketch_mcp_server.py
Forbidden shared files: src/cktir_flow/sketch/{types,geom_table,symbols,compiler,guard,priors,render_svg,__init__}.py, all legacy src/cktir_flow/{layer_a,layer_b,layer_c,layer_d}/**
+LOC quota & stop conditions: <= +220 raw LOC (mcp_server.py <= 200, cli.py <= +20); stop if any third-party runtime dep is needed
Verification commands: ruff check src tests scripts && pytest -q tests/test_sketch_mcp_server.py tests/test_sketch_cli_and_lockfile.py tests/test_packaging_hygiene.py
```

```text
Track / Wave: PR-M3-3 (Wave 3 — join PR; after PR-M3-2A & PR-M3-2B)
Repository & branch: why250/cktir-flow, feat/sketch-m3-join-docs-and-e2e, base origin/main@<post_wave2_sha>
Plan path & approved SHA: docs/plans/sketch-m3-hierarchy-retirement-and-mcp-plan.md, <approved_sha>
Allowed write-set: src/cktir_flow/sketch/__init__.py, README.md, docs/architecture.md, docs/cli-and-exports.md, docs/papers/relational-schematic-sketch-and-microkernel-charter.md, tests/test_sketch_m3_integration.py
Forbidden shared files: all other src/cktir_flow/** files
+LOC quota & stop conditions: <= +20 src raw LOC (unified <= 26,250); stop if SAR_ADC_12bit MCP E2E round-trip fails
Verification commands: ruff check src tests scripts && pytest -n auto -q -rs
```
