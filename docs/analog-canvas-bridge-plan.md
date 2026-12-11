# cktir-flow × Analog Canvas Geometry Bridge Plan (`v0.2.0 – v0.3.0`)

> **Baseline:** `main@41088af` (`25` Python files in `src/cktir_flow/`, `3,257` non-blank/non-comment LOC, `Apache-2.0`, host `cktir>=3.0.0`, `23/23` dual-pillar benchmarks integrated in CI).
> **Objective:** Export `cktir-flow`'s solved discrete-grid placement (`Λ = 20·Z²`), `D4` orientations, port anchors, and negotiated orthogonal wire segments from `PassSnapshot` into editable external formats consumable by **`cascode-ai/analog-canvas`** — starting with **SPICE+RNL (`0.4`/`0.6`)** and optionally **Portable Project JSON** — establishing an *"Auto-Layout in `cktir-flow` → Interactive Human Polish in `analog-canvas` → SVS Verify in `cktir`"* pipeline with zero `AGPL-3.0` dependency contamination.
> **Related Docs:** Companion to [`why250/cktir`](https://github.com/why250/cktir) (`docs/analog-canvas-interop-plan.md`) and [`README.md`](../README.md).

---

## 1. Architectural Positioning & License Guardrail

- **`cktir-flow` remains the sole deterministic automatic layout compiler (`Apache-2.0`)**: It solves global placement, array folding (`cdac_array_8b`, `sar_logic_8b`), L-BFGS-B + `highspy` MILP jog elimination, and negotiated orthogonal routing automatically from coordinate-free `cktir.model.Module` graphs.
- **`analog-canvas` acts strictly as an optional downstream interactive editor (`AGPL-3.0-only`)**: Users who need manual drag-and-drop tweaking, Razavi-style figure fine-tuning, or PowerPoint embedding can open files exported by `cktir-flow` inside their own local/hosted `analog-canvas` instance.
- **Hard Legal Boundary**: `cktir-flow` MUST NEVER vendor, import, or bundle any `cascode-ai/analog-canvas` source code or npm packages. All exporters are pure-Python, clean-room serializers targeting open interchange formats (SPICE+RNL and documented JSON schemas).

---

## 2. Code-Audited Gaps (`main@41088af`)

| ID | Gap Area | Current Code Evidence (`file:symbol`) | Target Production Standard |
|---|---|---|---|
| **F1** | **Solved `PassSnapshot` Geometry Is Only Emitted as Read-Only SVG** | `src/cktir_flow/compiler.py:FlowSchematicCompiler.compile_with_snapshot` (L50–79) and `src/cktir_flow/layer_b/snapshot.py:PassSnapshot` (L78–105): computes full `placed_devs`, `placed_insts`, `symmetry_pairs`, `local_left_ports`, `local_right_ports`, and routed `wire_segments`, but only `p7_annotate.py` serializes it to static SVG. | Dedicated `src/cktir_flow/export/rnl.py` serializes `PassSnapshot` geometry (exact `20px`-grid `(x, y)`, `D4` orientation `R0`/`MY`, ports, and orthogonal wire segments) into `RNL 0.4`-compatible SPICE+RNL (`*.rnl.sp`) importable by `analog-canvas` (`rnl core 0.6.0`). |
| **F2** | **No Registered `cktir.backends` Entry Point for Flow-Layout RNL Export** | `pyproject.toml` (L45–46): currently registers only `[project.entry-points."cktir.schematic_compilers"]` (`flow = "cktir_flow:FlowSchematicCompiler"`). Running `cktir netlist -b rnl` still uses `cktir`'s legacy `120px` grid instead of `cktir-flow`'s solved layout. | Register `flow-rnl = "cktir_flow.export.rnl:FlowRnlBackend"` under `[project.entry-points."cktir.backends"]`, enabling one-command `cktir materialize -b flow-rnl design.ckt.json -o out/` with full `cktir-flow` placement and wire geometry. |
| **F3** | **No Direct Visual-Preserving Portable Project JSON Exporter** | `src/cktir_flow/` has no JSON scene serializer mapping `PassSnapshot` symbols, pin anchors, and orthogonal polylines to an editable canvas document structure. | Optional `src/cktir_flow/export/canvas_json.py` (clean-room serializer) maps `PassSnapshot` instances, pin-to-net bindings, and orthogonal wire polylines to a portable JSON bundle (with explicit symbol-ID mapping table and zero AGPL code), verified by schema & connectivity checks. |

---

## 3. Execution Matrix (Dependencies, Risk & Budget)

| PR | Target Ver. | Fixes | Depends On | Parallelizable With | Est. Net LOC in `src/cktir_flow/` | Risk | CI Impact |
|---|---|---|---|---|---|---|---|
| **PR-F1** | `v0.2.0` | F1, F2 | None (enhances with `cktir` PR-AC1) | `cktir` PR-AC1 | `+220` | Low (pure serializer + backend plugin) | `< +2s` |
| **PR-F2** | `v0.3.0` | F3 | PR-F1 | `cktir` PR-AC2 | `+280` | Medium (symbol-ID & coordinate-origin mapping) | `< +2s` |

---

## 4. Sequenced PR Specifications

### PR-F1 (`v0.2.0`): `FlowRnlBackend` (`flow-rnl`) — Export `PassSnapshot` Geometry to SPICE+RNL
- **Fixes Gaps:** `F1`, `F2`
- **Target Files:**
  - `src/cktir_flow/export/__init__.py`
  - `src/cktir_flow/export/rnl.py`
  - `pyproject.toml` (add `[project.entry-points."cktir.backends"]` `flow-rnl`)
  - `tests/test_export_rnl.py`
- **Interface & Schema Contracts:**
  - `export_snapshot_rnl(design: Design, *, solver: str = "flow", include_wires: bool = True) -> str`
  - `class FlowRnlBackend`:
    - `name = "flow-rnl"`
    - `emit_netlist(self, design: Design) -> str`
    - `materialize(self, design: Design, out_dir: Path) -> list[Path]` (writes `<root>.rnl.sp`)
  - Emits:
    - `*# @VERSION("0.4")` and `*# @GENERATOR("cktir-flow")`
    - Valid structural SPICE via `cktir.backend.SpiceBackend().emit_netlist(design)`
    - `*# @CELL("<mod>")` blocks containing exact `PassSnapshot` `@PLACE("<ref>", x=..., y=..., orient="R0"|"MY", role="...")` for every device & instance, plus optional `*# @WIRE(x1=..., y1=..., x2=..., y2=...)` orthogonal segments from `snapshot.wire_segments`.
- **Concrete Implementation Steps:**
  1. Extract `(cx, cy)` centers and `D4` orientation (`MY` for right-side `SymmetryPair` members / mirrored banks, `R0` otherwise) deterministically from `PassSnapshot.placed_devs`, `PassSnapshot.placed_insts`, and `PassSnapshot.symmetry_pairs`.
  2. Delegate structural SPICE generation to `cktir.backend.SpiceBackend` (or `RNLBackend.emit_netlist(..., placements=...)` once `cktir` PR-AC1 lands) so netlist semantics stay single-source-of-truth.
  3. Register `flow-rnl` in `pyproject.toml` under `[project.entry-points."cktir.backends"]`.
  4. Add `tests/test_export_rnl.py` validating:
     - `cktir info` lists `flow-rnl` under `Registered backends`.
     - Every device in `benchmarks/analog_ip/` (`01_five_t_ota`, `04_folded_cascode_ota`, `08_bandgap_ref`) and `benchmarks/sar_adc/` (`strongarm_comp`, `cdac_array_8b`, `sar_adc_top`) receives a non-overlapping integer-grid `@PLACE` coordinate matching `PassSnapshot`.
     - Re-importing the generated `.rnl.sp` into `cktir.import_spice_text()` passes 1-WL `cktir.check_svs(design, reimported).equivalent is True`.
- **Non-Goals & Compatibility Guardrails:**
  - Do NOT alter `FlowSchematicCompiler.compile()` SVG output or any Layer A–D benchmark scores.
  - Do NOT add Node.js or external runtime dependencies.
- **Risk & Mitigation:**
  - **Risk:** Coordinate-axis convention mismatch (SVG Y-down vs. schematic editor Y-up) may invert circuits vertically upon import.
  - **Mitigation:** Expose `invert_y: bool = False` option with documented grid origin normalization (`min_x=0, min_y=0`) and verify orientation against a reference diff-pair fixture.
- **Verification Commands & Definition of Done:**
  ```bash
  ruff check src tests
  cktir info | grep -q "flow-rnl"
  pytest -q tests/test_export_rnl.py
  pytest -q
  ```
  - `100%` of tested benchmarks export valid SPICE+RNL with `0` duplicate/overlapping `@PLACE` anchors and `100%` 1-WL SVS roundtrip equivalence.

---

### PR-F2 (`v0.3.0`): Clean-Room Portable Canvas JSON Exporter (`flow-canvas`)
- **Fixes Gap:** `F3`
- **Target Files:**
  - `src/cktir_flow/export/canvas_json.py`
  - `tests/test_export_canvas_json.py`
- **Interface & Schema Contracts:**
  - `export_snapshot_canvas_json(module: Module, snapshot: PassSnapshot, *, symbol_map: Mapping[str, str] | None = None) -> dict[str, Any]`
  - Emits a self-contained, deterministic JSON document mapping `cktir` primitives (`nmos`, `pmos`, `res`, `cap`, `ind`, `diode`, `npn`, `pnp`, `vsrc`, `isrc`) to configurable external symbol IDs, carrying instance positions, `D4` orientations, parameter values, pin-to-net bindings, and orthogonal wire polylines.
- **Non-Goals & Compatibility Guardrails:**
  - Strictly clean-room JSON generation based on public format documentation; **zero** copied code, symbol artwork assets, or `AGPL-3.0` files from `cascode-ai/analog-canvas`.
- **Verification Commands & Definition of Done:**
  ```bash
  ruff check src tests
  pytest -q tests/test_export_canvas_json.py
  ```
  - Deterministic byte-identical JSON output across repeated runs; 100% of `PassSnapshot` devices, instances, and routed nets accounted for with zero dropped pins.

---

## 5. Quantitative Acceptance Dashboard

| Metric | Current Baseline (`main@41088af`) | Target After `PR-F1 – PR-F2` |
|---|---|---|
| **Editable Format Exports from `PassSnapshot`** | `0` (read-only SVG only) | `2` (`flow-rnl` SPICE+RNL + `flow-canvas` Portable JSON) |
| **SVS Roundtrip Equivalence (`flow-rnl` → `cktir`)** | N/A | `100%` across `analog_ip` & `sar_adc` suites |
| **Existing 23-Benchmark SVG Hard Gates & Scores** | `23/23` passing | Zero regression (`23/23` unchanged) |
| **License & Runtime Purity** | `Apache-2.0`, Python-only | Unchanged (`Apache-2.0`, `0` Node.js / `0` AGPL code) |
