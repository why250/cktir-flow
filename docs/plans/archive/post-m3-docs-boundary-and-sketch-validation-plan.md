# Post-M3 Plan: Entry-Doc Sync, Dual-Engine/MCP Boundary Freeze & Sketch Visual Sign-Off

- **Status:** `Completed (Archived)`
- **PR Classification:** `Milestone` (Plan Gate — plan-only PR)
- **Target Repository & Compatibility:** `why250/cktir-flow` (`v0.28.0`, `cktir>=4.1.0`, `API_VERSION == 2`; zero changes required in `why250/cktir` or `why250/cktir-eda`)
- **Pinned Baselines (verified `2026-12-24`):**
  - `why250/cktir-flow`: `origin/main@511cb02a80d4` (`v0.28.0`, post-PRs `#148`–`#168`; `100` modules in `src/cktir_flow/`, `25,984 / 26,250` raw LOC [`266` LOC headroom]; max module `536 / 560` soft LOC).
  - `why250/cktir`: `origin/main@071eb0d81aa0` (`v6.0.0`, `API_VERSION == 2`).
- **Workflow Revision:** `why250/cktir@071eb0d81aa0` (`docs/development-workflow.md`, `docs/improvement-plan-template.md`)
- **Related Docs:** [`README.md`](../../README.md), [`docs/architecture.md`](../architecture.md), [`docs/cli-and-exports.md`](../cli-and-exports.md), [`docs/papers/relational-schematic-sketch-and-microkernel-charter.md`](../papers/relational-schematic-sketch-and-microkernel-charter.md).

> **Objective:** Eliminate post-M3 entry-documentation contradictions (`README.md`, `docs/architecture.md`, `docs/cli-and-exports.md`), archive the 6 completed plans in `docs/plans/`, codify an explicit **Dual-Engine (`P1–P7` vs. `sketch/`) & Dual-MCP (`cktir mcp` vs. `cktir-flow mcp`)** convergence and ownership contract with automated hygiene guards, and run an empirical visual sign-off baseline for `sketch/` against human golden and `analog-canvas` references before opening any new compiler feature tracks under the tight `266`-LOC headroom.

---

## 1. Code-Audited Gaps & Non-Goals

### 1.1 Code-Audited Gaps (Verified on `origin/main@511cb02a80d4`)

