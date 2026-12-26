# Milestone M17 Plan — Asset Re-Synthesis, 12–53 Device Live Frontier LLM Sign-Off & Showcase Closure

- **Date:** `2026-12-26`
- **Status:** `Plan Gate (Docs-Only)`
- **Milestone:** `M17` (final milestone of the `M13`–`M17` pure `10*Z^2` single-kernel roadmap)
- **Workflow revision:** `why250/cktir@fa1df71a198c23778a6436e23d64d57280898265` (`docs/development-workflow.md`; released floor `v6.0.0@071eb0d81aa0b09317db7b3db35f7254ba161707`, `API_VERSION = 2`)
- **Base repo revision:** `why250/cktir-flow@5fc5b653c7d6db78e1af090feb61875720dda907` (post-M16 PR `#222`)
- **Coordinated EDA revision:** `why250/cktir-eda@15cbb036da0448a8610e5439869373aeb48ae100` (`v0.5.0` + `#35` Xschem `2.0x` scaling)
- **Post-M16 baseline footprint:** `43` files, `9,542 / 10,000` raw LOC (`458` LOC headroom; `sketch/` is `20` files / `4,639` LOC / `48.6%`; `layer_d/` is `9` files / `2,297` LOC / `24.1%`; root is `8` files / `1,502` LOC / `15.7%`; `layer_a/` is `4` files / `754` LOC / `7.9%`; `export/` is `2` files / `350` LOC / `3.7%`; max `sketch/guard.py = 487 / 500`, `layer_d/semantic_audit.py = 506 / 560`, `cli.py = 505 / 560`; runtime deps = `["cktir>=6.0.0"]` only).
- **License & clean-room boundary:** Strictly `Apache-2.0`. Zero code/artwork copied from `AGPL-3.0-only` references, zero vendored SPICE netlists, and zero vendored CC0-1.0 golden circuits.
- **Maintainer-confirmed dual-track mandate:** M17 delivers **both** (a) MCP/agentic re-synthesis, upgraded evaluation harnesses, and committed reproducible offline `*.sketch.json` + `*.geom.json` lockfiles across all three showcase asset groups, **and** (b) a real frontier LLM/VLM `--mode live` evaluation pass (using a maintainer-supplied API key provided during Slice 4 — never committed or logged) with quantitative scoring and human visual sign-off.

---

## 1. Gap Audit (`G1`–`G5`)

