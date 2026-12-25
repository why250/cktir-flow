# Milestone M6 Plan: Lockfile Replay Latency, Test/Hygiene Hardening, Changelog Sync & v0.29.0 Release Readiness

- **Status:** `Draft (Plan Gate)`
- **PR Classification:** `Milestone` (Plan Gate — plan-only PR)
- **Target Repository & Compatibility:** `why250/cktir-flow` (`v0.28.0` -> release candidate `v0.29.0`, `cktir>=4.1.0` floor unchanged, `API_VERSION == 2`; zero changes required in `why250/cktir` or `why250/cktir-eda`)
- **Pinned Baselines (verified `2026-12-25`):**
  - `why250/cktir-flow`: `origin/main@8234fe36c475` (post-PRs `#162`–`#181`; `100` files in `src/cktir_flow/`, `26,127 / 26,250` raw LOC [`123` LOC headroom]; `sketch/` = `2,460` raw LOC across `14` modules, max `labels.py` `302 / 400`; M5 landed as `#178`–`#181`).
  - `why250/cktir`: `origin/main@fa1df71a198c` (post-`v6.0.0`, `API_VERSION == 2`; `v6.0.0` tag at `071eb0d81aa0`).
- **Workflow Revision:** `why250/cktir@fa1df71a198c` (`docs/development-workflow.md` Sections 8–10, `docs/improvement-plan-template.md`)
- **Related Docs:** [`README.md`](../../README.md), [`CHANGELOG.md`](../../CHANGELOG.md), [`docs/architecture.md`](../architecture.md), [`docs/cli-and-exports.md`](../cli-and-exports.md), [`archive/sketch-m5-slimming-routing-and-sidecar-engine-plan.md`](archive/sketch-m5-slimming-routing-and-sidecar-engine-plan.md), [`archive/sketch-m4-visual-polish-and-port-coverage-plan.md`](archive/sketch-m4-visual-polish-and-port-coverage-plan.md).

> **Objective:** Close the verified gaps left after M1–M5 before cutting the first release that ships the `sketch/` micro-kernel: (1) restore the documented `<20 ms` lockfile-replay contract, which is currently violated on the 24-device benchmark circuit and not enforced by any test; (2) remove machine-specific test path assumptions that already produced one false failure, and add an AST-based unreferenced-module guard so future "orphan" claims are evidence-based; (3) rewrite the stale `Unreleased` changelog and version-stamp the README metrics; (4) prepare, but not publish, the `v0.29.0` Release PR under the Section 9 release gate. Net `src/` delta is `<= +12` raw LOC.

---

## 1. Code-Audited Gaps, Retrospective Corrections & Non-Goals

### 1.1 Code-Audited Gaps (Verified on `origin/main@8234fe36c475`)

