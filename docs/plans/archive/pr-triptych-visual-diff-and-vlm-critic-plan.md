# Plan: PR Triptych Visual Diff & Deterministic + VLM Four-Axiom Critic Split

- **Repository**: `why250/cktir-flow`
- **Base Commit**: `main@16d4b0b` (verified `2026-12-23`, `25,798 / 26,250` raw LOC)
- **Open PR Conflict Check**: `PR #140` (`fix/t2-tier3-folded-synergy`) is open and touches `src/cktir_flow/layer_a/` & `layer_b/`. **This plan consumes `0` raw LOC in `src/cktir_flow/`** — all tracks write strictly to `scripts/`, `tests/`, and `.github/workflows/`, ensuring 100% disjoint write-sets with `PR #140`.
- **Companion Plan**: `why250/cktir-golden-schematics` -> `docs/plans/cmos-pdk-tiered-corpus-plan.md`

## 1. Code-Grounded Gap Analysis (Verified on `main@16d4b0b`)

1. **GitHub Pages Lag & Missing Reference Panel (`scripts/visual_diff_check.py`, 72 lines)**:
   - Currently renders only a 2-panel `Before | After` collage for a single pair of SVGs, with no Reference panel, no batch changed-only filtering, and no PR artifact workflow. Reviewers must wait for GitHub Pages deployment to inspect schematic changes.
2. **Unbounded VLM Defect Taxonomy (`scripts/golden_diff_critic.py`, 616 lines)**:
   - `CRITIC_SYSTEM_PROMPT` (lines 48–71) mixes micro-geometry checks with structural critiques and hardcodes `>= 3` circuits for `algorithm` track (line 60), which is overly rigid for smaller PDK sub-families while lacking a strict 5-code structural taxonomy separating VLM critique from deterministic micro-geometry detectors.
3. **Single-Tier Held-Out Gate (`scripts/run_autonomous_gate.py`, 246 lines)**:
   - `evaluate_heldout_gate` (lines 26–90) evaluates a single `manifest.json`, coupling CMOS IC aesthetic optimization to the 165 CC0 community schematics instead of separating Tier-A (`cmos_pdk_manifest.json` aesthetic + structural gate) from Tier-B (`manifest.json` hard-gate 0/0/0 safety net).

## 2. Parallel-First Wave DAG & Disjoint Write-Sets

```
Wave 1 (Parallel, 100% Disjoint Write-Sets, 0 src/cktir_flow LOC):
  ├── Track F1: scripts/visual_diff_check.py + tests/test_visual_diff_check.py
  ├── Track F2: scripts/golden_diff_critic.py + tests/test_golden_diff_critic.py
  └── Track F3: scripts/run_autonomous_gate.py + tests/test_run_autonomous_gate.py

Wave 2 (Depends on F1 + F3):
  └── Track F4: .github/workflows/pr-visual-diff.yml
```

| Track | Wave | Exclusive Write-Set | `src/cktir_flow/` LOC | Script/Test `+LOC` Quota | Verification Gate |
| :--- | :---: | :--- | :---: | :---: | :--- |
| **F1** | 1 | `scripts/visual_diff_check.py`, `tests/test_visual_diff_check.py` | `0` | `<= +260` | `pytest tests/test_visual_diff_check.py` |
| **F2** | 1 | `scripts/golden_diff_critic.py`, `tests/test_golden_diff_critic.py` | `0` | `<= +180` | `pytest tests/test_golden_diff_critic.py` |
| **F3** | 1 | `scripts/run_autonomous_gate.py`, `tests/test_run_autonomous_gate.py` | `0` | `<= +180` | `pytest tests/test_run_autonomous_gate.py` |
| **F4** | 2 | `.github/workflows/pr-visual-diff.yml` | `0` | `<= +120` | Workflow lint + dry-run artifact verification |

## 3. Per-Track Handoff Packets

### Track F1: 3-Panel Triptych (`Reference | Before | After`) & Changed-Only Batch Mode
- **Target**: `scripts/visual_diff_check.py` (currently 72 lines) + `tests/test_visual_diff_check.py`.
- **Requirements**:
  1. Add optional `--ref-svg` / `--ref-png` CLI args. When provided, render a 3-panel `Reference | Before | After` PNG collage with a compact top metric delta banner (`crossings`, `bends`, `wire_len_per_net`, `tier1_distant_stubs`, `overlaps/opens/shorts`). Preserve 2-panel `Before | After` backward compatibility when omitted.
  2. Add `--batch-manifest <manifest.json> --base-svg-dir <dir> --head-svg-dir <dir> --out-dir <dir> --only-changed`:
     - Computes `sha256` on normalized SVG content for each circuit; **skips unchanged circuits** (`before_sha == after_sha`).
     - Emits triptych PNGs only for changed circuits plus a self-contained `pr_visual_diff.html` index and `summary.json` (total circuits, changed count, per-circuit metric deltas).