| ID | Gap Area | Current Code / Doc Evidence (`file:line`) | Target Production Standard |
| :--- | :--- | :--- | :--- |
| **G1** | Retired ordinal-plan CLI/API claims & stale counts in `README.md` | `README.md` L9, L88–L106, L141, L158 still advertise retired `semantic-layout-plan-v1..v3`, removed CLI flags (`--plan`, `--strict-plan`, `--no-auto-plan`, `--plan-dir`), and deleted `scripts/generate_semantic_plan.py` (all removed in PR `#163`), directly contradicting `README.md` L182. `README.md` L25 still reports `96` files (actual: `100` files in `src/cktir_flow/`). GitHub repository `description` is unset (`None`). | `README.md` documents only live interfaces (`--sketch`, `--geom`, `--save-lock`, `--use-cktir-semantics`, `cktir-flow mcp`), reflects the verified `100`-file / `<= 26,250` LOC baseline, and GitHub repo `description` matches `pyproject.toml`. |
| **G2** | Outdated architecture references & missing Dual-Engine / Dual-MCP boundary contract | `docs/architecture.md` L9–L11, L32, L36 still list deleted Ring-1 ordinal-plan modules (`p4_semantic.py`, `semantic_plan.py`, `semantic_plan_io.py`, `plan_*`, `rulebook.py`, `legalizer.py`) and describe Ring-3 exporters (`export/rnl.py`, `canvas_json.py`, `eda_source_v3.py`, migrated in PR `#126`) as `staged for migration`. Neither `docs/architecture.md` nor `docs/cli-and-exports.md` defines the default selection policy between `P1–P7` ($20\mathbb{Z}^2$) and `sketch/` ($10\mathbb{Z}^2$) or the tool-ownership split between `cktir mcp` and `cktir-flow mcp` (`src/cktir_flow/sketch/mcp_server.py:L63-L68`). | `docs/architecture.md` and `docs/cli-and-exports.md` accurately reflect post-M3 modules and Ring-3 completion, and include an explicit **Dual-Engine & Dual-MCP Responsibility and Convergence Matrix** freezing parallel feature sprawl across both engines. |
| **G3** | Completed plan backlog & missing stale-doc regression guard | 6 completed plans remain unarchived in `docs/plans/`: `architecture-boundary-freeze-and-slimming-plan.md`, `pr-triptych-visual-diff-and-vlm-critic-plan.md`, `real-world-semantics-closed-loop-plan.md`, `relational-sketch-microkernel-plan.md`, `sketch-m2-live-llm-and-cli-plan.md`, and `sketch-m3-hierarchy-retirement-and-mcp-plan.md`. `tests/test_pr5_tooling_and_docs_hygiene.py` does not fail on retired symbol/flag references in entry docs. | All 6 completed plans are moved to `docs/plans/archive/`; `tests/test_pr5_tooling_and_docs_hygiene.py` enforces zero references to removed flags/scripts/modules (`--strict-plan`, `generate_semantic_plan.py`, `p4_semantic.py`, `staged for migration`) in `README.md` and `docs/architecture.md`. |
| **G4** | Empirical visual sign-off needed before next compiler feature track | M1–M3 landed `sketch/` and evaluation scripts (`scripts/eval_sketch_live_benchmark.py`, `scripts/visual_diff_check.py`), leaving only `266` raw LOC of unified headroom (`25,984 / 26,250`). No post-M3 visual benchmark report compares `sketch/` side-by-side against `P1–P7`, human golden schematics, and `analog-canvas` references to prioritize the next high-leverage visual defects. | Execute the 8-circuit live sketch benchmark + non-blind side-by-side visual comparison (`P1–P7` vs. `sketch/` vs. human golden / `analog-canvas`), record verified baseline metrics and top visual failure clusters, and gate any new compiler feature PR on those empirical findings. |

### 1.2 Non-Goals

- **Zero `src/cktir_flow/` production LOC growth:** This milestone adds `0` raw LOC to `src/cktir_flow/` (preserving `25,984 / 26,250` raw LOC and `100` modules).
- **Zero changes to `why250/cktir` or `why250/cktir-eda`.**
- **Zero new `P1–P7` or `sketch/` layout/routing heuristics** until `PR-C3` empirical visual sign-off identifies verified `min_support >= 3` (or `>= 2` Four-Axiom critic) defect clusters.
- **Zero held-out blind-set leakage:** All visual comparisons in `PR-C3` use non-blind circuits only (`heldout=49` remains strictly aggregate-only).

---

## 2. Hard Invariants & LOC Budget

1. **Zero Core Code Bloat:** `src/cktir_flow/` remains `<= 25,984 / 26,250` raw LOC across `100` modules (`0` LOC delta), with every module `<= 560` soft / `600` hard LOC.
2. **English-Only Repo Hygiene:** All docs, comments, commit messages, and PR descriptions are strictly in English.
3. **Host Compatibility Unchanged:** `cktir>=4.1.0` and `API_VERSION == 2` remain untouched; `ruff check src tests scripts` and `pytest -n auto -q -rs` pass green across all CI legs.
4. **Dual-Engine & Dual-MCP Contract Clarity:**
   - **`P1–P7` ($20\mathbb{Z}^2$):** Default deterministic zero-LLM compiler behind `cktir render --compiler flow` and `compile_geometry()` (`ModuleGeometryPlan v1`); maintained for hard-gate/SVS reliability and 20-module real-world semantics ratchets; no new topology-specific `p4_*` files.
   - **`sketch/` ($10\mathbb{Z}^2$):** Opt-in relational micro-kernel (`--sketch` / `--geom` / `--save-lock` / `cktir-flow mcp`) for LLM/agent-driven interactive placement, constructive invariant guarding, and `<20ms` lockfile rendering.
   - **MCP Split:** `cktir mcp` owns circuit IR authoring, ERC, `ngspice`/`Xyce` simulation, PVT/MC sizing, SVS, and single-shot `cktir_render_svg`; `cktir-flow mcp` owns strictly the 6 stateful schematic-canvas tools (`load_circuit`, `compile_and_guard`, `move_labels`, `render_svg`, `save_lockfile`, `get_prompt_contract`) for iterative visual layout refinement.

