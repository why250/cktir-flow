# cktir-flow v0.18.x Improvement Plan: Automated Continuous "Sync -> Calibrate -> Iterate" Loop with `why250/cktir-golden-schematics`

**Status**: Implemented (`v0.18.3`)  
**Target Versions**: `v0.18.0` – `v0.18.3`  
**Baseline Commit**: `main@6d8f0fc` (`v0.17.3`, live on PyPI)  
**Companion Corpus**: `why250/cktir-golden-schematics` (`CC0-1.0`, `main@5e6a6f0`, `165` verified circuits: `116` calibration / `49` heldout)  
**Date**: 2026-12-15

---

## 1. Live 165-Circuit & Code-Grounded Baseline (`main@6d8f0fc`)

First full run of `v0.17.3` against all **165 verified CC0-1.0 circuits** in `why250/cktir-golden-schematics`:

| Dimension | Measured Baseline | Notes |
| :--- | :--- | :--- |
| **Source footprint** | `58` src files, `13,828` raw lines | Max file: `layer_c/router.py` (`548`), `layer_b/p6_closure.py` (`540`); `0` `> 560`; `ruff` `0` errors |
| **165-circuit compile rate** | **`164/165` (`99.4%`)** (`115/116` cal, `49/49` heldout) | Only `1` circuit failed SPICE import (`sin=` stimulus) |
| **Calibration split (`n = 115`)** | Accuracy **`72.2%`**, Inversion **`35.6%`** (`41/115`), Mean Gap **`+13.26`** | Skewed by classless `<g>` over-counting (`G_util` inflated `-0.78`, `G_departures` inflated `-13.63`) |
| **Held-out split (`n = 49`)** | Accuracy **`55.1%`**, Inversion **`55.1%`** (`27/49`), Mean Gap **`+0.33`** | Same classless metric inflation crushed several Golden scores to `0.0` (`6xt79thkaz`, `dma8n9tykv`, `pphnxrdqvt`) |
| **True layout gaps (`feat(F) - feat(G)`)** | `aspect_ratio`: **`+2.73` (cal) / `+3.02` (heldout)**; `wire_bends_per_net`: **`+1.65` / `+2.11`**; `wire_crossings_per_net`: **`+1.11` / `+1.53`**; `wire_len_per_net`: **`+629.0` / `+749.7`** | Clear, consistent layout-compactness & routing signal across 164 real-world circuits |

---

## 2. Root-Cause Gap Table (Backed by Live 165-Circuit Run & `file:symbol`)

| ID | Gap | Exact Code Evidence (`file:symbol`) | Measured Live Symptom |
| :--- | :--- | :--- | :--- |
| **G1** | **Relative manifest paths break cross-repo CI invocation** | `scripts/calibrate_scorer.py:run_calibration` resolves `entry["svg_path"]` / `entry["netlist_path"]` against `os.getcwd()` instead of `manifest_path.parent` | Running `calibrate_scorer.py --manifest ../cktir-golden-schematics/manifest.json` from `cktir-flow` failed all `165/165` entries until CWD was switched manually |
| **G2** | **Classless SVG nested-`<g>` inflation in `golden_metrics.py`** | `src/cktir_flow/layer_d/golden_metrics.py:_collect_group_bboxes` & `_count_interior_departures` double-count nested `<g>` boxes and treat internal device strokes as wire departures | Golden SVGs got `area_utilization` inflated (`delta = -0.78`) and `13.6–17.2` false `terminal_departures`, forcing Golden scores to `0.0` (`fwh8wc37aj`, `6xt79thkaz`, `dma8n9tykv`) and depressing heldout accuracy to `55.1%` |
| **G3** | **No automated trend ledger, regression gate, or Dashboard Issue loop** | `why250/cktir-golden-schematics/.github/workflows/weekly-sync-and-calibrate.yml` only prints corpus counts; `cktir-flow` has no release/weekly calibration workflow | New community CC0 circuits sync weekly, but calibration trends, Top-K visual diffs, and regression alerts are not tracked automatically over time |
| **G4** | **Large real-world compactness gap (`AR +2.7–3.0`, `wire_len +629–750`)** | `src/cktir_flow/layer_b/p4_placement.py:run_p4_placement` & `layer_c/grid_placer.py` | Across 164 real CC0 circuits, `cktir-flow` remains `~2.8` flatter/wider with `+1.7–2.1` extra bends/net and `+630–750` extra wire length/net vs human Golden schematics |

---

## 3. Execution Matrix (4 Sequential PRs)