| ID | Target `file:symbol` | Verified Post-M16 Gap | M17 Target |
|---|---|---|---|
| **G1** | `scripts/eval_sketch_live_benchmark.py:_build_ahuja_ota_24dev`; `scripts/eval_sketch_touchstones.py:build_touchstone_cases`; `tests/test_sketch_live_benchmark.py:_PRE_M17_TIER1_STUB_COUNTS`, `test_m7_ahuja_dual_rail_parity_port_circles_and_ohm_escaping`, `test_m9_all_12_touchstones_zero_aesthetic_warnings` | `_PRE_M17_TIER1_STUB_COUNTS` still exempts `ahuja_ota_24dev` (`1`), `folded_cascode_ota` (`2`), and `strongarm_comp` (`2`) from `TIER1_SIGNAL_STUB_ABUSE`; two tests filter `w.code != "TIER1_SIGNAL_STUB_ABUSE"`. | Refactor those 3 fixtures onto continuous `auto_net` Tier-1 trunks, delete `_PRE_M17_TIER1_STUB_COUNTS` and both filters, and enforce `audit_sketch_lock(..., check_port_terminals=True, check_signal_continuity=True) == ()` and `audit_sketch_aesthetics(...) == ()` across `12/12` touchstones and `8/8` core fixtures. |
| **G2** | `benchmarks/sketch_sg13g2/*.{sketch,geom}.json`; `scripts/_common/sg13g2_sketch_specs.py`; `tests/test_sketch_pages_upgrade.py:test_sg13g2_sketch_lockfiles_valid_and_routed` | Zero `*.sketch.json` specs committed. `BANDGAP_REF` (`53` elems) is legacy stub-soup (`wires=13`, `stubs=109`, `rails=0`). The remaining 7 modules (`CHARGE_PUMP`, `LC_VCO`, `LC_VCO_FPLL`, `LC_VCO_NOIND`, `LOOP_FILTER`, `PFD_CP_LF`, `PHASE_FREQ_DET`) lack committed `*.sketch.json` specs and strict M15 continuity verification. | Upgrade `BANDGAP_REF` to dual-rail `VDD`/`VSS` `RailSpec` + continuous `auto_net` Tier-1 wires (using SVS-verified `virtual_fold` only on pure-digital glue while keeping BJT/mirror/opamp cores transistor-level); verify all `8/8` pass `check_signal_continuity=True` with `0` aesthetic warnings; commit paired `*.sketch.json` + `*.geom.json` for all `8/8` and tighten `test_sg13g2_sketch_lockfiles_valid_and_routed`. |
| **G3** | `benchmarks/sketch_serdes_sky130/*.{sketch,geom}.json`; `scripts/eval_sketch_serdes_sky130.py:evaluate_sketch_serdes_sky130`, `main`; `tests/test_sketch_serdes_sky130.py`; `tests/test_sketch_pages_upgrade.py:test_serdes_sketch_lockfiles_have_real_routed_wires` | All `12/12` lockfiles currently have `rails=0`, zero committed `*.sketch.json` files, and heavy stub-soup (up to `391` stubs in `sspd_5g_pdk` and `302` stubs in `pfd_5g_prog_pdk`). `evaluate_sketch_serdes_sky130` calls `audit_sketch_lock(mod, lock, check_port_terminals=True)` without `check_signal_continuity=True`. | Re-synthesize all `12/12` modules via the M15+M16 MCP/agentic workbench (`fold_virtual_cells` on pure CMOS digital glue with analog motif protection + SVS proof; dual-rail `VDD`/`VSS` `RailSpec`; continuous `auto_net` Tier-1 wires; M15 Razavi symbols `tcoil`/`cswitch`/`tgate`/`vcvs`/`opamp` where applicable — zero vendored SPICE); commit paired `*.sketch.json` + `*.geom.json` (plus folded sub-sheet lockfiles where folded); enable `check_signal_continuity=True` in `evaluate_sketch_serdes_sky130` under `--strict`; tighten offline unit tests for paired files, `rails >= 1` on powered multi-device modules, and routed Tier-1 wires. |
| **G4** | `scripts/eval_sketch_live_benchmark.py:build_benchmark_cases`, `run_benchmark`, `build_parser`, `_write_gallery_html`; `src/cktir_flow/sketch/agent_loop.py:run_agentic_sketch_synthesis`; `src/cktir_flow/sketch/live_synth.py:make_llm_transport`, `rasterize_svg` | `eval_sketch_live_benchmark.py` only evaluates 8 mostly 5–8 device fixtures, calls legacy `run_live_synthesis` without `auto_fold`, `vlm_transport`, `max_vlm_rounds`, or `check_signal_continuity=True`, and omits `tier1_routed_ratio`, `aspect_ratio`, `virtual_cells_folded`, and VLM telemetry. | Add `--suite {core8,analog12plus,all}` (`core8` unchanged for fast CI fixture tests; `analog12plus` covering `9` non-blind `12–53` device real circuits); wire `--mode live` to M16 `run_agentic_sketch_synthesis` with `--auto-fold`, `--max-vlm-rounds`, `--provider`, `--model`, `--base-url`, `--strict-continuity`, and deterministic PNG triptych export via `rasterize_svg`; execute one real frontier LLM/VLM `--mode live` pass in Slice 4 using the maintainer-supplied API key, publish the sanitized scorecard + paired PNG visual sign-off report, and record human visual approval. |
| **G5** | `scripts/build_pages_showcase.py:_build_sketch_showcase_records`, `build_showcase`; `tests/test_pages_showcase.py`; `README.md`; `CHANGELOG.md`; `docs/plans/archive/` | Pages showcase still renders pre-M17 stub-soup SerDes/`BANDGAP_REF` lockfiles and does not expose recursive virtual-fold sub-sheet tabs or M17 closure metrics. `docs/plans/sketch-m16-agentic-workbench-and-virtual-folding-plan.md` is still active in `docs/plans/`. | Refresh `build_pages_showcase.py` to render upgraded `8` core benchmark + `8` SG13G2 + `12` SerDes schematics (and sub-sheet tabs where folded) across all 4 themes with zero CDN links and `0` SVG audit errors; archive M16 plan in Slice 1 and M17 plan upon closure; update `README.md` & `CHANGELOG.md` for `M13`–`M17` convergence sign-off; track downstream `why250/cktir-eda` zero-CDN showcase refresh as a coordinated post-merge follow-up. |

