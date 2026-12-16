# cktir-flow v0.16.x Improvement Plan: Golden-Corpus Scorer Calibration & Prior-Driven Automatic Rendering

**Status**: Proposed  
**Target Versions**: `v0.16.0` – `v0.16.3`  
**Baseline Commit**: `main@2dcc460` (`v0.15.3`, live on PyPI)  
**Date**: 2026-12-15

---

## 1. Code-Grounded Baseline (`main@2dcc460`)

| Dimension | Measured Value | Notes |
| :--- | :--- | :--- |
| **Source footprint** | `56` files, `12,891` raw lines (`src/cktir_flow/`) | Max file: `layer_c/router.py` (`548` raw lines); `0` files `> 560`; `ruff` `0` errors |
| **Internal 39 benchmarks** | `39/39` hard-gate pass, `0` text clips, `9` text overlaps | Tier 1 avg `92.70` (min `86.00`), Tier 2 avg `91.05` (min `86.60`), Tier 3 avg `85.97` (min `81.10`) |
| **Wire crossings & density** | `717` total wire-wire crossings (`-3.1%` vs `v0.14.3`); `33/39` below `util=0.36` | `sar_adc_top=190`, `preamplifier=64` (`util=0.14`), `opamp_cascode=28` (`util=0.19`) |
| **External Tier 4 test** | `tests/test_benchmarks_tier4_external.py:65` fails when `ANALOG_CANVAS_REPO` is set | `bulk_pair` (`design.ok == False` due to external `pch_pdk`) triggers `ValueError` in `export_eda_source_v3` |
| **External golden calibration** | None | Scorer weights (`layer_d/scorer.py`) and routing/density thresholds (`layer_b`/`layer_c`) are manually tuned without pairwise golden-reference calibration |

---

## 2. Root-Cause Gap Table (Backed by `file:symbol` & Live Diagnostics)

| ID | Gap | Exact Code Evidence (`file:symbol`) | Measured Symptom |
| :--- | :--- | :--- | :--- |
| **G1** | **No rights-filtered external golden-corpus ingestion or style-agnostic feature extractor** | No `golden_metrics.py` / `golden_corpus_ingest.py`; `tests/test_benchmarks_tier4_external.py:65` lacks `if design.ok:` guard before `export_eda_source_v3` | Cannot systematically ingest CC0-1.0 / whitelisted open-dataset `(netlist, golden_svg)` pairs from `analog-canvas` Community Gallery exports, and Tier 4 external test fails on invalid PDK subcircuits (`bulk_pair`) |
| **G2** | **Layer D scorer weights lack pairwise golden-reference calibration** | `src/cktir_flow/layer_d/scorer.py:evaluate_compiled_schematic` & `layer_d/visual_audit.py` use hand-picked weights with no automated inversion-case audit against human/refined schematics | Visually cluttered auto-layouts can score close to or above clean human-drawn schematics (high-score/messy-visual blind spots) |
| **G3** | **Routing & placement lack empirical golden structural priors** | `src/cktir_flow/layer_c/ortho_router.py:_route_net_orthogonal`, `layer_b/p4_dummy_dock.py:attach_dummy_dock`, `layer_b/p4_placement.py:run_p4_placement`, `layer_a/primitives.py:370` | Long bias/bus nets cross the entire sheet (`717` total crossings; `opamp_cascode` crossings rose `21 -> 28` via dock wires); `33/39` benchmarks stay `< 0.36` `util`; compact folded dummies drop `(×M)` and unknown MOS sizes render `?/? m=1` |
| **G4** | **No held-out generalization gate for scorer & renderer upgrades** | No deterministic Train (70% Calibration) / Held-out (30% Validation) split over real-world circuits | Risk of overfitting weights or heuristics to a few internal benchmarks instead of improving real-world circuit generalization |

---

## 3. Execution Matrix (4 Sequential PRs)

