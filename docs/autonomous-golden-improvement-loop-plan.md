# Autonomous Golden-Driven Schematic Improvement Loop (`cktir-flow` v0.26+ Architecture Plan)

**Target Repository:** `why250/cktir-flow`
**Baseline Commit:** `main@7e656b8` (`v0.25.0` + PR #64/#65)
**Companion Corpus:** `why250/cktir-golden-schematics` (CC0-1.0, `165` circuits: `cal=115`, `heldout=49`, strict clean-room boundary)
**Host Compatibility:** `cktir>=4.1.0` (`API_VERSION == 2`)
**Target Milestone:** `v0.26.0` (Autonomous Golden-Diff Critic, Two-Track Router & Blind Held-Out Gate)

---

## 1. Verified Code-Grounded Baseline (`main@7e656b8`)

Measured directly from the repository checkout at `7e656b8`:

- **Codebase Footprint & Modularity:** `71` Python modules under `src/cktir_flow/`, `17,682` raw LOC (`0` files `> 560` LOC, `0` files `> 600` LOC hard cap; largest modules: `layer_c/router.py` at `548` LOC, `layer_c/ortho_router.py` at `497` LOC, `layer_d/scorer.py` at `479` LOC), `33` test files under `tests/`.
- **Existing Automation & Calibration Assets:**
  - Corpus ingestion & deterministic split: `scripts/golden_corpus_ingest.py` (`277` LOC, `ingest_golden_corpus`, `_assign_split`).
  - Style-agnostic SVG geometry feature extraction: `src/cktir_flow/layer_d/golden_metrics.py` (`357` LOC, `LayoutFeatureVector`, `extract_layout_features`).
  - Pairwise ranking, Bradley-Terry fit & visual-diff rendering: `src/cktir_flow/layer_d/golden_calibration.py` (`304` LOC, `PairwiseAuditEntry`, `CalibrationReport`, `evaluate_calibration_pairs`, `render_visual_diff_png`, `write_calibration_reports`).
  - Continuous calibration loop & regression triggers: `scripts/publish_calibration_loop.py` (`215` LOC, `evaluate_triggers`, `publish_calibration_loop`) wired to `.github/workflows/golden-calibration-loop.yml`.
  - Sidecar LLM Plan-Verify-Repair loop: `scripts/generate_semantic_plan.py` (`325` LOC, `run_plan_verify_repair_loop`, `_make_default_transport`).
  - Anti-Patch & hygiene guardrails: `tests/test_packaging_hygiene.py` (`119` LOC, `test_src_modules_raw_line_ceiling`, `test_anti_patch_guardrails_no_benchmark_special_cases`).
- **Core Motivation:** Analog circuit engineers should not have to hand-diagnose graph-theory or P&R algorithms circuit by circuit. Because `why250/cktir-golden-schematics` already encodes human analog schematic conventions across `165` circuits (`cal=115`, `heldout=49`), a **Dual-Modality Golden-Diff Critic** can compare `Human Golden` vs. `cktir-flow` automatically on `cal=115`, cluster recurring structural defects, route fixes into general `Layer C`/`Layer D` improvements or sidecar plans, and gate every candidate PR strictly on the unseen `heldout=49` split.

---

## 2. Structural Gaps & Code Evidence (`file:symbol`)

| Gap ID | Current Limitation | Exact Code Evidence (`file:symbol`) | Impact on Autonomous Loop |
| :--- | :--- | :--- | :--- |
| **G1 — Missing Dual-Modality Critic** | `render_visual_diff_png` generates side-by-side PNGs for CI artifacts only; no script pairs visual diffs with structured `LayoutFeatureVector` deltas to produce machine-readable defect clusters. | `src/cktir_flow/layer_d/golden_calibration.py:render_visual_diff_png`, `scripts/publish_calibration_loop.py:publish_calibration_loop` | Visual diffs require manual human inspection; cannot automatically feed structured improvement tickets to a builder agent. |
| **G2 — No Cluster-then-Fix Anti-Overfitting Filter** | Single-circuit visual review risks overfitting `layer_b/p4_*` or `layer_c/*` to individual calibration circuits instead of general graph/routing flaws. | `scripts/calibrate_scorer.py:run_calibration`, `tests/test_packaging_hygiene.py:test_anti_patch_guardrails_no_benchmark_special_cases` | Without a minimum cross-circuit recurrence threshold (`>= 3` distinct `cal` circuits) and expanded ID/pattern checks, autonomous edits can degrade generalization. |
| **G3 — No Two-Track Triage (Plan vs. Algorithm)** | `scripts/generate_semantic_plan.py` handles per-circuit semantic plans, while compiler algorithm defects share no formal triage contract separating macro intent from solver flaws. | `scripts/generate_semantic_plan.py:run_plan_verify_repair_loop`, `src/cktir_flow/layer_d/semantic_audit.py:audit_semantic_readability` | Single-circuit macro layout preferences risk polluting general compiler code instead of staying in sidecar `.plan.json` files. |
| **G4 — Routing Congestion Proxy Disconnected from Router** | `detect_congested_columns` estimates congestion from incident net count per 80px bucket (`len(nets)`) rather than consuming the router's actual accumulated `history` hotspots. | `src/cktir_flow/layer_c/congestion_feedback.py:detect_congested_columns`, `src/cktir_flow/layer_c/router.py:negotiate_ripup_reroute` | Congestion widening can miss actual multi-pass rip-up bottlenecks and cannot provide exact hotspot coordinates to the Critic Diff JSON. |
| **G5 — Release-Only Calibration Trigger & No PR Blind Gate** | `.github/workflows/golden-calibration-loop.yml` triggers only on `release: published` or manual `workflow_dispatch`; autonomous PRs lack a dedicated blind `heldout=49` acceptance verdict. | `.github/workflows/golden-calibration-loop.yml`, `scripts/publish_calibration_loop.py:evaluate_triggers` | Autonomous algorithm PRs cannot be automatically gated against unseen held-out regressions before human merge review. |

---

## 3. Four-Stage Autonomous Closed-Loop Architecture

```text
   ┌─────────────────────────────────────────────────────────────────────────┐
   │  STRICT AIR-GAP: cal=115 ONLY (Critic & Builder NEVER see heldout=49)  │
   └─────────────────────────────────────────────────────────────────────────┘
                                       │
                                       ▼
  Stage 1: Dual-Modality Golden-Diff Critic (`scripts/golden_diff_critic.py`)
    • Compiles cal=115 with current `cktir-flow`, ranks Top-K worst gaps
    • Feeds BOTH: (a) side-by-side PNG (`render_visual_diff_png`)
                  (b) structured Metrics Diff JSON (`LayoutFeatureVector` +
                      `SemanticReadabilityReport` + router `history` hotspots)
    • Enforces Coordinate-Free Invariant Comparison (zero absolute-XY copying)
    • Outputs `golden-diff-cluster-v1` (retains ONLY defects recurring in >= 3 cal circuits)
                                       │
                                       ▼
  Stage 2: Two-Track Triage Router (`scripts/triage_golden_clusters.py`)
    ├── Track A (Single-circuit macro intent) ──► `scripts/generate_semantic_plan.py`
    │     Updates sidecar `.plan.json` only (zero compiler source changes)
    └── Track B (Cross-circuit recurring defect) ──► `algo-ticket-v1`
          1) Codify measurable invariant in `layer_d/semantic_audit.py` first
          2) Target general `layer_c/` solver (e.g., Left-Edge channel tracks,
             Trunk-Branch routing, real congestion heatmap, affine MILP, 1-WL)
                                       │
                                       ▼
  Stage 3: Constrained Builder Agent & Local Verification
    • Implements `algo-ticket-v1` on a clean feature branch
    • Hard local gates: `pytest` (39/39 internal + unit), `ruff`, `<= 560` LOC/file,
      expanded Anti-Patch CI guardrails, non-regressing `cal=115` metrics
                                       │
                                       ▼
  Stage 4: Blind Held-Out Gatekeeper (`heldout=49`, CI-isolated)
    • Evaluates candidate branch on unseen `heldout=49` (`scripts/run_autonomous_gate.py`)
    • PASS iff: hard_gates == 100%, regression_alert == False, AND
      (heldout pairwise_accuracy ↑ OR heldout wire_len_per_net Δ ↓ by >= 5%)
    • On PASS: opens draft/ready PR + GitHub Pages 2-way visual diff preview
    • Human analog engineer performs final visual spot-check & clicks Merge
```

### Three Mandatory Anti-Overfitting Invariants

1. **Cluster-then-Fix (`min_support >= 3`):** No compiler code change may be triggered by a single circuit. Every `algo-ticket-v1` must cite at least `3` distinct `cal` circuit IDs exhibiting the same topological or routing defect class.
2. **Coordinate-Free Invariant Comparison:** The Critic prompt forbids comparing raw `(x, y)` coordinates or pixel overlap against Golden SVGs. Comparisons must be stated strictly in circuit-engineering and topological invariants (signal-flow monotonicity, symmetry axis alignment, common-gate bias co-linearity, bridge-chord span, inter-column bus track order, crossing/bend counts).
3. **Blind Held-Out Air-Gap (`heldout=49`):** `cal=115` IDs and assets are accessible to Stage 1–3; `heldout=49` IDs, SVGs, and per-circuit diffs are never passed to the Critic or Builder. Stage 4 exposes only aggregate pass/fail metrics and top-level gate verdicts until a human inspects the PR artifact.

---

## 4. Explicit Interface, Schema & CLI Contracts

### 4.1 `golden-diff-cluster-v1` (Stage 1 Critic Output)

```json
{
  "schema_version": "golden-diff-cluster-v1",
  "baseline_commit": "7e656b8",
  "split": "calibration",
  "sample_size": 115,
  "top_k_inspected": 10,
  "clusters": [
    {
      "cluster_id": "intercol-bus-serpentine",
      "defect_category": "routing_channel_congestion",
      "support_count": 7,
      "cal_circuit_ids": ["cal_id_1", "cal_id_2", "cal_id_3"],
      "invariant_violated": "Parallel inter-column nets tangle with >= 4 bends/net instead of ordered channel tracks",
      "quantitative_evidence": {
        "mean_wire_len_delta_px": 482.5,
        "mean_bends_delta": 14.2,
        "mean_crossings_delta": 3.8
      },
      "recommended_track": "algorithm",
      "target_modules": ["src/cktir_flow/layer_c/bus_corridor.py", "src/cktir_flow/layer_c/router.py"]
    }
  ]
}
```

### 4.2 `algo-ticket-v1` (Stage 2 Triage Output)

```json
{
  "schema_version": "algo-ticket-v1",
  "ticket_id": "ALGO-2026-001",
  "source_cluster_id": "intercol-bus-serpentine",
  "audit_first_rule": {
    "module": "src/cktir_flow/layer_d/semantic_audit.py",
    "metric_name": "intercolumn_bus_excess_bends",
    "description": "Measure excess bends per net in multi-net inter-column corridors"
  },
  "solver_scope": {
    "allowed_dirs": ["src/cktir_flow/layer_c/", "src/cktir_flow/layer_d/"],
    "forbidden_patterns": ["hardcoded circuit IDs", "exact device-count branches"],
    "algorithm_family": "left_edge_channel_track_allocation"
  },
  "acceptance_criteria": {
    "internal_hard_gates": "39/39",
    "cal_mean_wire_len_delta_reduction_pct": 5.0,
    "heldout_regression_alert": false
  }
}
```

### 4.3 `heldout-gate-result-v1` (Stage 4 Gatekeeper Verdict)

```json
{
  "schema_version": "heldout-gate-result-v1",
  "base_commit": "7e656b8",
  "head_commit": "<candidate_sha>",
  "heldout_count": 49,
  "hard_gates_passed": true,
  "metrics": {
    "pairwise_accuracy_base": 0.918,
    "pairwise_accuracy_head": 0.939,
    "wire_len_delta_px_base": 417.89,
    "wire_len_delta_px_head": 312.40,
    "inversion_rate_head": 0.143
  },
  "verdict": "PASS",
  "reasons": ["heldout wire_len_delta reduced by 25.2% with non-regressing pairwise accuracy"]
}
```

### 4.4 CLI Contracts

```bash
# Stage 1: Dual-Modality Critic (strictly rejects --split heldout)
python scripts/golden_diff_critic.py \
  --manifest golden-corpus/manifest.json \
  --split calibration \
  --top-k 10 \
  --min-support 3 \
  --out /tmp/critic-out \
  --provider gemini

# Stage 2: Two-Track Triage Router
python scripts/triage_golden_clusters.py \
  --clusters /tmp/critic-out/clusters.json \
  --out /tmp/triage-out

# Stage 4: Blind Held-Out Gatekeeper (CI-only, compares base vs candidate)
python scripts/run_autonomous_gate.py \
  --manifest golden-corpus/manifest.json \
  --base-report /tmp/base-heldout.json \
  --head-out /tmp/head-heldout \
  --min-wire-improvement-pct 5.0 \
  --verdict-json /tmp/gate-verdict.json
```

---

## 5. Phased Execution Matrix (PR1–PR4)

| PR | Scope & Key Deliverables | Depends On | Parallelizable | Est. `+LOC` | Risk | CI Impact |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **PR1 — Telemetry & Real Congestion Heatmap** | Cut `v0.25.0` Held-Out baseline; expose router `history` hotspot coordinates from `layer_c/router.py:negotiate_ripup_reroute` into `layer_c/congestion_feedback.py` and structured Diff JSON. | None | Yes (with PR2) | `+140` | Low | `+0s` unit, `+15s` cal loop |
| **PR2 — Dual-Modality Critic & Triage CLI** | Add `scripts/golden_diff_critic.py` (`golden-diff-cluster-v1`) and `scripts/triage_golden_clusters.py` (`algo-ticket-v1`) with strict `split == "calibration"` enforcement and mock-LLM unit tests. | None | Yes (with PR1) | `+420` | Medium | `+2s` mocked tests |
| **PR3 — Blind Held-Out Gate & Anti-Patch Expansion** | Add `scripts/run_autonomous_gate.py`, `.github/workflows/autonomous-heldout-gate.yml` (label-triggered on PRs), and expand `test_anti_patch_guardrails_no_benchmark_special_cases` to block all corpus IDs. | PR1, PR2 | No | `+260` | Low | `+45s` on labeled PRs |
| **PR4 — First Autonomous Algorithm Cycle (P0 Routing)** | Run full loop end-to-end on `cal=115` to validate Left-Edge inter-column channel tracks + Trunk-Branch multi-pin routing in `layer_c/`, gated by PR3 on `heldout=49`. | PR1–PR3 | No | `+380` | Medium | `+5s` unit, `+45s` blind gate |

---

## 6. Non-Goals & Compatibility Guardrails

- **Zero Core Runtime Dependency Bloat:** `pyproject.toml` dependencies remain strictly `["cktir>=4.1.0", "numpy>=1.26", "scipy>=1.11", "highspy>=1.7"]`. All VLM/LLM HTTP calls live exclusively in `scripts/` using stdlib `urllib.request` (matching `scripts/generate_semantic_plan.py:_make_default_transport`).
- **Apache-2.0 Clean Repository:** Never vendor CC0-1.0 golden netlists, SVGs, or PNGs into `why250/cktir-flow`; fetch `why250/cktir-golden-schematics` ephemerally in CI or `/tmp` only.
- **Coordinate-Free `.ckt.json`:** No layout coordinates or Critic metadata may ever be written into `.ckt.json`.
- **Module Ceiling & Anti-Patch Enforcement:** Every `src/cktir_flow/**/*.py` remains `<= 560` raw LOC (`600` hard cap in `tests/test_packaging_hygiene.py`). Zero circuit-ID checks or narrow `len(devices) == N` branches in `src/`.
- **Human Final Approval:** Autonomous agents may open PRs and attach blind gate verdicts + Pages diff links, but **never auto-merge** into `main`.

---

## 7. Risk & Mitigation Matrix

| Failure Mode | Likelihood | Mitigation |
| :--- | :--- | :--- |
| **Single-circuit overfitting / patch drift** | High | Enforce `min_support >= 3` in `golden_diff_critic.py`, audit-first `Layer D` metrics, and AST/regex Anti-Patch CI checks in `test_packaging_hygiene.py`. |
| **VLM visual hallucination on dense SVGs** | Medium | Dual-modality payload: always pair side-by-side PNG with exact `LayoutFeatureVector` + `SemanticReadabilityReport` + router `history` hotspot JSON; discard Critic claims lacking numeric evidence. |
| **Coordinate memorization against Golden** | Medium | Explicit Critic system prompt rule forbidding absolute `(x, y)` comparison; `heldout=49` blind gate catches template memorization immediately. |
| **Held-out data leakage into Critic/Builder** | Low (if enforced) | Hard `assert args.split == "calibration"` in `golden_diff_critic.py`; `heldout=49` evaluated only in a separate GitHub Actions job (`autonomous-heldout-gate.yml`) that outputs aggregate `heldout-gate-result-v1` JSON. |
| **LLM API cost or CI timeout** | Medium | Critic runs on Top-K (`K=10`) worst `cal` samples per cycle (capped at `<= 12` VLM calls/run); unit tests use deterministic mock transports (`0` live network calls in standard CI). |

---

## 8. Verification Commands & Quantitative Definition of Done (DoD)

### Copy-Pasteable Local & CI Verification

```bash
# 1. Code style, modularity ceiling (<=600 LOC), and Anti-Patch guardrails
ruff check src tests scripts
pytest tests/test_packaging_hygiene.py -v

# 2. Full internal test suite (39/39 internal benchmarks + unit tests)
pytest -q

# 3. Deterministic offline Critic & Triage smoke test (mock transport, zero API cost)
python scripts/golden_diff_critic.py --help
pytest tests/test_golden_diff_critic.py -v
```

### Before-vs-Target Quantitative Acceptance Dashboard

| Metric | Verified Baseline (`v0.25.0` / `v0.20.2` Cal) | Target (`v0.26.0` Autonomous Loop) |
| :--- | :--- | :--- |
| Internal Core + Tier 2/3 Hard Gates | `39/39` (`100%`) | `39/39` (`100%`, zero regression) |
| `src/cktir_flow/**/*.py` Max Raw LOC | `548` (`0 > 560`) | `<= 560` (`0 > 600` hard cap) |
| Held-Out (`n=49`) Pairwise Accuracy | `91.8%` (`v0.20.2` baseline) | `>= 94.0%` |
| Held-Out (`n=49`) `wire_len_per_net` Δ | `+417.89 px` (`v0.20.2` baseline) | `<= +280.0 px` (`>= 30%` reduction via P0 routing cycle) |
| Held-Out (`n=49`) Inversion Rate | `18.4%` (`v0.20.2` baseline) | `<= 14.0%` |
| Human Effort per Algorithm Iteration | Manual visual diffing + hand-written specs | Review blind gate verdict + Pages 2-way diff & click Merge |
