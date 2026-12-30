# `cktir-flow` Active Roadmap & Ecosystem Alignment

> **Single-page status truth** for humans and agents. Historical plans live in [`docs/plans/archive/`](plans/archive/); active milestone plans live in [`docs/plans/`](plans/).

- **Last updated:** `2026-12-27`
- **Current `main` baseline:** `cktir-flow` `v0.30.0` + Milestone `M18` (`#231`–`#239`)
- **Core footprint:** `42` files, `9,284 / 10,000` raw LOC (`716` headroom; `guard.py` `487/500`, `cli.py` `505/560`, `mcp_server.py` `372/430`, `agent_loop.py` `240/280`)
- **Runtime dependencies:** `["cktir>=6.0.0"]` only (zero `numpy`, zero `highspy`)

## 1. Latest Completed Milestone (`M18` — Textbook Compaction, Low-Crossing Routing & Semantic VLM)

Plan Gate (archived): [`docs/plans/archive/sketch-m18-textbook-compaction-low-crossing-and-semantic-vlm-plan.md`](plans/archive/sketch-m18-textbook-compaction-low-crossing-and-semantic-vlm-plan.md) (`#231`, merged & archived). Sign-Off Report: [`docs/reports/m18_live_parity_summary.json`](reports/m18_live_parity_summary.json).