| PR | Target Version | Scope | Depends On | Est. `+LOC` | Risk | CI Impact |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| **PR-1** | `v0.16.0` | **Rights-Filtered Golden Corpus Ingestion & Unified Geometry Feature Extractor** (`golden_metrics.py` + `golden_corpus_ingest.py` + Tier 4 `design.ok` fix) | None | `+230` src / `+110` tests | Low | `+2s` |
| **PR-2** | `v0.16.1` | **Layer D Pairwise Ranking Calibration & Side-by-Side Visual-Diff Engine** (`golden_calibration.py` + `calibrate_scorer.py`) | PR-1 | `+260` src / `+120` tests | Low (offline audit only) | `+2s` |
| **PR-3** | `v0.16.2` | **Golden-Derived Structural Priors -> Layer B/C Stub Promotion, Motif Placement & Compact Labels** | PR-2 | `+210` src / `+110` tests | Medium (SVS & Core 23 non-regression) | `+3s` |
| **PR-4** | `v0.16.3` | **Layer D Weight Recalibration & 30% Held-Out Generalization Gate** | PR-2, PR-3 | `+110` src / `+90` tests | Medium (score recalibration vs Core 23 floor) | `+2s` |

---

## 4. Detailed Work Packages & Explicit Contracts

### PR-1 (`v0.16.0`): Rights-Filtered Golden Corpus Ingestion & Style-Agnostic Feature Extractor
- **External Ingestion Script (`scripts/golden_corpus_ingest.py`)**:
  - Reads a local external directory produced outside this repository by `analog-canvas/scripts/gallery-download.mjs --verified 1 --netlistable 1` or `pnpm gallery:dataset`.
  - **Hard Rights Gate (Strict Clean-Room Boundary)**: Inspects each entry's `rights` metadata and **only accepts entries with explicit `CC0-1.0` dedication receipts or user-whitelisted open dataset licenses**. Automatically skips all legacy entries without rights receipts (`no inferred license`) and logs exact accepted/skipped counts.
  - Deterministically partitions accepted entries by SHA-256 of entry ID into **70% Calibration Set** and **30% Held-Out Validation Set**, emitting `manifest.json` outside the repo.
  - Fixes `tests/test_benchmarks_tier4_external.py:65` by guarding `export_eda_source_v3(design, solver="flow")` behind `if design.ok:`.
- **Style-Agnostic Geometry Extractor (`src/cktir_flow/layer_d/golden_metrics.py`, `<= 230` raw lines)**:
  ```python
  @dataclass(frozen=True)
  class LayoutFeatureVector:
      area_utilization: float
      aspect_ratio: float
      wire_bends_per_net: float
      wire_len_per_net: float
      wire_crossings_per_net: float
      local_stub_ratio: float
      text_overlaps: int
      text_clipping: int
      terminal_departures: int
      symmetry_alignment: float

  def extract_layout_features(svg: str) -> LayoutFeatureVector: ...
  ```
  - Parses pure geometric primitives (orthogonal wire paths, `<text>` bounding boxes, symbol bounding boxes, `viewBox`) identically for both Golden SVG (`G`) and `cktir-flow` SVG (`F`), independent of symbol artwork or fonts.

### PR-2 (`v0.16.1`): Layer D Pairwise Ranking Calibration & Visual-Diff Audit
- **Calibration Module (`src/cktir_flow/layer_d/golden_calibration.py`, `<= 260` raw lines) & Runner (`scripts/calibrate_scorer.py`)**:
  - For every `(G, F)` pair in the 70% Calibration Set:
    1. Computes unified geometry scores `Score(G)` and `Score(F)` via Layer D.
    2. Flags **Inversion Cases** where `Score(F) >= Score(G) - margin` (default `margin = 8.0`).
    3. Attributes blind spots by ranking mean feature deltas `feat(F) - feat(G)` across all Inversion Cases.
    4. Runs a pure-stdlib Bradley-Terry / logistic sensitivity fit over `(feat(G), feat(F))` pairs to propose clean-room weight ranges (zero third-party ML dependencies).
  - **Side-by-Side Visual-Diff Generator**: Renders Top-K worst/inverted pairs as side-by-side PNGs (left Golden `G`, right `cktir-flow` `F`, feature-delta footer showing `Δscore`, `Δutil`, `Δxing`, `Δbends`, `Δstub`) when optional `cairosvg` + `Pillow` are installed, plus `calibration_report.json` and `calibration_report.md`.

