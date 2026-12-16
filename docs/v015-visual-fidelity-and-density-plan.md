# cktir-flow v0.15.x Improvement Plan: Visual Fidelity Audit, Dummy-Device Isolation & Crossing-Aware Compaction

**Status**: Proposed  
**Target Versions**: `v0.15.0` – `v0.15.3`  
**Baseline Commit**: `main@a0b35c2` (`v0.14.3`, live on PyPI)  
**Date**: 2026-12-15

---

## 1. Code-Grounded Baseline (`main@a0b35c2`)

| Dimension | Measured Value | Notes |
| :--- | :--- | :--- |
| **Source footprint** | `54` files, `12,060` raw lines (`src/cktir_flow/`) | Max file: `layer_c/router.py` (`552` raw lines); `0` files `> 560` |
| **Test suite** | `131 passed`, `ruff` `0` errors | Includes live Draft-2020-12 `eda-source-v3` schema hook (`39/39` `0` errors) |
| **Tier 1 (Core 23)** | `23/23` hard-gate pass, avg **`92.88`**, min **`86.50`** | avg `util=0.30` (`18/23 < 0.36`), **`531` wire-wire crossings** (max `sar_adc_top=168`), `0` text clips, **`11` text overlaps** |
| **Tier 2 (12 RF/BJT/Behavioral)** | `12/12` hard-gate pass, avg **`91.11`**, min **`85.80`** | avg `util=0.23` (`11/12 < 0.36`), **`89` wire-wire crossings** (max `rf_gilbert_mixer=24`), `0` text clips, `0` text overlaps |
| **Tier 3 (4 PDK/PEX)** | `4/4` hard-gate pass, avg **`85.20`**, min **`81.60`** | avg `util=0.18` (`4/4 < 0.36`), **`120` wire-wire crossings** (`preamplifier=90`, `opamp_cascode=21`), **`2` text clips**, **`16` text overlaps** |
| **Showcase Target (`opamp_cascode`)** | `98` raw devs (`62/98` are `D==S` dummy FETs) -> `19` folded symbols (`17` `instanceGroups`) | `score=82.3`, `util=0.11`, `ar=2.56`, `wire_crossings=21`, `text_clipped=1` |

---

## 2. Root-Cause Gap Table (Backed by `file:symbol` & Live Diagnostics)

| ID | Gap | Exact Code Evidence (`file:symbol`) | Measured Symptom |
| :--- | :--- | :--- | :--- |
| **G1** | **Visual-audit blind spots (`WIRE_CROSSES`, `<text>` viewBox clipping, post-fold `×M` text overlaps)** | `src/cktir_flow/layer_d/defects.py:audit_svg_viewbox_clipping` scans only `path`/`line`/`rect`/`polygon` (skips `<text>`); `layer_b/p6_svg_emit.py:compute_full_extrema_viewbox` omits estimated `<text>` extents; `layer_b/p4_parallel_fold.py:annotate_folded_svg` appends `(×M)` after P7 label collision checks; `layer_d/scorer.py:evaluate_compiled_schematic` has `0` penalty for wire-wire crossings | **`740` wire-wire crossings**, **`27` text-text overlaps**, and **`2` right-edge text clips** (`opamp_cascode`, `preamplifier`) across 39 benchmarks all report `label_collisions=0` and `viewbox_clipping=0` |
| **G2** | **Layout-matching dummy FETs (`D == S` shorted) pollute the main analog signal flow** | `src/cktir_flow/layer_b/p1_topology.py:run_p1_topology` and `layer_b/p4_placement.py:run_p4_placement` place shorted-channel dummy devices alongside active gain/cascode stages | In `opamp_cascode`, **`62/98` (`63.3%`)** devices are `D == S` shorted dummies (e.g., `XM100_dummy_1..10`); even after `×M` folding, dummy blocks sit inside the active cascode flow, dragging `util` to **`0.11`** and adding `21` crossings |
| **G3** | **Crossing-blind orthogonal trunk selection & wide supply-bus clutter** | `src/cktir_flow/layer_c/ortho_router.py:_pick_clear_trunk_y` & `_route_net_orthogonal` avoid device boxes and collinear prior segments, but never score perpendicular wire-wire crossings; `layer_b/p6_svg_emit.py:render_vdd_safe_power_rails` draws full-width supply bars even over sparse wide spans | `preamplifier` accumulates **`90` wire-wire crossings**, `sar_adc_top` **`168`**, `sar_logic_8b` **`143`**, `rf_gilbert_mixer` **`24`**, `opamp_cascode` **`21`** |
| **G4** | **Sparse canvas density (`util < 0.36`) & missing external held-out stress harness** | `src/cktir_flow/layer_d/scorer.py:evaluate_compiled_schematic` only penalizes `area_utilization < 0.20` (well below textbook/gallery empirical target `>= 0.36`); `layer_b/p4_placement.py:run_p4_placement` & `layer_c/grid_placer.py` leave excessive whitespace on medium/large circuits | **`33/39` benchmarks** fall below `util=0.36` (Tier 1 avg `0.30`, Tier 2 avg `0.23`, Tier 3 avg `0.18`); no env-gated Tier 4 harness for external real-world SPICE corpora (`ANALOG_CANVAS_REPO/netlists/`) |