| PR | Target Version | Scope | Depends On | Est. `+LOC` | Risk | CI Impact |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| **PR-1** | `v0.18.0` | **Portable Manifest Path Resolution & Classless SVG Nested-`<g>` / Departure Fix** | None | `+110` src/scripts / `+90` tests | Low | `+1s` |
| **PR-2** | `v0.18.1` | **Trend Ledger (`metrics_history.jsonl`), Regression Diff & Dashboard Publisher (`scripts/publish_calibration_loop.py`)** | PR-1 | `+210` scripts / `+100` tests | Low | `+2s` |
| **PR-3** | `v0.18.2` | **Bidirectional Cross-Repo GitHub Actions Loop (`cktir-golden-schematics` Weekly Sync <-> `cktir-flow` Release Gate)** | PR-2 | `+140` YAML/docs | Low | Scheduled / tag-only |
| **PR-4** | `v0.18.3` | **First Closed-Loop Layout Iteration (AR & Wire-Length Compaction Verified on 49-Circuit Held-Out Split)** | PR-1, PR-2 | `+150` src / `+90` tests | Medium (Core 23 non-regression) | `+2s` |

---

## 4. Detailed Work Packages & Explicit Contracts

### PR-1 (`v0.18.0`): Cross-Repo Path Portability & Classless SVG Metric Accuracy Fix
- **`scripts/calibrate_scorer.py`**:
  - Resolve any relative `svg_path` / `netlist_path` in `manifest.json` against `manifest_path.resolve().parent` so `calibrate_scorer.py --manifest /any/path/manifest.json` works identically from any working directory and in GitHub Actions.
- **`src/cktir_flow/layer_d/golden_metrics.py`** (keep `<= 360` raw lines):
  - Deduplicate nested `<g>` bounding boxes (keep only maximal non-overlapping leaf symbol boxes, or compute union area on a coarse occupancy grid) so `area_utilization` strictly reflects true symbol coverage (`~0.20–0.50`, never `~1.0`).
  - Restrict `_count_interior_departures` on classless SVGs to wire `<polyline>`/`<path>` segments outside `<g>` symbol subtrees (skipping internal transistor/passive strokes), eliminating the false `13.6–17.2` departures that zeroed out Golden scores on `fwh8wc37aj` and `6xt79thkaz`.

### PR-2 (`v0.18.1`): Continuous Trend Ledger & Dashboard Publisher
- **New Script (`scripts/publish_calibration_loop.py`, `<= 220` raw lines, Python stdlib only)**:
  - CLI contract:
    ```bash
    python3 scripts/publish_calibration_loop.py \
      --manifest ../cktir-golden-schematics/manifest.json \
      --history reports/metrics_history.jsonl \
      --out reports/latest \
      --render-top-k 5
    ```
  - Runs `calibrate_scorer.py` on both `calibration` (`70%`) and `heldout` (`30%`) splits, appends one JSON line to `metrics_history.jsonl` (`timestamp`, `cktir_flow_version`, `corpus_sha`, `cal_n`, `heldout_n`, `cal_acc`, `cal_inv`, `cal_gap`, `heldout_acc`, `heldout_inv`, `heldout_gap`, `heldout_deltas`, `bt_weights`), and emits `dashboard.md` + `trigger_status.json`.
  - **Actionable Alert Triggers (`trigger_status.json`)**:
    - `corpus_growth`: `delta_accepted_circuits >= 10` since last recorded baseline;
    - `inversion_alert`: `heldout_inversion_rate > 0.20`;
    - `regression_alert`: `heldout_pairwise_accuracy` drops `> 0.03` or `heldout_mean_gap` worsens `> 2.0` vs previous entry.

### PR-3 (`v0.18.2`): Bidirectional Cross-Repo GitHub Actions Automation
- **In `why250/cktir-golden-schematics` (`.github/workflows/weekly-sync-and-calibrate.yml`)**:
  1. Weekly Monday `06:00 UTC` (`schedule` + `workflow_dispatch`): runs `scripts/sync_cc0_gallery.py --out .` and commits newly verified CC0 circuits (keeping `manifest.json` 70/30 deterministic split stable).
  2. Installs latest `cktir` + `cktir-flow` (or checks out `why250/cktir-flow@main` scripts), runs `publish_calibration_loop.py`, commits `reports/metrics_history.jsonl` + `reports/latest/dashboard.md`, uploads Top-5 side-by-side PNG diffs as **Actions Artifacts** (never committed to Git!), and updates a pinned **Calibration Dashboard Issue** whenever `trigger_status.json` flags an alert.
- **In `why250/cktir-flow` (`.github/workflows/golden-calibration-loop.yml`)**:
  - Triggered on `release: [published]` and `workflow_dispatch`: shallow-clones `why250/cktir-golden-schematics` (public read-only, zero secrets needed), runs `publish_calibration_loop.py` against the 49+ circuit Held-out Split, attaches the Markdown dashboard to the GitHub Job Summary (`$GITHUB_STEP_SUMMARY`), and flags any regression on the 30% Held-out Split.