### PR-3 (`v0.16.2`): Golden-Derived Structural Priors -> Layer B/C Placement, Routing & Label Upgrades
- **Clean-Room Empirical Priors (`extract_corpus_priors(calibration_manifest) -> CorpusPriors`)**: Distills only statistical medians/quantiles from the 70% Calibration Golden Set (zero coordinate copying):
  1. **Distance-to-Stub Promotion Prior**: Adds `FlowConfig.signal_stub_span_threshold: float = 520.0` (overridable, `0.0` disables). In `layer_c/ortho_router.py:_route_net_orthogonal`, promotes non-differential, high-span bias/control nets whose full route would add `>= 4` wire-wire crossings to clean local named stubs (`0` opens / `0` shorts in `audit_svg_connectivity`). Updates `layer_b/p4_dummy_dock.py:attach_dummy_dock` to use pure local `_emit_stub_pill` tags on dummy gates (`IB`/`VB_A`/`VB_B`/`bias*`), eliminating cross-dock clutter.
  2. **Motif Relative-Geometry Priors**: Feeds empirical diff-pair pitch, folded-cascode input-left / dual-stack-right adjacency, and current-mirror `flip_x` polarity into `layer_b/p4_placement.py` and `layer_c/milp_align.py`.
  3. **Scale-Bucketed Density & Clean Textbook Labels**: Tunes `layer_c/grid_placer.py` inter-column/row slack toward scale-bucketed (`<15`, `15–40`, `>40`) Golden `util` medians; restores `(×M)` multiplicity suffixes on compact folded dummy labels (`layer_b/p4_parallel_fold.py`) and suppresses `?/?` / redundant `m=1` placeholders when MOS `W`/`L` are absent (`layer_a/primitives.py`).

### PR-4 (`v0.16.3`): Layer D Weight Recalibration & 30% Held-Out Generalization Gate
- Projects the clean-room calibrated weights (rounded to deterministic constants) into `src/cktir_flow/layer_d/scorer.py:evaluate_compiled_schematic` and `layer_d/visual_audit.py`.
- **Two-Gate Acceptance**:
  1. **30% Held-Out Golden Set** (never inspected during PR-2/PR-3 tuning): verifies Pairwise Ranking Accuracy `>= 85%` (Inversion Rate cut by `>= 50%` vs PR-2 baseline) and mean `Score(G) - Score(F)` gap narrowed by `>= 30%`.
  2. **Internal 39 Tier 1/2/3 Benchmarks**: verifies `39/39` hard-gate pass, `0` text clips, Core 23 `min >= 85.0`, total crossings `<= 460` (`-35%+`), and Tier 4 external suite `100%` green.

---

## 5. Non-Goals & Compatibility Guardrails

- **Strict Clean-Room Apache-2.0**: Zero `analog-canvas` Gallery SVG/JSON/SPICE files, AGPL-3.0 code, or CC BY-SA 4.0 symbol tables are committed or vendored into `cktir-flow`. All external corpus paths are passed via CLI flags or environment variables and gated by explicit CC0-1.0 / whitelisted license checks.
- **Zero new core runtime dependencies**: Calibration fitting uses Python stdlib only; `cairosvg` / `Pillow` for side-by-side visual-diff PNGs remain optional dev extras.
- **File-size & LOC guardrails**: Every file in `src/cktir_flow/` MUST remain `<= 560` raw lines (hard ceiling `600`); steady-state total source `<= 13,700` raw lines.
- **Determinism & opt-out**: Byte-for-byte deterministic outputs; `FlowConfig(signal_stub_span_threshold=0.0, isolate_dummy_devices=False, label_style="verbose")` preserves legacy flat/full-wire behavior.