---

## 3. Execution Matrix (4 Sequential/Semi-Parallel PRs)

| PR | Target Version | Scope | Depends On | Est. `+LOC` | Risk | CI Impact |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| **PR-1** | `v0.15.0` | **Visual Honesty Audit (`WIRE_CROSSES`, `<text>` ViewBox Clipping & Post-Fold Reflow)** | None | `+220` src / `+130` tests | Medium (score recalibration on existing benchmarks) | `+2s` |
| **PR-2** | `v0.15.1` | **Dummy-Device Isolation Dock (`D == S` / `dummy` Zone) & Active-Core Compaction** | PR-1 | `+240` src / `+110` tests | Medium (SVS & `eda-source-v3` coordinate fidelity) | `+2s` |
| **PR-3** | `v0.15.2` | **Crossing-Aware Trunk Router & Local Rail Flag Promotion** | PR-1 (parallelizable with PR-2) | `+150` src / `+100` tests | Medium (routing runtime & Core 23 non-regression) | `+4s` |
| **PR-4** | `v0.15.3` | **Compact Textbook Labels, `util` Compaction Tuning & Env-Gated Tier 4 Stress Suite** | PR-2, PR-3 | `+140` src / `+120` tests | Low | `+3s` |

---

## 4. Detailed Work Packages & Explicit Contracts

### PR-1 (`v0.15.0`): Visual Honesty Audit & Post-Fold Text-Clipping Fix
- **New Module**: `src/cktir_flow/layer_d/visual_audit.py` (`<= 220` raw lines; keeps `defects.py` (`461`) and `scorer.py` (`472`) comfortably below `560`).
- **Clean-Room Visual Audits**:
  1. `audit_wire_wire_crossings(svg: str) -> int`: Counts strict interior perpendicular intersections between orthogonal wire segments belonging to distinct `data-net` paths. Reported in `TieredScoreReport.diagnostics` as `wire_wire_crossings` and penalized softly in `DefectVector.wire` (`+ min(6.0, (wire_wire_crossings / routed_nets) * 1.2)`) so genuine clutter is visible without triggering false Tier-0 drops on dense digital blocks.
  2. `audit_svg_text_clipping(svg: str, *, tol: float = 0.5) -> int`: Estimates `<text>` bounding boxes using `text-anchor` (`start`/`middle`/`end`) and `font-size` and flags any label extending outside `viewBox`. Integrated into `audit_svg_viewbox_clipping` (fixing the `opamp_cascode` and `preamplifier` right-edge clipping blind spot).
  3. `audit_terminal_departures(svg: str, pin_coords: dict[tuple[str, str], tuple[float, float]], device_bboxes: list[tuple[float, float, float, float]]) -> int`: Counts wire segments departing a device pin directly back across its own symbol interior (clean-room geometric check; reported in `diagnostics["terminal_departure_defects"]`).
- **ViewBox & Post-Fold Reflow Fix**:
  - Extend `src/cktir_flow/layer_b/p6_svg_emit.py:compute_full_extrema_viewbox` to include estimated `<text>` extents (`x`, `y`, `font-size`, `text-anchor`, string length) so wide labels never clip past the right/left SVG border.
  - Update `src/cktir_flow/layer_b/p4_parallel_fold.py:annotate_folded_svg` (and `apply_parallel_fold_postprocess`) to recompute `viewBox` and nudge collided `(×M)` labels into the nearest clear slot before the final Layer D audit.

### PR-2 (`v0.15.1`): Dummy-Device Isolation Dock (`D == S` Shorted MOS)
- **New Module**: `src/cktir_flow/layer_b/p4_dummy_dock.py` (`<= 240` raw lines).
- **Config Contract (`src/cktir_flow/config.py`)**:
  ```python
  @dataclass(frozen=True)
  class FlowConfig:
      ...
      isolate_dummy_devices: bool = True
  ```
