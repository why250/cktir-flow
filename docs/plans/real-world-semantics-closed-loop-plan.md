# Real-World Semantics Closed-Loop & Three-Repo Boundary Alignment Plan

- **Target Repository:** `why250/cktir-flow` (cross-repo Milestone coordinating `why250/cktir`, `why250/cktir-flow`, and `why250/cktir-eda`)
- **Pinned Host Baseline:** `why250/cktir@cf1df8bc64fa` (`v6.0.0`, `cktir-semantics/v0.2`)
- **Pinned Layout Engine Baseline:** `why250/cktir-flow@828bdca8860e` (`v0.28.0`, post-PR #125 Three-Ring boundary freeze; `99` src files, `26,989` LOC)
- **Pinned EDA Plugin Baseline:** `why250/cktir-eda@fc62a1d304ae` (`v0.5.0`, plus PR `#20@edb689f8c593`)
- **PR Classification:** `Milestone` (Plan Gate — plan-only commit on Draft PR; 4 sequenced cross-repo PRs `P1`–`P4`)
- **Document Path:** `docs/plans/real-world-semantics-closed-loop-plan.md`

---

## 1. Strategic Context & Three-Repo Boundary Alignment

`why250/cktir-eda#20` established the first end-to-end 3-way benchmark (`Auto` vs. coordinate-free `cktir.semantics v0.2` vs. hand-crafted `plan.json` / human Xschem `.sch` references) across all **20 real engineering modules** (`12` SKY130 SerDes 5G + `8` IHP SG13G2 2.4 GHz LC-VCO FPLL). That benchmark achieved **20/20 hard-gate pass** and **20/20 `1-WL SVS` pass**, with coordinate-free `cktir.semantics` averaging **`+0.95`** over zero-hint `Auto` (`63.8 -> 64.7`) and **`+3.88` pts** over hand-crafted `plan.json` on SerDes — while exposing **5 concrete generic gaps** in `cktir.semantics` and `cktir-flow`'s `semantics_bridge` / Ring-1 engine.

However, continuing to drive `cktir-flow` layout-engine optimization exclusively through `why250/cktir-eda` creates three structural problems:

1. **Inverted Ownership:** `cktir-eda` is the bidirectional EDA I/O plugin repository (`Xschem / KiCad / LTspice` round-trip, PDK symbol mapping, human `.sch` reference rendering). Layout-engine ratchets, `semantics_bridge` tuning, and Ring-1 compaction belong in `cktir-flow`.
2. **Detached PR Feedback:** Changes pushed to `cktir-flow` do not run the 20-module real-world semantics ratchet during `cktir-flow` PR CI, nor do they automatically refresh `https://why250.github.io/cktir-eda/`.
3. **Split SSOT:** The external benchmark manifest (`benchmarks/external_rf/sources.json`) already lives in `why250/cktir`, whereas the 20 `.semantics.json` overlays were introduced under `why250/cktir-eda/scripts/semantics_overlays/`.

### Target Three-Repo Responsibility Split (Zero Duplication, Ring-3 Clean)

| Repository | Canonical Responsibility | Consumes |
| :--- | :--- | :--- |
| **`why250/cktir`** | **Real-World Benchmark & Semantics SSOT:** Host `benchmarks/external_rf/semantics_overlays/*.semantics.json` right beside `benchmarks/external_rf/sources.json`; fix `cktir.semantics` signal-graph rail/pin bugs; gate all 20 overlays with `audit_semantics` in CI. | Core `cktir` only (zero third-party/EDA deps) |
| **`why250/cktir-flow`** | **Layout Engine Closed Loop & Real-World Ratchet:** Run the 20-module `Auto vs. cktir.semantics` benchmark & anti-regression ratchet directly in `cktir-flow` (pure SPICE -> CktIR -> `cktir-flow`, zero `cktir-eda` dependency); publish the 20-module real-world delta dashboard on `https://why250.github.io/cktir-flow/`; fix Ring-1 / `semantics_bridge` gaps (`G3`–`G5`); dispatch `cktir-eda` Pages rebuild on `main` merge. | `why250/cktir` + `serdes_sky130` + `SG13G2` (build-time only) |
| **`why250/cktir-eda`** | **EDA I/O & Human `.sch` Reference Portal:** Keep `_xschem_ref_svg.py` human `.sch` side-by-side comparison, 4×4 cross-EDA parity, ngspice Bode parity, and downloadable Xschem `.zip` bundles; load overlays from `--cktir-repo/benchmarks/external_rf/semantics_overlays/` (removing duplicate copies) and rebuild Pages on `repository_dispatch`. | `why250/cktir` + `why250/cktir-flow` |

---

## 2. Code-Grounded Baseline & Gap Table (`file:symbol`)

### Measured Baseline (`cktir@cf1df8b`, `cktir-flow@828bdca`, `cktir-eda#20@edb689f`)
- **`cktir-flow` codebase:** `99` Python source files, `26,989` LOC in `src/cktir_flow/`; `333+` pytest cases.
- **20-Module Real-World Benchmark (`use_cktir_semantics=True` with 20 v0.2 overlays):**
  - Hard-gate pass: **`20 / 20` (`100%`)**; `1-WL SVS` pass: **`20 / 20` (`100%`)**
  - Overall avg score (`20` modules): `Auto = 63.8`, `cktir.semantics = 64.7` (`Δ = +0.95`)
  - SG13G2 avg score (`8` modules): `Auto = 83.7`, `cktir.semantics = 81.2` (`Δ = -2.5`, dragged down by `G3`/`G4` on `lc_vco_noind`, `lc_vco`, `loop_filter`)
  - SKY130 SerDes avg score (`12` modules): `Auto = 50.5`, `cktir.semantics = 53.8` (`Δ = +3.3` vs Auto; `+3.88` vs `plan.json = 49.9`)

### Code-Grounded Gaps

| ID | Repo & Exact `file:symbol` | Root Cause | Measured Impact (`20`-Module Suite) |
| :--- | :--- | :--- | :--- |
| **G1** | `why250/cktir`: `src/cktir/semantics.py:build_signal_graph` (L97–104) | `power, ground = classify_rails(module)` is unconditionally unioned with `module.semantics["rails"]`, so explicit `semantics.rails` cannot override false-positive heuristic rail guesses. | `sky130_serdes_lc_vco_5g` (`-2.1`): differential RF outputs `vp`/`vn` misclassified as power/ground rails, breaking `Xcore -> vp/vn -> Xdiv2` signal paths in `G_sig`. |
| **G2** | `why250/cktir`: `src/cktir/semantics.py:_SUBSTRATE_PINS` & `build_signal_graph` (L18, L122–127) | `_SUBSTRATE_PINS = {"B", "SUB", "DNW", "ISO"}` strips pin `"b"` unconditionally on subcircuit instances (`inst.pin_bindings`), even for 2-terminal passive/tgate subcircuits (`a`/`b` terminals). | `sky130_serdes_ldo_hv18`: signal pins `Xrefgate.b=ref_start` and `Xrtop.b=fb_return` dropped from `G_sig`, preventing natural end-to-end `signal_paths`. |
| **G3** | `why250/cktir-flow`: `src/cktir_flow/layer_b/semantics_bridge.py:seed_plan_from_semantics` (L105–114) & `src/cktir_flow/layer_b/p4_semantic.py:_compute_group_col_offsets` (L43–93) | Every `blocks` entry is emitted with strict sequential `order: idx` alongside `symmetry_pairs`. Peripheral well-tie/sub-tie resistor blocks displace symmetric cross-coupled active cores. | `sg13g2_lc_vco_noind` (`86.4 -> 70.0`, **`-16.4`**, crossings `10 -> 21`); `sg13g2_lc_vco` (`80.3 -> 71.2`, **`-9.1`**). |
| **G4** | `why250/cktir-flow`: `src/cktir_flow/layer_b/semantics_bridge.py:seed_plan_from_semantics` (L105–114) | Sequential `groups` ordering on purely passive networks (RC loop filters, bridged T-coils) overrides native vertical shunt-RC column alignment (`p4_orient._align_shunt_vertical_passives`). | `sky130_serdes_tcoil_5g` (`91.3 -> 80.4`, **`-10.9`**, crossings `6 -> 12`); `sg13g2_loop_filter` (`94.1 -> 86.9`, **`-7.2`**). |
| **G5** | `why250/cktir-flow`: `src/cktir_flow/layer_b/p4_semantic.py` & Ring-1 router (`distant_net_stubs`) | On dense 30–112 device/instance blocks, group inter-stage spacing inflates horizontal wire spans and pushes nets over the `max_stub_span_x` threshold. | `sspd_5g` (`36 -> 49` stubs), `div_ab_5g` (`13 -> 20` stubs), `ldo_hv18` (`10 -> 20` stubs), `bandgap_ref` (`3 -> 6` stubs). |
| **G6** | Cross-repo: `why250/cktir-flow/.github/workflows/pages.yml`, `scripts/build_pages_showcase.py`, and `why250/cktir-eda/.github/workflows/pages.yml` | No 20-module real-world ratchet in `cktir-flow` CI/Pages; overlays duplicated outside `cktir/benchmarks/external_rf/`; `cktir-flow` merges do not trigger `cktir-eda` Pages refresh. | Layout improvements in `cktir-flow` have delayed/manual visibility against human `.sch` references and lack automated real-world regression gating. |

---

## 3. Multi-PR Execution Matrix (`P1`–`P4`)

| PR | Target Repo | Scope & Deliverables | Depends On | Parallelizable | Est. LOC Delta | Risk | CI Impact |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: | :--- |
| **P1** | `why250/cktir` | **Semantics `G_sig` Fixes & Overlay SSOT:** Fix **G1** (when `module.semantics["rails"]` explicitly declares `power` or `ground`, treat it as authoritative rather than unioning heuristic `classify_rails` guesses) and **G2** (strip `"B"` only on MOS/BJT primitives or `>= 4`-pin bulk-bearing instances, never 2-terminal/tgate `"a"`/`"b"` signal pins); promote the 20 coordinate-free `.semantics.json` overlays to `benchmarks/external_rf/semantics_overlays/` with unit tests and `audit_semantics` contract check. | Plan Gate approval | Independent (start first) | `+50 / -10` (code) + `20` JSON overlays | Low | L1 (`ruff` + `pytest`, `< 2s`) |
| **P2** | `why250/cktir-flow` | **Real-World 20-Module Ratchet & Pages Tab:** Add `scripts/eval_real_world_semantics.py` (reads `--cktir-repo/benchmarks/external_rf/sources.json` + `semantics_overlays/`, compiles `Auto` vs. `cktir.semantics` across all 20 modules, emits `real_world_semantics_summary.json` and ratchet JSON); integrate a "Real-World 20-Module Semantics" section into `scripts/build_pages_showcase.py` and `.github/workflows/pages.yml`. | P1 (or local overlay flag) | After P1 | `+260 / -20` | Low | L1 + Pages (`+35s` build time) |
| **P3** | `why250/cktir-flow` | **`semantics_bridge` & Ring-1 Generic Fixes (G3–G5):** (a) Classify passive/well-tie auxiliary groups as soft/unordered peripheral clusters in `semantics_bridge.py` so symmetric active motifs (`cross_coupled_pair`, `diff_pair`, `current_mirror`) are never displaced (**G3**); (b) suppress strict sequential inter-stage column offsets for purely passive networks so vertical shunt-RC alignment holds (**G4**); (c) tighten group inter-stage spacing and scale `distant_net_stubs` compaction on dense `>= 25`-element blocks (**G5**); add regression tests in `tests/`. | P2 (ratchet in place) | Sequential after P2 | `+160 / -40` | Medium | L1 + Golden + 20-module ratchet |
| **P4** | `why250/cktir-eda` + `why250/cktir-flow` | **SSOT Cleanup & Cross-Repo Pages Dispatch:** Update `cktir-eda/scripts/_semantics_harness.py` to resolve overlays from `--cktir-repo/benchmarks/external_rf/semantics_overlays/` first and remove duplicate local copies; add `repository_dispatch` (`types: [cktir-flow-updated]`) to `cktir-eda/.github/workflows/pages.yml` triggered at the end of `cktir-flow/.github/workflows/pages.yml` on `main`. | P1, P2 | Parallel with P3 | `+45 / -1800` (dedup JSON) | Low | L1 + Pages dispatch |

---

## 4. Explicit Interface, Schema & CLI Contracts

1. **`cktir.semantics.build_signal_graph(module: Module) -> SignalGraph` (`P1`):**
   - If `isinstance(sr := (module.semantics or {}).get("rails"), Mapping)`:
     - When `sr.get("power")` is explicitly provided (non-empty sequence), use `_expand(sr["power"])` as `power` instead of unioning `classify_rails(module)[0]`.
     - When `sr.get("ground")` is explicitly provided (non-empty sequence), use `_expand(sr["ground"])` as `ground` instead of unioning `classify_rails(module)[1]`.
     - When omitted, fall back to `classify_rails(module)` (100% backward compatible for unannotated modules).
   - Pin stripping on `inst.pin_bindings`: strip `"SUB"`, `"DNW"`, `"ISO"` unconditionally; strip `"B"` on instances **only** when `"A"` is **not** also a pin name (preserving 2-terminal `a`/`b` passives and `a`/`b`/`en`/`en_b` transmission gates while still stripping MOSFET `D/G/S/B` bulk pins).
2. **`scripts/eval_real_world_semantics.py` CLI (`P2`, `why250/cktir-flow`):**
   - `python3 scripts/eval_real_world_semantics.py --cktir-repo <path> --serdes-repo <path> --sg13g2-repo <path> --out-dir <path> [--fail-on-hard-gate]`
   - Emits `<out-dir>/real_world_semantics_summary.json` conforming to `cktir-flow-real-world-semantics/v1` with `aggregates` (`total_modules`, `hard_gates_passed`, `avg_auto_score`, `avg_semantics_score`, `avg_delta_sem_vs_auto`, `sg13g2_avg_semantics_score`, `serdes_avg_semantics_score`) and per-module `auto` / `semantics` metrics.
3. **`semantics_bridge.seed_plan_from_semantics(module)` (`P3`, `why250/cktir-flow`):**
   - Preserve exact return schema `semantic-layout-plan-v3` (`partial: True`, `placements: []`).
   - Auxiliary well-tie / substrate-tie groups (all devices are 2-terminal passives connected solely to rails/substrate nets) are omitted from ordered stage `groups` so they do not compete with active symmetric cores.
   - Purely passive modules (zero active MOSFET/BJT/subckt-active stages) emit `rails`, `matching`, `signal_paths`, and `port_sides` without forcing multi-band `order` offsets that break vertical shunt-RC alignment.
4. **Cross-Repo Pages Dispatch (`P4`):**
   - `cktir-eda/.github/workflows/pages.yml` adds `repository_dispatch: { types: [cktir-flow-updated] }`.
   - `cktir-flow/.github/workflows/pages.yml` adds a best-effort (`continue-on-error: true`) dispatch step using a scoped `PAGES_DISPATCH_TOKEN` secret when present.

---

## 5. Non-Goals, Guardrails & Risk Mitigations

- **Strict Three-Ring Boundary Preservation:** `cktir-flow` never imports `cktir_eda`, never parses Xschem `.sch` files, and never adds topology-specific `p4_*` branches (`cktir-flow#125` freeze remains intact).
- **Apache-2.0 Cleanliness:** External benchmark repos (`why250/serdes_sky130`, `why250/SG13G2_2.4GHz_LC_VCO_FPLL`) are shallow-cloned at CI/Pages build time only and never vendored into any of the three repositories.
- **Zero-Coordinate Overlays:** All `benchmarks/external_rf/semantics_overlays/*.semantics.json` files remain strictly `cktir-semantics/v0.2` (zero coordinates, zero `col`/`row`/`placements`).
- **Steady-State LOC Budget:** Net `cktir-flow` `src/` delta across `P2`–`P3` is `<= +160 LOC` (`< 0.6%` of `26,989` LOC); `cktir` core delta is `<= +50 LOC` (well within `cktir#137` per-ring LOC budgets).

### Risks & Mitigations
- **Risk (P1):** Changing `build_signal_graph` explicit-rails precedence could affect existing `cktir` tests that specify only partial rails in `semantics.rails`.
  - **Mitigation:** Override `power` and `ground` independently (if only `ground` is declared, `power` still uses `classify_rails`), and run full `cktir` `pytest -q` suite.
- **Risk (P3):** Softening passive/auxiliary `groups` in `semantics_bridge` could regress existing golden corpus scores in `cktir-flow`.
  - **Mitigation:** Gate `P3` on both the existing 4-layer `cktir-flow` golden/heldout anti-regression ratchet AND the new 20-module real-world ratchet (`0` hard-gate regressions, net positive `avg_delta_sem_vs_auto`).
- **Risk (P4):** Missing `PAGES_DISPATCH_TOKEN` secret in forks or before token configuration could fail `cktir-flow` Pages deploys.
  - **Mitigation:** Guard the dispatch step with `if: ${{ secrets.PAGES_DISPATCH_TOKEN != '' }}` and `continue-on-error: true`.

---

## 6. Verification Commands & Acceptance Dashboard

### Verification Commands

```bash
# P1 (why250/cktir)
ruff check src tests
pytest -q

# P2 & P3 (why250/cktir-flow)
ruff check src tests scripts
pytest -q
python3 scripts/eval_real_world_semantics.py \
  --cktir-repo ../cktir \
  --serdes-repo ../serdes_sky130 \
  --sg13g2-repo ../SG13G2_2.4GHz_LC_VCO_FPLL \
  --out-dir /tmp/cktir_flow_rw_eval \
  --fail-on-hard-gate

# P4 (why250/cktir-eda)
ruff check src tests scripts
pytest -q
```

### Before vs. Target Acceptance Dashboard

| Metric | Baseline (`828bdca` / `cktir-eda#20`) | Target (After `P1`–`P4`) |
| :--- | :---: | :---: |
| Real-world `cktir-semantics/v0.2` overlay SSOT | `cktir-eda/scripts/` (duplicated) | `cktir/benchmarks/external_rf/semantics_overlays/` (`20/20` CI-audited) |
| `cktir.semantics` `G_sig` false-rail / `"b"`-pin bugs (`G1`, `G2`) | `2` open bugs (`lc_vco_5g`, `ldo_hv18`) | **`0`** (`vp`/`vn` & `Xrefgate`/`Xrtop` paths clean in `G_sig`) |
| 20-module Mode B hard-gate pass rate | `20 / 20` (`100%`) | **`20 / 20` (`100%`)** (no regressions) |
| SG13G2 avg score (`8` modules): Auto vs. `cktir.semantics` | `83.7` vs. `81.2` (`-2.5`) | **`>= 84.5`** (`>= +0.8` over Auto; `lc_vco*` & `loop_filter` non-regressing) |
| Overall 20-module avg `Δ Sem − Auto` | `+0.95` (`63.8 -> 64.7`) | **`>= +3.0`** (`>= 66.8` avg) |
| `sky130_serdes_tcoil_5g` (`G4`) & `sg13g2_lc_vco_noind` (`G3`) `Δ Sem − Auto` | `-10.9` / `-16.4` | **`>= -1.0`** (regression eliminated) |
| `cktir-flow` Pages & CI real-world ratchet | Missing (`cktir-eda` only) | Live on `why250.github.io/cktir-flow/` + auto-dispatch to `cktir-eda` |