- **Must Not Touch**: `src/cktir_flow/**`, `scripts/golden_diff_critic.py`, `scripts/run_autonomous_gate.py`, `.github/workflows/**`.

### Track F2: Deterministic vs. VLM Four-Axiom Critic Split
- **Target**: `scripts/golden_diff_critic.py` (lines 48–90 & cluster filtering) + `tests/test_golden_diff_critic.py`.
- **Requirements**:
  1. **Strict Division of Labor**:
     - Deterministic detectors (`routing_aesthetics.py` + `tier1_distant_stubs`) own all micro-geometry checks (exit bends, 16–32px jogs, shunt spans, distant stubs).
     - VLM Critic (`Reference | Rendered`) focuses strictly on **5 structural defect codes**:
       - `A1_RAIL_ORDER` (supply/ground potential monotonicity violated)
       - `A2_COLUMN_BREAK` (bias/current mirror column alignment broken)
       - `A3_SIGNAL_FLOW` (left-to-right input-to-output signal flow reversed/tangled)
       - `A4_SYMMETRY_LOSS` (differential pair / matched stage mirror symmetry lost)
       - `R1_WIRE_CLUTTER` (Tier-3 long cross-block routing clutter / unnecessary crossings)
  2. **Anti-Patching Gate**:
     - Enforce `--min-support` (default `2`, i.e., **2-Circuit Rule**: `support_count >= 2` required for `recommended_track == "algorithm"`; single-circuit issues are downgraded to `sidecar_plan` or rejected).
     - Keep `validate_generic_invariant_rule` (lines 83–90) rejecting concrete device refs (`XM1`, `R1`, etc.) and raw pixel coordinates.
     - Validate every cluster's `defect_category` against the 5-code enum above.
- **Must Not Touch**: `src/cktir_flow/**`, `scripts/visual_diff_check.py`, `scripts/run_autonomous_gate.py`.

### Track F3: Dual-Tier Held-Out Gate (`Tier-A CMOS PDK` + `Tier-B CC0 Safety Net`)
- **Target**: `scripts/run_autonomous_gate.py` (lines 26–90 & CLI) + `tests/test_run_autonomous_gate.py`.
- **Requirements**:
  1. Add optional `--tier-a-manifest` (CMOS PDK held-out split) and `--tier-b-manifest` (165 CC0 safety net) CLI flags while keeping legacy `--manifest` backward-compatible.
  2. **Tier-A Verdict**: Enforces aggregate non-regression on `pairwise_accuracy`, `mean_gap`, `wire_len_per_net`, and `micro_geometry_total_defects` on unseen CMOS PDK held-out circuits (never leaking individual held-out circuit IDs or SVGs).
  3. **Tier-B Safety Net Verdict**: Enforces **hard gates only** (`overlaps == 0`, `opens == 0`, `shorts == 0`, `failed_compile_count == 0`). Aesthetic weight fluctuations on CC0 community circuits never block a CMOS IC improvement.
- **Must Not Touch**: `src/cktir_flow/**`, `scripts/visual_diff_check.py`, `scripts/golden_diff_critic.py`.

### Track F4: PR Triptych Visual Diff Workflow (`.github/workflows/pr-visual-diff.yml`)
- **Depends On**: Track F1 merged.
- **Goal**: Trigger on `pull_request` touching `src/cktir_flow/**`:
  1. Compile Tier-A calibration circuits on `base` and `head` commits.
  2. Run `python3 scripts/visual_diff_check.py --batch-manifest ... --only-changed --out-dir /tmp/pr-visual-diff`.
  3. Upload `/tmp/pr-visual-diff` (`pr_visual_diff.html` + changed triptych PNGs) via `actions/upload-artifact@v4` (14-day retention).
  4. Post/update a single concise sticky PR comment summarizing changed circuit count, aggregate metric deltas (`tier1_distant_stubs`, `crossings`, `bends`), and a direct link to the Actions Artifact run — eliminating GitHub Pages deployment lag.