---

## 6. Risk & Mitigation

| PR | Primary Risk | Concrete Mitigation |
| :--- | :--- | :--- |
| **PR-1** | Unlicensed legacy Gallery entries accidentally leak into calibration set | Hard-fail/skip any entry missing explicit `CC0-1.0` receipt or user-provided license whitelist; unit-test rights filter with mock legacy/CC0/dataset entries |
| **PR-2** | SVG DOM structure differences between `analog-canvas` and `cktir-flow` bias feature extraction | Restrict `extract_layout_features` strictly to standard SVG geometric primitives (`<path>`, `<line>`, `<rect>`, `<text>`, `viewBox`) and validate symmetry on synthetic fixtures |
| **PR-3** | Aggressive stub promotion fragments readable short-range signal nets | Restrict stub promotion to non-differential, high-span nets adding `>= 4` crossings and cap `local_stub_ratio` in Layer D |
| **PR-4** | Overfitting scorer weights to the Calibration Set | Enforce deterministic 70/30 Calibration/Held-Out split plus mandatory 39-benchmark Core regression gate |

---

## 7. Verification Commands & Acceptance Dashboard

### Copy-Pasteable Verification Commands
```bash
ruff check src tests
ANALOG_CANVAS_EDA_SOURCE_V3_SCHEMA=../analog-canvas/fixtures/eda-source/eda-source-v3.schema.json \
  ANALOG_CANVAS_REPO=../analog-canvas pytest -q
find src/cktir_flow -name '*.py' -exec wc -l {} + | sort -n | tail -n 10
```

### External Golden Calibration Workflow (Local Outside Repo)
```bash
node ../analog-canvas/scripts/gallery-download.mjs --verified 1 --netlistable 1 --out ~/analog-canvas-data/gallery
python3 scripts/golden_corpus_ingest.py --input ~/analog-canvas-data/gallery --out ~/analog-canvas-data/manifest.json --cc0-only
python3 scripts/calibrate_scorer.py --manifest ~/analog-canvas-data/manifest.json --split calibration --out ~/analog-canvas-data/cal_report
python3 scripts/calibrate_scorer.py --manifest ~/analog-canvas-data/manifest.json --split heldout --out ~/analog-canvas-data/heldout_report
```

### Before-vs-Target Acceptance Dashboard

| Metric | Baseline (`v0.15.3` @ `2dcc460`) | Target (`v0.16.3`) |
| :--- | :---: | :---: |
| **CC0 external calibration pipeline** | None | End-to-end `ingest -> calibrate -> visual diff`, `100%` legacy skipped |
| **30% Held-out Pairwise Ranking Accuracy** | Established in PR-2 | **`>= 85%`** (`>= 50%` reduction in Inversion Rate vs PR-2) |
| **30% Held-out Mean `Score(G) - Score(F)` Gap** | Established in PR-2 | **Narrowed by `>= 30%`** |
| **Internal 39 benchmarks & Tier 4 external suite** | `39/39` hard-gate, Tier 4 `1` failure | **`39/39` hard-gate + Tier 4 `100%` green** |
| **Total wire-wire crossings / text overlaps (39)** | `717` / `9` | **`<= 460` (`-35%+`) / `<= 3`** |
| **`opamp_cascode` showcase** | `score=86.6`, `util=0.19`, `xing=28` | **`score >= 89.0`**, **`util >= 0.28`**, **`xing <= 10`**, `0` `?/?` |
| **Max source file / steady-state LOC** | `548` lines / `12,891` lines | **`<= 560` lines / `<= 13,700` lines** |