- **Detection & Placement Contract**:
  - `detect_dummy_devices(module: Module) -> frozenset[str]`: Deterministically identifies layout-matching dummy transistors where `kind.lower() in {"nmos", "pmos"}` and `D == S` (non-empty identical drain/source net, e.g., `dummy_100` in `opamp_cascode`) or all non-bulk terminals tie to a single net.
  - **Isolation Behavior**:
    1. Exclude isolated dummy devices from the main signal-flow column/row placement (`p4_placement.py`), keeping active input pairs, cascode stacks, and mirrors tightly packed.
    2. Place folded dummy symbols in a compact, cleanly labeled **"Dummy Devices" dock band** along the bottom (or right) margin of the schematic, connected via short local named net stubs (`IB`, `VCC`, `VSS`, `dummy_*`) instead of dragging long cross-sheet wires through the active core.
    3. **Zero-Loss Invariant**: All dummy devices remain present in the SVG, `compiled.pin_coords`, RNL 0.4, and `eda-source-v3` (`0` opens/shorts in `audit_svg_connectivity`); `FlowConfig(isolate_dummy_devices=False)` restores legacy inline placement.

### PR-3 (`v0.15.2`): Crossing-Aware Orthogonal Trunk Router & Local Rail Flags
- **Target Modules**: `src/cktir_flow/layer_c/ortho_router.py` (`405` lines -> keep `<= 520`), `src/cktir_flow/layer_b/p6_svg_emit.py` (`285` lines -> keep `<= 360`), `src/cktir_flow/config.py`.
- **Config Contract**:
  ```python
  @dataclass(frozen=True)
  class FlowConfig:
      ...
      crossing_penalty_weight: float = 12.0
      local_rail_span_threshold: float = 420.0
  ```
- **Routing & Rail Improvements**:
  1. In `layer_c/ortho_router.py:_pick_clear_trunk_y`, score every candidate trunk Y by `(prior_wire_crossings * cfg.crossing_penalty_weight) + vertical_detour_cost`, breaking ties deterministically toward the net centroid.
  2. In `layer_c/router.py`, route short local 2-pin nets first and long high-fanout nets with crossing-aware trunk selection so bias/clock buses pick outer tracks rather than slicing through inner stage interconnects.
  3. In `layer_b/p6_svg_emit.py:render_vdd_safe_power_rails`, promote isolated power/ground taps whose horizontal span to the nearest rail cluster exceeds `cfg.local_rail_span_threshold` (or crosses `>= 2` active columns) to local power/ground flags (`draw_power_flag` / ground symbol) instead of stretching long bus bars across empty space.

### PR-4 (`v0.15.3`): Compact Textbook Labels, Density Tuning & Env-Gated Tier 4 Stress Suite
- **Config & CLI Contract (`src/cktir_flow/config.py`, `src/cktir_flow/cli.py`)**:
  - Add `label_style: str = "compact"` (`"compact"` | `"verbose"`) to `FlowConfig` and `--label-style` to `cli.py`.
  - In `"compact"` mode: shorten repetitive dummy/folded prefixes cleanly where unambiguous in display text (preserving exact `data-ref` and `data-folded-refs` for SVS/interop), display `×M` multiplicity without redundant `W/L` clutter on crowded symbols, and push crowded labels outward into clear quadrants.
- **Density Compaction**:
  - Tune inter-column / inter-row pitch slack in `layer_b/p4_placement.py` and `layer_c/grid_placer.py` for medium/large circuits (`N >= 15`) so empty whitespace shrinks toward the `0.30–0.45` empirical target without inducing overlaps or stubs.
  - Gently raise the `space` soft-utilization floor in `layer_d/scorer.py` from `0.20` to `0.26` (graduated penalty, keeping `0.36+` zero-penalty) once PR-2 & PR-3 compaction lands.
- **Env-Gated Tier 4 External Stress Suite (`tests/test_benchmarks_tier4_external.py`)**:
  - When `ANALOG_CANVAS_REPO` is set, discovers SPICE netlists under `$ANALOG_CANVAS_REPO/netlists/` (e.g., `rlc-broadband-50-to-200-match`, `rlc-rf-bandpass-100mhz`, `phase-9-heldout-*`), compiles parseable subcircuits through `FlowSchematicCompiler`, and asserts `0` hard-gate violations, `0` text viewBox clips, and `0` `eda-source-v3` Draft-2020-12 schema errors. Skips cleanly when the env var is unset.

---

## 5. Non-Goals & Compatibility Guardrails