---

## 2. Quantitative Acceptance Targets & Live LLM Scorecard Contract

### 2.1 Per-Asset-Group Gate Matrix

| Asset Group | Count | Hard Violations (`check_port_terminals=True`, `check_signal_continuity=True`) | Aesthetic Warnings (`audit_sketch_aesthetics`) | Tier-1 Routed-Wire Ratio | Compactness & Aspect Ratio | Replay Latency |
|---|---|---|---|---|---|---|
| Touchstones (`eval_sketch_touchstones.py`) | `12` | `0` (`12/12`) | `0` (`12/12`) | `1.00` (`100%`) | `util >= 0.35`, `AR <= 3.5` | `< 20 ms` (`<= 8` dev) |
| Core benchmark fixtures (`--suite core8`) | `8` | `0` (`8/8`) | `0` (`8/8`) | `1.00` (`100%`) | `util >= 0.35`, `AR <= 3.5` | `< 20 ms` (`<= 8` dev), `<= 30 ms` (`<= 30` dev) |
| SG13G2 lockfiles (`benchmarks/sketch_sg13g2/`) | `8` | `0` (`8/8`) | `0` (`8/8`) | `1.00` (`100%`) | `util >= 0.35`, `AR <= 3.5` | `<= 30 ms` (`<= 30` dev), `<= 60 ms` (`31–120` dev) |
| SKY130 SerDes 5G (`benchmarks/sketch_serdes_sky130/`) | `12` | `0` (`12/12`) | `0` (`12/12`) | `1.00` (`100%`) | `util >= 0.35` median, `AR <= 3.5` | `<= 60 ms` (`31–120` dev) |
| Live frontier LLM (`--mode live --suite analog12plus`) | `9` | `0` on `>= 8/9` post-repair (`0` SVS errors) | `0` on passing circuits (reported per circuit) | `>= 0.95` aggregate (`1.00` on passing circuits) | `util >= 0.35` median, `AR <= 3.5` | `<= 60 ms` lockfile replay |

### 2.2 Live LLM & VLM Efficiency Thresholds

- `pass@1 >= 60%` (clean initial compilation under `check_port_terminals=True, check_signal_continuity=True`).
- `post_repair_pass_rate >= 90%` (`>= 8/9` passing) within `max_repairs <= 3`.
- `max_vlm_rounds <= 2` per circuit; zero silent VLM exceptions (`vlm_errors` surfaced explicitly in telemetry).
- Strict monotonic SVS rollback: `0` SVS regressions accepted after any VLM structural patch.

### 2.3 `live_benchmark_summary.json` Schema Contract

```json
{
  "schema": "cktir-flow-sketch-live-benchmark/v2",
  "mode": "live",
  "suite": "analog12plus",
  "provider": "gemini | openai-compatible",
  "model": "<exact-model-id>",
  "temperature": 0.0,
  "auto_fold": true,
  "max_repairs": 3,
  "max_vlm_rounds": 2,
  "strict_continuity": true,
  "total_count": 9,
  "passed_count": 9,
  "first_pass_rate": 0.67,
  "post_repair_pass_rate": 1.0,
  "tier1_routed_ratio": 1.0,
  "median_area_utilization": 0.42,
  "max_aspect_ratio": 2.8,
  "rows": [
    {
      "name": "ahuja_ota_24dev",
      "devices": 24,
      "attempts": 1,
      "violations": 0,
      "aesthetic_warnings": 0,
      "svg_audit_passed": true,
      "tier1_routed_ratio": 1.0,
      "area_utilization": 0.44,
      "aspect_ratio": 2.1,
      "lockfile_rerender_ms": 12.4,
      "virtual_cells_folded": {},
      "vlm_rounds": 1,
      "vlm_accepted_patches": 1,
      "vlm_errors": [],
      "elapsed_s": 14.2
    }
  ],
  "visual_signoff_pairs": {
    "largest_improvement": { "name": "...", "metric": "...", "seed": 20261226 },
    "worst_regression_or_smallest_gain": { "name": "...", "metric": "...", "seed": 20261226 },
    "seeded_random_non_blind": { "name": "...", "metric": "...", "seed": 20261226 }
  }
}
```

