# cktir-flow v0.25 Architecture Plan: Semantic–MILP Unification, Circuit-Driven Layer D Audits & Anti-Patch Development Loop

**Target Repository:** `why250/cktir-flow`
**Baseline Commit:** `main@defe560` (`v0.24.0` + Showcase PR #62)
**Host Compatibility:** `cktir>=4.1.0` (`API_VERSION == 2`)
**Target Milestone:** `v0.25.0`

---

## 1. Verified Baseline (`main@defe560`)

- **Codebase Hygiene:** `69` Python files under `src/cktir_flow/`, `17,115` raw lines (`0 > 560`, `0 > 600`; largest module `layer_c/router.py` at `548` lines; `layer_b/p6_closure.py` reduced to `419` lines after extracting `layer_b/p6_ports.py` at `203` lines).
- **CI & Showcase Health:** Main CI (`49961156974`) and GitHub Pages (`49961156981`) are green across Python 3.11/3.12/3.13, host-4.1.0/host-5.3.0 wheels, and all `8` strict Semantic Plan + 2-way Golden showcase builds.
- **Golden Calibration & Release Telemetry Gap:**
  - The latest published PyPI wheel (`0.20.2`) and `Golden Calibration Loop (Held-Out Gate)` run (`49765985953`, `v0.20.2`, `165` CC0 circuits, `cal=115`, `heldout=49`: Held-Out Pairwise Accuracy `91.8%`, Inversion Rate `18.4%`, Mean Gap `+18.82`, `wire_len_per_net` Δ `+417.89 px`) predate `v0.21.3`–`v0.24.0`.
  - No GitHub Release has yet triggered the calibration loop for `v0.21.3` (`motif_order.py`, `p4_cmos_comb.py`, `enable_post_wrap_milp`) or evaluated `scripts/generate_semantic_plan.py` at corpus scale.

---

## 2. Two Core Architectural Bottlenecks (`file:symbol` Evidence)

Between `v0.21.3` and `v0.24.0`, `cktir-flow` established the right two-layer split—macro circuit semantics (`semantic-layout-plan-v1`) vs. deterministic geometry, routing, and SVS. However, two structural disconnects explain why development still risks sliding back into circuit-specific patches:

1. **Disconnection Between Macro Semantic Plan and Deterministic Micro-Refinement (`src/cktir_flow/layer_b/p4_placement.py:run_p4_placement`, `layer_b/p4_semantic.py:place_from_semantic_plan`):**
   - When `semantic_plan` is supplied, `run_p4_placement` (lines 109–141) invokes `place_from_semantic_plan`—which maps `(col, tier, flip_x)` using fixed `col_pitch` / `row_pitch` lattice stepping (`GRID_UNIT = 20`)—and **returns immediately** with `placement_strategy="semantic_plan_v1"`.
   - As a result, `semantic_plan_v1` placements completely bypass `solve_vertical_jog_milp` (`layer_c/milp_align.py`), `compact_wide_grid_placement` (`layer_c/corridor_expand.py`), and crossing-aware post-route adjustments. Fine jog/whitespace issues still encourage manual tweaking of fractional `(col, tier)` numbers in `.plan.json` instead of deterministic solver cleanup.
2. **Stale Global Measurement & Uncaptured Circuit Aesthetics (`Golden Calibration Loop` & `src/cktir_flow/layer_d/semantic_audit.py`):**
   - Without a release-triggered calibration baseline post-`v0.20.2`, algorithm changes (`v0.21.3`) and semantic-plan generation (`v0.23.0`–`v0.24.0`) lack an up-to-date 49-circuit Held-Out comparison.
   - `layer_d/semantic_audit.py` (`audit_dc_flow_monotonicity`, `audit_input_signal_intrusion`) currently captures two high-value analog conventions, but other universal circuit aesthetics (passive bridge/Miller chord spans, common-gate bias bus co-linearity, switch-driver co-location in switched-capacitor arrays) still trigger ad-hoc per-circuit fixes in `layer_b/p4_*` or `layer_b/p6_*` rather than unified Layer D audits.

---

## 3. Four-Step Evolution Roadmap (`v0.24.0` → `v0.25.0+`)

Instead of reactively patching failing or ugly individual schematics, execute four disciplined phases grounded in **circuit-engineer intuition upstream + deterministic math/routing downstream**:

### Step 1 — Establish Current Quantitative Baselines (Release & Batch Eval)
- Cut a GitHub Release (`v0.24.x`) so `.github/workflows/golden-calibration-loop.yml` records post-`v0.21.3` metrics across the full 165-circuit Golden corpus (`cal=115`, `heldout=49`) and syncs PyPI beyond `0.20.2`.
- Run `scripts/generate_semantic_plan.py` in batch over the Top-10 Held-Out wire-length offenders (e.g., `9snpnsxfw5`, `849btky2jj`, `xbgk9x4qcy`, `es22ayzew3`, `gw67crty84`) to measure `Baseline Flow` vs. `LLM Plan + 1-turn repair` vs. `Human Golden` side by side before modifying placement code.

### Step 2 — Codify Circuit Intuition into Universal `Layer D` Semantic Audits (`layer_d/semantic_audit.py`)
Translate domain review feedback from analog/mixed-signal engineers directly into general topological rules inside `audit_semantic_readability` (driving both 1-turn LLM repair under `--strict-plan` and no-plan penalty telemetry):
- **Bridge / Compensation Chord Span Rule:** A two-terminal passive (`C_comp`, feedback `R`/`C`) connecting interior signal nodes `(u, v)` must lie horizontally within `[min(x_u, x_v), max(x_u, x_v)]` (stacked above/below the main stage corridor) rather than drifting outside the stage span.
- **Common-Gate Bias Bus Co-Linearity Rule:** Matched non-input current-mirror / bias transistors sharing a common bias gate net should stay vertically aligned within `design_basis` tolerance unless explicitly stepped by cascode stacking.
- **Switch-Driver Adjacency Rule:** Pass switches and their local bootstrap / clock-inverter drivers (e.g., `sky130_sar12_switches`, `sky130_sar9b_adc`) should cluster along aligned control rows rather than scattering across canvas diagonals.

### Step 3 — Unify Semantic Plan Ordering with Deterministic MILP, Bridge Placement & 1-Pass Congestion Feedback
Replace divergent single-shot fallbacks with one coherent compilation flow (`layer_b/p4_placement.py`, `p4_semantic.py`, `layer_c/`):
1. **Semantic Plan + Post-Placement MILP Refinement:** Treat `SemanticLayoutPlan` `(col, tier, flip_x)` and `symmetry_pairs` as **hard relative ordering and symmetry-lock priors**, then run `solve_vertical_jog_milp` (`milp_align.py`) and pitch compaction on unlocked two-terminal and isolated devices to eliminate Z-jogs and wasted grid whitespace automatically.
2. **No-Plan Backbone Enhancements (`general_flow.py` & `p6_closure.py`):**
   - Place SPQR-style passive bridge chords cleanly above/below their anchor endpoints `[x_u, x_v]` to attack the `+417.89 px/net` Held-Out wire-length gap.
   - Add a **1-round bounded routing-congestion feedback hook**: when `P6` hits high wire detour or local corridor crowding, widen only the congested column pitch and re-run local alignment/routing instead of hiding port badges or stretching detours.

### Step 4 — Enforce Strict Anti-Patch PR Guardrails
Every PR targeting `v0.25+` layout/routing must pass three process checks alongside existing CI gates:
1. **Zero Benchmark-Specific Special Cases:** No circuit-name checks, hardcoded ref strings, or narrow `len(devices) == N` branches in `src/cktir_flow/`; every change must target a general graph invariant, `Layer C` constraint, or `Layer D` semantic rule.
2. **Root-Cause Attribution Required:** Any edit to `layer_b/p4_*` or `layer_b/p6_*` must state which upstream geometric constraint or audit rule was missing—never mask layout disorder with end-of-pipeline suppression.
3. **Full-Suite & Held-Out Verification:** Acceptance requires `39/39` internal benchmarks, non-regressing external PDK hard gates, `<= 560` raw LOC per file (`600` hard cap), and Held-Out corpus delta tracking—never a single showcase screenshot alone.

---

## 4. Non-Goals & Compatibility Invariants

- **Do not import heavyweight runtime dependencies:** Keep dependencies strictly `["cktir>=4.1.0", "numpy>=1.26", "scipy>=1.11", "highspy>=1.7"]` (no PyTorch or native C extensions required in core `cktir-flow`).
- **Keep `.ckt.json` coordinate-free:** Semantic plans remain strictly in sidecar `<stem>.plan.json` / CLI `--plan` / opt-in hints.
- **Maintain per-file modularity:** All source modules under `src/cktir_flow/` stay `<= 560` raw lines (`test_src_modules_raw_line_ceiling` enforces `600`).