| ID | Gap Area | Evidence (`file:symbol:line` / measurement) | Target Production Standard |
| :--- | :--- | :--- | :--- |
| **G1** | Lockfile replay violates the documented `<20 ms` contract and wastes ~80% of its time re-solving labels that are already persisted | Warm `render_from_lockfile` on the 24-device benchmark lockfile measures `55.8–67.4 ms` (8 runs, min `55.8`), versus `11.95 ms` recorded in the M3 sign-off. The 8-circuit fixture run reports `max_lockfile_rerender_ms = 52.13` (`ahuja_ota_24dev`; the other 7 circuits are `2.7–10.1 ms`). `cProfile` attributes `0.170 s` of `0.216 s` to `solve_cohort_labels`, called unconditionally at `src/cktir_flow/sketch/render_svg.py:149` and then overwritten by `lock.labels` at L151–L153. `audit_sketch_lock` contributes a further `11.5 ms`. The only automated bound is `tests/test_sketch_live_benchmark.py:45` (`< 200.0 ms`), so the regression was not caught. | `render_sketch_svg` solves labels only for owners missing from `lock.labels`; replay of a complete lockfile is byte-identical to the current output; warm min-of-5 replay of the 24-device lockfile is `<= 30 ms` and every circuit with `<= 8` devices is `< 20 ms`; the benchmark guard is tightened from `200` ms to a measured bound. |
| **G2** | Tests hard-code a sibling checkout path and a stale-host assumption | `tests/conftest.py:46`, `tests/test_sketch_hierarchy_and_arrays.py:34`, `tests/test_sketch_m3_integration.py:41,92`, and `tests/test_sketch_mcp_server.py:98` resolve `<repo>/../cktir/{src,benchmarks}` directly. On a machine whose sibling `cktir` checkout was stale, `test_hierarchical_sar_adc_mcp_e2e_roundtrip` failed (`opens: B_N0..`) even though the intended host was correct, because the subprocess prepended the stale path ahead of `PYTHONPATH`. | One shared helper resolves the host `cktir` source and benchmarks directory from the importable `cktir` package (and `CKTIR_BENCHMARKS_DIR`), so subprocess tests use the same host as the parent process. |
| **G3** | No evidence-based guard against false "orphan module" conclusions | The M5 plan (`G1`) classified `layer_c/milp_align.py` as having `0` production callers based on a module-name grep. It is in fact called from `src/cktir_flow/layer_b/p4_placement.py:10,335,369` through the re-export `from ..layer_c import solve_vertical_jog_milp`. PR `#180` correctly retired only `palette.py`. An AST import-graph audit of the current tree finds `0` unreferenced modules other than the `cli.py` entry point. | An AST-based hygiene test that follows `from pkg import name` re-exports and fails when a non-entry-point module has no importer; documented in the plan archive as an erratum so the dead-code claim is not repeated. |
| **G4** | Stale `Unreleased` changelog and unversioned README metrics | `CHANGELOG.md` `[Unreleased]` (L5–L13) still documents the retired `semantic-layout-plan-v3` bridge, `plan_overrides`, and `--plan` propagation, and contains no entry for M1–M5 (`sketch/`, `cktir-flow mcp`, `--engine`, `geometry_plan_version == 2`). README `## Benchmarks & Golden Calibration (v0.28.0)` mixes v0.28.0 numbers with post-M3/M4 rows without dates, contrary to `development-workflow.md` Section 10. | `[Unreleased]` describes only user-visible changes since `v0.28.0`; every README metric row carries version, date, and sample size. |
| **G5** | No recorded release-gate evidence for the first `sketch/` release | `development-workflow.md` Section 9 requires version/tag/CHANGELOG/README agreement, a clean-environment wheel install smoke test, host pairing verification, L1–L5 evidence, and explicit maintainer authorization. `.github/workflows/ci.yml` pins the current pair to host `071eb0d81aa0` (`v6.0.0`), while all three `cktir-eda` checkouts (`L90`, `L177`, `L306`) still point to pre-release `f5c0bdee1a89` instead of the released `v0.5.0` tag `326b853e6667` (which guards retired `semantic_plan` kwargs for `cktir-flow>=0.28.0`). The live-LLM path (`scripts/eval_sketch_live_benchmark.py --mode live`) needs `LLM_API_KEY` or `GEMINI_API_KEY`, which are absent in the agent environment. | A `Release` PR (`PR-M6-4`) that bumps versions consistently and records L1–L3 evidence; the live-LLM L5 run is executed by the maintainer and only aggregate results are pasted into the PR. |

### 1.2 Retrospective Corrections (`development-workflow.md` Section 10)

1. **Incorrect assumption (M5 `G1`):** `milp_align.py` was not an orphan. The audit method (module-name grep) cannot see re-export imports. `PR-M6-2` adds the AST guard and an erratum.
2. **Unenforced contract (`<20 ms`):** the claim was verified once at sign-off and then guarded only by a `200 ms` CI bound. `PR-M6-1` replaces it with a measured bound.
3. **Environment drift:** a stale sibling checkout caused a misleading failure. `PR-M6-2` removes the hard-coded sibling paths.

### 1.3 Non-Goals

- **No `MAX_SRC_RAW_LOC` change.** The ceiling stays `26,250`. The AST audit shows there is no free dead code to reclaim, so tightening requires a real consolidation milestone with its own A/B evidence.
- No new `P1–P7` heuristics, no new `sketch/` primitives, and no routing/label changes (`12/12` touchstones and `8/8` benchmark circuits already report `0` crossings, `0` label overlaps, `0` label-wire hits, and `0` missing port terminals).
- No publication. `PR-M6-4` prepares the release; tagging and PyPI publication require explicit maintainer authorization (Section 9, item 3).
- No `cktir` floor change (`cktir>=4.1.0`) and no `pyproject.toml` entry-point changes.
- No held-out blind-set leakage (`heldout=49` remains aggregate-only).

