# cktir-flow v0.22 Architecture Plan: `semantic-layout-plan-v1` & Hybrid LLM-Guided Deterministic Compilation

**Target Repository:** `why250/cktir-flow`
**Baseline Commit:** `main@85eefcb` (`v0.21.3`)
**Branch:** `feat/v022-semantic-layout-plan`

## 1. Verified Baseline (`main@85eefcb`, `v0.21.3`)

- **Codebase Hygiene:** `66` Python files under `src/cktir_flow/`, `16,083` raw lines (`0 > 560`, `0 > 600`; largest file `layer_c/router.py` at `548` lines).
- **Static Checks:** `ruff check src tests scripts` = `0` errors.
- **Motivating Benchmark (`ss2hsg8c7j`, 15-device PMOS-input differential OTA):**
  - Baseline `v0.21.3`: `Layout Score = 89.7`, `Total Wire = 6,530 px`, `Bends = 28`, `Area Util = 0.155`, `Cal Score = 75.84` (vs. Human Golden `78.33`); visual defects include `ISS` placed below `XM9/XM10` and `Vin1` routing above `VDD`.

## 2. Execution Matrix (D1 – D4)

| Phase | Target | Files | Core Mechanism |
| :--- | :--- | :--- | :--- |
| **D1** | Schema & Strict Validator | `src/cktir_flow/layer_b/semantic_plan.py` | `SEMANTIC_PLAN_SCHEMA = "semantic-layout-plan-v1"`, `SemanticDeviceSlot`, `SemanticLayoutPlan`, `SemanticPlanError`, `parse_semantic_plan` (schema/finite/coverage/slot-collision validation). |
| **D2** | P4 Compiler + Auto-Spacing & Hard-Gate Fallback | `src/cktir_flow/layer_b/p4_semantic.py`, `layer_b/p4_placement.py`, `layer_b/__init__.py`, `config.py` | Deterministic `GRID_UNIT=20` lattice mapping with automatic pitch stepping (`140 -> 160 -> ...`) on overlap, Layer D hard-gate verification + retry (`step=2`), and silent fallback to standard P4 (or `SemanticPlanError` under strict mode). |
| **D3** | CLI & API Entry Points | `src/cktir_flow/cli.py`, `compiler.py`, `__init__.py` | `cktir-flow render --plan plan.json [--strict-plan]`, `FlowSchematicCompiler.compile(..., semantic_plan=..., strict_semantic_plan=...)`, and `module.hints["semantic_plan"]`. |
| **D4** | Prompt Contract & Regression Suite | `docs/semantic-layout-plan-prompt.md`, `tests/test_v022_semantic_plan.py` | Copy-pasteable LLM System Prompt + 1-turn self-correction contract and comprehensive unit/CLI/determinism tests. |

## 3. Non-Goals & Guardrails

- Zero new runtime dependencies (`cktir`, `numpy`, `scipy`, `highspy` only; no LLM SDKs or network calls).
- Byte-for-byte identical output when no `semantic_plan` is supplied.
- Every `src/cktir_flow/**/*.py` file remains `<= 560` raw lines (`600` hard cap).