---

## 3. Parallel-First Wave DAG & Disjoint Write-Set Matrix

```mermaid
flowchart TD
    W1A["Wave 1A: PR-C1<br/>Fix README stale CLI/plan sections<br/>Archive 6 completed plans · Hygiene guard · Repo description"]
    W1B["Wave 1B: PR-C2<br/>Sync docs/architecture.md & docs/cli-and-exports.md<br/>Codify Dual-Engine & Dual-MCP Boundary Matrix"]
    W2["Wave 2: PR-C3<br/>Run 8-circuit sketch live benchmark & side-by-side visual sign-off<br/>Record verified baseline metrics & prioritize next visual defect clusters"]

    W1A --> W2
    W1B --> W2
```

| Wave | PR | Branch | Fixes | Depends On | Parallel With | Allowed Write-Set (Disjoint Within Wave) | `src/` LOC Delta | Risk | CI Impact |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| **Wave 1A** | **PR-C1** | `docs/post-m3-readme-and-archive-cleanup` | `G1`, `G3` | `origin/main@511cb02a80d4` | `PR-C2` | `README.md`, `docs/plans/*.md` (git mv to `docs/plans/archive/`), `tests/test_pr5_tooling_and_docs_hygiene.py` (+ GitHub repo `description` API update) | `0` | Low | `0s` |
| **Wave 1B** | **PR-C2** | `docs/dual-engine-and-mcp-boundary` | `G1`, `G2` | `origin/main@511cb02a80d4` | `PR-C1` | `docs/architecture.md`, `docs/cli-and-exports.md` | `0` | Low | `0s` |
| **Wave 2** | **PR-C3** | `bench/sketch-visual-signoff-baseline` | `G4` | `PR-C1`, `PR-C2` | None | `README.md` (benchmark table update only), `docs/plans/post-m3-docs-boundary-and-sketch-validation-plan.md` (status & empirical results appendix, then archive) | `0` | Low | `0s` |

---

## 4. Detailed Track Specifications

### PR-C1 (`Wave 1A`, parallel with `PR-C2`): `README.md` Sync, Plan Archival & Stale-Doc Guard
- **Fixes Gaps:** `G1`, `G3`
- **Concrete Steps:**
  1. Update `README.md`:
     - Replace retired `semantic-layout-plan-v1..v3` mentions at L9, L88–L106, L141, and L158 with the live workflow: `cktir.semantics` (`--use-cktir-semantics`) for deterministic `P1–P7` flow, plus `--sketch` / `--geom` / `--save-lock`, `scripts/synthesize_sketch.py`, and `cktir-flow mcp` for the $10\mathbb{Z}^2$ relational sketch micro-kernel.
     - Update L25 file count from `96` to `100` files (`<= 26,250` unified raw LOC ceiling).
     - Remove all references to deleted CLI flags (`--plan`, `--strict-plan`, `--no-auto-plan`, `--plan-dir`) and deleted `scripts/generate_semantic_plan.py`.
  2. Archive all 6 completed plans from `docs/plans/` into `docs/plans/archive/` via `git mv`:
     - `architecture-boundary-freeze-and-slimming-plan.md`
     - `pr-triptych-visual-diff-and-vlm-critic-plan.md`
     - `real-world-semantics-closed-loop-plan.md`
     - `relational-sketch-microkernel-plan.md`
     - `sketch-m2-live-llm-and-cli-plan.md`
     - `sketch-m3-hierarchy-retirement-and-mcp-plan.md`
  3. Extend `tests/test_pr5_tooling_and_docs_hygiene.py` with a fast static test asserting that `README.md` and `docs/architecture.md` do not contain removed CLI flags or retired module/script references (`--strict-plan`, `--no-auto-plan`, `generate_semantic_plan.py`, `p4_semantic.py`, `semantic_plan.py`, `staged for migration`).
  4. Set the GitHub repository `description` field to match `pyproject.toml` (`Industrial-grade deterministic schematic compiler plugin for CktIR (Box IR, P1–P7 pipeline, MILP alignment, negotiated orthogonal routing, and 10*Z^2 relational sketch micro-kernel)`).