---

## 2. Hard Invariants & LOC Budget

1. **Byte-identical replay:** for a lockfile whose `labels` cover every label owner, the SVG produced after `PR-M6-1` equals the SVG produced before it, for all `12` touchstones and `8` benchmark circuits.
2. **Partial-lockfile safety:** a lockfile with missing or empty `labels` still renders (labels are solved only for the missing owners); no `KeyError`.
3. **Determinism and zero-trust:** no RNG; `audit_svg_connectivity` passes `12/12` and `8/8`.
4. **Module caps:** every `src/cktir_flow/*.py` stays `<= 600` raw LOC; every `sketch/*.py` stays `<= 400`.
5. **English-only repository content** and anti-patch discipline (no circuit-ID or exact device-count branches).

| Phase | Raw LOC Delta | Resulting `src/cktir_flow/` | Ceiling | Headroom |
| :--- | :---: | :---: | :---: | :---: |
| Baseline (`8234fe36c475`) | — | `26,127` | `26,250` | `123` |
| `PR-M6-1` (replay skip) | `<= +12` | `<= 26,139` | `26,250` | `>= 111` |
| `PR-M6-2` / `PR-M6-3` (tests, docs) | `0` | `<= 26,139` | `26,250` | `>= 111` |
| `PR-M6-4` (version bump only) | `0` | `<= 26,139` | `26,250` | `>= 111` |

---

## 3. Parallel-First Wave DAG & Disjoint Write-Set Matrix

```mermaid
flowchart TD
    W1A["Wave 1A: PR-M6-1 (Patch)<br/>Skip redundant label re-solve on replay<br/>Measured latency ratchet"]
    W1B["Wave 1B: PR-M6-2 (Patch, tests only)<br/>Host-path helper · AST unreferenced-module guard<br/>M5 plan erratum"]
    W1C["Wave 1C: PR-M6-3 (Docs)<br/>Rewrite Unreleased changelog<br/>Version-stamp README metrics"]
    W2["Wave 2: PR-M6-4 (Release)<br/>Bump to v0.29.0 · pairing record · L1-L3 evidence<br/>Maintainer-run L5 live-LLM aggregate · no publication"]

    W1A --> W2
    W1B --> W2
    W1C --> W2
```

| Wave | PR | Class | Branch | Fixes | Depends On | Parallel With | Allowed Write-Set (Disjoint Within Wave) | `src/` LOC | Risk |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: | :---: |
| **1A** | **PR-M6-1** | Patch | `fix/sketch-replay-skip-resolved-labels` | `G1` | `origin/main@8234fe36c475` | `PR-M6-2`, `PR-M6-3` | `src/cktir_flow/sketch/render_svg.py`, `scripts/eval_sketch_live_benchmark.py`, `tests/test_sketch_symbols_and_svg.py`, `tests/test_sketch_live_benchmark.py` | `<= +12` | Low |
| **1B** | **PR-M6-2** | Patch | `test/host-path-helper-and-module-guard` | `G2`, `G3` | `origin/main@8234fe36c475` | `PR-M6-1`, `PR-M6-3` | `tests/conftest.py`, `tests/test_sketch_hierarchy_and_arrays.py`, `tests/test_sketch_m3_integration.py`, `tests/test_sketch_mcp_server.py`, `tests/test_packaging_hygiene.py`, `docs/plans/archive/sketch-m5-slimming-routing-and-sidecar-engine-plan.md` | `0` | Low |
| **1C** | **PR-M6-3** | Docs | `docs/changelog-and-readme-sync` | `G4` | `origin/main@8234fe36c475` | `PR-M6-1`, `PR-M6-2` | `CHANGELOG.md`, `README.md`, `docs/cli-and-exports.md` | `0` | Low |
| **2** | **PR-M6-4** | Release | `release/v0.29.0` | `G5` | `PR-M6-1`, `PR-M6-2`, `PR-M6-3` | None | `pyproject.toml`, `src/cktir_flow/__init__.py`, `CHANGELOG.md`, `README.md`, `.github/workflows/ci.yml` (pairing record only), version assertions in tests, `docs/plans/sketch-m6-*.md -> docs/plans/archive/` | `0` | Medium |

