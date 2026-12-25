# Milestone M4 Plan: `sketch/` Label Collision Avoidance, Port-Terminal Coverage Guard & 8-Circuit Visual Polish

- **Status:** `Completed (Archived)`
- **PR Classification:** `Milestone` (Plan Gate — plan-only PR)
- **Target Repository & Compatibility:** `why250/cktir-flow` (`v0.28.0`, `cktir>=4.1.0`, `API_VERSION == 2`; zero changes required in `why250/cktir` or `why250/cktir-eda`)
- **Pinned Baselines (verified `2026-12-24`):**
  - `why250/cktir-flow`: `origin/main@b9582500708e` (`v0.28.0`, post-PRs `#167`–`#173`; `100` modules in `src/cktir_flow/`, `25,984 / 26,250` raw LOC [`266` LOC headroom]; `sketch/` = `2,272` LOC across `13` modules; max `sketch/` module `287 / 400` LOC; `131` `tests/test_sketch*.py` tests passing).
  - `why250/cktir`: `origin/main@071eb0d81aa0` (`v6.0.0`, `API_VERSION == 2`).
  - `why250/cktir-eda`: `origin/main@326b853e` (`v0.5.0`).
  - **Empirical Visual Baseline (`PR #173`, `scripts/eval_sketch_live_benchmark.py --mode fixture`):** `8/8` circuits pass (`100.0%` first-pass, `0` guard violations, `8/8` `audit_svg_connectivity` pass, `max_lockfile_rerender_ms = 11.88 ms < 20 ms`), with two `min_support >= 3` visual defect clusters (`LABEL_OVERLAP` `3/8`, `PORT_STUB_MISSING` `3/8`) and one fixture hygiene defect (`BJT_TIE_TAIL` `1/8`).
- **Workflow Revision:** `why250/cktir@071eb0d81aa0` (`docs/development-workflow.md`, `docs/improvement-plan-template.md`)
- **Related Docs:** [`docs/plans/archive/post-m3-docs-boundary-and-sketch-validation-plan.md`](archive/post-m3-docs-boundary-and-sketch-validation-plan.md), [`docs/architecture.md`](../architecture.md), [`docs/papers/relational-schematic-sketch-and-microkernel-charter.md`](../papers/relational-schematic-sketch-and-microkernel-charter.md).

> **Objective:** Eliminate the two empirically verified `min_support >= 3` visual defect clusters (`LABEL_OVERLAP` and `PORT_STUB_MISSING`) plus the `bandgap_startup` dangling BJT tie-tail in the $10\mathbb{Z}^2$ `sketch/` micro-kernel, while adding quantitative label-collision and port-terminal coverage ratchets to the 8-circuit benchmark — spending `<= +140` raw LOC (`>= 126` LOC headroom preserved under `26,250`).

---

## 1. Code-Audited Gaps & Non-Goals

### 1.1 Code-Audited Gaps (Verified on `origin/main@b9582500708e`)