- **Human-in-the-Loop Guardrail**: Sync, calibration, trend logging, visual-diff generation, and Dashboard Issue updates are **100% automated**; actual Layer B/C/D code & weight changes always go through human-reviewed PRs gated by both the 39 internal benchmarks and the 30% Held-out Split.

### PR-4 (`v0.18.3`): First Closed-Loop Layout Compaction Iteration (164-Circuit Driven)
- Targets the top two real-world gaps measured across all 164 CC0 circuits (`aspect_ratio +2.73/+3.02`, `wire_len_per_net +629/+750`):
  - Tighten multi-band row wrapping (`est_ar > 1.85` for `N >= 10`) and post-routing column compaction in `layer_b/p4_placement.py` & `layer_c/grid_placer.py`.
  - Verify measurable gains on the **49-circuit Held-out Split** (`aspect_ratio` delta cut by `>= 35%`, `wire_len_per_net` delta cut by `>= 25%`) while maintaining `39/39` internal hard-gate pass and Core 23 `min >= 85.0`.

---

## 5. Non-Goals & Compatibility Guardrails

- **No blind auto-merging of weight/algorithm edits**: Automation produces objective reports, visual diffs, and Dashboard Issues; code edits remain PR-reviewed.
- **Zero binary PNGs committed to Git**: Side-by-side visual-diff PNGs are uploaded strictly as ephemeral GitHub Actions Artifacts (14–30 day retention).
- **Strict Clean-Room Apache-2.0**: `cktir-flow` stays 100% free of Gallery data; `why250/cktir-golden-schematics` stays 100% CC0-1.0 verified.
- **File-size & LOC guardrails**: Every file in `src/cktir_flow/` MUST remain `<= 560` raw lines (hard ceiling `600`); steady-state total source `<= 14,150` raw lines.

---

## 6. Risk & Mitigation

| PR | Primary Risk | Concrete Mitigation |
| :--- | :--- | :--- |
| **PR-1** | Union/leaf `<g>` bbox heuristic under-counts complex multi-group symbols | Validate against both `cktir-flow` SVGs and sanitized classless `analog-canvas` fixtures; assert `0.15 <= G_util <= 0.65` across `>= 90%` of the 165-circuit corpus |
| **PR-2** | `metrics_history.jsonl` merge conflicts during concurrent Actions runs | Use GitHub Actions `concurrency: { group: corpus-sync, cancel-in-progress: false }` |
| **PR-3** | Scheduled Actions fails if upstream Gallery is temporarily unreachable | Make `sync_cc0_gallery.py` retry transient HTTP errors and exit gracefully without corrupting existing `circuits/` or `manifest.json` |
| **PR-4** | Tighter multi-band wrapping hurts Core 23 readability or increases bends | Gate wrapping on `est_ar > 1.85` and verify both `39/39` internal benchmarks and `49/49` Held-out CC0 circuits before merging |

---

## 7. Verification Commands & Acceptance Dashboard

```bash
ruff check src tests
ANALOG_CANVAS_EDA_SOURCE_V3_SCHEMA=../analog-canvas/fixtures/eda-source/eda-source-v3.schema.json \
  ANALOG_CANVAS_REPO=../analog-canvas pytest -q
python3 scripts/publish_calibration_loop.py \
  --manifest ../cktir-golden-schematics/manifest.json \
  --history /tmp/metrics_history.jsonl \
  --out /tmp/cal_loop_out
find src/cktir_flow -name '*.py' -exec wc -l {} + | sort -n | tail -n 10
```

| Metric | Baseline (`v0.17.3` @ `6d8f0fc`) | Target (`v0.18.3`) |
| :--- | :---: | :---: |
| **Cross-repo `calibrate_scorer.py` from any CWD** | `0/165` (relative path bug) | **`164+/165` (`>= 99%`)** |
| **Golden classless `util` & `departures` accuracy** | `G_util` inflated (`-0.78`), `14–17` false departures | **True `G_util` (`0.20–0.50`), `0` false symbol-stroke departures** |
| **49-circuit Held-Out Pairwise Accuracy / Inversion** | `55.1%` / `55.1%` (skewed by false `0.0` Golden scores) | **`>= 88%` / `<= 18%`** (true metrics) |
| **164-circuit `aspect_ratio` / `wire_len_per_net` delta** | `+2.73–3.02` / `+629–750` | **Cut by `>= 35%` / `>= 25%`** |
| **Weekly Sync -> Calibrate -> Dashboard Loop** | Manual local run only | **100% automated via GitHub Actions (both repos)** |
| **Max source file / steady-state LOC** | `548` lines / `13,828` lines | **`<= 560` lines / `<= 14,150` lines** |