- **Forbidden cross-writes in Wave 1:** `PR-M6-1` must not touch `tests/conftest.py`, `tests/test_sketch_m3_integration.py`, `tests/test_sketch_mcp_server.py`, `CHANGELOG.md`, or `README.md`; `PR-M6-2` must not touch `src/**` or `scripts/**`; `PR-M6-3` must not touch `src/**`, `tests/**`, or `scripts/**`.
- `pyproject.toml` and `.github/workflows/**` are contract-bearing and are touched only by `PR-M6-4` under full `Release` verification.

---

## 4. Detailed Track Specifications & Interface Contracts

### PR-M6-1 (`Wave 1A`): Skip Redundant Label Re-Solve on Lockfile Replay
- **Patch evidence (anti-patch discipline):** *Invariant violation:* warm replay of the 24-device lockfile takes `55.8 ms` against a `<20 ms` contract. *Control:* the other 7 benchmark circuits replay in `2.7–10.1 ms`. *Counterexample to guard against:* a lockfile with empty or partial `labels` must still render.
- **Contract (`render_svg.py:render_sketch_svg`):** keep the signature. Replace the unconditional `solve_cohort_labels(...)` call with a lazy solve that mirrors the exact owner set emitted by `labels.py:solve_cohort_labels` (`L237–L300`): required owners are (1) device refs (`e.ref` for `e in lock.elements` with `e.kind.lower() not in ("port", "power", "ground", "vdd", "vss", "gnd")`), (2) `port:<ref>` for `e.kind.lower() == "port"`, (3) `stub:<i>` for `enumerate(lock.stubs)`, (4) `route:<i>` for `enumerate(lock.route_labels)`, and (5) `rail:<i>` / `marker:<i>` **except** ground rails/markers when `len(ground_nets) == 1` (`ground_nets = {r.net for r in lock.rails if r.role == "ground"} | {m.net for m in lock.markers if m.role == "ground"}`), matching `labels.py:286–300` (single-ground Option B) so single-ground circuits hit the fast path while `render_svg.py:224,240` continue to read `by_owner.get(...)`. If `lock.labels` is non-empty and covers this required owner set, use `lock.labels` directly without calling `solve_cohort_labels`; otherwise solve and overlay `lock.labels` per owner exactly as today.
- **Measurement fix (`scripts/eval_sketch_live_benchmark.py`):** time `render_from_lockfile` as the minimum of `5` warm repetitions after one untimed warm-up, so import and cache effects do not dominate; report `lockfile_rerender_ms` as that minimum.
- **Tests:**
  - `tests/test_sketch_symbols_and_svg.py`: (a) SVG from a complete lockfile is byte-identical with and without the skip (compare against a forced re-solve); (b) a single-ground complete lockfile (with no ground `rail:<i>`/`marker:<i>` labels) hits the fast path (assert `solve_cohort_labels` is not called via monkeypatch); (c) a lockfile with `labels=()`, a strict subset of owners, or missing `route:<i>` for `route_labels` falls back cleanly and renders without `KeyError`.
  - `tests/test_sketch_live_benchmark.py`: replace the `< 200.0 ms` guard with `<= 30.0 ms` for the 24-device circuit and `< 20.0 ms` for every circuit with `<= 8` devices (minimum-of-5 measurement).
- **Stop condition:** if the 24-device minimum stays above `30 ms` after the skip, do not loosen the bound; return to the Plan Gate with a profile of `audit_sketch_lock` (`11.5 ms`, pairwise segment loops in `guard.py`) as the next candidate.

