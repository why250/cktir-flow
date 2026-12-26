# Milestone M12 Plan: 12-Module SKY130 SerDes 5G $10\mathbb{Z}^2$ Sketch End-to-End Verification & Cross-Repo Pages Upgrade

- **Status:** Proposed (Plan Gate PR)
- **Target Repositories:** `why250/cktir-flow` (primary), `why250/cktir-eda` (Wave 2 Track D cross-repo PR)
- **Baseline:** `why250/cktir-flow@80df1966f7da` (v0.29.0 RC, M1–M11 complete), `why250/cktir-eda@326b853e`, `why250/serdes_sky130@6b55602d`
- **License & Hygiene Guardrails:** Apache-2.0 clean-room; **zero** new third-party runtime dependencies; **zero** edits to `pyproject.toml`; **zero** vendoring of external SPICE netlists; 100% zero-CDN GitHub Pages output; English-only repo files/commits/PRs.

---

## 1. Code-Grounded Baseline & Motivation

### 1.1 Why Public Showcases Still Render Legacy `P1–P7` Schematics
A code-grounded audit of both GitHub Pages pipelines identified the exact causes:
1. **`cktir-flow` Pages (`scripts/build_pages_showcase.py`, `scripts/eval_real_world_semantics.py`):**
   - `index.html` and `real_world_semantics.html` invoke `FlowSchematicCompiler.compile(..., solver="flow")` (`P1–P7` legacy pipeline).
   - The $10\mathbb{Z}^2$ Sketch micro-kernel (`M1–M11`) is currently displayed only on `sketch_showcase.html` for the 8 M8/M9 benchmark circuits.
2. **`cktir-eda` Pages (`scripts/build_pages_showcase.py`, `scripts/_sg13g2_compare.py`):**
   - Pages builds green (`51791866617`, `cktir-eda@326b853e`) against latest `cktir-flow@main`, but neither `why250/serdes_sky130` nor `why250/SG13G2_2.4GHz_LC_VCO_FPLL` stores `*.geom.json` sidecars, and `cktir-flow`'s `_try_compile_sketch_sidecar` only checks `module.source_path` (which is `None` for in-memory `import_spice_text()` modules).
   - Consequently, both `why250.github.io/cktir-eda/#serdes` and `#sg13g2` fall back to legacy `P1–P7`.
3. **Xschem Lattice Scaling Mismatch (`cktir-eda/src/cktir_eda/backend_xschem.py:357`):**
   - `reanchor_geometry_plan(geometry_plan, mod.devices, 20.0, _xschem_allowed, scale=1.0, ...)` hardcodes `scale=1.0` with `target_grid_step=20.0`. When given a Sketch `ModuleGeometryPlan v2` (`grid_step=10.0`), odd $10\mathbb{Z}^2$ coordinates are rounded onto $20\mathbb{Z}^2$ instead of scaled by `20.0 / geometry_plan.grid_step = 2.0` (exact lattice isomorphism).

### 1.2 Verified Inventory: 12 SKY130 SerDes 5G Modules (`why250/serdes_sky130@6b55602d`)
Audited live via `cktir.import_spice.import_spice_text` + `cktir.parse_design_dict` against `cktir/benchmarks/external_rf/sources.json`:
- **Totals:** `12` modules, `259` primitive devices, `168` subcircuit instances, `8` device kinds (`nmos: 120`, `pmos: 102`, `cap: 20`, `res: 11`, `ind: 3`, `mutual: 1`, `vswitch: 1`, `vsrc: 1`).
- **Symbol & Geometry Readiness:** `0` unsupported device kinds — `sketch/geom_table.py` and `sketch/symbols.py` already implement `nmos`, `pmos`, `res`, `cap`, `ind`, `vsrc`, `mutual`, `vswitch`, and hierarchical `subckt` (`resolve_subckt_geometry` + `_subckt_glyph` / `_gate_glyph`), and `sketch/compiler.py` already resolves `module.instances`.

