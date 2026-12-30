# AGENTS.md — `why250/cktir-flow`

## Start here (status & shared workflows)

- **Tri-Repo Ultimate Mission:** Turn **pure netlist input** (LLM-generated or open-source) into human-readable, drillable, spec-verified real EDA projects ([`why250/cktir/docs/architecture.md#tri-repository-ultimate-mission-the-lean-proof-gap`](https://github.com/why250/cktir/blob/main/docs/architecture.md#tri-repository-ultimate-mission-the-lean-proof-gap); canonical 4-gate standard in [`why250/cktir-eda/docs/ACCEPTANCE_STANDARD.md`](https://github.com/why250/cktir-eda/blob/main/docs/ACCEPTANCE_STANDARD.md)). `cktir-flow` owns the deterministic geometry-layout layer in Post-M18 Maintenance Mode.
- **Active status & next Wave:** Read [`docs/ROADMAP.md`](docs/ROADMAP.md) first before scanning `docs/plans/archive/`.
- **Core serial workflow:** Follow [`why250/cktir/docs/development-workflow.md`](https://github.com/why250/cktir/blob/main/docs/development-workflow.md) (pin the exact `why250/cktir@<SHA>` in every Milestone plan and PR) for tightly-coupled single-core milestones.
- **Parallel Wave-DAG workflow:** For orthogonal multi-asset, multi-module, or cross-repo milestones, follow [`why250/cktir/docs/improvement-plan-template.md`](https://github.com/why250/cktir/blob/main/docs/improvement-plan-template.md) (`Wave 0` contract -> `Wave 1` concurrent Track PRs with disjoint file write-sets and per-track `+LOC` quotas -> `Wave 2` join). Use single-orchestrator execution (parallel read-only audits, automatic advancement of unblocked Waves, batched green PR summaries for maintainer merge approval).
- **Language & Git hygiene:**
  - All in-repository docs, plans, code comments, commit messages, and PR descriptions must be written in English only.
  - Classify every PR (`Docs`, `Patch`, `Milestone`, `Release`, or `P0 Hotfix`) before editing, and check open/recently merged PRs plus `main` to prevent duplicate or competing implementations.
  - Never use `--no-verify`, never force-push shared branches, and never consider a PR complete until all required GitHub Actions CI jobs pass green on the pushed head.

## Repository scope & hard guardrails

- **Role**: Deterministic schematic layout engine, $10\mathbb{Z}^2$ sketch compiler, MCP agentic workbench, schematic audits, Golden evaluation, and visual verification.
- **Runtime dependencies**: Keep core runtime dependencies minimal (`cktir>=6.0.0` only; do not add unapproved heavy runtime dependencies such as `numpy` or `highspy`).
- **Module size**: Keep `src/cktir_flow/` within `<= 10,000` raw LOC total, every `src/cktir_flow/sketch/*.py <= 500` raw LOC, and every `src/cktir_flow/**/*.py <= 560` soft / `600` hard raw LOC.
- **License & data boundary**: Apache-2.0 clean Git repository. Never vendor CC0-1.0 golden circuits (`why250/cktir-golden-schematics`), external SPICE netlists, or `AGPL-3.0-only` code/artwork into this repo.
- **Unified Human/VLM closed-loop & anti-patch discipline**: Treat human visual critiques and autonomous VLM critiques as the same Stage-1 input to the general compiler ratchet—zero circuit-specific patches. Never special-case benchmark circuit IDs, filenames, or exact device counts. Correctness fixes need 1 invariant violation + control + counterexample; heuristic changes need `min_support >= 3` distinct calibration circuits.
- **Post-M18 Maintenance Mode & Non-Competition Boundary**: Follow [`why250/cktir/docs/architecture.md#strategic-positioning-differentiation-and-anti-wheel-reinvention`](https://github.com/why250/cktir/blob/main/docs/architecture.md#strategic-positioning-differentiation-and-anti-wheel-reinvention). After M18 Wave 2B closes, keep `cktir-flow` in Maintenance Mode (<= 10% ecosystem effort: bug fixes, SVS/0-violation stability, and `cktir-eda` coordinate handoff). Do not open new aesthetic-parity milestones (`M19+`) competing with `analog-canvas` on interactive canvas UX or publication-grade typesetting.
- **Blind-set isolation**: Never paste held-out circuit IDs, individual results, or images from `cktir-golden-schematics` (`heldout=49`) into implementation conversations or public PRs. Run blind evaluations via summary-only output or an isolated CI workflow.

## Contract-bearing non-code files

Changes to the following paths are never Docs-only and must run their contract and CI checks:

- `pyproject.toml` (version, `cktir>=6.0.0` compatibility bound, entry points)
- `.github/workflows/**`
- `benchmarks/sketch_sg13g2/**` and `benchmarks/sketch_serdes_sky130/**` (must pass Pages lockfile guards)

## Local verification commands

- **L1 (lint, unit, Pages lockfile guard & prompt sync)**:
  - `ruff check src tests scripts`
  - `pytest -n 2 -q -rs`
- **L2 / L3 (host bridge & SAR12 strict audit)**:
  - `CKTIR_REQUIRE_FLOW_BRIDGES=1 pytest -q -rs ./_cktir_host/tests/test_flow_bridge_integration.py`
  - `python ./_cktir_host/benchmarks/external_pdk/audit_sar12_top.py --compiler flow --strict --out /tmp/sar12_top_flow`
- **L4 (blind held-out evaluation)**:
  - Run against the frozen `why250/cktir-golden-schematics` held-out split via aggregate-only output; when both layout and scoring change, report the full 2x2 matrix (A/B/C/D).
- **Visual sign-off**:
  - For any drawing behavior change, provide paired non-blind images for largest improvement, worst regression (or smallest gain), and one seeded random non-blind circuit with metric and seed.