### PR-M6-2 (`Wave 1B`): Host-Path Helper, AST Module Guard & M5 Erratum
- **Contracts:**
  1. `tests/conftest.py`: add `host_cktir_src() -> Path` (parent of the imported `cktir` package directory) and `host_benchmarks_dir() -> Path | None` (`CKTIR_BENCHMARKS_DIR` if set, else `<host_cktir_src>/../benchmarks` if it exists). Subprocess tests build `PYTHONPATH` from `src/` and `host_cktir_src()` only, preserving `env["PYTHONPATH"]` after them.
  2. Replace the five hard-coded `../cktir` / `parents[2] / "cktir"` lookups listed in `G2` with these helpers. Tests keep skipping cleanly when no benchmarks directory is available.
  3. `tests/test_packaging_hygiene.py`: add `test_every_src_module_is_imported_somewhere`. Parse every `src/cktir_flow/**/*.py` with `ast`, resolve relative imports, and count `from pkg import name` as an import of both `pkg` and `pkg.name`. Allow-list only `cktir_flow.cli` (console-script entry point) and the entry-point targets declared in `pyproject.toml`. The failure message lists the unreferenced module and its LOC.
  4. Append an `Erratum` section to the archived M5 plan stating that `milp_align.py` is reachable through `layer_b/p4_placement.py` and that `PR-M5-1` correctly retired only `palette.py`.
- **Verification:** run the touched test files with `PYTHONPATH` pointing at a deliberately stale sibling checkout and confirm the suite still uses the host that `import cktir` resolves.

### PR-M6-3 (`Wave 1C`): Changelog Rewrite & README Metric Stamping
- Rewrite `CHANGELOG.md` `[Unreleased]` to describe only changes since `v0.28.0`:
  - **Added:** `cktir_flow.sketch` relational micro-kernel on $\Lambda = 10\mathbb{Z}^2$ with `SketchGeometryLock` (`*.geom.json`); `cktir-flow render --sketch/--geom/--save-lock`; `cktir-flow mcp` (6 tools); hierarchical `module.instances` and folded arrays; `MISSING_PORT_TERMINAL` guard; Sidecar-First `--engine {auto,sketch,p1p7}` and `ModuleGeometryPlan` v2 bridge; `scripts/synthesize_sketch.py` and the 12-touchstone / 8-circuit evaluators.
  - **Changed:** `use_cktir_semantics` now drives zero-coordinate `SemanticHints`; unified `MAX_SRC_RAW_LOC = 26,250`.
  - **Removed (breaking, pre-1.0):** `semantic-layout-plan-v1..v3`, `--plan`, `--export-plan`, `--strict-plan`, `--plan-dir`, `--no-auto-plan`, `SemanticLayoutPlan`, `parse_semantic_plan`, `layer_a/palette.py`, and the listed scripts.
- README: stamp every metric row with version, date, and sample size (for example `main@8234fe36c475, 2026-12-25, n=12 / n=8`); replace the single `v0.28.0` benchmark header with a current-main table plus a clearly labeled `v0.28.0` historical table; keep roadmap text separate from current state; update the file-count and LOC sentence to `100` files, `26,127 / 26,250`.
- `docs/cli-and-exports.md`: confirm `--engine` documentation matches `cli.py`.

### PR-M6-4 (`Wave 2`, `Release`): `v0.29.0` Release Candidate (Not Published)
- **Preconditions:** `PR-M6-1`–`PR-M6-3` merged; `origin/main` CI green.
- **Changes:** bump the version in `pyproject.toml` and `src/cktir_flow/__init__.py` to `0.29.0`; rename `[Unreleased]` to `[0.29.0] - <date>` and open a fresh empty `[Unreleased]`; update README version stamps; update any test that asserts the literal `0.28.0`; keep `cktir>=4.1.0` and verify that the README Host Compatibility Policy text still matches `pyproject.toml`; archive this plan via `git mv docs/plans/sketch-m6-replay-latency-hygiene-and-release-readiness-plan.md docs/plans/archive/sketch-m6-replay-latency-hygiene-and-release-readiness-plan.md` with `Status: Completed` and updated relative links.
- **Pairing record (`ci.yml`):** keep the minimum host `baf0c41b1d46` (`4.1.0`) and the current pair `071eb0d81aa0` (`6.0.0`); align all three `cktir-eda` pins (`L90`, `L177`, `L306`) from pre-release `f5c0bdee1a89` to the released `v0.5.0` tag `326b853e6667a0d7df41ae50a79226c64d34b903`.
- **Evidence for the PR body (Section 8 layers):**
  - L1–L3: `ruff check src tests scripts`; `pytest -n auto -q -rs`; `CKTIR_REQUIRE_FLOW_BRIDGES=1 pytest -q -rs` for the host bridge test; SAR12 strict audit per `AGENTS.md`.
  - Wheel: build from the recorded revision, install into a clean virtual environment, run `cktir-flow render` on a sample and `cktir-flow mcp` `initialize`/`tools/list`.
  - L4: held-out aggregate only, via the isolated workflow; report the 2x2 matrix only if both layout and scoring changed (they did not in M6).
  - L5: the maintainer runs `python scripts/eval_sketch_live_benchmark.py --mode live --out-dir <dir>` with their own API key and pastes only the aggregate (`passed_count`, `first_pass_rate`, `post_repair_pass_rate`, `max_lockfile_rerender_ms`); no keys or transcripts enter the PR.
  - Visual sign-off (`AGENTS.md`): paired images for the largest improvement, the worst regression or smallest gain, and one seeded random non-blind circuit, with metric and seed.