| # | `task_id` | `top_module` | Type | Devs | Insts | Ports | Device Kinds |
|---|---|---|---|---:|---:|---:|---|
| 1 | `sky130_serdes_hs_esd_5g` | `hbm_source_2kv` | Flat | 6 | 0 | 2 | `cap:2, vswitch:1, vsrc:1, res:1, ind:1` |
| 2 | `sky130_serdes_tcoil_5g` | `hs_tcoil_m5m4_em` | Flat | 13 | 0 | 4 | `res:5, ind:2, mutual:1, cap:5` |
| 3 | `sky130_serdes_lf_5g` | `lf_5g_prog_pdk` | Flat | 43 | 0 | 6 | `nmos:18, pmos:14, cap:6, res:5` |
| 4 | `sky130_serdes_cp_v5` | `cp_5g_prog_pdk` | Flat | 73 | 0 | 11 | `nmos:37, pmos:34, cap:2` |
| 5 | `sky130_serdes_pfd_5g` | `pfd_5g_prog_pdk` | Flat | 112 | 0 | 11 | `nmos:60, pmos:52` |
| 6 | `sky130_serdes_ctle_5g` | `serdes_rx_ctle_shunt_5g_w3_pdk` | Hier | 0 | 1 | 9 | `subckt` only |
| 7 | `sky130_serdes_lc_vco_5g` | `vco5g_lc_div2_oct_pdk` | Hier | 0 | 2 | 13 | `subckt` only |
| 8 | `sky130_serdes_slicer_5g` | `serdes_rx_dt_slicer_5g` | Hier | 0 | 2 | 13 | `subckt` only |
| 9 | `sky130_serdes_div_ab_5g` | `pll_div_ab_5g_v2` | Hier | 0 | 19 | 8 | `subckt` only |
| 10 | `sky130_serdes_pi_v4_5g` | `serdes_rx_pi_4ph_iq_8ph` | Hier | 0 | 28 | 43 | `subckt` only |
| 11 | `sky130_serdes_ldo_hv18` | `serdes_pll_supply_hv18_v2_cur_probe` | Mixed | 7 | 31 | 15 | `nmos:5, pmos:2` + 31 subckts |
| 12 | `sky130_serdes_sspd_5g` | `sspd_5g_pdk` | Mixed | 5 | 85 | 13 | `cap:5` + 85 subckts |

### 1.3 Current `cktir-flow` Quality & LOC Baseline (`main@80df1966f7da`)
- `src/cktir_flow/` raw LOC: **`26,209 / 26,250`** (`101` modules, **`41` LOC headroom**; `sketch/render_svg.py = 338`, `cli.py = 491`).
- `eval_sketch_touchstones.py`: `12/12` pass, `0` hard violations, `0` aesthetic warnings, `0.88 ms` median lockfile replay.
- `eval_sketch_live_benchmark.py --mode fixture`: `8/8` pass (`100%` first-pass), `0` hard violations, `0` aesthetic warnings, `7.34 ms` max lockfile replay.

---

## 2. Exact `file:symbol` Gap Table

| Gap ID | Repo | `file:symbol` | Current Behavior | Target M12 Behavior |
|---|---|---|---|---|
| **G1** | `cktir-flow` | `src/cktir_flow/config.py:FlowConfig` | No `sketch_dir` lookup path for external sidecars | Add optional `sketch_dir: str \| Path \| None = None` |
| **G2** | `cktir-flow` | `src/cktir_flow/sketch/pipeline.py:discover_sketch_sidecar` & `src/cktir_flow/compiler.py:_try_compile_sketch_sidecar` | Only checks sibling files of `module.source_path` (`None` for in-memory SPICE imports) | When `source_path` has no sibling sidecar and `config.sketch_dir` is set, resolve `<sketch_dir>/<module.name>.geom.json` (or `.sketch.json`) |
| **G3** | `cktir-flow` | `benchmarks/sketch_serdes_sky130/` & `scripts/eval_sketch_serdes_sky130.py` (new) | No $10\mathbb{Z}^2$ lockfiles or evaluation ratchet for the 12 SKY130 SerDes 5G modules | 12 verified Apache-2.0 `*.geom.json` lockfiles (zero vendored SPICE) + deterministic `eval_sketch_serdes_sky130.py` ratchet (`12/12` pass, `0` violations, `0` aesthetic warnings) |
| **G4** | `cktir-flow` | `scripts/build_pages_showcase.py`, `scripts/_common/sketch_showcase_template.py`, `scripts/_common/real_world_template.py` | `index.html` & `real_world_semantics.html` showcase legacy `P1–P7` only; `sketch_showcase.html` shows only 8 benchmarks | Add 12 SKY130 SerDes modules to `sketch_showcase.html` (4 themes + net highlight + DC-OP toggle), promote $10\mathbb{Z}^2$ Sketch on `index.html`, and add Sketch vs Legacy `P1–P7` view toggle on `real_world_semantics.html` |
| **G5** | `cktir-eda` | `src/cktir_eda/backend_xschem.py:357` (`_export_xschem_module`) | Calls `reanchor_geometry_plan(..., 20.0, ..., scale=1.0)` regardless of `geometry_plan.grid_step` | Compute `scale = 20.0 / geometry_plan.grid_step` when `0 < geometry_plan.grid_step < 20.0` (`2.0` for $10\mathbb{Z}^2$), preserving exact integer lattice mapping |
| **G6** | `cktir-eda` | `scripts/build_pages_showcase.py`, `scripts/_sg13g2_compare.py` | Renders legacy `P1–P7` for `#serdes` and `#sg13g2` with no `sketch_dir` wired | Pass `FlowConfig(sketch_dir=...)` pointing to `cktir-flow`'s verified `*.geom.json` directories for SKY130 SerDes (12/12) & SG13G2 touchstones, displaying Sketch-backed Xschem/SVG schematics with SVS 0-mismatch verification |