- **Strict Clean-Room Apache-2.0**: Zero code, SVG symbol geometry, fonts, or gallery schematics copied or vendored from `analog-canvas` (AGPL-3.0-only / CC BY-SA 4.0). Only clean-room algorithmic rules and env-gated external test hooks are permitted.
- **Zero new third-party core dependencies**: Keep core `cktir-flow` self-contained with zero CDN dependencies in HTML exports.
- **File-size guardrail**: Every file in `src/cktir_flow/` MUST remain `<= 560` raw lines (hard ceiling `600`).
- **Zero-regression hard gates**: `39/39` Tier 1+2+3 benchmarks must keep `0` hard-gate violations, `0` missing visible pins, and `0` Draft-2020-12 `eda-source-v3` schema errors after every PR.
- **Opt-out preservation**: `FlowConfig(isolate_dummy_devices=False, label_style="verbose")` preserves legacy flat/verbose behavior.
- **Byte-for-byte determinism**: Repeated runs on identical inputs produce identical SVG, HTML, RNL 0.4, and `eda-source-v3` outputs.

---

## 6. Risk & Mitigation

| PR | Primary Risk | Concrete Mitigation |
| :--- | :--- | :--- |
| **PR-1** | Adding `wire_wire_crossings` penalty drops Core 23 scores below `85.0` on dense digital cells (`sar_adc_top`, `sar_logic_8b`) | Normalize crossings by `routed_nets` with a soft cap (`min(6.0, ...)`) and verify Core 23 `min >= 85.0` before merging; PR-3 subsequently recovers score by cutting actual crossings |
| **PR-2** | Dummy-device detection misclassifies diode-connected loads (`G == D`) or caps as dummies | Restrict electrical dummy rule strictly to `D == S` shorted MOS channels (never `G == D` diode-connected active loads) and add unit tests covering diode loads, cascode mirrors, and MOS caps |
| **PR-3** | Crossing-aware trunk search slows down routing on `N >= 50` circuits or increases wire bends | Bound trunk candidate evaluation to `<= 16` grid rows per net with pre-indexed segment intervals (`O(K)` per candidate) and enforce `< 2.0s` compile latency gate on all Tier 3 benchmarks |
| **PR-4** | External `ANALOG_CANVAS_REPO/netlists/` SPICE dialects include unsupported PDK cards | Filter Tier 4 tests through `cktir` parser with explicit skip/xfail diagnostics for unsupported behavioral/PDK primitives so CI never flakes on unrelated dialect extensions |

---

## 7. Verification Commands & Acceptance Dashboard

### Copy-Pasteable Verification Commands
```bash
ruff check src tests
pytest -q
ANALOG_CANVAS_EDA_SOURCE_V3_SCHEMA=../analog-canvas/fixtures/eda-source/eda-source-v3.schema.json \
  ANALOG_CANVAS_REPO=../analog-canvas pytest -q
find src/cktir_flow -name '*.py' -exec wc -l {} + | sort -n | tail -n 10
```

### Before-vs-Target Acceptance Dashboard

| Metric | Baseline (`v0.14.3` @ `a0b35c2`) | Target (`v0.15.3`) |
| :--- | :---: | :---: |
| **Hard-gate pass (Tier 1 + 2 + 3)** | `39/39` (`0` violations) | **`39/39` (`0` violations)** |
| **Text viewBox clipping (39 benchmarks)** | `2` (`opamp_cascode`, `preamplifier`) | **`0`** |
| **Post-fold / SVG text overlaps (39 benchmarks)** | `27` | **`<= 4` (`0` on `opamp_cascode` & `preamplifier`)** |
| **Total wire-wire crossings (39 benchmarks)** | `740` (`Tier 3: 120`) | **`<= 480` (`>= 35%` reduction; `Tier 3 <= 65`)** |
| **`opamp_cascode` visual quality** | `util=0.11`, `xing=21`, `tclip=1`, dummies mixed in core | **`util >= 0.30`**, **`xing <= 8`**, **`tclip=0`**, dummies isolated in dock, **`score >= 86.0`** |
| **`preamplifier` visual quality** | `util=0.10`, `xing=90`, `tclip=1`, `tov=8` | **`util >= 0.24`**, **`xing <= 50`**, **`tclip=0`**, **`tov=0`**, **`score >= 83.0`** |
| **Tier 1 (Core 23) score & density** | avg `92.88`, min `86.50`, avg `util=0.30` | **avg `>= 92.0`**, **min `>= 85.0`**, **avg `util >= 0.34`** |
| **Max source file length** | `552` raw lines (`layer_c/router.py`) | **`<= 560` raw lines** (`0` files `> 560`) |
| **Steady-state source LOC** | `12,060` (`54` files) | **`<= 12,900`** (`<= 57` files) |
