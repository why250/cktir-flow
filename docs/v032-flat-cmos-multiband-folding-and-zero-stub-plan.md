# cktir-flow v0.32 Improvement Plan: Large Flat CMOS Multi-Band Folding & Zero-Stub Degeneration Fix

**Target Repositories:**
- **PR-1 (Compiler Core):** `why250/cktir-flow` (Baseline `main@ffabd5d`)
- **PR-2 (Showcase & Plan Hygiene):** `why250/cktir-eda` (Baseline `main@1c97bd7`)
- **Pinned Host Baseline:** `why250/cktir@2694afe` (`cktir==5.4.1`, `API_VERSION == 2`; **zero changes required in `why250/cktir`**)
- **PR Classification:** `Milestone`
- **Target Milestone:** `v0.32.0`

## 1. Problem Statement & Root-Cause Evidence

On the `why250/cktir-eda` live showcase, the 5 GHz programmable Phase-Frequency Detector (`pfd_5g_prog_pdk` from `serdes_sky130/analog/pll/pfd/spice/pfd_sc_prog.spice` — a flat **112-transistor** CMOS sequential cell with `52` PMOS, `60` NMOS, `60` nets, `11` ports, `92.9%` shared-gate complementary ratio, and `27` detected motifs: `13` cascode, `8` cross-coupled pairs, `6` transmission gates) visibly degenerates into disconnected single transistors floating with net labels.

Root-cause auditing of `why250/cktir-flow@ffabd5d` and `why250/cktir-eda@1c97bd7` reveals **two compounding defects**:

| # | Gap | Exact Code Evidence (`file:symbol`) | Measured Impact on Baseline (`ffabd5d` / `1c97bd7`) |
| :--- | :--- | :--- | :--- |
| 1 | `cmos_digital` placer hard-codes a single 2-row strip (`row0`/`row1`) with no multi-band folding, no PMOS-to-NMOS gate-column alignment, and no grouping for same-polarity series stacks | `cktir-flow:src/cktir_flow/layer_b/p4_digital.py:_place_cmos_digital_cell` (L190–339) | On `pfd_5g_prog_pdk` in 0-plan mode: **`score = 0.0`**, **`AR = 16.55`**, `space = 52.795`, `wire = 47.409`, `208` wire-wire crossings, `36,861.8 px` total wire length |
| 2 | `cmos_combinational` band splitter caps at 3 bands (`_split_into_bands`) regardless of column count | `cktir-flow:src/cktir_flow/layer_b/p4_cmos_comb.py:_split_into_bands` (L130–148) | Very wide flat combinational cells (`> 24` columns) still exceed target aspect ratio when capped at 3 bands |
| 3 | Power-rail drop auto-cap (`max_power_rail_drop`) only applies to `stage_flow` / `hierarchical`, omitting multi-band `cmos_digital` / `cmos_combinational` | `cktir-flow:src/cktir_flow/layer_b/p6_closure.py:run_p6_closure` (L334–340) | Multi-band CMOS digital cells incur `> 1000 px` vertical `vdd` rail drops cutting across intermediate bands |
| 4 | Curated `sky130_serdes_pfd_5g.plan.json` puts **39 / 58 signal nets** into `net_hints.stub_nets`, shredding the 112-transistor PFD into disconnected singletons (`529` labels) while the internal score masks the stub penalty | `cktir-eda:scripts/semantic_plans/sky130_serdes_pfd_5g.plan.json` (763 LOC, `39` `stub_nets`) | `evaluate_compiled_schematic` scores **`5.4`** (`wire = 94.403`, `label_count = 529`), whereas the same circuit routed physically without excessive stubbing scores `60.1–75.7` |

## 2. Two-PR Execution Matrix

| PR / Phase | Repository & Scope | Dependencies | Est. `+LOC` | Risk | CI Impact |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **PR-1 / P1** | `why250/cktir-flow`: Multi-band min-cut DP folding (`total_cols > 14`), PMOS/NMOS gate-column alignment (`_align_gate_columns`), and same-polarity series-stack clustering (`"series"`) in `layer_b/p4_digital.py` | Baseline `ffabd5d` | `+174` (`339 -> 513`, `<= 560`) | Low | `< 0.5s` |
| **PR-1 / P2** | `why250/cktir-flow`: Dynamic `3–6` band scaling in `layer_b/p4_cmos_comb.py:_split_into_bands` + multi-band power-rail drop auto-cap in `layer_b/p6_closure.py:run_p6_closure` | Baseline `ffabd5d` | `+15` (`p4_cmos_comb`: `343`, `p6_closure`: `458`) | Low | `< 0.2s` |
| **PR-1 / P3** | `why250/cktir-flow`: Add `tests/test_cmos_digital_multiband.py` (64-transistor synthetic flat CMOS sequential cell verifying multi-band folding, gate alignment, `AR <= 3.5`, `score >= 70.0`, and `0` hard-gate violations) + this plan doc | P1, P2 | `+115` | Low | `< 1.0s` |
| **PR-2 / P4** | `why250/cktir-eda`: Remove the 39-`stub_nets` degeneration on `sky130_serdes_pfd_5g` so `build_pages_showcase.py` renders `pfd_5g_prog_pdk` with physical gate-structured multi-band routing and zero reward-hacking stub abuse; add stub-ratio regression guard in `tests/test_pages_showcase.py` | PR-1 | `~60` | Low | `< 0.5s` |

## 3. Explicit Interface & Algorithmic Contracts