| ID | Defect Cluster & Support | Exact Code Evidence (`file:symbol:line`) | Target Production Standard |
| :--- | :--- | :--- | :--- |
| **G1** | `LABEL_OVERLAP` (`3/8`: `ahuja_ota_24dev`, `strongarm_comp`, `sg13g2_lc_vco_noind`) | `src/cktir_flow/sketch/labels.py:solve_cohort_labels` (L190–L207) scores all cohort members against `placed_boxes` only *after* committing the cohort, omitting intra-cohort pairwise collision checks (allowing mirrored `M_1`/`M_2` in `ahuja_ota_24dev` to collide). `_device_slots` (L88–L98), `_stub_candidates` (L107–L115), and `_route_candidates` (L124–L125) probe only 4–5 tight fixed offsets and never expand to stepped/nudged fallback candidates when `best_cost >= 10` (causing `C_C 3.3pF`/`C_BP 5pF` wire collisions in `ahuja_ota_24dev` and `v_on` touching the drain-source wire in `strongarm_comp`). No automated label-collision counter exists. | `solve_cohort_labels` checks intra-cohort pairwise collisions, allows per-member fallback when a shared cohort slot collides (`cost >= 10`), and expands to stepped clearance offsets (`+/-10..20px`) only on collision; `count_label_collisions(lock, labels)` provides a deterministic quantitative audit (`0` label-label overlaps across all 8 benchmark circuits). |
| **G2** | `PORT_STUB_MISSING` (`3/8`: `ota_5t`, `bandgap_startup`, `sky130_ldo_hv18`, plus `folded_cascode_ota` & `sg13g2_loop_filter` touchstones) | `src/cktir_flow/sketch/guard.py:audit_sketch_lock` (L55–L230) enforces 5 geometric/SVS invariants (`OFF_LATTICE_COORD`, `KEEP_OUT_COLLISION`, `FOREIGN_BODY_OR_PIN_CROSSING`, `UNDECLARED_WIRE_SHORT_OR_TAP`, `SVS_NET_DIFF`) but never verifies that connected non-rail `module.ports` have a visible terminal (`port` element or `lock.stubs` entry). `src/cktir_flow/sketch/priors.py` does not explicitly instruct LLM synthesis to declare `StubSpec` for every non-rail signal port. `scripts/eval_sketch_touchstones.py` omits `StubSpec` for `vout` (`ota_5t` L108–L112, `folded_cascode_ota` L141–L145), `vbg` (`bandgap_startup` L275–L291), `vout`/`vfb` (`sky130_ldo_hv18` L428), and `icp`/`vctrl` (`sg13g2_loop_filter` L346–L363). | `"MISSING_PORT_TERMINAL"` is added to `ViolationCode` (`types.py:L16`), checked read-only by `audit_sketch_lock(..., check_port_terminals=...)` for all connected non-rail `module.ports`, documented in `priors.py`, and enforced (`0` violations) across all 8 benchmark circuits and `sketch/pipeline.py` synthesis. |
| **G3** | `BJT_TIE_TAIL` (`1/8`: `bandgap_startup`) | `scripts/eval_sketch_touchstones.py` (L288–L289) includes two redundant `RouteSpec("VSS", "direct", ...)` dangling tail wires (`Q1.B -> (70, 260)` and `Q2.B -> (250, 260)`) extending below the `VSS` ground symbols even though `Q1.B`/`Q2.B` are already tied to `Q1.C`/`Q2.C` on L284–L285. | Remove the two redundant dangling `VSS` tail routes in `bandgap_startup` so the BJT base-collector ties terminate cleanly at the collector/ground junction (`0` `src/` LOC). |

### 1.2 Non-Goals

- **Zero changes to `P1–P7` (`layer_a/`, `layer_b/`, `layer_c/`, `compiler.py`):** Per the Dual-Engine Boundary Policy, this milestone touches `sketch/` and `scripts/` only.
- **Zero changes to `why250/cktir` or `why250/cktir-eda`.**
- **Zero heuristic auto-mutation inside `guard.py` or `compiler.py`:** `audit_sketch_lock` remains strictly read-only; port terminals are declared explicitly via `StubSpec` or `PlaceSpec(port)` (never silently invented by the compiler), preserving the Zero-Heuristic Constructive Invariant.
- **Zero `SketchGeometryLock` schema breakage:** `geometry_plan_version == 2` JSON lockfiles remain 100% backward-compatible.
- **Zero held-out blind-set leakage:** Visual inspection and fixture updates apply strictly to non-blind circuits (`heldout=49` remains aggregate-only).

---

## 2. Hard Invariants & LOC Budget

1. **Unified Raw LOC Cap:** `src/cktir_flow/` stays `<= 26,124 / 26,250` raw LOC (`<= +140` total across all tracks, preserving `>= 126` LOC headroom).
2. **Per-Module Cap:** Every `src/cktir_flow/sketch/*.py` module remains `<= 400` LOC (soft `<= 350`).
3. **Zero-Trust SVG & Rerender Latency:** `audit_svg_connectivity` passes `8/8` (`100%`), `audit_sketch_lock` passes with `0` violations, and `max_lockfile_rerender_ms < 20 ms` across all 8 benchmark circuits.
4. **Strict Determinism & English-Only Hygiene:** Purely deterministic candidate ordering (no RNG), `ruff check src tests scripts` clean, full `pytest` suite green, all repo docs/code/commits/PRs in English.

---

## 3. Parallel-First Wave DAG & Disjoint Write-Set Matrix

```mermaid
flowchart TD
    W1A["Wave 1A: PR-M4A<br/>Intra-cohort + stepped label collision avoidance<br/>count_label_collisions() metric & unit tests"]
    W1B["Wave 1B: PR-M4B<br/>MISSING_PORT_TERMINAL violation code & guard<br/>priors.py prompt contract & guard unit tests"]
    W2["Wave 2: PR-M4C<br/>Wire check_port_terminals + label collision ratchet into benchmark & pipeline<br/>Fix touchstone port stubs & bandgap BJT tie-tail · Visual sign-off & archive plan"]

    W1A --> W2
    W1B --> W2
```