| Wave | PR | Gaps | Status | Scope (Disjoint Within Wave) | `+LOC` Quota / Target |
|---|---|---|---|---|---|
| **Wave 0** | **PR-0 (`#231`)** | Contracts | Merged | Freeze M18 Wave-DAG contracts, write-sets, and handoff packets | `0` (`9,542`) |
| **Wave 1A** | **PR-1A (`#232`)** | `G1` | Merged | Reclaim `>= 650` raw LOC from `layer_d/` into `scripts/_common/` (**merges FIRST**) | `<= -650` (`<= 8,892`) |
| **Wave 1B** | **PR-1B (`#233`)** | `G2` | Merged | Add `sketch/compact.py` + `test_sketch_m18_compact.py` | `<= +280` (`util >= 0.28`, `AR <= 2.8`) |
| **Wave 1C** | **PR-1C (`#234`)** | `G3` | Merged | Crossing-aware `auto_net` ordering, corridor detour & bounded R&R | `<= +140` (crossings `<= 52`, `-60%`) |
| **Wave 1D** | **PR-1D (`#235`)** | `G4A` | Merged | Turn-0 `seed_skeleton` (`priors.py`) + `sketch/semantic_ops.py` (callback-decoupled) | `<= +280` (`6` semantic actions) |
| **Wave 1E** | **PR-1E (`#236`)** | `G5A` | Merged | Clean-room `razavi_parity` (`8` circuits) harness + `--no-seed-skeleton` | `0` (`scripts/` + `tests/` only) |
| **Wave 2A** | **PR-2A (`#237`)** | `G4B` | Merged | Exclusive shared-hub join: `sketch/__init__.py`, `mcp_server.py` (#10/#11), `agent_loop.py`, prompt | `<= +120` (`<= 9,712 / 10,000`) |
| **Wave 2B** | **PR-2B (`#239`)** | `G5B` | Merged | Live `analog12plus` `9/9 (100%)` sign-off (`max_AR 5.321 -> 4.298`, `BANDGAP_REF` X `21 -> 1`, `CHARGE_PUMP` X `8 -> 2`), `razavi_parity` `8/8` offline + `razavi_01` live `pass@1`, plan archive & closure | `0` (`9,284 / 10,000`) |


## 1A. Post-M18 Maintenance Mode Policy

> **Shared Tri-Repo Mission:** Turn pure netlist input (LLM-generated or open-source) into real native EDA projects that human engineers can read, drill down, and verify against real PDK business specs ([`why250/cktir/docs/architecture.md`](https://github.com/why250/cktir/blob/main/docs/architecture.md#tri-repository-ultimate-mission-the-lean-proof-gap); 4-gate acceptance & benchmark rubric in [`why250/cktir-eda/docs/ACCEPTANCE_STANDARD.md`](https://github.com/why250/cktir-eda/blob/main/docs/ACCEPTANCE_STANDARD.md)). `cktir-flow` serves this mission as the frozen, deterministic geometry-layout kernel.

Per [`why250/cktir/docs/architecture.md#strategic-positioning-differentiation-and-anti-wheel-reinvention`](https://github.com/why250/cktir/blob/main/docs/architecture.md#strategic-positioning-differentiation-and-anti-wheel-reinvention), **`M18` is the final feature-expansion milestone for `cktir-flow`**. Upon Wave 2B closure:

- **In scope (Maintenance Mode, <= 10% ecosystem effort):** Bug fixes, SVS/0-violation correctness regressions, host `cktir` compatibility updates, and clean coordinate handoff for `cktir-eda`.
- **Out of scope (Frozen):** New aesthetic/typesetting milestones (`M19+`), chasing `analog-canvas` visual parity, or expanding interactive canvas UX. Primary ecosystem investment shifts to `why250/cktir` (Semantic IR & electrical Verifier) and `why250/cktir-eda` (real-world de-gauging, cross-PDK migration & external tool bridges).
- **Downstream Phase 1 & CI Freeze Guard:** Downstream Xschem usability (`XschemBackend` Gates `G1`–`G5`) and optional external `analog-canvas` `.icproj.json -> ModuleGeometryPlan v2` coordinate ingestion live in [`why250/cktir-eda/docs/ROADMAP.md`](https://github.com/why250/cktir-eda/blob/main/docs/ROADMAP.md). The Post-M18 freeze (`src/cktir_flow/sketch/*.py` module set and no active `M19+` plans under `docs/plans/`) is enforced by `tests/test_packaging_hygiene.py`.

## 2. Latest Completed Milestone (`M17` — Final Convergence of `M13`–`M17`)

Plan Gate (archived): [`docs/plans/archive/sketch-m17-resynthesis-and-live-llm-signoff-plan.md`](plans/archive/sketch-m17-resynthesis-and-live-llm-signoff-plan.md) (`#223`, merged).

| Wave | Track / Slice | Status | Scope | Allowed Write-Set (Disjoint) |
|---|---|---|---|---|
| **Wave 0** | Plan Gate (`#223`) | Merged | Lock M17 acceptance criteria, schemas, and asset inventories | `docs/plans/sketch-m17-*.md` |
| **Wave 1A** | Slice 1 (`#224`) | Merged | Remove `_PRE_M17_TIER1_STUB_COUNTS`; `12/12` touchstones & `8/8` core fixtures on continuous Tier-1 routing | `scripts/eval_sketch_touchstones.py`, `tests/test_sketch_live_benchmark.py`, archive M16 plan |
| **Wave 1B** | Slice 2 (`#225`) | Merged | Re-synthesize `8/8` SG13G2 modules (incl. 53-dev `BANDGAP_REF`) with paired `*.sketch.json` + `*.geom.json` | `benchmarks/sketch_sg13g2/*`, `scripts/_common/sg13g2_sketch_specs.py` |
| **Wave 1C** | Slice 3 (`#227`) | Merged | Re-synthesize `12/12` SKY130 SerDes modules with virtual CMOS folding + strict `--strict` continuity | `benchmarks/sketch_serdes_sky130/*`, `scripts/eval_sketch_serdes_sky130.py`, `tests/test_sketch_serdes_sky130.py` |
| **Wave 2** | Slice 4 (`#228`, `G4` + `G5`) | Merged (`#228`; `gemini-4-helium MEDIUM`: `8/9` / `88.9%` pass, `100%` Tier-1 routed) | `analog12plus` (`12–53` dev) live frontier LLM/VLM sign-off ([`m17_live_helium_summary.json`](reports/m17_live_helium_summary.json)), zero-CDN Pages refresh, `ROADMAP`/`CHANGELOG` closure, `cktir-eda` Pages follow-up | `scripts/eval_sketch_live_benchmark.py`, `scripts/_common/llm_client.py`, `scripts/build_pages_showcase.py`, `docs/reports/m17_live_helium_summary.json`, `docs/ROADMAP.md`, `CHANGELOG.md` |

## 3. Recent Milestone Summary (`M13`–`M18`)

| Milestone | PRs | Summary |
|---|---|---|
| **M13** | `#215` / `#216` | Default compiler & CLI cutover onto pure $10\mathbb{Z}^2$ auto-sketch single kernel |
| **M14** | `#217` / `#218` | Retired legacy P1–P7 stack, dropped `numpy`/`highspy`, raised host floor to `cktir>=6.0.0` |
| **M15** | `#219` / `#220` | Razavi $10\mathbb{Z}^2$ analog symbols, `auto_net` trunk router, continuity & departure guards |
| **M16** | `#221` / `#222` | 9-tool stateful MCP workbench (`inspect_pins`, `fold_virtual_cells`), SVS-verified CMOS folding, unified agent loop & structural VLM rollback |
| **M17** | `#223`, `#224`, `#225`, `#227`, `#228` | Asset re-synthesis (`20` PDK modules), `12–53` device live LLM sign-off (`8/9` / `88.9%` on `gemini-4-helium MEDIUM`), Pages closure |
| **M18** | `#231`–`#239` | `layer_d/` slimming (`-956` LOC), $10\mathbb{Z}^2$ compactor, crossing-aware R&R router, 6 semantic VLM ops, 11-tool MCP (`v1.2`), `analog12plus` `9/9 (100%)` live sign-off & `razavi_parity` suite |

## 4. Cross-Repo Version Alignment

| Repository | Role | Current Floor / Pin | CI / Release Coupling |
|---|---|---|---|
| [`why250/cktir`](https://github.com/why250/cktir) | Host IR, SPICE/SVS kernel, shared workflow docs | `v6.0.0` (`API_VERSION = 2`) | `ci.yml` tests against `main` and pinned `v6.0.0` wheel |
| [`why250/cktir-flow`](https://github.com/why250/cktir-flow) | Deterministic $10\mathbb{Z}^2$ schematic compiler plugin | `0.30.0` (`cktir>=6.0.0`) | Must stay `<= 10,000` raw LOC; zero third-party core deps |
| [`why250/cktir-eda`](https://github.com/why250/cktir-eda) | Xschem / KiCad / Cadence EDA bridge | `v0.5.0` (`5be14e96`, `#39`) | Pinned in `ci.yml`; daily nightly guardrails aligned |

## 5. Serial vs. Parallel Execution Rule

- **Tightly-coupled core kernel milestones** (shared edits to `src/cktir_flow/sketch/` or `cli.py`): follow `One milestone, one PR` with sequential slice commits per [`why250/cktir/docs/development-workflow.md`](https://github.com/why250/cktir/blob/main/docs/development-workflow.md).
- **Orthogonal multi-asset or multi-module milestones** (e.g., M17 Wave 1B/1C): follow **Wave DAG + Disjoint Write-Set** concurrent Track PRs per [`why250/cktir/docs/improvement-plan-template.md`](https://github.com/why250/cktir/blob/main/docs/improvement-plan-template.md), executed via single-orchestrator batched merge approval.