- **Publication:** explicitly out of scope until the maintainer authorizes it; after authorization follow Section 9, item 4 (tag, GitHub Release, PyPI, clean install from the index).

---

## 5. Verification Commands & Acceptance Dashboard

```bash
# L1: lint, unit and hygiene
ruff check src tests scripts
pytest -q -rs tests/test_packaging_hygiene.py tests/test_pr5_tooling_and_docs_hygiene.py tests/test_sketch*.py

# L2: evaluators (touchstones and 8-circuit fixture benchmark)
python3 scripts/eval_sketch_touchstones.py --out-dir /tmp/m6_touchstones
python3 scripts/eval_sketch_live_benchmark.py --mode fixture --out-dir /tmp/m6_bench

# L3: LOC and module-size gate
python3 - << 'EOF'
from pathlib import Path
files = sorted(Path("src/cktir_flow").rglob("*.py"))
total = sum(len(f.read_text(encoding="utf-8").splitlines()) for f in files)
assert total <= 26250, f"LOC cap exceeded: {total}"
for f in Path("src/cktir_flow/sketch").glob("*.py"):
    assert len(f.read_text(encoding="utf-8").splitlines()) <= 400, f
print(f"LOC OK: {len(files)} files, {total}/26250")
EOF
```

| Metric | Baseline (`8234fe36c475`) | Milestone M6 Target |
| :--- | :---: | :---: |
| Warm min-of-5 replay, `ahuja_ota_24dev` | `55.8 ms` | **`<= 30 ms`** |
| Warm replay, each circuit with `<= 8` devices | `2.7–10.1 ms` | **`< 20 ms`** (guarded) |
| Benchmark latency guard | `< 200 ms` | **`<= 30 ms` / `< 20 ms`** as above |
| Replay SVG vs. pre-change SVG (`12` + `8` circuits) | — | **byte-identical** |
| Hard-coded sibling `cktir` paths in `tests/` | `5` | **`0`** |
| Unreferenced `src/` modules (excluding `cli.py`) | `0` (unguarded) | **`0`** (guarded by AST test) |
| Stale retired-API entries in `CHANGELOG.md` `[Unreleased]` | `>= 3` | **`0`** |
| `src/cktir_flow/` raw LOC | `26,127 / 26,250` | **`<= 26,139 / 26,250`** |
| Touchstones / benchmark circuits at `0` crossings, overlaps, wire hits, missing ports | `12/12`, `8/8` | **`12/12`, `8/8`** (unchanged) |

- **Risks & mitigations:**
  - *Replay skip changes output for hand-edited lockfiles:* the skip applies only when `lock.labels` covers every required owner; otherwise the current behavior is preserved. Byte-identity is asserted on all `20` fixtures.
  - *Latency bound flakes on slow CI runners:* minimum-of-5 after warm-up and a `1.5x` margin on the 24-device bound; the `< 20 ms` bound applies only to small circuits.
  - *AST guard false positives on dynamic imports:* the allow-list is explicit and the failure message names the module; dynamic `importlib` targets must be added to the allow-list with a comment.