### 2.4 Credential & Blind-Set Hygiene

- **API keys:** Read exclusively from environment variables (`LLM_API_KEY`, `GEMINI_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`). Never written to disk, committed JSON, logs, PR bodies, or screenshots.
- **Blind-set isolation:** Zero held-out circuit IDs, individual results, or images from `why250/cktir-golden-schematics` (`heldout=49`) may appear in plans, commits, PRs, or gallery artifacts. Any L4 check runs in aggregate-only summary mode.
- **Non-blind visual sign-off:** Paired PNGs are generated strictly from public non-blind circuits (`core8`, `analog12plus`, SG13G2, SKY130 SerDes) with exact metric and PRNG seed recorded.

---

## 3. Exact Asset Inventories

### 3.1 SG13G2 Modules (`benchmarks/sketch_sg13g2/`, `8` Modules)

Current baseline measured on `origin/main@5fc5b653c7d6`:

| Module | Current Elems | Current Wires | Current Stubs | Current Rails | Current Markers | M17 Target |
|---|---:|---:|---:|---:|---:|---|
| `BANDGAP_REF` | `53` | `13` | `109` | `0` | `0` | Full re-synthesis: dual-rail `VDD`/`VSS`, continuous `auto_net` Tier-1 wires, SVS-verified `virtual_fold` on pure-digital glue only, paired `.sketch.json` + `.geom.json` |
| `CHARGE_PUMP` | `21` | `15` | `15` | `2` | `3` | Audit & upgrade Tier-1 continuity to `0` warnings; commit paired `.sketch.json` + `.geom.json` |
| `LC_VCO` | `29` | `11` | `22` | `2` | `1` | Audit & upgrade Tier-1 continuity to `0` warnings; commit paired `.sketch.json` + `.geom.json` |
| `LC_VCO_FPLL` | `13` | `13` | `12` | `2` | `2` | Audit & upgrade Tier-1 continuity to `0` warnings; commit paired `.sketch.json` + `.geom.json` |
| `LC_VCO_NOIND` | `28` | `11` | `22` | `2` | `1` | Audit & upgrade Tier-1 continuity to `0` warnings; commit paired `.sketch.json` + `.geom.json` |
| `LOOP_FILTER` | `12` | `6` | `0` | `1` | `2` | Confirm strict continuity + `0` warnings; commit paired `.sketch.json` + `.geom.json` |
| `PFD_CP_LF` | `7` | `9` | `0` | `2` | `2` | Confirm strict continuity + `0` warnings; commit paired `.sketch.json` + `.geom.json` |
| `PHASE_FREQ_DET` | `7` | `8` | `1` | `2` | `5` | Eliminate remaining stub warning; commit paired `.sketch.json` + `.geom.json` |

### 3.2 SKY130 SerDes 5G Modules (`benchmarks/sketch_serdes_sky130/`, `12` Modules)

Current baseline measured on `origin/main@5fc5b653c7d6` (`0/12` have `rails > 0`, `0/12` have `.sketch.json`):