---

## 3. Parallel-First Wave DAG & Execution Matrix

```text
Wave 0 (Plan Gate — this PR, cktir-flow)
   └── docs/sketch-m12-plan  ──► User Merge Approval
                                       │
         ┌─────────────────────────────┴─────────────────────────────┐
         ▼                                                           ▼
Wave 1 — Track A (cktir-flow)                              Wave 1 — Track B (cktir-flow)
  feat/m12-sketch-dir-sidecar                                feat/m12-sky130-serdes-12mod
  • FlowConfig.sketch_dir + sidecar fallback                 • 12 SKY130 SerDes *.geom.json lockfiles
  • Unit tests + strict <= +25 src LOC                       • scripts/eval_sketch_serdes_sky130.py
         │                                                           │
         └─────────────────────────────┬─────────────────────────────┘
                                       ▼ (after Track A & B merge)
         ┌─────────────────────────────┴─────────────────────────────┐
         ▼                                                           ▼
Wave 2 — Track C (cktir-flow)                              Wave 2 — Track D (cktir-eda)
  feat/m12-pages-sketch-upgrade                              feat/m12-xschem-sketch-bridge-and-pages
  • sketch_showcase.html (+12 SerDes)                        • backend_xschem.py 10->20 lattice scale
  • index.html & real_world_semantics.html                   • build_pages_showcase.py & _sg13g2_compare.py
    Sketch-first upgrade (zero-CDN)                            wired to cktir-flow *.geom.json sidecars
         │                                                           │
         └─────────────────────────────┬─────────────────────────────┘
                                       ▼
Wave 3 — Signoff & Archival (cktir-flow)
  docs/m12-signoff-and-archive
  • Verify both GitHub Pages deploys green (cktir-flow + cktir-eda)
  • Archive M12 plan to docs/plans/archive/, update CHANGELOG.md
```

---

## 4. Disjoint Write-Sets & Per-Track LOC Quotas

| Wave / Track | Repo | Branch | Disjoint Write-Set | `src/` LOC Quota |
|---|---|---|---|---|
| **W0 Plan Gate** | `cktir-flow` | `docs/sketch-m12-plan` | `docs/plans/sketch-m12-sky130-serdes-12mod-and-pages-upgrade-plan.md` | `0` |
| **W1 Track A** | `cktir-flow` | `feat/m12-sketch-dir-sidecar` | `src/cktir_flow/config.py`, `src/cktir_flow/sketch/pipeline.py`, `src/cktir_flow/compiler.py`, `tests/test_sketch_sidecar_dir.py` | `<= +25` (total `<= 26,234 / 26,250`) |
| **W1 Track B** | `cktir-flow` | `feat/m12-sky130-serdes-12mod` | `benchmarks/sketch_serdes_sky130/*.geom.json`, `scripts/eval_sketch_serdes_sky130.py`, `tests/test_sketch_serdes_sky130.py` | `0` (`src/` untouched) |
| **W2 Track C** | `cktir-flow` | `feat/m12-pages-sketch-upgrade` | `scripts/build_pages_showcase.py`, `scripts/_common/sketch_showcase_template.py`, `scripts/_common/real_world_template.py`, `tests/test_pages_showcase_sketch.py` | `0` (`src/` untouched) |
| **W2 Track D** | `cktir-eda` | `feat/m12-xschem-sketch-bridge-and-pages` | `src/cktir_eda/backend_xschem.py`, `scripts/build_pages_showcase.py`, `scripts/_sg13g2_compare.py`, `tests/test_xschem_sketch_geometry.py` | `<= +20` in `cktir-eda/src/` |
| **W3 Signoff** | `cktir-flow` | `docs/m12-signoff-and-archive` | `docs/plans/archive/...`, `CHANGELOG.md` | `0` |

