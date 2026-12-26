# Milestone M13 Plan: Pure $10\mathbb{Z}^2$ Single-Kernel Cutover (`auto_sketch.py`, Honest `LayoutMetrics`, Default Compiler/CLI Cutover & Xschem `2.0x` CI Pin)

- **Status:** Proposed (Plan Gate PR — awaiting maintainer approval before Wave 1 code edits)
- **Classification:** `Milestone` (Plan Gate — `0` `src/` LOC in this PR)
- **Target Repository:** `why250/cktir-flow` (`src/cktir_flow/sketch/`, `src/cktir_flow/compiler.py`, `src/cktir_flow/cli.py`, `scripts/_common/routed_analog_sketch.py`, `.github/workflows/ci.yml`, `tests/`)
- **Prerequisites:**
  - `why250/cktir-flow#213` (Architecture pure-$10\mathbb{Z}^2$ single-kernel pivot + transitional dual-bucket LOC ratchet `MAX_LEGACY_RAW_LOC = 23_400`, `MAX_SKETCH_RAW_LOC = 5_000`, `MAX_SKETCH_MODULE_RAW_LOC = 400`).
- **Pinned Ecosystem Baselines (verified `2026-12-26`):**
  - `why250/cktir`: `fa1df71a198c23778a6436e23d64d57280898265` (`v6.0.0`, `API_VERSION = 2`)
  - `why250/cktir-flow`: `33eb5c965311d7bd61b2715bd3c369700fc81f47` (`origin/main`, post-`#214`, `101` modules, `26,219` total raw LOC = `2,845` `sketch/` + `23,374` non-`sketch/`)
  - `why250/cktir-eda`: `15cbb036da0448a8610e5439869373aeb48ae100` (`v0.5.0` + `#35` Xschem `2.0x` $10\mathbb{Z}^2 \to 20\mathbb{Z}^2$ lattice scaling)
- **License & Hygiene Guardrails:** Apache-2.0 clean-room; **zero** new third-party runtime dependencies; **zero** edits to `pyproject.toml` (all 5 entry points preserved); **zero** new features in deprecated `layer_b/`/`layer_c/`; **zero** blind-set (`heldout=49`) leakage; English-only repo files, commits, and PR descriptions.

---

## 0. Master 5-Milestone Single-Kernel Convergence Roadmap (`M13` -> `M17`)

Following maintainer sign-off on the four strategic architecture decisions (`2026-12-26`), `cktir-flow` pivots 100% onto **one sole $\Lambda = 10\mathbb{Z}^2$ `sketch/` micro-kernel** rather than maintaining two divergent layout engines (`20\mathbb{Z}^2` `P1–P7` vs. `10\mathbb{Z}^2` `sketch/`):

