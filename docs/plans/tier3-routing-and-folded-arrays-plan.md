# LOC Headroom Slimming, 3-Tier CMOS Routing & Folded Array Symbols (Touchstone 2) Plan

- **Status:** `Draft` (Milestone Plan Gate — runs in parallel with `why250/cktir` and `why250/cktir-eda` Wave 1)
- **Baseline:** `why250/cktir-flow` `origin/main@6322a87` (`96` modules in `src/cktir_flow/`, `26,179 / 26,250` raw LOC [`71` LOC headroom], host `why250/cktir@409b83b` with PR `#145` `PortBus`/`DeviceArray`/`InstanceArray` + `classify_visual_nets` + `LayoutMetrics.tier1_distant_stubs` already merged, `0` open PRs).
- **Objective:** Free `>= 500` raw LOC headroom in `src/cktir_flow/`, adopt `cktir`'s deterministic 3-tier CMOS visual net stratification (`classify_visual_nets` + `tier1_distant_stubs`), and render folded `DeviceArray`/`InstanceArray`/`PortBus` symbols to close **Touchstone 2 (`SAR_ADC_12bit` folded `0/0/0`)**.
- **Companion Parallel Plans:** `why250/cktir` (`docs/plans/pr-semantic-diff-and-serdes-level1-plan.md`), `why250/cktir-eda` (`docs/plans/xschem-visual-degauging-and-folded-export-plan.md`).

---

## 1. Code-Audited Gaps

| ID | Gap Area | Current Code Evidence (`file`, `origin/main@6322a87`) | Target Production Standard |
|---|---|---|---|
| **G1** | Only `71` raw LOC headroom blocks new compiler features | `src/cktir_flow/` is `26,179 / 26,250` raw LOC (`MAX_SRC_RAW_LOC`); largest modules include `layer_a/subckt_symbol.py` (`27.0 KB`), `layer_a/primitives.py` (`26.0 KB`), `layer_b/semantic_plan.py` (`25.0 KB`), `layer_b/p4_orient.py` (`24.3 KB`), `layer_b/p4_side_dock.py` (`23.7 KB`), `layer_b/p6_closure.py` (`23.7 KB`). | Deduplicate shared helper patterns in `layer_b/` & `layer_a/` to reach `<= 25,650` raw LOC (`>= 600` LOC headroom) with zero visual/score regression. |
| **G2** | Router does not consume `cktir.schematic.classify_visual_nets` (3-tier CMOS net stratification) | Current router penalizes all stubs uniformly (`stubbed_nets == ()`), dragging 4-terminal CMOS bulk/substrate (`B`/`SUB`/`DNW`) and digital/clock control nets across analog signal columns. | Consume `classify_visual_nets(module)`: keep Tier-1 solid wires continuous, route Tier-2 (`B==S`, `D==G`, `SUB==P/N`) as local micro-ties, emit Tier-3 rail/bulk/clock nets as local stubs/badges, and populate `LayoutMetrics.tier1_distant_stubs`. |
| **G3** | Renderer expands `DeviceArray` / `InstanceArray` into flat scalars instead of folded array symbols (Touchstone 2) | `layer_a/` and `layer_c/grid_placer.py` place every expanded scalar entry from `Module.devices`/`instances` rather than folded `Module.device_arrays`/`instance_arrays` anchors now accepted by `cktir#145` `validate_geometry_plan` and `audit_svg_connectivity`. | Render compact folded array symbols (`C_P<0:7>`, `XSW<0:7>`) with bus labels (`B_P<0:7>`) and pass strict `0/0/0` array-anchor `audit_svg_connectivity` on `SAR_ADC_12bit`. |

---

## 2. Wave DAG & Execution Matrix

| Wave | PR | Repo & Branch | Fixes | Depends On | Parallel With | Allowed Write-Set | Raw LOC Quota | Risk |
|---|---|---|---|---|---|---|---|---|
| **Wave 1B-0** | **PR-F1** | `cktir-flow` `refactor/loc-headroom-slimming` | G1 | `origin/main@6322a87` | `cktir` Wave 1A/1D, `cktir-eda` Wave 1C | `src/cktir_flow/layer_b/p4_orient.py`, `p4_side_dock.py`, `p6_closure.py`, `layer_a/subckt_symbol.py` | **Net `<= -500` raw LOC** (target `<= 25,680`) | Low |
| **Wave 1B-1** | **PR-F2** | `cktir-flow` `feat/tier3-cmos-visual-nets` | G2 | PR-F1 | `cktir` Wave 1A/1D, `cktir-eda` Wave 1C | `src/cktir_flow/layer_b/*`, `src/cktir_flow/layer_c/*`, `tests/test_tier3_visual_nets.py` | `<= +220` raw LOC (stays `<= 25,900`) | Medium |
| **Wave 2A** | **PR-F3** | `cktir-flow` `feat/folded-array-symbols-sar12` | G3 | PR-F2 | `cktir` Wave 2B | `src/cktir_flow/layer_a/*`, `src/cktir_flow/layer_c/grid_placer.py`, `tests/test_folded_arrays.py` | `<= +250` raw LOC (stays `<= 26,150 / 26,250`) | Medium |

---

## 3. Non-Goals & Compatibility Guardrails
- Do **not** raise `MAX_SRC_RAW_LOC = 26_250` or add forbidden `ALLOWED_P4_MODULES` / `ALLOWED_EXPORT_MODULES` entries.
- Do **not** break compatibility with released `cktir 5.3.0` wheel smoke (guard `classify_visual_nets` / `device_arrays` access with `getattr` / feature detection).
- Do **not** regress the 20-module real-world average score (`>= 63.00`) or any golden showcase ratchet test.

---

## 4. Quantitative Acceptance Dashboard

| Metric | Baseline (`origin/main@6322a87`) | Target After Plan |
|---|---|---|
| `src/cktir_flow/` raw LOC | `26,179 / 26,250` (`71` headroom) | `<= 26,150 / 26,250` (`>= 100` headroom after G1+G2+G3) |
| 4-terminal CMOS Tier-3 bulk/clock routing | Drawn as full-span wires | Local badges/stubs; `tier1_distant_stubs == 0` on single-page analog IP |
| Touchstone 2 (`SAR_ADC_12bit` folded arrays) | Scalar-expanded only | Folded CDAC/switch arrays pass `0` overlaps / `0` crossings / `0` opens / `0` shorts |

---

## 5. Per-Track Handoff Packet (Copy-Paste for Parallel Session)

```text
Track / Wave: cktir-flow Wave 1B (PR-F1 slimming -> PR-F2 Tier-3 CMOS routing; parallel with cktir Wave 1A/1D & cktir-eda Wave 1C)
Repository & branch: why250/cktir-flow, refactor/loc-headroom-slimming (then feat/tier3-cmos-visual-nets), base origin/main@6322a87
Plan path: docs/plans/tier3-routing-and-folded-arrays-plan.md
Host contract baseline: why250/cktir@409b83b (PR #145 merged: classify_visual_nets, VisualNetTiers, tier1_distant_stubs, DeviceArray/InstanceArray/PortBus)
Allowed write-set: src/cktir_flow/layer_a/*, layer_b/*, layer_c/*, tests/test_tier3_visual_nets.py
Forbidden shared files: Do NOT modify why250/cktir or why250/cktir-eda; do NOT raise MAX_SRC_RAW_LOC (26_250)
LOC quota & stop conditions: PR-F1 must free >= 500 raw LOC first; stop if 20-module score < 63.00 or any showcase ratchet fails
Verification commands: ruff check src tests && pytest -n auto -q
```