*File-level safety ceilings preserved:* `src/cktir_flow/` total `<= 26,250`, every `sketch/*.py <= 400` (`<= 340` soft target), every `src/cktir_flow/*.py <= 600` (`560` soft cap).

---

## 5. Explicit Interface, Schema & CLI Contracts

1. **`FlowConfig.sketch_dir` (`src/cktir_flow/config.py`):**
   - Field: `sketch_dir: str | Path | None = None` (default `None`, 100% backward compatible).
2. **`discover_sketch_sidecar` (`src/cktir_flow/sketch/pipeline.py`):**
   - Signature: `discover_sketch_sidecar(source_path: str | Path | None, *, module_name: str | None = None, sketch_dir: str | Path | None = None) -> tuple[str, Path] | None`
   - Precedence:
     1. Sibling `<stem>.geom.json` / `<stem>.sketch.json` next to `source_path` (unchanged existing behavior).
     2. If none found and `sketch_dir` is set and `module_name` is non-empty: `<sketch_dir>/<module_name>.geom.json`, then `<sketch_dir>/<module_name>.sketch.json`.
   - Zero silent fallback on malformed JSON: invalid lockfiles still raise explicitly.
3. **SKY130 SerDes Lockfile Naming (`benchmarks/sketch_serdes_sky130/`):**
   - Filenames match `top_module` verbatim (`<top_module>.geom.json`, e.g., `hbm_source_2kv.geom.json`, `hs_tcoil_m5m4_em.geom.json`, `pfd_5g_prog_pdk.geom.json`, `sspd_5g_pdk.geom.json`) so `FlowConfig(sketch_dir="benchmarks/sketch_serdes_sky130")` resolves all 12 modules automatically with zero task-ID mapping table.
   - Schema: `cktir-flow/sketch-geom/v1` (verified by `cktir-flow audit`).
4. **Evaluator CLI (`scripts/eval_sketch_serdes_sky130.py`):**
   - `python3 scripts/eval_sketch_serdes_sky130.py --cktir-repo ../cktir --serdes-repo <path> [--lock-dir benchmarks/sketch_serdes_sky130] [--out <json>] [--strict]`
   - Emits summary JSON with per-module `{task_id, top_module, devices, instances, violations, aesthetic_warnings, replay_ms, passed}` and exits non-zero under `--strict` if any module fails or has `> 0` violations/warnings.
5. **Xschem Grid Scale Contract (`cktir-eda/src/cktir_eda/backend_xschem.py`):**
   - `grid_step = float(getattr(geometry_plan, "grid_step", 20.0) or 20.0)`
   - `scale = (20.0 / grid_step) if 0.0 < grid_step < 20.0 else 1.0`
   - Preserves `scale = 1.0` for legacy `P1–P7` (`grid_step == 20.0`) and applies exact `scale = 2.0` for $10\mathbb{Z}^2$ Sketch (`grid_step == 10.0`).

---

## 6. Non-Goals & Compatibility Guardrails

- **No vendoring of external SPICE netlists:** `benchmarks/sketch_serdes_sky130/*.geom.json` stores only coordinate/routing geometry authored under Apache-2.0 — never copies `.spice` files or device model parameters from `why250/serdes_sky130` or `SG13G2_2.4GHz_LC_VCO_FPLL`.
- **No removal of legacy `P1–P7`:** `solver="flow"` and `use_cktir_semantics=True` remain fully intact and tested for backward compatibility and baseline comparison.
- **No `pyproject.toml` edits or new runtime dependencies.**
- **No CDN assets:** All upgraded Pages HTML files (`index.html`, `sketch_showcase.html`, `real_world_semantics.html`, `cktir-eda/index.html`) must remain 100% self-contained offline HTML with zero external `<script>` / `<link>` URLs.
- **No autonomous merging:** Every PR waits for 100% green GitHub Actions CI and explicit user merge confirmation.

---