- **Rollback order:** `PR-M6-4` -> `{PR-M6-1, PR-M6-2, PR-M6-3}` (each independently revertible).
- **Stop conditions (return to Plan Gate):** the 24-device replay stays above `30 ms` after `PR-M6-1`; any SVG differs from the pre-change output for a complete lockfile; any `src/` growth above `+12` LOC; any CI host-pairing leg (`4.1.0`, `6.0.0`, `main`) fails in `PR-M6-4`.

---

## 6. Independent Per-Track Handoff Packets

```text
Track / Wave: PR-M6-1 (Wave 1A, Patch)
Repository & branch: why250/cktir-flow, fix/sketch-replay-skip-resolved-labels, base origin/main@8234fe36c475
Plan path: docs/plans/sketch-m6-replay-latency-hygiene-and-release-readiness-plan.md
Allowed write-set: src/cktir_flow/sketch/render_svg.py, scripts/eval_sketch_live_benchmark.py, tests/test_sketch_symbols_and_svg.py, tests/test_sketch_live_benchmark.py
Forbidden shared files: tests/conftest.py, tests/test_sketch_m3_integration.py, tests/test_sketch_mcp_server.py, CHANGELOG.md, README.md, pyproject.toml
LOC quota & stop conditions: <= +12 raw LOC; stop if 24-device min-of-5 replay stays > 30 ms or any complete-lockfile SVG changes
Verification commands: ruff check src tests scripts && pytest -q tests/test_sketch*.py && python3 scripts/eval_sketch_live_benchmark.py --mode fixture --out-dir /tmp/m6_bench
```

```text
Track / Wave: PR-M6-2 (Wave 1B, Patch, tests only)
Repository & branch: why250/cktir-flow, test/host-path-helper-and-module-guard, base origin/main@8234fe36c475
Plan path: docs/plans/sketch-m6-replay-latency-hygiene-and-release-readiness-plan.md
Allowed write-set: tests/conftest.py, tests/test_sketch_hierarchy_and_arrays.py, tests/test_sketch_m3_integration.py, tests/test_sketch_mcp_server.py, tests/test_packaging_hygiene.py, docs/plans/archive/sketch-m5-slimming-routing-and-sidecar-engine-plan.md
Forbidden shared files: src/**, scripts/**, README.md, CHANGELOG.md
LOC quota & stop conditions: 0 src LOC; stop if the AST guard reports any module other than cli.py as unreferenced
Verification commands: ruff check src tests scripts && pytest -q tests/test_packaging_hygiene.py tests/test_sketch_hierarchy_and_arrays.py tests/test_sketch_m3_integration.py tests/test_sketch_mcp_server.py
```

```text
Track / Wave: PR-M6-3 (Wave 1C, Docs)
Repository & branch: why250/cktir-flow, docs/changelog-and-readme-sync, base origin/main@8234fe36c475
Plan path: docs/plans/sketch-m6-replay-latency-hygiene-and-release-readiness-plan.md
Allowed write-set: CHANGELOG.md, README.md, docs/cli-and-exports.md
Forbidden shared files: src/**, tests/**, scripts/**, pyproject.toml
LOC quota & stop conditions: 0 src LOC; stop if any README link breaks or the Host Compatibility Policy text no longer matches pyproject.toml
Verification commands: pytest -q tests/test_packaging_hygiene.py tests/test_pr5_tooling_and_docs_hygiene.py
```

```text
Track / Wave: PR-M6-4 (Wave 2, Release, requires explicit maintainer authorization to publish)
Repository & branch: why250/cktir-flow, release/v0.29.0, base origin/main@<post_wave1_sha>
Plan path: docs/plans/sketch-m6-replay-latency-hygiene-and-release-readiness-plan.md
Allowed write-set: pyproject.toml, src/cktir_flow/__init__.py, CHANGELOG.md, README.md, .github/workflows/ci.yml (pairing record only), tests asserting the literal version, docs/plans/sketch-m6-replay-latency-hygiene-and-release-readiness-plan.md -> docs/plans/archive/
Forbidden shared files: all other src/**, scripts/**
LOC quota & stop conditions: 0 src LOC; stop if any host-pairing CI leg fails or wheel smoke fails
Verification commands: ruff check src tests scripts && pytest -n auto -q -rs && CKTIR_REQUIRE_FLOW_BRIDGES=1 pytest -q -rs && python -m build && clean-venv wheel smoke
```
