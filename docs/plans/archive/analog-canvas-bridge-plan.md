# cktir-flow × Analog Canvas Geometry Bridge Plan (`v0.2.0 – v0.3.0`)

> **Baseline:** `main@41088af` (`25` Python files in `src/cktir_flow/`, `3,257` non-blank/non-comment LOC, `Apache-2.0`, host `cktir>=3.0.0`, `23/23` dual-pillar benchmarks integrated in CI).
> **Objective:** Export `cktir-flow`'s solved discrete-grid placement (`Λ = 20·Z²`), `D4` orientations, port anchors, and negotiated orthogonal wire segments from `PassSnapshot` into editable external formats consumable by **`cascode-ai/analog-canvas`** — starting with **SPICE+RNL (`0.4`/`0.6`)** and **Portable Canvas JSON** — establishing an *"Auto-Layout in `cktir-flow` → Interactive Human Polish in `analog-canvas` → SVS Verify in `cktir`"* pipeline with zero `AGPL-3.0` dependency contamination.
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
| **F3** | **No Direct Visual-Preserving Portable Project JSON Exporter** | `src/cktir_flow/` has no JSON scene serializer mapping `PassSnapshot` symbols, pin anchors, and orthogonal polylines to an editable canvas document structure. | Dedicated `src/cktir_flow/export/canvas_json.py` (clean-room serializer) maps `PassSnapshot` instances, pin-to-net bindings, and orthogonal wire polylines to a portable JSON bundle (with explicit symbol-ID mapping table and zero AGPL code), verified by schema & connectivity checks. |

---

## 3. Execution Matrix (Dependencies, Risk & Budget)

| PR | Target Ver. | Fixes | Status | Depends On | Parallelizable With | Risk | CI Impact |
|---|---|---|---|---|---|---|---|
| **PR-F1** | `v0.2.0` | F1, F2 | **Completed** (PR #7, `2e97ea1`) | None | `cktir` PR-AC1 | Low | `< +2s` |
| **PR-F2** | `v0.3.0` | F3 | **Completed** | PR-F1 | `cktir` PR-AC2 | Low | `< +2s` |

---

## 4. Sequenced PR Specifications

### PR-F1 (`v0.2.0`): `FlowRnlBackend` (`flow-rnl`) — Export `PassSnapshot` Geometry to SPICE+RNL *(Completed — PR #7)*
- **Fixes Gaps:** `F1`, `F2`
- **Implemented Files:**
  - `src/cktir_flow/export/__init__.py`
  - `src/cktir_flow/export/rnl.py` (`extract_snapshot_geometry`, `export_snapshot_rnl`, `FlowRnlBackend`)
  - `pyproject.toml` (`flow-rnl` entry point under `cktir.backends`)
  - `tests/test_export_rnl.py`
- **Verification Results:**
  - `100%` of tested Pillar 1 & Pillar 2 benchmarks export valid SPICE+RNL with `0` duplicate/overlapping `@PLACE` anchors and `100%` 1-WL SVS roundtrip equivalence (`31 passed`).

---

### PR-F2 (`v0.3.0`): Clean-Room Portable Canvas JSON Exporter (`flow-canvas`) *(Completed)*
- **Fixes Gap:** `F3`
- **Implemented Files:**
  - `src/cktir_flow/export/canvas_json.py` (`DEFAULT_SYMBOL_MAP`, `export_snapshot_canvas_json`, `export_design_canvas_json`, `FlowCanvasJsonBackend`)
  - `src/cktir_flow/export/__init__.py`, `src/cktir_flow/__init__.py`, `pyproject.toml` (`flow-canvas` entry point under `cktir.backends`)
  - `tests/test_export_canvas_json.py`
- **Verification Results:**
  - Deterministic byte-identical JSON output across repeated runs; 100% of `PassSnapshot` devices, hierarchical instances, pins, ports, and routed wires accounted for with zero dropped pins.

---

## 5. Quantitative Acceptance Dashboard

| Metric | Baseline (`main@41088af`) | Final After `PR-F1 – PR-F2` |
|---|---|---|
| **Editable Format Exports from `PassSnapshot`** | `0` (read-only SVG only) | `2` (`flow-rnl` SPICE+RNL + `flow-canvas` Portable JSON) |
| **SVS Roundtrip Equivalence (`flow-rnl` → `cktir`)** | N/A | `100%` across `analog_ip` & `sar_adc` suites |
| **Existing 23-Benchmark SVG Hard Gates & Scores** | `23/23` passing | Zero regression (`23/23` unchanged) |
| **License & Runtime Purity** | `Apache-2.0`, Python-only | Unchanged (`Apache-2.0`, `0` Node.js / `0` AGPL code) |