| Wave | PR | Branch | Fixes | Depends On | Parallel With | Allowed Write-Set (Disjoint Within Wave) | `src/` LOC Quota | Risk | CI Impact |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| **Wave 1A** | **PR-M4A** | `feat/sketch-label-collision-avoidance` | `G1` | `origin/main@b9582500` | `PR-M4B` | `src/cktir_flow/sketch/labels.py`, `tests/test_sketch_symbols_and_svg.py` | `<= +70` (`235 -> <= 305`) | Low | `<2s` |
| **Wave 1B** | **PR-M4B** | `feat/sketch-port-stub-coverage-guard` | `G2` | `origin/main@b9582500` | `PR-M4A` | `src/cktir_flow/sketch/types.py`, `src/cktir_flow/sketch/guard.py`, `src/cktir_flow/sketch/priors.py`, `tests/test_sketch_guard.py` | `<= +60` (`+5/+40/+15`) | Low | `<2s` |
| **Wave 2** | **PR-M4C** | `bench/sketch-m4-visual-signoff-and-fixtures` | `G2`, `G3` | `PR-M4A`, `PR-M4B` | None | `src/cktir_flow/sketch/pipeline.py`, `scripts/eval_sketch_touchstones.py`, `scripts/eval_sketch_live_benchmark.py`, `tests/test_sketch_live_benchmark.py`, `README.md`, `docs/plans/sketch-m4-visual-polish-and-port-coverage-plan.md` (archive to `docs/plans/archive/`) | `<= +10` (`182 -> <= 192`) | Low | `<5s` |

- **Forbidden Cross-Writes in Wave 1:** `PR-M4A` MUST NOT touch `types.py`, `guard.py`, `priors.py`, `pipeline.py`, or `scripts/`; `PR-M4B` MUST NOT touch `labels.py`, `render_svg.py`, `pipeline.py`, or `scripts/`.

---

## 4. Detailed Track Specifications & Explicit Contracts

### PR-M4A (`Wave 1A`, parallel with `PR-M4B`): Deterministic Label Collision Avoidance & Metric
- **Fixes Gap:** `G1` (`LABEL_OVERLAP`)
- **Explicit Interface Contracts (`src/cktir_flow/sketch/labels.py`):**
  1. `solve_cohort_labels(lock: SketchGeometryLock, *, device_values: Mapping[str, str] | None = None, port_nets: Collection[str] | None = None) -> tuple[LabelPlacement, ...]` (signature unchanged):
     - **Intra-cohort collision scoring:** While evaluating candidate `sname` for `members`, score each member against already-selected `trial` bboxes in the same cohort (weight `22`, matching `placed_boxes`) so mirrored pairs (`M1`/`M2`) never silently overlap.
     - **Per-member collision fallback:** After choosing the best cohort-level slot, if any individual member still has `_score(lp.bbox) >= 10` (collides with another label, wire, junction, or keepout), search expanded offset candidates for that member (`+/-10`, `+/-18` perpendicular/vertical nudges and opposite side) and commit the strictly lower-cost placement.
     - **Expanded stub & route candidates:** In `_pick`, when all primary candidates have `best_cost >= 10`, probe a deterministic secondary ring (`dx/dy` in `(+/-10, +/-16)` along the free side of the stub/route) before committing, preserving zero movement for already-clean labels.
  2. `count_label_collisions(lock: SketchGeometryLock, labels: tuple[LabelPlacement, ...]) -> tuple[int, int]`:
     - Pure read-only helper returning `(label_label_overlaps, label_wire_or_keepout_hits)` using the exact same `_boxes_overlap` / `_seg_hits_box` geometry predicates as `solve_cohort_labels`.
- **Risk & Mitigation:**
  - *Risk:* Aggressive fallback nudging could push a device label too far from its symbol or increase viewbox bloat (`area_utilization` regression).
  - *Mitigation:* Trigger secondary offsets strictly when `best_cost >= 10`, cap fallback radius at `<= 20 px` (`2` grid steps), and add unit assertions verifying `area_utilization` stays within `+/-5%` on `ota_5t` and `ahuja_ota_24dev`.

