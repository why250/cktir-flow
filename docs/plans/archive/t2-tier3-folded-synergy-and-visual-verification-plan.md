# T2 Tier-3 + Folded Array Synergy, Tier-2 Micro-Ties & Visual Verification Plan

- **Status:** `Completed` (Lightweight Hardening Plan Gate — runs in parallel with `why250/cktir` and `why250/cktir-eda` hardening PRs)
- **Baseline:** `why250/cktir-flow` `origin/main@01887de` (`PR #136`, `#137`, `#138` merged; `25,798 / 26,250` raw LOC [`452` LOC headroom]; `0` open PRs).
- **Objective:** Close the 3 code-level gaps found in the T2 health check (`p6_closure.py:55`, `p6_closure.py:66`, `layer_a/bus.py:52`) so 3-tier CMOS net stratification and folded array symbols work together on `SAR_ADC_12bit` and pure bus-interface modules, then refresh the visual showcase.
- **Companion Parallel Plans:** `why250/cktir` (`docs/plans/t4-pr-review-hardening-and-dogfooding-plan.md`), `why250/cktir-eda` (`docs/plans/t1-xschem-degauge-hardening-and-roundtrip-plan.md`).

---

## 1. Code-Audited Gaps (From Live Health Check)

| ID | Gap / Bug | Exact Code Evidence (`file:line`) | Target Standard |
|---|---|---|---|
| **G1** | Folded arrays disable Tier-3 auto-stubs | `src/cktir_flow/layer_b/p6_closure.py:55` sets `tier3_auto_stubs = frozenset()` whenever `snap.folded_arrays` is truthy, preventing SAR ADC folded-array schematics from using Tier-3 bulk/clock local stubs. | Allow `_select_tier3_auto_stubs` on `snap.folded_arrays` modules (preserving bus signal wires in Tier 1 while stubbing Tier-3 substrate/clock/rail nets cleanly) and verify `SAR_ADC_12bit` stays `0/0/0`. |
| **G2** | Tier-2 micro-ties (`B==S`, `D==G`, `SUB==P/N`) recorded only as snapshot metadata | `src/cktir_flow/layer_b/p6_closure.py:66` stores `tier2_micro_ties` in `PassSnapshot` without routing same-device self-ties as compact local pin hooks outside inter-column tracks. | Route `tier2_micro_ties` as short local pin micro-hooks inside/adjacent to the symbol footprint without consuming inter-column routing channels, preserving `0` overlaps/opens/shorts. |
| **G3** | Pure `port_buses` modules skip bus folding | `src/cktir_flow/layer_a/bus.py:52` returns early on `if not dev_arrays and not inst_arrays`, leaving port buses uncollapsed on top-level or wrapper modules that have `port_buses` without `device_arrays`/`instance_arrays`. | Fold `port_buses` cleanly when referenced by bused bindings even if `device_arrays` and `instance_arrays` are empty, keeping scalar-only modules untouched. |

---

## 2. Wave DAG & Execution Matrix

| Wave | PR | Repo & Branch | Fixes | Depends On | Parallel With | Allowed Write-Set | Raw LOC Quota | Risk |
|---|---|---|---|---|---|---|---|---|
| **Wave 1B** | **PR-H2** | `cktir-flow` `fix/t2-tier3-folded-synergy` | G1, G2, G3 | `origin/main@01887de` | `cktir` PR-H1, `cktir-eda` PR-H3 | `src/cktir_flow/layer_a/bus.py`, `src/cktir_flow/layer_b/p6_closure.py`, `tests/test_tier3_visual_nets.py`, `tests/test_folded_arrays.py` | `<= +140` raw LOC (stays `<= 25,950 / 26,250`) | Medium |
| **Wave 2B** | **PR-H5** | `cktir-flow` `chore/pages-refresh-t2-showcase` | Visual Pages | PR-H2 | `cktir` PR-H4 | `scripts/build_pages_showcase.py`, `docs/` | `0` `src/cktir_flow/` LOC | Low |

---

## 3. Verification Commands & Definition of Done

```bash
ruff check src tests
pytest -q tests/test_tier3_visual_nets.py tests/test_folded_arrays.py
pytest -n auto -q
```

- `SAR_ADC_12bit` compiles with **both** folded array symbols and Tier-3 substrate/clock stubs active, passing `0` overlaps / `0` wire-device crossings / `0` opens / `0` shorts.
- `tier2_micro_ties` (`B==S`, `D==G`) render as local hooks with reduced total wire length/bends on classic 4-terminal CMOS cells and zero showcase ratchet regressions.
- `src/cktir_flow/` stays strictly `<= 26,250` raw LOC and `wheel-smoke` passes.

---

## 4. Per-Track Handoff Packet (Parallel Session)

```text
Track / Wave: cktir-flow Hardening Wave 1B (PR-H2 — parallel with cktir PR-H1 & cktir-eda PR-H3)
Repository & branch: why250/cktir-flow, fix/t2-tier3-folded-synergy, base origin/main@01887de
Plan path: docs/plans/t2-tier3-folded-synergy-and-visual-verification-plan.md
Allowed write-set: src/cktir_flow/layer_a/bus.py, src/cktir_flow/layer_b/p6_closure.py, tests/test_tier3_visual_nets.py, tests/test_folded_arrays.py
Forbidden shared files: Do NOT modify why250/cktir or why250/cktir-eda; do NOT raise MAX_SRC_RAW_LOC (26_250)
LOC quota & stop conditions: <= +140 raw LOC; stop if any golden showcase ratchet or 20-module score regresses
Verification commands: ruff check src tests && pytest -q tests/test_tier3_visual_nets.py tests/test_folded_arrays.py && pytest -n auto -q
```