| Milestone | Theme | Core Deliverables | Exit Gate |
| :--- | :--- | :--- | :--- |
| **M13 (this plan)** | **Single-Kernel Cutover & Zero-LLM Fallback** | Promote `sketch/auto_sketch.py`; populate honest `LayoutMetrics` / `audited_metrics`; cut over default `FlowSchematicCompiler` (`--engine auto`) and `cli.py` (`--recursive`, `--rnl`, `--eda-source*`) onto $10\mathbb{Z}^2$; bump CI `cktir-eda` pin to `15cbb036da04`; pin legacy $20\mathbb{Z}^2$ tests to `engine="p1p7"` | L2 bridges (`flow-rnl`, `flow-canvas`, `xschem`, `kicad`, `ltspice`) + L3 `SAR12` strict audit pass on $10\mathbb{Z}^2$; full matrix CI green |
| **M14** | **Retire Legacy $20\mathbb{Z}^2$ `P1–P7` Stack** | Remove `layer_b/`, `layer_c/`, legacy $20\mathbb{Z}^2$ drawing (`layer_a/{primitives,symbols,symbols_rf,boxes,box}.py`), and legacy-only tests; retain shared array-folding/subckt/theme helpers & thin entry-point shims; extract reusable SVG scene checks for `sketch/` | Unified `MAX_SRC_RAW_LOC <= 10,000` (net `~-17k` LOC removed); all remaining tests & host bridges green |
| **M15** | **Razavi Textbook Contract, Analog Macros & Anti-Stub-Soup Gate** | Hard guards `TIER1_SIGNAL_STUB_ABUSE` (no stub-only collapse on Tier-1 signal & passive coupling nets) and `TERMINAL_DEPARTURE_VIOLATION` (outward pin exit normals); power-rail T-taps without solder dots; clean-room $10\mathbb{Z}^2$ macro symbols (`opamp`/`ota`, `comp`, `gm` trapezoid, `vcvs`/`vccs`/`cccs`/`ccvs`, `tgate`/`cswitch`, `varicap`/`zener`, `no_connect`); trunk-and-T-tap `route_net` planner | `0` Tier-1 stub-soup violations, `0` backward/side pin exits, $D_4$ lattice tests pass on every new symbol family |
| **M16** | **Multi-Turn Stateful Agent Workbench & Virtual Gate Folding** | SVS-preserving Virtual Gate & Slice Folding (`virtual_fold.py`) for 30–120+ transistor flat netlists (`inv`, `nand`, `nor`, `tgate`, latches, mirror banks) with sub-sheet drill-down; unified stateful tool-calling runtime shared by `cktir-flow mcp` and single-command `cktir-flow render xxx.sp --llm` featuring `inspect_pins` (eliminating LLM pin-offset arithmetic), `pdk` propagation, PNG preview, and multi-round structural VLM `patch_sketch` + `move_labels` critique | `1-WL SVS == equal` on folded hierarchies; deterministic scripted-transport CLI/MCP parity tests pass; `inspect_pins` zero-math workflow verified |
| **M17** | **Full Re-Synthesis & Live Frontier LLM Proof** | Re-synthesize all 12 SKY130 SerDes + 8 SG13G2 modules (committing both readable `*.sketch.json` and compiled `*.geom.json` with continuous Tier-1 wires & virtual gate folding) + establish a 15–60 device real analog IP live LLM benchmark scorecard (`pass@k`, repair rounds, routed-signal-wire ratio, `area_util >= 0.36`, `aspect <= 3.5:1`, blind visual review) | Zero-CDN Pages updated (`cktir-flow` + `cktir-eda`), `12/12` + `8/8` pass M15 hard gates, live LLM benchmark & paired visual sign-off |

---

## 1. Verified Code-Grounded Baseline (`origin/main@33eb5c965311`)

Direct inspection of `why250/cktir-flow@33eb5c965311`, `why250/cktir@fa1df71a198c`, and `why250/cktir-eda@15cbb036da04` establishes:

1. **Cross-Repo Contract Safety (Zero `layer_b`/`layer_c` Coupling):**
   - `why250/cktir` consumes `cktir-flow` solely through the `cktir.schematic_compilers` entry point (`FlowSchematicCompiler.compile()` / `compile_geometry()`) and checks `"connectivity_opens" in compiled.metrics.audited_metrics` (`tests/test_schematic_compiler.py:125`).
   - `why250/cktir-eda` (`src/cktir_eda/backend_rnl.py:42-62`, `backend_eda_source_v3.py:290-299`) already accepts any `ModuleGeometryPlan` duck-type via `_coerce_geometry_plan`, and `cktir-eda@15cbb036da04` (`#35`) already applies exact `2.0x` scaling when translating $10\mathbb{Z}^2$ (`grid_step=10.0`) plans into Xschem's $20\mathbb{Z}^2$ grid.
   - `why250/cktir/benchmarks/external_pdk/audit_sar12_top.py` invokes `compile_schematic(mod, compiler="flow", solver="grid")` and checks `audit_svg_connectivity(page, mod)` + `page.metrics.hard_gates_passed`.