| Module | Elems | Wires | Stubs | Rails | Markers | `virtual_fold` Applicability & M17 Target |
|---|---:|---:|---:|---:|---:|---|
| `pfd_5g_prog_pdk` | `112` | `11` | `302` | `0` | `2` | Apply `fold_virtual_cells` to pure CMOS gates (`inv`/`nand2`/`nor2`/`tgate`) with SVS proof; dual-rail `VDD`/`VSS` + `auto_net` Tier-1 wires; commit `.sketch.json` + `.geom.json` |
| `sspd_5g_pdk` | `90` | `10` | `391` | `0` | `0` | Apply `fold_virtual_cells` to pure CMOS digital glue; preserve analog sampling/diff-pair cores transistor-level; dual-rail + `auto_net` |
| `cp_5g_prog_pdk` | `73` | `5` | `204` | `0` | `2` | Apply `fold_virtual_cells` to pure CMOS switches/inverters; preserve mirror/current-source cores transistor-level; dual-rail + `auto_net` |
| `lf_5g_prog_pdk` | `43` | `7` | `95` | `0` | `2` | Apply `fold_virtual_cells` only where pure CMOS control gates exist; dual-rail/ground rail + continuous passive/switch `auto_net` trunks |
| `serdes_pll_supply_hv18_v2_cur_probe` | `38` | `3` | `118` | `0` | `2` | Dual-rail/probe framing + continuous `auto_net` trunks; check Razavi `cswitch`/`vcvs` hints |
| `serdes_rx_pi_4ph_iq_8ph` | `28` | `1` | `212` | `0` | `0` | Dual-rail `VDD`/`VSS` + symmetric phase-interpolator `auto_net` trunks; `fold_virtual_cells` if digital phase-select inverters present |
| `pll_div_ab_5g_v2` | `19` | `5` | `110` | `0` | `0` | Apply `fold_virtual_cells` on pure CMOS divider logic; dual-rail + continuous clock/feedback `auto_net` |
| `hs_tcoil_m5m4_em` | `13` | `4` | `14` | `0` | `0` | Textbook `tcoil`/inductor/capacitor differential symmetry with continuous `auto_net` trunks |
| `hbm_source_2kv` | `6` | `5` | `3` | `0` | `0` | Continuous RLC discharge path + ground rail/marker; `0` stubs |
| `serdes_rx_ctle_shunt_5g_w3_pdk` | `1` | `0` | `9` | `0` | `0` | Hierarchical wrapper: clean port stubs + explicit pin-order frame (no artificial rails if single macro wrapper) |
| `serdes_rx_dt_slicer_5g` | `2` | `2` | `15` | `0` | `0` | Hierarchical wrapper: clean differential interconnect + explicit port terminals |
| `vco5g_lc_div2_oct_pdk` | `2` | `2` | `15` | `0` | `0` | Hierarchical wrapper: clean differential VCO-to-div2 `auto_net` interconnect + explicit port terminals |

### 3.3 `analog12plus` Live Frontier LLM Suite (`9` Non-Blind Circuits, `12–53` Devices)

| Circuit Name | Source | Devices | Ports | `--auto-fold` | Expected Rail Frame |
|---|---|---:|---:|---|---|
| `06_fully_diff_ota_cmfb` | `why250/cktir/benchmarks/analog_ip/06_fully_diff_ota_cmfb.ckt.json` | `12` | `8` | `false` | `dual_rail` |
| `08_bandgap_ref` | `why250/cktir/benchmarks/analog_ip/08_bandgap_ref.ckt.json` | `13` | `4` | `false` | `dual_rail` |
| `sar_clk_gen` | `why250/cktir/benchmarks/sar_adc/sar_clk_gen.ckt.json` | `16` | `8` | `true` | `dual_rail` |
| `sar_bit_slice` | `why250/cktir/benchmarks/sar_adc/sar_bit_slice.ckt.json` | `18` | `9` | `true` | `dual_rail` |
| `CHARGE_PUMP` | SG13G2 external module | `21` | per SPICE | `false` | `dual_rail` |
| `ahuja_ota_24dev` | `scripts/eval_sketch_live_benchmark.py:_build_ahuja_ota_24dev` | `24` | `4` | `false` | `dual_rail` |
| `sar_seq_stage` | `why250/cktir/benchmarks/sar_adc/sar_seq_stage.ckt.json` | `26` | `8` | `true` | `dual_rail` |
| `LC_VCO` | SG13G2 external module | `29` | per SPICE | `false` | `dual_rail` |
| `BANDGAP_REF` | SG13G2 external module | `53` | per SPICE | `true` | `dual_rail` |

---

## 4. Atomic Implementation Slices (`Slice 1`–`Slice 4`)

1. **Slice 1 (`G1` + Archive M16 Plan):**
   - Move `docs/plans/sketch-m16-agentic-workbench-and-virtual-folding-plan.md` to `docs/plans/archive/`.
   - Refactor `ahuja_ota_24dev`, `folded_cascode_ota`, and `strongarm_comp` onto continuous `auto_net` Tier-1 trunks.
   - Delete `_PRE_M17_TIER1_STUB_COUNTS` and both `TIER1_SIGNAL_STUB_ABUSE` filters in `tests/test_sketch_live_benchmark.py`.
   - Gate: `12/12` touchstones and `8/8` core fixtures pass `audit_sketch_lock(..., check_port_terminals=True, check_signal_continuity=True) == ()` and `audit_sketch_aesthetics(...) == ()`.

