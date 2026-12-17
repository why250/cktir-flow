# AGENTS.md — `why250/cktir-flow`

## Shared development workflow

Follow the canonical ecosystem workflow in [`why250/cktir/docs/development-workflow.md`](https://github.com/why250/cktir/blob/main/docs/development-workflow.md) (pin the exact `why250/cktir@<SHA>` in every Milestone plan and PR). Do not duplicate policy rules here.

- All in-repository docs, plans, code comments, commit messages, and PR descriptions must be written in English only.
- Classify every PR (`Docs`, `Patch`, `Milestone`, `Release`, or `P0 Hotfix`) before editing.
- Never use `--no-verify`, never force-push shared branches, and never consider a PR complete until all required GitHub Actions CI jobs pass green on the pushed head.

## Repository scope & hard guardrails

- **Role**: Deterministic schematic layout engine, motif/rulebook compiler, schematic audits, Golden evaluation, and visual verification.
- **Runtime dependencies**: Keep core runtime dependencies minimal (`cktir>=4.1.0`; do not add unapproved heavy runtime dependencies).
- **Module size**: Keep every `src/cktir_flow/**/*.py` within `<= 560` soft / `600` hard raw LOC.
- **License & data boundary**: Apache-2.0 clean Git repository. Never vendor CC0-1.0 golden circuits (`why250/cktir-golden-schematics`) or external datasets into this repo.
- **Anti-patch discipline**: Never special-case benchmark circuit IDs, filenames, or exact device counts. Correctness fixes need 1 invariant violation + control + counterexample; heuristic changes need `min_support >= 3` distinct calibration circuits.
- **Blind-set isolation**: Never paste held-out circuit IDs, individual results, or images from `cktir-golden-schematics` (`heldout=49`) into implementation conversations or public PRs. Run blind evaluations via summary-only output or an isolated CI workflow.

## Contract-bearing non-code files

Changes to the following paths are never Docs-only and must run their contract and CI checks:

- `docs/semantic-layout-plan-prompt.md` (requires `python scripts/build_semantic_prompt.py --check`)
- `src/cktir_flow/data/*.json`
- `pyproject.toml` (version, `cktir` compatibility bound, 5 entry points)
- `.github/workflows/**`

## Local verification commands

- **L1 (lint, unit & prompt sync)**:
  - `ruff check src tests scripts`
  - `python scripts/build_semantic_prompt.py --check`
  - `pytest -n 2 -q -rs`
- **L2 / L3 (host bridge & SAR12 strict audit)**:
  - `CKTIR_REQUIRE_FLOW_BRIDGES=1 pytest -q -rs ./_cktir_host/tests/test_flow_bridge_integration.py`
  - `python ./_cktir_host/benchmarks/external_pdk/audit_sar12_top.py --compiler flow --strict --out /tmp/sar12_top_flow`
- **L4 (blind held-out evaluation)**:
  - Run against the frozen `why250/cktir-golden-schematics` held-out split via aggregate-only output; when both layout and scoring change, report the full 2x2 matrix (A/B/C/D).
- **Visual sign-off**:
  - For any drawing behavior change, provide paired images for largest improvement, worst regression (or smallest gain), and one seeded random non-blind circuit with metric and seed.