### PR-C2 (`Wave 1B`, parallel with `PR-C1`): Architecture & CLI Boundary Alignment
- **Fixes Gaps:** `G1`, `G2`
- **Concrete Steps:**
  1. Update `docs/architecture.md`:
     - Remove deleted ordinal-plan modules (`p4_semantic`, `semantic_plan*`, `plan_*`, `rulebook`, `legalizer`) from L9, L10, L32, and L36; list `sketch/*` explicitly under Ring 1.
     - Update L11 (Ring 3) to reflect that `export/rnl.py`, `export/canvas_json.py`, and `export/eda_source_v3.py` have **completed migration** to `why250/cktir-eda` (`>=0.5.0`, PR `#126`), with only lazy forwarding shims remaining in `src/cktir_flow/export/__init__.py`.
     - Add a concise **Dual-Engine (`P1–P7` vs. `sketch/`) & Dual-MCP (`cktir mcp` vs. `cktir-flow mcp`) Boundary & Convergence Policy** table defining default entry points, grid/audit contracts, MCP tool ownership, and the rule that parallel feature expansion across both engines is frozen pending empirical visual sign-off.
  2. Update `docs/cli-and-exports.md` to ensure CLI flags match `src/cktir_flow/cli.py` (`--geom`, `--sketch`, `--save-lock`, `--use-cktir-semantics`, `cktir-flow mcp`) with zero retired `--plan` flags.

### PR-C3 (`Wave 2`, after `PR-C1` + `PR-C2`): Empirical Visual Sign-Off Baseline for `sketch/`
- **Fixes Gap:** `G4`
- **Concrete Steps:**
  1. Run the 8-circuit live sketch benchmark (`scripts/eval_sketch_live_benchmark.py`) and triptych visual diff (`scripts/visual_diff_check.py`) on non-blind benchmark circuits (including side-by-side comparison against `P1–P7`, human golden references, and `analog-canvas` where available).
  2. Record verified pass rates, hard-gate/SVS parity, and the top ranked visual defect clusters (following the Four-Axiom 5-code taxonomy) in the benchmark summary and `README.md` benchmark table.
  3. Archive this plan to `docs/plans/archive/` once `PR-C1`–`PR-C3` are complete and use the ranked empirical clusters to scope the next single-focus compiler Milestone Plan PR.

---

## 5. Verification Commands & Acceptance Criteria

```bash
# L1: lint, unit & docs hygiene
ruff check src tests scripts
pytest -n auto -q -rs
pytest -q tests/test_pr5_tooling_and_docs_hygiene.py tests/test_packaging_hygiene.py

# L2: verify zero stale references in entry docs
python3 -c '
from pathlib import Path
for p in ("README.md", "docs/architecture.md", "docs/cli-and-exports.md"):
    txt = Path(p).read_text(encoding="utf-8")
    for bad in ("--strict-plan", "--no-auto-plan", "generate_semantic_plan.py", "p4_semantic.py", "staged for migration"):
        assert bad not in txt, f"Stale ref {bad!r} in {p}"
print("DOCS HYGIENE OK")
'
```