2. **Slice 2 (`G2` — 8 SG13G2 Modules):**
   - Re-synthesize `BANDGAP_REF` (`53` elems) to dual-rail `VDD`/`VSS` + continuous `auto_net` Tier-1 wires (SVS-verified `virtual_fold` only on pure-digital glue).
   - Audit and upgrade the remaining 7 SG13G2 modules to `0` hard violations and `0` aesthetic warnings under `check_signal_continuity=True`.
   - Commit paired `*.sketch.json` + `*.geom.json` for all `8/8` modules under `benchmarks/sketch_sg13g2/` and tighten `tests/test_sketch_pages_upgrade.py:test_sg13g2_sketch_lockfiles_valid_and_routed`.

3. **Slice 3 (`G3` — 12 SKY130 SerDes 5G Modules + Strict Continuity Ratchet):**
   - Re-synthesize all `12/12` modules using M15+M16 MCP/agentic workflow (`fold_virtual_cells` with analog motif protection + SVS proof, dual-rail `RailSpec`, continuous `auto_net` trunks, Razavi symbols where appropriate; zero vendored SPICE).
   - Commit paired `*.sketch.json` + `*.geom.json` (plus folded sub-sheet lockfiles where folded) under `benchmarks/sketch_serdes_sky130/`.
   - Flip `scripts/eval_sketch_serdes_sky130.py:evaluate_sketch_serdes_sky130` to `check_signal_continuity=True` under `--strict` and tighten `tests/test_sketch_serdes_sky130.py` + `tests/test_sketch_pages_upgrade.py`.

4. **Slice 4 (`G4` + `G5` — 12–53 Device Live Frontier LLM Run, Visual Sign-Off, Pages Refresh & Closure):**
   - Upgrade `scripts/eval_sketch_live_benchmark.py` (`--suite {core8,analog12plus,all}`, M16 `run_agentic_sketch_synthesis` wiring, `--auto-fold`, `--max-vlm-rounds`, `--provider`, `--model`, `--base-url`, `--strict-continuity`, `rasterize_svg` PNG triptych export, v2 summary schema).
   - Run real frontier LLM/VLM `--mode live --suite analog12plus --auto-fold --strict-continuity` using maintainer-supplied environment API key (never committed or logged).
   - Publish sanitized scorecard + paired PNG visual sign-off (largest improvement, worst regression / smallest gain, 1 seeded random non-blind circuit with metric and seed) and obtain maintainer approval.
   - Refresh `scripts/build_pages_showcase.py` (all 4 themes, zero CDN, sub-sheet tabs where folded), verify `tests/test_pages_showcase.py` & `tests/test_sketch_pages_upgrade.py`, archive this M17 plan, update `README.md` & `CHANGELOG.md`, and open the coordinated `why250/cktir-eda` Pages refresh follow-up issue/PR.

---

## 5. LOC, Dependency & Architecture Budget

- **`src/cktir_flow/` raw LOC delta:** `<= +60` LOC (projected total `9,542..9,602 / 10,000`, keeping `>= 398` LOC headroom).
- **Per-module LOC caps:** Every `src/cktir_flow/sketch/*.py <= 500` raw LOC (`guard.py` remains `487 / 500`); every `src/cktir_flow/**/*.py <= 560` soft / `600` hard (`cli.py <= 560`).
- **Runtime dependencies:** Unchanged — `dependencies = ["cktir>=6.0.0"]` only (zero `numpy`, zero `highspy`, zero external HTTP/SDK packages).
- **Data & license boundary:** Zero vendored SPICE netlists, zero CC0-1.0 golden circuits, zero `AGPL-3.0-only` code or artwork.

---

## 6. Risks, Pitfalls & Rollback