2. **Existing Unpackaged Auto-Sketcher (`#214`):**
   - PR `#214` (`33eb5c965311`) added `scripts/_common/routed_analog_sketch.py` (`463` LOC), a topology-aware $10\mathbb{Z}^2$ routed `SketchSpec` generator (`build_routed_analog_sketch_spec`). Because it lives under `scripts/`, it is **excluded from installed wheels** and cannot serve as `FlowSchematicCompiler`'s zero-LLM fallback.
   - Its initial SerDes lockfiles on `main@33eb5c9` still rely heavily on stubs on large flat modules (`pfd_5g_prog_pdk`: 112 elems, 11 wire nets, 302 stubs; `sspd_5g_pdk`: 90 elems, 10 wire nets, 391 stubs) — expected to be fixed permanently by M15's anti-stub-soup gate, M16's virtual gate folding, and M17's re-synthesis.
3. **Current Engine Split & CI Pin Drift:**
   - `src/cktir_flow/compiler.py:263` throws `ValueError("compile_with_snapshot requires P1-P7 PassSnapshot...")` when `engine="sketch"` or `solver="sketch"`.
   - `src/cktir_flow/cli.py:108,244-245,263,308` forces `--recursive`, `--rnl`, `--eda-source`, and `--eda-source-dir` (`snap_only`) back onto `compile_with_snapshot()` (legacy `P1–P7`).
   - `.github/workflows/ci.yml` lines `90`, `177`, and `306` still pin `why250/cktir-eda` at `326b853e6667a0d7df41ae50a79226c64d34b903` (missing `#35`'s `2.0x` Xschem scaling).
   - `src/cktir_flow/sketch/render_svg.py` returns `CompiledSchematic(svg=..., pin_coords=...)` with default dummy `LayoutMetrics` (missing `audited_metrics`, real counts, wire length, bends, and `solver_used`).

---

## 2. Exact `file:symbol` Gap Table (`G1`–`G6`)

| Gap ID | `file:symbol` | Verified Current Behavior | Target M13 Behavior |
| :--- | :--- | :--- | :--- |
| **G1** | `scripts/_common/routed_analog_sketch.py` (`463` LOC) → new `src/cktir_flow/sketch/auto_sketch.py` (`<= 360` LOC) | Lives in `scripts/`, excluded from built wheels; emits markers/stubs instead of top/bottom `RailSpec` frames; lacks motif `BranchSpec`/`MirrorSpec` emission and optional zero-coordinate `module.semantics` ordering. | Promote & tighten into `src/cktir_flow/sketch/auto_sketch.py` exporting `build_auto_sketch_spec(module, *, use_cktir_semantics=False) -> SketchSpec` and `compile_auto_sketch(module, *, dc_op=None, show_values=False, theme=None, use_cktir_semantics=False) -> tuple[SketchGeometryLock, CompiledSchematic]`. Add top/bottom `RailSpec` framing, simple diff-pair/current-mirror `BranchSpec`/`MirrorSpec` grouping, and optional `module.semantics` stage ordering. Slim `scripts/_common/routed_analog_sketch.py` to a thin re-export wrapper (`-400+` script LOC). |
| **G2** | `src/cktir_flow/sketch/render_svg.py:render_sketch_svg` & `src/cktir_flow/sketch/guard.py` | Returns default dummy `LayoutMetrics(0, 0, 0, 0, 0.0, 0, 100.0)` with empty `audited_metrics=()` and empty `solver_used=""`. | Compute real `LayoutMetrics` from `lock` + `audit_sketch_lock` (`device_count`, `instance_count`, `motif_count`, `device_overlaps`, `total_wire_length`, `wire_bends`, `layout_score`, `area_utilization`, `aspect_ratio`, `distant_net_stubs`, `wire_device_crossings`, `label_collisions`, `connectivity_opens`, `connectivity_shorts`, `floating_ports`, `audited_metrics=("connectivity_opens", "connectivity_shorts", "floating_ports", "device_overlaps", "wire_device_crossings", "label_collisions")`) and set `solver_used="sketch"`. |
| **G3** | `src/cktir_flow/compiler.py:FlowSchematicCompiler` (`compile`, `compile_geometry`, `_try_compile_sketch_sidecar`) | Without a sibling/sidecar file, `--engine auto` silently runs legacy `P1–P7` (`20\mathbb{Z}^2`). `solver="grid"`/`"default"`/`"flow"` without sidecar hits `compile_with_snapshot()`. | Under `engine="auto"` (default) and `engine="sketch"`, dispatch in order: **(1) sibling or `sketch_dir` `*.geom.json` → (2) `*.sketch.json` → (3) `compile_auto_sketch(..., use_cktir_semantics=use_cktir_semantics)`** (covering host calls with `solver="grid"` / `"default"` / `"flow"` / `"sketch"`). Keep explicit `FlowConfig(engine="p1p7")` (and explicit `solver in {"milp", "fast"}` when `engine != "sketch"`) working during M13 transition only. |
| **G4** | `src/cktir_flow/cli.py:_compile_recursive_submodules` (L108), `_cmd_render` (L244–245, L263, L308) | `--recursive`, `--rnl`, `--eda-source`, and `--eda-source-dir` (`snap_only`) bypass `sketch/` and call `compile_with_snapshot()`. | Route `_compile_recursive_submodules()` and `_cmd_render()` through `compiler.compile()` + `compiler.compile_geometry()`, passing `ModuleGeometryPlan v2` objects directly into `compiled_snapshots` (supported by `cktir_eda`'s `_coerce_geometry_plan`). Remove the `snap_only` bypass on L244–245. Preserve `--engine p1p7` opt-in for transitional diffing only. |
| **G5** | `.github/workflows/ci.yml` (lines `90`, `177`, `306`) | Pins `why250/cktir-eda` at `326b853e6667a0d7df41ae50a79226c64d34b903`, predating `#35` (`15cbb036da04`) Xschem `2.0x` $10\mathbb{Z}^2 \to 20\mathbb{Z}^2$ lattice scaling. | Bump all 3 pinned `why250/cktir-eda` refs to `15cbb036da0448a8610e5439869373aeb48ae100`. Because touching `.github/workflows/ci.yml` triggers `full_matrix=true`, run and pass full Python `3.11`/`3.12`/`3.13` + `wheel-install-check` matrices. |
| **G6** | `tests/` (legacy $20\mathbb{Z}^2$ unit tests + new cutover tests) | Legacy tests assert $20\mathbb{Z}^2$ `P1–P7` internals using default `FlowConfig()` without specifying `engine="p1p7"`. | Pin legacy $20\mathbb{Z}^2$-internal tests explicitly to `FlowConfig(engine="p1p7")` (marked for M14 removal alongside `layer_b/`/`layer_c/`). Add `tests/test_sketch_auto_fallback_and_cutover.py` validating default $10\mathbb{Z}^2$ compilation on flat, hierarchical (`sar_adc_top`, `SAR12`), array-folded (`cdac_array_8b`), recursive HTML, and `flow-rnl` / `flow-canvas` / `xschem` / `kicad` / `ltspice` bridges. |

---

## 3. Execution Structure & Wave Breakdown

Per `why250/cktir/docs/development-workflow.md` Section 5.1 ("one milestone, one PR" by default), execute M13 as ordered, atomic slice commits on a single draft PR branch `feat/m13-single-kernel-cutover`:

```text
Slice 1 (G1 + G2): sketch/auto_sketch.py + slim scripts/_common/routed_analog_sketch.py
                   + honest LayoutMetrics / audited_metrics in render_svg.py & guard.py
        │
        ▼
Slice 2 (G5):      Bump pinned cktir-eda SHA in .github/workflows/ci.yml (L90, L177, L306)
        │
        ▼
Slice 3 (G3 + G4): Cut over compiler.py default dispatch & cli.py (--recursive, --rnl,
                   --eda-source*) onto 10*Z^2 auto_sketch / ModuleGeometryPlan v2
        │
        ▼
Slice 4 (G6):      Pin legacy P1-P7 internal tests to engine="p1p7" + add
                   tests/test_sketch_auto_fallback_and_cutover.py
```

### Write-Set & Transitional Dual-Bucket LOC Budget

| File / Area | Role | Est. Raw LOC Delta | Ceiling |
| :--- | :--- | :---: | :---: |
| `src/cktir_flow/sketch/auto_sketch.py` (new) | Packaged zero-LLM $10\mathbb{Z}^2$ auto-sketcher (`G1`) | `+320` to `+360` | `<= 400` / module |
| `src/cktir_flow/sketch/render_svg.py` & `guard.py` | Honest `LayoutMetrics` & `audited_metrics` (`G2`) | `+35` to `+55` | `<= 400` / module |
| `src/cktir_flow/sketch/__init__.py` | Export `build_auto_sketch_spec`, `compile_auto_sketch` | `+4` | `<= 400` / module |
| **`sketch/` Bucket Total** | Active core | **`~2,845 -> ~3,240`** | **`MAX_SKETCH_RAW_LOC = 5,000`** |
| `src/cktir_flow/compiler.py` | Default $10\mathbb{Z}^2$ dispatch (`G3`) | `-5` to `+10` | `<= 600` / module |
| `src/cktir_flow/cli.py` | Unify `--recursive`/`--rnl`/`--eda-source*` off `PassSnapshot` (`G4`) | `-25` to `+5` | `<= 600` / module |
| **Non-`sketch/` Bucket Total** | Deprecated legacy + shared shell | **`<= 23,374` (`+0` max net)** | **`MAX_LEGACY_RAW_LOC = 23,400`** |
| `scripts/_common/routed_analog_sketch.py` | Thin re-export wrapper | **`~-440`** | N/A |
| `.github/workflows/ci.yml` | Pin `cktir-eda@15cbb036da04` (L90, L177, L306) (`G5`) | `+3 / -3` | Contract file (full CI) |
| `tests/` | Legacy `engine="p1p7"` pinning + cutover tests (`G6`) | `+180` | N/A |

---

## 4. Explicit Interface & Dispatch Contracts

1. **`src/cktir_flow/sketch/auto_sketch.py`:**
   ```python
   def build_auto_sketch_spec(
       module: Module,
       *,
       use_cktir_semantics: bool = False,
       max_routed_nets: int = 30,
   ) -> SketchSpec: ...

   def compile_auto_sketch(
       module: Module,
       *,
       dc_op: Mapping[str, float] | None = None,
       show_values: bool = False,
       theme: str | None = None,
       use_cktir_semantics: bool = False,
       max_routed_nets: int = 30,
   ) -> tuple[SketchGeometryLock, CompiledSchematic]: ...
   ```
   - Zero LLM calls, deterministic across repeated runs, strictly on $\Lambda = 10\mathbb{Z}^2$.
   - Honors `fold_module_arrays(module)` for `DeviceArray`, `InstanceArray`, and `PortBus`.
   - When `use_cktir_semantics=True`, reads coordinate-free `module.semantics` (`blocks`, `signal_paths`, `rails`) to bias stage ordering without embedding coordinates into `.ckt.json`.

2. **`FlowSchematicCompiler` Dispatch Precedence (`compiler.py`):**
   - `engine="auto"` (default) and `solver not in {"milp", "fast"}`:
     1. Sidecar `*.geom.json` (sibling of `module.source_path`, else `config.sketch_dir/<module.name>.geom.json`).
     2. Sidecar `*.sketch.json` (same search order).
     3. `compile_auto_sketch(module, ..., use_cktir_semantics=use_cktir_semantics)`.
   - `engine="sketch"` or `solver="sketch"`:
     - Same precedence as above (never calls legacy `P1–P7`). Note: if `engine="sketch"` has no sidecar and `auto_sketch` is invoked via `compile()`/`compile_geometry()`, it succeeds cleanly instead of raising `FileNotFoundError` unless a future strict sidecar flag demands one.
   - `engine="p1p7"` (or explicit `solver in {"milp", "fast"}` while `engine != "sketch"`):
     - Transitional legacy $20\mathbb{Z}^2$ `P1–P7` path (`compile_with_snapshot()`), scheduled for removal in **M14**.

3. **Honest `CompiledSchematic.metrics` (`render_svg.py` & `guard.py`):**
   - `audited_metrics = ("connectivity_opens", "connectivity_shorts", "floating_ports", "device_overlaps", "wire_device_crossings", "label_collisions")`
   - `solver_used = "sketch"`
   - `device_overlaps`, `wire_device_crossings`, `connectivity_opens`, `connectivity_shorts`, `floating_ports`, and `label_collisions` are computed directly from `audit_sketch_lock` + `count_label_collisions` (never hardcoded zeros).
   - `hard_gates_passed` reflects real audit state; zero-defect lockfiles achieve `hard_gates_passed == True`.

4. **CLI `compile_geometry` Handoff (`cli.py`):**
   - `_compile_recursive_submodules()` collects `{sub_name: compiler.compile(sub_mod, ...)}` plus `{sub_name: compiler.compile_geometry(sub_mod, ...)}` (or caches both from one sidecar/auto-sketch call so each module compiles **once**).
   - `--rnl`, `--eda-source`, and `--eda-source-dir` pass `{mod_name: ModuleGeometryPlan}` as `compiled_snapshots` to `cktir_eda.backend_rnl.export_snapshot_rnl` / `cktir_eda.backend_eda_source_v3.export_eda_source_v3`.

---

## 5. Non-Goals (Deferred to M14–M17)

- **No deletion of `layer_b/` or `layer_c/` in M13** (deferred cleanly to **M14** so cutover regressions can be bisected & rolled back safely).
- **No `TIER1_SIGNAL_STUB_ABUSE` / `TERMINAL_DEPARTURE_VIOLATION` hard gates or new analog macro symbols in M13** (scheduled in **M15**).
- **No `virtual_fold.py`, `inspect_pins` MCP tool, or multi-round structural VLM `patch_sketch` loop in M13** (scheduled in **M16**).
- **No re-synthesis of the 12 SKY130 SerDes / 8 SG13G2 lockfiles or live LLM scorecard runs in M13** (scheduled in **M17**).
- **No edits to `pyproject.toml` or new runtime dependencies.**

---

## 6. Risks, Mitigations & Rollback

| Risk | Likelihood | Impact | Mitigation |
| :--- | :--- | :--- | :--- |
| Host `test_flow_bridge_integration.py` or `audit_sar12_top.py --strict` reveals edge case in $10\mathbb{Z}^2$ `auto_sketch.py` (e.g., `cdac_array_8b` folded pins or `SAR12` port labels) | Medium | High | Test locally against sibling `../cktir` and `../cktir-eda` in Slice 1/3 before pushing; fix inside `auto_sketch.py` / `geom_export.py` cleanly without circuit-ID hacks |
| `Xschem` / `KiCad` / `LTspice` backend rejects odd $10\mathbb{Z}^2$ coordinates or `ModuleGeometryPlan v2` fields | Low | High | Bump CI pin to `cktir-eda@15cbb036da04` (verified `2.0x` Xschem scaling) and run full `test_flow_bridge_integration.py` with `CKTIR_REQUIRE_FLOW_BRIDGES=1` |
| Bumping `.github/workflows/ci.yml` activates `full_matrix=true` (Python 3.11/3.12/3.13 + wheel-install-check) exposing a latent version/compat issue | Low | Medium | Keep `auto_sketch.py` pure stdlib + `cktir>=4.1.0` (`API_VERSION == 2`), verified against `host-4.1.0-api-v2` and `host-6.0.0-current-pair` wheels |
| `sketch/render_svg.py` (`338` LOC) or `sketch/guard.py` (`292` LOC) nears `400`-LOC module cap | Medium | Low | Place `LayoutMetrics` helper inside `auto_sketch.py` or a small pure helper function in `guard.py` keeping every `sketch/*.py <= 400` raw LOC |

**Rollback:** Because M13 preserves `engine="p1p7"` intact, reverting the single M13 implementation PR (or Slice 3's default switch in `compiler.py` / `cli.py`) restores $20\mathbb{Z}^2$ `P1–P7` defaults immediately without data loss or schema migration.

---

## 7. Verification Commands & Acceptance Dashboard

```bash
# L1: Lint, hygiene, and unit suite
ruff check src tests scripts
pytest -n 2 -q -rs
pytest -q -rs tests/test_packaging_hygiene.py tests/test_pr5_tooling_and_docs_hygiene.py tests/test_sketch_auto_fallback_and_cutover.py

# L2: Cross-repo EDA bridges (with CKTIR_REQUIRE_FLOW_BRIDGES=1)
CKTIR_REQUIRE_FLOW_BRIDGES=1 pytest -q -rs ../cktir/tests/test_flow_bridge_integration.py

# L3: 37-benchmark sweep & SAR12 strict audit on default 10*Z^2 engine
python ../cktir/benchmarks/run_bench.py --suite all --compiler flow --benchmarks-root ../cktir/benchmarks
python ../cktir/benchmarks/external_pdk/audit_sar12_top.py --compiler flow --strict --out /tmp/m13_sar12_flow

# L5: Full CI matrix (triggered by .github/workflows/ci.yml pin bump)
# - test (3.11, 3.12, 3.13)
# - wheel-install-check (host-4.1.0-api-v2, host-6.0.0-current-pair + negative <4.1.0 check)
```

| Metric | Before (M12 Baseline `@33eb5c965311`) | M13 Target |
| :--- | :--- | :--- |
| Default zero-sidecar engine (`--engine auto`, `solver="grid"`) | Legacy $20\mathbb{Z}^2$ `P1–P7` | **Packaged $10\mathbb{Z}^2$ `sketch/auto_sketch.py`** |
| CLI `--recursive`, `--rnl`, `--eda-source*` engine | Forced legacy `PassSnapshot` (`P1–P7`) | **`10\mathbb{Z}^2` `compile()` + `compile_geometry()`** |
| `CompiledSchematic.metrics.audited_metrics` on `sketch/` | Empty `()` (dummy zeros) | **Real audited counts (`connectivity_opens`, `shorts`, `floating_ports`, `overlaps`, `crossings`, `label_collisions`)** |
| CI pinned `why250/cktir-eda` ref | `326b853e6667` (pre-`2.0x` Xschem scale) | **`15cbb036da04` (`#35` `2.0x` Xschem scaling)** |
| `cktir` L2 bridges (`flow-rnl`, `flow-canvas`, `xschem`, `kicad`, `ltspice`) | Passing on legacy `P1–P7` | **100% PASS on default $10\mathbb{Z}^2$ `sketch/`** |
| `SAR12` top-level strict audit (`--compiler flow --strict`) | Passing on legacy `P1–P7` | **PASS on default $10\mathbb{Z}^2$ `sketch/`** |
| `src/cktir_flow/` dual-bucket raw LOC | `2,845 / 5,000` `sketch/` + `23,374 / 23,400` legacy | **`<= 3,260 / 5,000` `sketch/` + `<= 23,374 / 23,400` legacy (`+0` legacy)** |
| `scripts/_common/routed_analog_sketch.py` LOC | `463` | **`<= 30` (thin wrapper)** |
| **Visual Spot-Check** | N/A | Paired PNG comparison on largest gain, worst regression (or smallest gain), and 1 seeded random non-blind circuit (with metric & seed) for maintainer sign-off before merge |