| Acceptance Criterion | Baseline (`511cb02a80d4`) | Target After `PR-C1`–`PR-C3` |
| :--- | :--- | :--- |
| Stale retired-plan / Ring-3 refs in entry docs | `>= 10` stale refs across `README.md` & `docs/architecture.md` | **`0`** (guarded by `tests/test_pr5_tooling_and_docs_hygiene.py`) |
| Unarchived completed plans in `docs/plans/` | `6` completed plans | **`0`** (all archived in `docs/plans/archive/`) |
| Dual-Engine & Dual-MCP boundary documented | Missing | Explicit decision matrix in `docs/architecture.md` & `docs/cli-and-exports.md` |
| GitHub repository `description` | `None` | Populated and aligned with `pyproject.toml` |
| `src/cktir_flow/` raw LOC | `25,984 / 26,250` (`100` files) | **`25,984 / 26,250`** (`0` LOC growth) |
| Post-M3 `sketch/` empirical visual sign-off | Not recorded | Verified 8-circuit + side-by-side comparison metrics & ranked defect clusters recorded |

---

## 6. Empirical Visual Sign-Off Results (`PR-C3`, verified on `main@91fa708f`)

Executed `PYTHONPATH=.:src:../cktir/src python3 scripts/eval_sketch_live_benchmark.py --mode fixture --out-dir /tmp/pr_c3_bench` across all 8 non-blind circuits (`ahuja_ota_24dev`, `ota_5t`, `folded_cascode_ota`, `strongarm_comp`, `bandgap_startup`, `sg13g2_lc_vco_noind`, `sg13g2_loop_filter`, `sky130_ldo_hv18`) and visually inspected all 8 side-by-side triptych PNGs (`Legacy Auto` | `Legacy Semantics` | `Sketch`).

### 6.1 Quantitative Summary

| Circuit | Devices | First-Pass | Violations | `audit_svg_connectivity` | Area Util. | Lockfile Re-Render |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `ahuja_ota_24dev` | 24 | Yes | 0 | Pass | 0.123 | 11.95 ms |
| `ota_5t` | 5 | Yes | 0 | Pass | 0.139 | 1.11 ms |
| `folded_cascode_ota` | 6 | Yes | 0 | Pass | 0.182 | 1.41 ms |
| `strongarm_comp` | 7 | Yes | 0 | Pass | 0.154 | 1.98 ms |
| `bandgap_startup` | 5 | Yes | 0 | Pass | 0.135 | 1.09 ms |
| `sg13g2_lc_vco_noind` | 6 | Yes | 0 | Pass | 0.152 | 1.67 ms |
| `sg13g2_loop_filter` | 5 | Yes | 0 | Pass | 0.084 | 0.65 ms |
| `sky130_ldo_hv18` | 4 | Yes | 0 | Pass | 0.097 | 0.68 ms |
| **Aggregate (`8/8`)** | **62** | **`100.0%`** | **`0`** | **`8/8` Pass** | **0.084–0.182** | **`max 11.95 ms (<20 ms)`** |

### 6.2 Ranked Visual Defect Clusters (Next Compiler Milestone Input)

1. **`LABEL_OVERLAP` / Inner-Channel Text Collision (`support = 3/8`: `strongarm_comp`, `ahuja_ota_24dev`, `sg13g2_lc_vco_noind`):** Tight inner-branch net/device labels (`v_on` touching the right drain-source wire in `strongarm_comp`; `M_1`/`M_2` colliding in the center of `ahuja_ota_24dev` and `C_C 3.3pF` / `C_BP 5pF` sitting on wires). Highest-leverage target for deterministic label-box collision avoidance in `sketch/render_svg.py`.
2. **`PORT_STUB_MISSING` / Omitted Output Port Terminals (`support = 3/8`: `ota_5t`, `bandgap_startup`, `sky130_ldo_hv18`):** Input/bias ports render hollow `port-terminal` circles, whereas output/feedback ports (`vout`, `vbg`, `vfb`) are omitted when not explicitly declared as `StubSpec` entries. Candidate for an opt-in coverage guard or auto-stub synthesis in `sketch/`.
3. **BJT Tie-Tail Polish (`support = 1/8`: `bandgap_startup`):** Diode-connected BJT base-collector tie lines extend slightly below ground symbols with open vertical tails; track as secondary polish under `sketch/` symbol routing.
