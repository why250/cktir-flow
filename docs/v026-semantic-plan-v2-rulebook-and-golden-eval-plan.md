# cktir-flow v0.26 Improvement Plan: Semantic Layout Plan v2, Structured Rulebook & Golden-Driven Prompt Eval Loop

**Target Repository:** `why250/cktir-flow`
**Baseline Commit:** `main@7e656b8` (`v0.25.0`, PR #64 / #65 merged)
**Host Compatibility:** `cktir>=4.1.0` (`API_VERSION == 2`; **zero changes required in `why250/cktir`**)
**Target Milestone:** `v0.26.0`

---

## 1. Verified Baseline (`main@7e656b8`, `v0.25.0`)

- **Codebase Footprint:** `71` Python files under `src/cktir_flow/`, `17,682` raw LOC (`0 > 560`, `0 > 600`; largest module `src/cktir_flow/layer_c/router.py` at `548` LOC).
  - Key target modules:
    - `src/cktir_flow/layer_b/semantic_plan.py` (`303` LOC)
    - `src/cktir_flow/layer_b/p4_semantic.py` (`247` LOC)
    - `src/cktir_flow/layer_b/p6_closure.py` (`419` LOC)
    - `src/cktir_flow/layer_d/semantic_audit.py` (`452` LOC)
    - `src/cktir_flow/layer_d/scorer.py` (`479` LOC)
    - `src/cktir_flow/cli.py` (`344` LOC)
    - `scripts/generate_semantic_plan.py` (`325` LOC)
- **External Golden Corpus:** `why250/cktir-golden-schematics` (CC0-1.0, `165` circuits: `cal=115`, `heldout=49`; read externally at runtime with zero vendored CC0 data in this Apache-2.0 repo).
- **Measured Reference Case (`benchmarks/analog_ip/04_folded_cascode_ota.ckt.json`, 11 MOSFETs):**
  - Current `v1` (following prompt's left=`false` / right=`true`, placing current-mirror gates outward): `wire_length=4764.0`, `wire_bends=22`, `wire_wire_crossings=24`, `score=94.0` (`hard_gates_passed=true`).
  - Inward-gate `v1` (current-mirror left=`true` / right=`false`, zero engine changes): `wire_length=4220.0`, `wire_bends=20`, `wire_wire_crossings=20`, `score=94.7` (`hard_gates_passed=true`).
  - Prototype `v2` (inward mirror gates + inter-stage group gap + `stub_nets=["VBP1","VBP2","VBN1","VBN2"]`): `wire_length=2612.0` (`-45.2%`), `wire_bends=11` (`-50.0%`), `wire_wire_crossings=8` (`-66.7%`), `score=92.6` (penalized by unexempted `stub_pen`).

---

## 2. Root-Cause Gaps (`file:symbol` Evidence)

| ID | Gap | Code Evidence (`file:symbol`) | Impact |
| :--- | :--- | :--- | :--- |
| **G1** | **Inverted mirror-gate guidance & missing Layer D orientation audit** | `docs/semantic-layout-plan-prompt.md` (*"mirror right-side devices inward with `flip_x: true`"*) contradicts `src/cktir_flow/layer_a/primitives.py:render_device_symbol` where `flip_x=False` (`R0`) places Gate on the **left** (`x=166`) and `flip_x=True` (`MY`) places Gate on the **right** (`x=234`). `src/cktir_flow/layer_d/semantic_audit.py:audit_semantic_readability` has no mirror-gate orientation check. | LLMs orient shared-gate current mirrors (`M4/M5`, `M6/M7`, `M8/M9`, `M10/M11`) back-to-back outward, inflating detours and crossings without structured repair feedback. |
| **G2** | **Monolithic untestable Markdown prompt & static all-or-nothing injection** | `scripts/generate_semantic_plan.py:load_system_prompt` extracts a single static text block via regex from `docs/semantic-layout-plan-prompt.md`. | Individual rules cannot be unit-tested in `pytest`, ablated for marginal gain, or filtered by topology motifs. |
| **G3** | **Lossy `v1` schema & indiscriminate bias-stub score penalty** | `src/cktir_flow/layer_b/semantic_plan.py:_ALLOWED_TOP_KEYS` allows only 4 keys (`schema`, `circuit_role`, `symmetry_pairs`, `placements`). `src/cktir_flow/layer_b/p6_closure.py:run_p6_closure` already supports `force_stubs: frozenset[str]` internally, but only auto-enables bias stubs when `_total_el >= 14`. `src/cktir_flow/layer_d/scorer.py:compute_layout_score` (line 383) penalizes all `distant_net_stubs` uniformly. | High-SNR LLM architectural intent (inter-stage `groups`, `align_x`, `net_hints.stub_nets`, `port_sides`) is dropped at the schema boundary; explicit bias stubs are unfairly penalized. |
| **G4** | **No automated Golden-driven prompt evaluation or motif few-shot retrieval** | `scripts/` contains only single-circuit `generate_semantic_plan.py`; no corpus-level prompt benchmark or `cktir.motifs.detect_motifs`-indexed casebook exists. | Prompt edits rely on manual spot checks, risking overfitting to a few topologies or silent regressions. |

---

## 3. Execution Matrix (F1 – F4)

| Phase | PR / Scope | Dependencies | Parallelizable | Est. `+LOC` | Risk | CI Runtime Impact |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **F1** (`v0.25.1`) | PR 1: Layer D mirror-gate orientation audit + pin-convention prompt fix | None (`main@7e656b8`) | Yes (with F2) | `~110` | Low | `< 0.5s` |
| **F2** (`v0.25.2`) | PR 2: Stdlib JSON structured rulebook + prompt compiler + example unit tests & ablation flags | None (`main@7e656b8`) | Yes (with F1) | `~210` | Low | `< 0.5s` |
| **F3** (`v0.26.0`) | PR 3: Backward-compatible `semantic-layout-plan-v2` (`groups`, `align_x`, `net_hints.stub_nets`, `port_sides`) & declared-stub scorer exemption | F1 | No | `~280` | Medium | `< 1.0s` |
| **F4** (`v0.26.1`) | PR 4: Golden-driven prompt eval harness (`scripts/eval_semantic_prompt.py`) + motif-indexed dynamic few-shot casebook | F2, F3 | No | `~260` | Low (mocked in CI) | `< 0.8s` |

All modified/added files under `src/cktir_flow/` remain `<= 560` raw LOC (`600` hard cap).

---

## 4. Explicit Interface, Schema & CLI Contracts

### F1 — Mirror-Gate Orientation Audit (`layer_d/semantic_audit.py` or `layer_d/orientation_audit.py`)
- **New audit function:**
  ```python
  def audit_mirror_gate_orientation(
      module: Module,
      placed_devs: Mapping[str, SymbolRender],
      sym_pairs: Sequence[SymmetryPair],
  ) -> list[str]:
      ...
  ```
  - Triggers only on paired same-polarity MOSFETs sharing a non-rail gate net (`d1.pins["G"] == d2.pins["G"]`) in the same vertical band (`cx1 < cx2`): flags when `gx1 < cx1` and `gx2 > cx2` (both gates facing outward) as `f"{left_ref}/{right_ref}({gate_net})"`.
- **Report extension:** Add `outward_mirror_gates: tuple[str, ...] = ()` to `SemanticReadabilityReport` and surface it in `--strict-plan --json` error payloads for 1-turn LLM repair.
- **Prompt convention fix:** Explicitly specify `flip_x=false` -> Gate on LEFT, `flip_x=true` -> Gate on RIGHT; shared-gate current mirrors/cascodes use left=`true` / right=`false` (gates facing inward), whereas differential input pairs orient gates according to input-port side.

### F2 — Stdlib JSON Structured Rulebook & Prompt Compiler
- **Single source of truth:** `src/cktir_flow/data/semantic_rules.json` (stdlib `json`, **zero `PyYAML` dependency**). Each rule entry specifies:
  - `id` (`str`, e.g., `"R04_MIRROR_GATES_INWARD"`), `applies_to` (`list[str]` motif tags), `severity` (`"hard" | "soft"`), `prompt` (`str`), `validator_check` (`str | null`), and `unit_example` (inline `{module, plan}` validated in `pytest`).
- **New module:** `src/cktir_flow/layer_b/rulebook.py` (`< 160` LOC):
  - `load_semantic_rules(path: Path | None = None) -> tuple[SemanticRule, ...]`
  - `compile_system_prompt(rules: Sequence[SemanticRule], *, motifs: Collection[str] | None = None, disabled_ids: Collection[str] = ()) -> str`
- **CLI & Doc Sync:**
  - `scripts/build_semantic_prompt.py --check` verifies `docs/semantic-layout-plan-prompt.md` stays in sync with `semantic_rules.json` in CI.
  - `scripts/generate_semantic_plan.py` adds `--disable-rules <ID1,ID2>` (ablation) and `--filter-by-motifs` (topology-scoped prompt compilation).

### F3 — Backward-Compatible `semantic-layout-plan-v2`
- **Schema support (`src/cktir_flow/layer_b/semantic_plan.py`):**
  - Accept both `"semantic-layout-plan-v1"` (unchanged, 100% backward compatible) and `"semantic-layout-plan-v2"`.
  - Optional `v2` top-level keys (unknown keys still strictly rejected with `unknown_field`):
    - `groups`: `list[{"id": str, "refs": list[str], "order": int}]` -> `p4_semantic.py` inserts `+0.6` column separation between consecutive `order` groups.
    - `align_x`: `list[list[str]]` -> validates coaxial column alignment across listed refs.
    - `net_hints`: `{"stub_nets": list[str], "diff_pairs": list[list[str]], "corridors": list[{"net": str, "side": str}]}` -> `stub_nets` wires directly into `p6_closure.py:run_p6_closure`'s `force_stubs` (restricted to bias/clock/control nets or fanout `>= 3` nets to prevent routing evasion); `diff_pairs` and `corridors` are schema-validated and stored on `SemanticLayoutPlan` for downstream router consumption.
    - `port_sides`: `{"left": list[str], "right": list[str], "top": list[str], "bottom": list[str]}` -> validated against `module.ports` and passed to `p6_ports.py`.
- **Scorer calibration (`src/cktir_flow/layer_d/scorer.py`):**
  - `compute_layout_score(..., declared_stub_nets: Collection[str] = ())` applies `stub_pen` only to involuntary stubs (`max(0, m.distant_net_stubs - len(declared_stub_nets))`).

### F4 — Golden-Driven Prompt Eval & Motif Few-Shot Casebook
- **New eval script:** `scripts/eval_semantic_prompt.py`
  - CLI: `python scripts/eval_semantic_prompt.py --golden-dir <path> --split cal|heldout --limit 15 [--disable-rules ...] [--few-shot-k 2] -o eval_report.json`
  - Emits JSON + Markdown summary with: `pass_at_1`, `pass_at_2`, `mirror_orientation_agreement`, `col_order_kendall_tau`, `symmetry_pair_f1`, `avg_wire_length`, `avg_wire_bends`, `avg_wire_crossings`, and `prompt_tokens_est`.
- **Dynamic Few-Shot Retrieval (`scripts/generate_semantic_plan.py`):**
  - Adds `--golden-dir <path> --few-shot-k 2`: computes motif signature via `cktir.motifs.detect_motifs()` and retrieves the top-`k` nearest `(summary, plan)` pairs strictly from the external `cal` split (excluding `heldout` and the target circuit itself).

---

## 5. Non-Goals & Compatibility Guardrails

- **Full `v1` compatibility:** Every existing `semantic-layout-plan-v1` file (including all 8 GitHub Pages showcase plans) continues to compile and pass `--strict-plan --strict` without modification.
- **Zero new third-party runtime dependencies:** Core package remains restricted to `cktir`, `numpy`, `scipy`, `highspy`; rulebook and eval harness use Python stdlib only.
- **Strict LOC & Anti-Patch hygiene:** Every `src/cktir_flow/**/*.py` remains `<= 560` raw LOC (`600` hard cap); zero circuit-name/filename hardcoding (enforced by `tests/test_packaging_hygiene.py`); zero vendored CC0 Golden files in Git.
- **Zero changes in `why250/cktir`:** All work is self-contained in `why250/cktir-flow`.

---

## 6. Risk & Mitigation

| Phase | Primary Failure Mode | Mitigation |
| :--- | :--- | :--- |
| **F1** | False-positive `outward_mirror_gates` on asymmetrical single-ended bias transistors | Restrict check to paired same-polarity MOSFETs sharing a non-rail gate net within the same vertical band and `SymmetryPair`; verify `0` false positives across `cal` corpus |
| **F2** | Compiled rulebook prompt bloats token count or omits critical `v1` invariants | Enforce `< 1,200` token prompt budget in CI and assert 100% rule coverage parity with existing `v1` prompt |
| **F3** | LLM abuses `net_hints.stub_nets` to stub primary signal nets and game crossing counts | Reject `stub_nets` entries that are primary 2-pin signal nets; allow only bias/clock/control nets or fanout `>= 3` nets |
| **F4** | Overfitting rules to `cal` split or leaking `heldout` examples into few-shot retrieval | Enforce strict `cal` vs. `heldout` split isolation and leave-one-out exclusion in `eval_semantic_prompt.py` and `generate_semantic_plan.py` |

---

## 7. Copy-Pasteable Verification Commands & Quantitative DoD

```bash
# 1. Lint & core regression + Anti-Patch/LOC guardrails
ruff check src tests scripts
pytest -q tests/test_packaging_hygiene.py tests/test_v022_semantic_plan.py tests/test_v023_sidecar_llm_and_hierarchy.py tests/test_v025_semantic_milp_and_audits.py

# 2. F2 rulebook doc-sync & embedded example validation
python scripts/build_semantic_prompt.py --check
pytest -q tests/test_v026_rulebook_and_plan_v2.py

# 3. F3 folded-cascode v2 end-to-end strict verification
cktir-flow render benchmarks/analog_ip/04_folded_cascode_ota.ckt.json --plan tests/fixtures/fc_v2.plan.json --strict-plan --strict --json -o /tmp/fc_v2.svg

# 4. F4 external Golden held-out prompt evaluation
python scripts/eval_semantic_prompt.py --golden-dir /path/to/cktir-golden-schematics --split heldout --limit 15 --few-shot-k 2 -o /tmp/eval_heldout.json
```

### Acceptance Dashboard (Before vs. Target)

| Metric | Baseline (`v0.25.0`, `main@7e656b8`) | Target (`v0.26.0`) |
| :--- | :--- | :--- |
| `ruff check src tests scripts` | `0` errors | `0` errors |
| `src/cktir_flow/**/*.py > 560 LOC` | `0` / `71` | `0` (all modified/new files `<= 540` LOC) |
| `04_folded_cascode_ota` wire length / bends / crossings | `4764` / `22` / `24` (outward `v1`) | `<= 2700` / `<= 12` / `<= 10` (`v2`, `hard_gates_passed=true`) |
| `04_folded_cascode_ota` `v2` layout score | `92.6` (unexempted stub penalty) | `>= 95.0` (with declared bias-stub exemption) |
| Embedded rule example CI coverage | `0%` (static Markdown) | `100%` rules validated by `parse_semantic_plan` |
| Held-out `Pass@2` & mirror-orientation agreement | Unmeasured | Automated baseline established; net improvement with zero regressions |