## 7. Risks & Mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Large flat/mixed SerDes modules (`pfd_5g_prog_pdk`: 112 devs; `sspd_5g_pdk`: 85 insts) trigger corridor congestion or aesthetic warnings | Medium | High | Use hierarchical/banded column grouping and explicit rail corridors in `*.geom.json`; verify every module through `compile_lockfile` + `audit_sketch_aesthetics` (`0` hard violations, `0` warnings) + `cktir-flow audit` |
| `src/cktir_flow/` approaches the `26,250` raw LOC ceiling (`41` LOC headroom) | Medium | Medium | Cap Track A at `<= +25` raw LOC in `src/`; keep Tracks B & C 100% in `scripts/`, `benchmarks/`, and `tests/` (`0` `src/` LOC) |
| `cktir-eda` CI runs without `why250/serdes_sky130` checked out in PR unit tests | Low | Medium | Unit tests in `cktir-eda` use synthetic $10\mathbb{Z}^2$ `ModuleGeometryPlan` fixtures; full 12-module SKY130 SerDes + SG13G2 Pages build runs in `cktir-eda/.github/workflows/pages.yml` where both repos are already checked out |
| Xschem SVS regression when scaling $10\mathbb{Z}^2 \to 20\mathbb{Z}^2$ | Low | High | Verify `reanchor_geometry_plan` pin-collision avoidance + run `cktir-eda` SVS check (`0` mismatches) on all 12 SerDes modules before opening Track D PR |

---

## 8. Verification Commands & Before-vs-Target Quantitative DoD

### Copy-Pasteable Verification Commands
```bash
# 1. Docs & LOC hygiene (every PR in cktir-flow)
export PYTHONPATH="$PWD:$PWD/src:$PWD/scripts:$PWD/../cktir/src"
pytest -q -rs tests/test_pr5_tooling_and_docs_hygiene.py
python3 -c 'import pathlib; p=pathlib.Path("src/cktir_flow"); print("src LOC:", sum(len(f.read_text().splitlines()) for f in p.rglob("*.py")))'

# 2. Track A unit tests
pytest -q -rs tests/test_sketch_sidecar_dir.py

# 3. Track B 12-module SKY130 SerDes 5G end-to-end verification
python3 scripts/eval_sketch_serdes_sky130.py \
  --cktir-repo ../cktir \
  --serdes-repo /tmp/m12_audit/serdes_sky130 \
  --lock-dir benchmarks/sketch_serdes_sky130 \
  --strict
python3 -m cktir_flow.cli audit benchmarks/sketch_serdes_sky130

# 4. Track C Pages showcase build & zero-CDN verification
python3 scripts/build_pages_showcase.py \
  --out-dir /tmp/m12_pages_out \
  --cktir-repo ../cktir \
  --serdes-repo /tmp/m12_audit/serdes_sky130
pytest -q -rs tests/test_pages_showcase_sketch.py

# 5. Track D (in cktir-eda) Xschem bridge + SVS verification
pytest -q -rs tests/test_xschem_sketch_geometry.py
```

### Before-vs-Target Quantitative DoD

| Metric | Before (M11 Baseline) | M12 Target |
|---|---|---|
| SKY130 SerDes 5G modules with verified $10\mathbb{Z}^2$ `*.geom.json` | `0 / 12` | **`12 / 12`** (`259` devs + `168` insts) |
| Hard violations across 12 SKY130 SerDes modules | N/A | **`0`** |
| `audit_sketch_aesthetics` warnings across 12 SKY130 SerDes modules | N/A | **`0`** |
| `cktir-flow audit` pass rate on `benchmarks/sketch_serdes_sky130/` | N/A | **`12 / 12`** (exit `0`) |
| `cktir-flow` Pages `sketch_showcase.html` circuits | `8` (benchmarks only) | **`20`** (`8` benchmarks + `12` SKY130 SerDes, 4 themes) |
| `cktir-flow` Pages `index.html` / `real_world_semantics.html` | Legacy `P1–P7` only | **$10\mathbb{Z}^2$ Sketch primary + Legacy `P1–P7` comparison** |
| `cktir-eda` Xschem $10\mathbb{Z}^2 \to 20\mathbb{Z}^2$ lattice scale | `scale=1.0` (rounding drift) | **`scale=2.0` exact lattice isomorphism + SVS `0` mismatches** |
| `cktir-eda` Pages `#serdes` & `#sg13g2` showcase engine | Legacy `P1–P7` | **$10\mathbb{Z}^2$ Sketch-backed Xschem/SVG** |
| `src/cktir_flow/` raw LOC | `26,209 / 26,250` | **`<= 26,250`** |
| Zero-CDN Pages compliance (`cktir-flow` + `cktir-eda`) | `100%` | **`100%`** |