### 3.1 `p4_digital.py` Multi-Band & Gate Alignment Contracts
- **`_align_gate_columns(pmos_refs, nmos_refs, dev_map) -> list[str]`**: Reorders `pmos_refs` so PMOS devices sharing a gate net with an NMOS device sit in the same X-column as their complementary NMOS while preserving series NMOS drain-to-source ordering.
- **`_order_digital_clusters(clusters, net_to_clusters, primary_inputs, primary_outputs) -> list[dict]`**: Signal-flow topological ordering from primary inputs to outputs with net-affinity tie-breaking so strongly coupled gates sit adjacent within each band.
- **`_fold_digital_bands(clusters, net_to_clusters, target_ar=1.9) -> list[list[dict]]`**: Exact min-cut dynamic programming partition over `2..6` bands triggered **only** when `total_cols > 14`; compact digital cells (`total_cols <= 14`) keep the exact prior 2-row layout for zero regression.
- **Step 4b (`"series"` clusters)**: Groups leftover same-polarity MOSFETs chained via internal drain/source nets into `"series"` clusters routed by Layer C's orthogonal router (avoiding `"gate"` internal-link shorts).

### 3.2 `p4_cmos_comb.py` & `p6_closure.py` Contracts
- `_split_into_bands` scales dynamically to `min(6, max(3, int(round(math.sqrt(total_cols / 3.5)))))` bands when `total_cols > 16`.
- `run_p6_closure` auto-caps `max_power_rail_drop` to `375.0` for `cmos_digital` / `cmos_combinational` layouts whose active device Y-span exceeds `360.0 px`, keeping per-band VDD/VSS supply symbols local instead of drawing full-height vertical power drops across intermediate bands.

## 4. Non-Goals & Compatibility Guardrails

- **Zero circuit-specific patches:** No PFD-specific names, net names, or circuit IDs anywhere in `src/cktir_flow/`. All improvements apply generically to any large flat CMOS sequential or combinational cell.
- **Zero regression on compact cells:** Digital cells with `total_cols <= 14` follow the unchanged 2-row path.
- **Zero new core runtime dependencies:** Pure Python stdlib + existing `cktir`, `numpy`, `scipy`, `highspy`.
- **Strict module LOC cap:** Every `src/cktir_flow/**/*.py` remains `<= 560` raw LOC (`600` hard cap).
- **Physical routing first:** Minimize virtual stub connections; physically wire every feasible signal net.

## 5. Risk & Mitigation

| Risk | Failure Mode | Mitigation |
| :--- | :--- | :--- |
| Same-polarity series cluster links shorting adjacent pins | Assigning `"gate"` cluster kind triggers direct internal drain links that can short across series chains | Use distinct `"series"` cluster kind so Layer C's negotiated orthogonal router wires series D/S nets with `0` shorts |
| Inter-band VDD/VSS drops crossing middle bands | Default unbounded `max_power_rail_drop` draws `1000+ px` supply stems on 4–5 band layouts | Auto-cap `max_power_rail_drop = 375.0` whenever `cmos_digital`/`cmos_combinational` Y-span `> 360.0 px` |
| Regression on existing 289 `cktir-flow` tests | Changing cluster ordering or band thresholds alters existing compact digital/combinational golden tests | Gate multi-band folding strictly behind `total_cols > 14` (`p4_digital`) and `total_cols > 16` (`p4_cmos_comb`); verify full suite passes |

## 6. Verification Commands & Acceptance Dashboard

```bash
# 1. Lint & packaging / LOC hygiene (why250/cktir-flow)
ruff check src tests scripts
pytest -q tests/test_packaging_hygiene.py

# 2. Targeted multi-band digital test
pytest -q tests/test_cmos_digital_multiband.py

# 3. Full cktir-flow regression suite
PYTHONPATH=../cktir/src:src pytest -q --tb=short

# 4. cktir-eda tests & full 12-circuit showcase build
PYTHONPATH=../cktir/src:../cktir-flow/src:src pytest -q
PYTHONPATH=../cktir/src:../cktir-flow/src:src python3 scripts/build_pages_showcase.py \
  --cktir-repo ../cktir --serdes-repo ../serdes_sky130 --cktir-flow-repo ../cktir-flow \
  --out-dir /tmp/eda_pages_verify --render-mode flow --skip-ngspice
```

| Metric (`pfd_5g_prog_pdk`, 112 MOSFETs, 60 nets) | Baseline `0-plan` (`ffabd5d`) | Baseline `plan.json` (`1c97bd7`, 39 stubs) | Verified PR-1 `0-plan` (`v0.32.0`) |
| :--- | :--- | :--- | :--- |
| `evaluate_compiled_schematic` Score | `0.0` | `5.4` | **`75.7`** (`+75.7` / `+70.3`) |
| Aspect Ratio (`W / H`) | `16.55` | `2.01` | **`2.66`** (`16.55 -> 2.66`) |
| Hard Gates Passed | Fail | Pass (via 39 stubs) | **`9/9` PASS** (`0` opens, `0` shorts, `0` overlaps, `0` wire-device crossings) |
| Physically Routed Nets / Stubbed Nets | N/A (`208` crossings) | `19 / 39` stubbed (shredded) | **`52 / 60` routed (`8` stubs)** |
| `defects.wire` / `defects.space` | `47.409` / `52.795` | `94.403` / `0.0` | **`23.706` / `0.370`** |
| `cktir-flow` Full `pytest` Suite | `289 passed, 4 skipped` | — | **`290 passed, 4 skipped`** |
| `src/cktir_flow/**/*.py > 560 LOC` | `0` | — | **`0`** (`p4_digital`: `513`, `p4_cmos_comb`: `343`, `p6_closure`: `458`) |