| Risk / Pitfall | Mitigation |
|---|---|
| **Over-folding analog transistors** inside `pfd_5g_prog_pdk`, `cp_5g_prog_pdk`, `sspd_5g_pdk`, or `BANDGAP_REF` | M16 analog motif protection (`diff_pair`, `current_mirror`, `cascode`, `cross_coupled_pair` excluded) + mandatory `verify_virtual_fold_svs` bijection proof + human visual sign-off of every folded lockfile. |
| **Corridor router saturation** (`12k` node cap) on 53–112 device flat modules | Phase-0 `fold_virtual_cells` reduces node density before routing; use hierarchical/trunk `auto_net` routing and `suggest_clear_via()` hints when blocked. |
| **External repo availability in CI** (`serdes_sky130`, `sg13g2`, `cktir` benchmarks) | Offline unit tests validate committed `*.sketch.json` + `*.geom.json` schema, pairing, rail counts, and routed wires without external repos; full L3 cross-repo replay runs when checkouts are provided. |
| **Live LLM nondeterminism, rate limits, or secret leakage** | Pin `temperature=0.0`, persist sanitized summary + resulting lockfiles, record retry/VLM telemetry explicitly without silent catch-alls, and read API keys exclusively from environment variables. |
| **Rollback** | Each slice is an independent PR touching scoped JSON lockfiles, scripts, tests, or docs with zero breaking public API or schema removals; revert per slice commit SHA cleanly. |

---

## 7. Verification Matrix (L1–L5 + Visual Sign-Off) & Definition of Done

- **L1 (lint, unit, contract & docs hygiene):**
  - `ruff check src tests scripts`
  - `pytest -n 2 -q -rs`
- **L2 (host bridge integration):**
  - `CKTIR_REQUIRE_FLOW_BRIDGES=1 pytest -q -rs ./_cktir_host/tests/test_flow_bridge_integration.py`
- **L3 (benchmarks, strict audits & Pages):**
  - `python scripts/eval_sketch_touchstones.py --out /tmp/m17_touchstones`
  - `python scripts/eval_sketch_live_benchmark.py --mode fixture --suite core8 --out-dir /tmp/m17_core8`
  - `python scripts/eval_sketch_live_benchmark.py --mode live --suite analog12plus --auto-fold --max-vlm-rounds 2 --strict-continuity --out-dir /tmp/m17_live` (API key via env vars only)
  - `python scripts/eval_sketch_serdes_sky130.py --cktir-repo <cktir> --serdes-repo <serdes> --strict --out /tmp/m17_serdes.json`
  - `python scripts/build_pages_showcase.py --out-dir /tmp/m17_pages`
  - `python ./_cktir_host/benchmarks/external_pdk/audit_sar12_top.py --compiler flow --strict --out /tmp/sar12_top_flow`
- **L4 (blind held-out evaluation):**
  - If any `src/cktir_flow/` scoring/layout code changes, run aggregate-only evaluation against the frozen `why250/cktir-golden-schematics` held-out split (`heldout=49`); zero held-out IDs, individual results, or images in PRs or logs.
- **L5 (clean wheel install & CLI smoke):**
  - Build wheel and verify `cktir-flow --help`, `cktir-flow render`, `cktir-flow audit`, and `cktir-flow mcp` entry points with `cktir>=6.0.0`.
- **Visual sign-off (mandatory before M17 closure):**
  - Attach paired non-blind PNG images for (1) largest improvement, (2) worst regression / smallest gain, and (3) one seeded random non-blind circuit with exact metric and seed, plus maintainer sign-off on the live LLM gallery.

### Definition of Done

1. `_PRE_M17_TIER1_STUB_COUNTS` deleted; `12/12` touchstones and `8/8` core fixtures pass `check_signal_continuity=True` with `0` violations and `0` aesthetic warnings.
2. `8/8` SG13G2 modules and `12/12` SKY130 SerDes modules have committed paired `*.sketch.json` + `*.geom.json` lockfiles passing strict continuity (`0` violations, `0` aesthetic warnings, `100%` Tier-1 routed ratio, dual-rail/rail frames on powered multi-device modules).
3. `analog12plus` (`9` real `12–53` device circuits) `--mode live` frontier LLM/VLM run completed with sanitized scorecard committed/attached (`pass@1 >= 60%`, `post_repair_pass_rate >= 90%`, `>= 0.95` Tier-1 routed ratio, `0` silent VLM errors, `0` SVS regressions) and maintainer human visual sign-off recorded.
4. Zero-CDN Pages showcase refreshed across all 4 themes with `0` SVG audit errors; M16 and M17 plans archived; `README.md` & `CHANGELOG.md` updated for `M13`–`M17` convergence.
5. `src/cktir_flow/` `<= 9,602 / 10,000` raw LOC; `dependencies = ["cktir>=6.0.0"]` only; all required GitHub Actions CI jobs pass green.
