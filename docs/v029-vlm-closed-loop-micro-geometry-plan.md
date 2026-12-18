# Closing the Autonomous VLM-Critic → General Compiler Fix Loop (`cktir-flow` v0.29 Plan)

**Target Repository:** `why250/cktir-flow`  
**Baseline Commit:** `main@c9f639e` (`v0.28.0` + PR #81/#82/#83)  
**Companion Corpus:** `why250/cktir-golden-schematics` (CC0-1.0, `165` circuits: `cal=115`, `heldout=49`, strict blind air-gap)  
**Host Compatibility:** `cktir>=4.1.0` (`API_VERSION == 2`)  
**Target Milestone:** `v0.29.0` (Deterministic Micro-Geometry Audit, Plan-Aware Dual-Modality Critic & End-to-End Closed-Loop Orchestrator)

---

## 1. Verified Code-Grounded Baseline (`main@c9f639e`)

Measured directly from the local repository checkout at `c9f639e`:

- **Codebase Footprint & Modularity:** `88` Python modules under `src/cktir_flow/`, `23,405` raw LOC (`0` files `> 560` soft cap, `0` files `> 600` hard cap). Top 5 largest modules:
  - `src/cktir_flow/layer_c/router.py` (`552` LOC)
  - `src/cktir_flow/layer_c/ortho_router.py` (`538` LOC)
  - `src/cktir_flow/layer_b/semantic_plan.py` (`531` LOC)
  - `src/cktir_flow/layer_c/route_polish.py` (`497` LOC)
  - `src/cktir_flow/layer_d/semantic_audit.py` (`492` LOC)
- **Test & Script Inventory:** `41` test files (`tests/test_*.py`), `243 passed, 2 skipped` on full suite; `12` scripts under `scripts/`.
- **Existing Loop Assets:**
  - `src/cktir_flow/layer_d/semantic_audit.py` (`492` LOC) & `src/cktir_flow/layer_d/orientation_audit.py` (`95` LOC) & `src/cktir_flow/layer_d/visual_audit.py` (`212` LOC)
  - `src/cktir_flow/layer_b/p4_orient.py` (`412` LOC) & `src/cktir_flow/layer_b/p6_ports.py` (`463` LOC)
  - `scripts/golden_diff_critic.py` (`610` LOC), `scripts/triage_golden_clusters.py` (`229` LOC), `scripts/run_autonomous_gate.py` (`235` LOC), `scripts/vlm_refine_plan.py` (`503` LOC)
- **Curated Calibration Showcase Baseline (`semantic-layout-plan-v2`, after PR #81–#83):**
  - `efx8jakksk` (5T OTA): `score=96.4`, `bends=8`, `overlaps=0`, `crossings=0`
  - `s5rbxwx9e9` (Cascode LNA): `score=97.8`, `bends=3`, `overlaps=0`, `crossings=0`
  - `jpqq8zh7r4`: `score=90.5`, `bends=22`, `overlaps=0`, `crossings=0`
  - `e2gfbh8ef6` (Multi-stage Cascode Amp): `score=92.3`, `bends=27`, `overlaps=0`, `crossings=0`
  - `y79rxtyrc6` (Widlar Bandgap): `score=93.2`, `bends=18`, `overlaps=0`, `crossings=0`
  - `9gywtcdpjz` (Two-Stage Op-Amp): `score=88.5`, `bends=43`, `overlaps=0`, `crossings=0`
- **Motivation:** Three manual visual-review cycles (PR #81 on 5T OTA, PR #82 on Cascode LNA, PR #83 on Multi-Stage Cascode Amp) exposed recurring, textbook-obvious micro-geometry defects on schematics that already scored `91–96+` with `0` overlaps and `0` crossings. Replacing manual visual spotting with an **LLM/VLM + deterministic micro-geometry closed loop**—strictly enforcing general compiler fixes (zero circuit-specific patches) and blind `heldout=49` verification—turns this workflow into a repeatable, autonomous engineering loop.

---

## 2. Structural Gaps & Code Evidence (`file:symbol`)

| Gap ID | Current Limitation | Exact Code Evidence (`file:symbol`) | Impact on Closed-Loop Quality |
| :--- | :--- | :--- | :--- |
| **G1 — Missing Micro-Geometry Readability Invariants** | `SemanticReadabilityReport` audits macro DC monotonicity, input intrusion, bridge span, bias colinearity, switch drivers, and outward mirror gates, but does not detect 4 high-impact micro-geometry defects caught in PR #81–#83: (a) edge port immediate exit bends, (b) facing mirror gates lacking a direct 0-bend horizontal spine, (c) vertically stacked channel/2-terminal series columns with 16–32 px x-jogs, and (d) off-span vertical shunt passives missing a T-junction. | `src/cktir_flow/layer_d/semantic_audit.py:SemanticReadabilityReport`, `src/cktir_flow/layer_d/orientation_audit.py:audit_mirror_gate_orientation`, `src/cktir_flow/layer_d/visual_audit.py` | Schematics with `91–96` macro scores still exhibit obvious visual jogs; neither deterministic CI nor the VLM critic has structured micro-geometry signals to rank or verify fixes. |
| **G2 — Critic Disconnected from `semantic-layout-plan-v2` Renders & Anti-Patch Prompting** | `golden_diff_critic.py` compiles calibration circuits only in pure `flow_auto` mode (no `--plan-source` option for `CURATED_CALIBRATION_PLANS` or a plan directory) and its `CRITIC_SYSTEM_PROMPT` does not include the 4 micro-geometry invariants or require a device-name-free `generic_invariant_rule` field. | `scripts/golden_diff_critic.py:CRITIC_SYSTEM_PROMPT`, `scripts/golden_diff_critic.py:main`, `scripts/build_pages_showcase.py:CURATED_CALIBRATION_PLANS` | The critic cannot audit the actual `Semantic Plan + Compiler` showcase outputs that users inspect, and single-circuit VLM feedback risks drifting toward circuit-specific patches. |
| **G3 — No End-to-End Closed-Loop Orchestrator with Visual Re-Audit + Blind Gate** | Stage 1 (`golden_diff_critic.py`), Stage 2 (`triage_golden_clusters.py`), and Stage 4 (`run_autonomous_gate.py`) exist as standalone CLIs, but no orchestrator drives `Critic -> Top-1 Algorithm Ticket -> Builder Fix -> Before/After Micro-Geometry & Visual Re-Audit -> Blind Held-Out Gate`, and `evaluate_heldout_gate` does not track aggregate micro-geometry defect reductions. | `scripts/triage_golden_clusters.py`, `scripts/run_autonomous_gate.py:evaluate_heldout_gate`, `scripts/vlm_refine_plan.py` | Humans still manually glue critic output, compiler edits, visual before/after verification, and held-out gating; fixes that reduce micro-geometry defects without moving `wire_len_per_net` by `>= 5%` cannot pass the blind gate cleanly. |

---

## 3. Three-Step Execution Matrix

| PR | Step | Scope & Primary Files | Depends On | Parallelizable | Est. `+LOC` | Risk | CI Impact |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **PR-1** | **Step 1: Deterministic Micro-Geometry Audit (`layer_d`)** | New `src/cktir_flow/layer_d/micro_geometry_audit.py` (~210 LOC), wire optional fields into `src/cktir_flow/layer_d/semantic_audit.py` (+25 LOC, stays `<= 520` LOC), add `tests/test_micro_geometry_audit.py` (+180 LOC). | `main@c9f639e` | Independent | `+415` (`+235` src) | Low (false-positive geometry thresholds) | `< +1.5s` |
| **PR-2** | **Step 2: Plan-Aware Dual-Modality Critic (`scripts/`)** | Extend `scripts/golden_diff_critic.py` (`--plan-source {none,curated,dir}`, micro-geometry payload + prompt checklist, `generic_invariant_rule` schema field), add `tests/test_golden_diff_critic_plan_mode.py` (+140 LOC) with mocked transport. | PR-1 | Sequential after PR-1 | `+240` (`0` src) | Low (mocked offline tests; live VLM optional) | `< +1.0s` |
| **PR-3** | **Step 3: Closed-Loop Orchestrator & Dual-Gate Verdict** | New `scripts/run_vlm_compiler_loop.py` (~260 LOC), extend `scripts/run_autonomous_gate.py` (`+45` LOC for aggregate `micro_geometry_defect_reduction` gate condition), add `tests/test_vlm_compiler_loop.py` (+160 LOC). | PR-1, PR-2 | Sequential after PR-2 | `+465` (`0` src) | Medium (loop termination & air-gap enforcement) | `< +1.5s` |

---

## 4. Explicit Interface, Schema & CLI Contracts

### 4.1 PR-1: `MicroGeometryAuditReport` (`src/cktir_flow/layer_d/micro_geometry_audit.py`)

```python
@dataclass(frozen=True)
class MicroGeometryAuditReport:
    """Deterministic micro-geometry readability audit for a compiled schematic."""

    port_immediate_bends: tuple[str, ...] = ()          # Edge ports bending within <= 24 px of badge exit
    unbridged_mirror_gates: tuple[tuple[str, str], ...] = ()  # Facing collinear gate pairs without direct 0-bend spine
    misaligned_vertical_stacks: tuple[tuple[str, str], ...] = ()  # Stacked channel/2-term pairs with 0.5 < |dx| <= 48 px
    off_span_shunt_passives: tuple[str, ...] = ()       # Vertical shunt passives outside connected horizontal net span

    @property
    def total_defects(self) -> int: ...

    def to_dict(self) -> dict[str, Any]: ...


def audit_micro_geometry(
    module: Module,
    placed_devs: Mapping[str, SymbolRender],
    wire_segments: Sequence[tuple[float, float, float, float]],
    port_anchors: Mapping[str, tuple[float, float]],
    power_rails: Collection[str],
    ground_rails: Collection[str],
) -> MicroGeometryAuditReport: ...
```

- **Backward Compatibility:** `SemanticReadabilityReport` keeps all existing fields and `passed` semantics unchanged; `micro_geometry: MicroGeometryAuditReport | None = None` is added as an optional trailing field and emitted under `"micro_geometry"` in `to_dict()` when populated.

### 4.2 PR-2: Plan-Aware Critic CLI & `golden-diff-cluster-v2` Contract (`scripts/golden_diff_critic.py`)

- **New CLI Flags:**
  - `--plan-source {none,curated,dir}` (default: `none` for full backward compatibility; `curated` loads `CURATED_CALIBRATION_PLANS`, `dir` loads `<plan_dir>/<circuit_id>.plan.json` when present).
  - `--plan-dir PATH` (used when `--plan-source dir`).
  - `--include-micro-geometry / --no-micro-geometry` (default: `True`).
- **Payload & Prompt Additions:**
  - Each calibration circuit diff entry embeds `micro_geometry` (`audit_micro_geometry(...).to_dict()`).
  - `CRITIC_SYSTEM_PROMPT` explicitly instructs the VLM to cross-check the 4 micro-geometry invariants alongside visual side-by-side PNGs and emit a device-name-free, coordinate-free `generic_invariant_rule` string per cluster.
- **Backward-Compatible Cluster Entry Extension:**
  ```json
  {
    "cluster_id": "obstructed-mirror-port-jog",
    "defect_category": "micro_geometry_port_exit",
    "support_count": 4,
    "cal_circuit_ids": ["cal_a", "cal_b", "cal_c", "cal_d"],
    "invariant_violated": "Edge bias ports behind outer devices bend immediately instead of exiting along a clear corridor",
    "generic_invariant_rule": "When all net pin rays to an edge are blocked, snap the edge port to the nearest obstacle-clear horizontal corridor inside the rail envelope.",
    "recommended_track": "algorithm",
    "target_modules": ["src/cktir_flow/layer_b/p6_ports.py"]
  }
  ```

### 4.3 PR-3: Closed-Loop Orchestrator & Extended Blind Gate (`scripts/run_vlm_compiler_loop.py`, `scripts/run_autonomous_gate.py`)

- **Orchestrator CLI (`scripts/run_vlm_compiler_loop.py`):**
  ```bash
  python3 scripts/run_vlm_compiler_loop.py \
    --manifest <golden_corpus>/manifest.json \
    --plan-source curated \
    --max-cycles 3 \
    --min-support 2 \
    --out-dir /tmp/vlm_loop_artifacts \
    [--dry-run]
  ```
- **Per-Cycle State Machine:**
  1. **Diagnose (Calibration Only):** Run `golden_diff_critic.py` (`--plan-source`) + `triage_golden_clusters.py` to select Top-1 `recommended_track == "algorithm"` ticket (`algo-ticket-v1`).
  2. **Record Pre-Fix Snapshot:** Persist pre-fix `MicroGeometryAuditReport` counts and side-by-side PNGs for the cited `cal_circuit_ids`.
  3. **Verify Post-Fix Delta (Re-Audit):** After a general compiler change is applied on a feature branch, re-compile the calibration set and require:
     - `micro_geometry.total_defects` strictly decreases on the target defect class (`delta < 0`) with `0` new defects on other calibration circuits;
     - `ruff check src tests scripts`, full `pytest`, `<= 560` LOC/file, and `test_anti_patch_guardrails_no_benchmark_special_cases` all pass;
     - Optional VLM visual re-audit confirms the before/after PNG resolved the cited `generic_invariant_rule`.
  4. **Blind Held-Out Gate (`scripts/run_autonomous_gate.py`):** Extend `evaluate_heldout_gate` so `PASS` is granted when `regression_alert == False` AND any of:
     - `heldout pairwise_accuracy` improves, OR
     - `heldout wire_len_per_net` delta improves by `>= min_wire_improvement_pct` (`5.0%`), OR
     - `heldout aggregate micro_geometry_total_defects` decreases by `>= 10%` with `0` regressions in `overlaps`, `crossings`, `opens`, or `shorts`.
  - **Air-Gap Preserved:** Individual held-out circuit IDs, SVGs, and per-circuit diffs are never printed or persisted.

---

## 5. Non-Goals & Compatibility Guardrails

- **Non-Goals:**
  - Do NOT add third-party ML/LLM SDKs (`openai`, `google-genai`, `anthropic`, `torch`) to core package dependencies; all VLM calls remain stdlib `urllib.request` in `scripts/`.
  - Do NOT auto-merge PRs to `main` without human review or green 6/6 GitHub Actions CI.
  - Do NOT weaken `test_anti_patch_guardrails_no_benchmark_special_cases` or introduce any circuit-ID / benchmark-name branching in `src/cktir_flow/`.
  - Do NOT change `cktir` host contract (`cktir>=4.1.0`, `API_VERSION == 2`) or break existing `SemanticReadabilityReport` / `heldout-gate-result-v1` consumers.
- **Hard Guardrails:**
  - Every `src/cktir_flow/**/*.py` module MUST remain `<= 560` soft LOC (`<= 600` hard LOC).
  - `0` hard-gate violations (`connectivity_opens`, `connectivity_shorts`, `device_overlaps`, `wire_device_crossings`, `floating_ports`, `viewbox_clipping`).
  - Strict `cal` vs `heldout` air-gap enforced at both script and CI workflow levels.

---

## 6. Risks & Mitigations

| PR | Primary Risk | Concrete Mitigation |
| :--- | :--- | :--- |
| **PR-1** | False positives in micro-geometry detectors on legitimate dense topologies (e.g., folded arrays or intentional bus-corridor bends). | Scope each detector to unambiguous geometric patterns (`abs(dx) <= 48` for vertical stacks, exact collinearity `< 1.0 px` for facing mirror gates, `<= 24 px` stub-bend check for non-folded edge ports) and validate against all 6 curated circuits (`0` false alarms on PR #81–#83 fixed targets). |
| **PR-2** | VLM critic emits device-name-specific patches or hallucinates circuit IDs not in the calibration payload. | Enforce post-parse validator in `golden_diff_critic.py` that strips unknown `cal_circuit_ids`, rejects clusters whose `generic_invariant_rule` references concrete ref prefixes (`XM1`, `R1`, etc.) or pixel coordinates, and requires `support_count >= min_support`. |
| **PR-3** | Live VLM endpoint quota/latency causes flaky CI or infinite retry loops; held-out gate rejects genuine micro-geometry wins that don't shrink total wire length by 5%. | Keep all CI unit tests 100% deterministic with injected mock transports; cap `--max-cycles` (`default=3`) with monotonic defect-count stopping; add aggregate `micro_geometry_total_defects` improvement as a first-class blind-gate pass criterion alongside accuracy and wire length. |

---

## 7. Verification Commands, Quantitative DoD & Steady-State LOC Budget

### Copy-Pasteable Verification Commands

```bash
# 1. Lint & LOC ceiling check
ruff check src tests scripts
python3 -c 'from pathlib import Path; bad=[(len(p.read_text().splitlines()),str(p)) for p in Path("src/cktir_flow").rglob("*.py") if len(p.read_text().splitlines())>560]; assert not bad, bad; print("LOC OK")'

# 2. Full test suite (with host benchmarks)
CKTIR_BENCHMARKS_DIR=../_cktir_host/benchmarks PYTHONPATH=src pytest -q

# 3. PR-1: Micro-geometry audit smoke check on curated calibration set
PYTHONPATH=src:scripts python3 -m pytest -q tests/test_micro_geometry_audit.py

# 4. PR-2: Plan-aware critic dry-run / mocked verification
PYTHONPATH=src:scripts python3 -m pytest -q tests/test_golden_diff_critic_plan_mode.py

# 5. PR-3: Closed-loop orchestrator & blind held-out gate verification
PYTHONPATH=src:scripts python3 -m pytest -q tests/test_vlm_compiler_loop.py tests/test_autonomous_improvement_loop.py
```

### Before-vs-Target Acceptance Dashboard

| Metric | Baseline (`main@c9f639e`) | Target (`v0.29.0`, after PR-1..3) |
| :--- | :--- | :--- |
| Deterministic micro-geometry defect detectors in `layer_d` | `0 / 4` | `4 / 4` (`port_immediate_bends`, `unbridged_mirror_gates`, `misaligned_vertical_stacks`, `off_span_shunt_passives`) |
| `golden_diff_critic.py` supports `semantic-layout-plan-v2` renders | No (`flow_auto` only) | Yes (`--plan-source {none,curated,dir}`) |
| Anti-patch invariant validation on Critic JSON output | Prompt-only | Prompt + deterministic post-parse validator (`generic_invariant_rule`) |
| End-to-end closed-loop CLI (`Critic -> Triage -> Re-Audit -> Blind Gate`) | Manual glue | Automated (`scripts/run_vlm_compiler_loop.py`) |
| `src/cktir_flow/**/*.py` max module LOC | `552 / 560` | `<= 552 / 560` (`micro_geometry_audit.py` ~210 LOC, `semantic_audit.py` `<= 520` LOC) |
| Full `pytest` + 6/6 GitHub Actions CI | `243 passed, 2 skipped` | `>= 260 passed`, `0` failures, 6/6 CI green |