### PR-M4B (`Wave 1B`, parallel with `PR-M4A`): Port-Terminal Coverage Guard & Prompt Contract
- **Fixes Gap:** `G2` (`PORT_STUB_MISSING`)
- **Explicit Interface Contracts:**
  1. `src/cktir_flow/sketch/types.py`: Extend `ViolationCode` `Literal` with `"MISSING_PORT_TERMINAL"`.
  2. `src/cktir_flow/sketch/guard.py`:
     - Update signature to `audit_sketch_lock(module: Module, lock: SketchGeometryLock, *, check_port_terminals: bool = False) -> tuple[GuardViolation, ...]`.
     - Keeping `check_port_terminals: bool = False` as the default preserves 100% backward compatibility for existing minimal unit-test fixtures while allowing strict opt-in enforcement in synthesis, MCP, and benchmarks.
     - When `check_port_terminals=True`: compute power/ground rails via `cktir.motifs.classify_rails(module)`, identify connected non-rail ports (`p in module.ports`, `p not in power_rails | ground_rails`, and `p` appears on at least one placed element's pins in `lock.elements`), and verify each has either a `port` element in `lock.elements` (`e.kind.lower() == "port" and e.ref == p`) or a stub in `lock.stubs` (`snet == p`). For each missing port, emit `GuardViolation("MISSING_PORT_TERMINAL", f"Connected signal port '{p}' has no visible port terminal or stub", refs=(p,), hint=f"Add StubSpec(<ref>, <pin>, '{p}', direction=...) or PlaceSpec('{p}', ...)")`.
  3. `src/cktir_flow/sketch/priors.py`: Add one concise bullet to the LLM synthesis prompt contract requiring a `StubSpec` (or `PlaceSpec` port) for every connected non-rail port in `module.ports`.
- **Risk & Mitigation:**
  - *Risk:* False positives on power/ground rails (`VDD`, `VSS`, `GND`) or unconnected dummy ports in simplified sub-core fixtures (e.g., `vinp`/`vinm` in the 6-device `folded_cascode_ota` core).
  - *Mitigation:* Explicitly exclude `classify_rails(module)` rails AND require the port net to appear in `net_to_pins` (connected to `>= 1` placed element). Cover all 3 cases (rail port, unconnected port, missing connected signal port) in `tests/test_sketch_guard.py`.

### PR-M4C (`Wave 2`, after `PR-M4A` + `PR-M4B`): Benchmark Ratchet, Touchstone Fixes & Visual Sign-Off
- **Fixes Gaps:** `G2`, `G3` (and locks `G1` regression ratchet)
- **Concrete Steps:**
  1. `src/cktir_flow/sketch/pipeline.py`: Pass `check_port_terminals=True` in `compile_and_audit` (or expose `check_port_terminals: bool = True` with backward-compatible default) so live synthesis and MCP repair loops enforce visible port terminals.
  2. `scripts/eval_sketch_touchstones.py`:
     - Add missing signal port `StubSpec`s for `ota_5t` (`vout`), `folded_cascode_ota` (`vout`), `bandgap_startup` (`vbg`), `sg13g2_loop_filter` (`icp`, `vctrl`), and `sky13g2_ldo_hv18` (`vout`, `vfb`).
     - Remove the 2 redundant dangling `VSS` tail routes in `bandgap_startup` (L288–L289).
  3. `scripts/eval_sketch_live_benchmark.py` & `tests/test_sketch_live_benchmark.py`:
     - Audit with `check_port_terminals=True` (`0` `MISSING_PORT_TERMINAL` violations across `8/8`).
     - Record `label_label_overlaps` and `label_wire_hits` via `count_label_collisions` in `benchmark_summary.json` and assert `label_label_overlaps == 0` across all 8 circuits in `tests/test_sketch_live_benchmark.py`.
  4. Re-render all 8 triptychs (`Legacy Auto | Legacy Semantics | Sketch`), perform visual sign-off confirming `LABEL_OVERLAP: 3/8 -> 0/8`, `PORT_STUB_MISSING: 3/8 -> 0/8`, and `BJT_TIE_TAIL: 1/8 -> 0/8`, update `README.md` benchmark table, and archive this plan to `docs/plans/archive/`.

---

## 5. Verification Commands & Quantitative Acceptance Dashboard

```bash
# L1: lint & targeted sketch tests
ruff check src tests scripts
pytest -q tests/test_sketch*.py tests/test_pr5_tooling_and_docs_hygiene.py tests/test_packaging_hygiene.py

# L2: 8-circuit benchmark & triptych regeneration
python3 scripts/eval_sketch_live_benchmark.py --mode fixture --out-dir /tmp/m4_bench

# L3: LOC budget & per-module cap gate
python3 - << 'EOF'
from pathlib import Path
files = sorted(Path("src/cktir_flow").rglob("*.py"))
total = sum(len(f.read_text(encoding="utf-8").splitlines()) for f in files)
assert total <= 26250, f"LOC cap exceeded: {total} > 26250"
for f in sorted(Path("src/cktir_flow/sketch").glob("*.py")):
    n = len(f.read_text(encoding="utf-8").splitlines())
    assert n <= 400, f"sketch module cap exceeded: {f} has {n} LOC"
print(f"LOC OK: {len(files)} files, {total}/26250 raw LOC (headroom {26250 - total})")
EOF
```

### Before vs. Target Acceptance Dashboard

| Metric | Baseline (`b9582500`) | Milestone M4 Target |
| :--- | :---: | :---: |
| 8-circuit fixture benchmark pass rate | `8/8 (100%)` | `8/8 (100%)` |
| `audit_svg_connectivity` pass rate | `8/8 (100%)` | `8/8 (100%)` |
| `max_lockfile_rerender_ms` | `11.88 ms` | `< 20.0 ms` |
| `LABEL_OVERLAP` visual cluster (`8` circuits) | `3/8` | `0/8` (`label_label_overlaps == 0`) |
| `PORT_STUB_MISSING` visual cluster (`8` circuits) | `3/8` | `0/8` (`MISSING_PORT_TERMINAL == 0`) |
| `BJT_TIE_TAIL` visual cluster (`8` circuits) | `1/8` | `0/8` |
| `src/cktir_flow/` raw LOC (`cap 26,250`) | `25,984` (`266` headroom) | `<= 26,124` (`>= 126` headroom) |
| Max `src/cktir_flow/sketch/*.py` LOC (`cap 400`) | `287` | `<= 350` |

---

## 6. Independent Per-Track Handoff Packets

- **Track M4A (`feat/sketch-label-collision-avoidance`)**: Checkout `origin/main@b9582500`; edit only `src/cktir_flow/sketch/labels.py` (`<= +70` LOC) and `tests/test_sketch_symbols_and_svg.py`; implement intra-cohort overlap penalty, per-member stepped fallback on `cost >= 10`, and `count_label_collisions(lock, labels)`; verify `ruff check` + `pytest -q tests/test_sketch*.py`.
- **Track M4B (`feat/sketch-port-stub-coverage-guard`)**: Checkout `origin/main@b9582500`; edit only `src/cktir_flow/sketch/types.py`, `src/cktir_flow/sketch/guard.py`, `src/cktir_flow/sketch/priors.py` (`<= +60` LOC total), and `tests/test_sketch_guard.py`; add `MISSING_PORT_TERMINAL` with `check_port_terminals: bool = False` default and connected-non-rail filtering; verify `ruff check` + `pytest -q tests/test_sketch*.py`.
- **Track M4C (`bench/sketch-m4-visual-signoff-and-fixtures`)**: Start after `PR-M4A` and `PR-M4B` merge to `main`; wire `check_port_terminals=True` + `count_label_collisions` into `pipeline.py`, `eval_sketch_live_benchmark.py`, and `tests/test_sketch_live_benchmark.py`; fix touchstone stubs & `bandgap_startup` BJT tails in `eval_sketch_touchstones.py`; visually inspect all 8 regenerated triptychs, update `README.md`, and `git mv` this plan to `docs/plans/archive/`.

---

## 7. Empirical M4 Sign-Off Results (Verified `2026-12-24`)

- **PRs Landed:** Plan Gate `#174` (`72c6ae4`), Wave 1A `PR-M4A` `#175` (`26fc217`), Wave 1B `PR-M4B` `#176` (`0c32ba8`), Wave 2 `PR-M4C`.
- **8-Circuit Benchmark (`scripts/eval_sketch_live_benchmark.py --mode fixture`, `check_port_terminals=True`):**
  - `8/8` pass (`100.0%` first-pass), `0` guard violations (including `0` `MISSING_PORT_TERMINAL`), `8/8` `audit_svg_connectivity` pass.
  - `total_label_label_overlaps = 0` (`8/8` circuits), `total_label_wire_hits = 1` (`strongarm_comp` `2 -> 0`, `ahuja_ota_24dev` `4 -> 1`, `7/8` circuits at `(0, 0)`).
  - Visual inspection confirmed: `strongarm_comp` (`v_op`/`v_on` clear of drain-source wires), `bandgap_startup` (`v_bg` port terminal added + dangling BJT `VSS` tails removed), `ota_5t` (`v_out` port terminal added), `sky130_ldo_hv18` (`v_out` + `v_fb` port terminals added), `ahuja_ota_24dev` (`C_C 3.3pF` / `C_BP 5pF` clear of wires).
