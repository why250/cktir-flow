# Milestone M13 Plan: Analog-Canvas LLM Schematic Drawing Parity (Live Benchmark, `rustc`-Grade Diagnostics, Structural VLM Loop & $10\mathbb{Z}^2$ Symbols)

- **Status:** Proposed (Plan Gate PR)
- **Classification:** `Milestone` (Plan Gate — `0` `src/` LOC in this PR)
- **Target Repository:** `why250/cktir-flow` (`Ring 1A` active core `src/cktir_flow/sketch/`, `docs/`, `scripts/`, `tests/`)
- **Prerequisites:**
  - `why250/cktir-flow#213` (Architecture Ring 1A/1B split + decoupled dual-bucket LOC ratchet `MAX_LEGACY_RAW_LOC = 23_400`, `MAX_SKETCH_RAW_LOC = 5_000`, `MAX_SKETCH_MODULE_RAW_LOC = 400` — CI green, awaiting merge before Wave 1).
- **Pinned Baseline:**
  - `why250/cktir-flow@49b4d6951d` (`v0.29.0` RC, `101` modules, `26,219` total raw LOC = `2,845` `sketch/` across `15` modules + `23,374` non-`sketch/` across `86` modules; `0` active plans in `docs/plans/`).
  - `why250/cktir@fa1df71a198c` (`v6.0.0`, `API_VERSION = 2`).
  - `why250/cktir-eda@15cbb036` (`v0.5.0`, Xschem `2.0x` $10\mathbb{Z}^2 \to 20\mathbb{Z}^2$ bridge).
- **License & Hygiene Guardrails:** Apache-2.0 clean-room; **zero** new third-party runtime dependencies; **zero** edits to `pyproject.toml`; **zero** edits to frozen Ring 1B/2 `layer_a/`–`layer_d/`; **zero** blind-set (`heldout=49`) leakage; English-only repo files, commits, and PRs.

---

## 1. Strategic Positioning, Parity Acceptance Criteria & Code-Grounded Baseline

### 1.1 Positioning & Parity Definition
`cktir-flow` is explicitly scoped as a **headless LLM schematic compiler and stateful MCP server** (the LaTeX / browser layout engine + SVS referee + multi-EDA geometry compiler for analog & mixed-signal schematics) rather than an interactive React Web canvas. Under this scope, reaching or exceeding `why250/analog-canvas` (`main`) LLM schematic-drawing quality is defined by **three falsifiable parity gates**:

1. **Kernel Expressiveness (LaTeX Glyphs & Local Routing):** `src/cktir_flow/sketch/` supports the core analog/RF/mixed-signal symbol set (`vcvs`, `vccs`, `ccvs`, `cccs`, `opamp`/`ota`/`comp`, `tcoil`, `varicap`, `tline` in addition to existing MOS/BJT/diode/RLC/switch/mutual/gate/subckt) and provides obstacle-aware local corridor routing with suggested `via` detours so complex circuits draw **real multi-segment routed signal nets** rather than stub/marker forests.
2. **Compiler-to-LLM Ergonomics (`rustc`-Grade MCP & Structural VLM Loop):** `cktir-flow mcp` and `--llm --vlm-polish` return actionable analog/visual diagnostics (catching real LLM drafting bugs + emitting exact `via` or `patch_sketch` recovery hints), propagate `pdk` cleanly, and support a bounded multi-round **structural VLM critique → `patch_sketch` → SVS/aesthetic gate** loop rather than 1-shot frozen-topology label nudging.
3. **Empirical Live LLM Proof:** Real frontier LLMs driving `cktir-flow mcp` / `--mode live` end-to-end on a multi-topology suite (5T OTA, Folded Cascode OTA, Bandgap w/ Startup, Ahuja 24-dev OTA, and multi-wire SerDes sub-blocks) match or exceed `analog-canvas` on **first-pass SVS**, **area utilization (`>= 36%`, target `~45%`, aspect ratio `<= 3.5:1`)**, **blind VLM/human visual parity**, and **lower token/turn cost**.

### 1.2 Verified Codebase Baseline (`main@49b4d6951d`)
Direct audit of `src/cktir_flow/` and `benchmarks/` establishes the exact starting state:

- **Footprint:** `2,845 / 5,000` raw LOC in `sketch/` (`15` files, max `render_svg.py = 338 / 400`), `23,374 / 23,400` raw LOC in frozen non-`sketch/` (`86` files).
- **Fixture/Lockfile Benchmarks (NOT Live LLM):**
  - `scripts/eval_sketch_touchstones.py`: `12/12` hand-authored Python `SketchSpec` fixtures (`0` violations, `0` warnings).
  - `scripts/eval_sketch_live_benchmark.py --mode fixture`: `8/8` hand-authored fixtures (`0` violations, `0` warnings); **`0` recorded `--mode live` runs** in repo.
  - `benchmarks/sketch_serdes_sky130/*.geom.json`: `12/12` pre-baked lockfiles (`259` devices + `168` instances, `0` violations/warnings), **but `2/12` files have `wires = 0` and `10/12` files have `wires = 2`** — relying almost entirely on stubs/markers/rails without stressing multi-segment signal routing.
  - `tests/test_sketch_live_synth.py`: mock transports only.

---

## 2. Exact `file:symbol` Gap Table

*(Note: Gap G0 — the `26,219 / 26,250` unified LOC crunch leaving only `31` LOC headroom — is resolved by prerequisite PR `#213`.)*

| Gap ID | `file:symbol` | Verified Current Behavior | Target M13 Behavior |
|---|---|---|---|
| **G1** | `scripts/eval_sketch_live_benchmark.py`, `benchmarks/sketch_serdes_sky130/*.geom.json`, `tests/test_sketch_live_synth.py` | Zero recorded live LLM end-to-end benchmark runs; all headline `100%` scores are hand-authored fixtures or pre-baked lockfiles; `12/12` SerDes lockfiles contain only `0` or `2` wires each. | Add routed-signal-wire ratio & compactness (`area_util >= 0.36`, `aspect <= 3.5`) metrics to `eval_sketch_live_benchmark.py`, enforce multi-wire signal routing on live benchmarks, and record reproducible live frontier-model scorecards + paired visual comparisons vs. `analog-canvas`. |
| **G2** | `src/cktir_flow/sketch/live_synth.py:run_headless_llm_synthesis` (L96, L124 `except Exception: pass`) | `--vlm-polish` is 1-shot, frozen-topology, label-only (`label_overrides`), and silently swallows all exceptions (`except Exception: pass`). Cannot fix placement, symmetry, or crossing defects identified by a VLM. | Upgrade `--vlm-polish` to a bounded multi-round (`max_vlm_rounds=2`) structural critique loop capable of emitting `patch_sketch` + `label_overrides` mutations gated strictly on `audit_sketch_lock` (`SVS == equal`, `0` hard violations) and non-regressing `audit_sketch_aesthetics`; surface structured VLM errors/telemetry instead of silent `pass`. |
| **G3** | `src/cktir_flow/sketch/corridor.py:route_bounded_corridor` (L81, L90 `max_expanded_nodes=4000`) & `src/cktir_flow/sketch/guard.py:audit_sketch_lock` (L56), `audit_sketch_aesthetics` (L265) | Corridor A* caps at `4,000` expanded nodes with no suggested clear `via` returned when a route is blocked; `guard.py` emits only 8 hard codes + 4 aesthetic warnings (vs. `analog-canvas`'s 70 rules) and lacks analog-specific LLM failure diagnostics (e.g., floating gate, shorted transistor, duplicate/unconnected port, lookalike net names, stub-only signal collapse) or executable fix payloads. | Raise corridor search robustness (`max_expanded_nodes=12000` default, obstacle-aware suggested `via` fallback returned on failure) and add `src/cktir_flow/sketch/diagnostics.py` implementing high-signal analog/visual LLM diagnostics with structured `suggested_fix` payloads wired into `guard.py` and `mcp_server.py`. |
| **G4** | `src/cktir_flow/sketch/mcp_server.py:SketchMCPServer` (L47, L100, L113 `_ = pdk`) | `load_circuit` schema advertises `pdk`, but L113 discards it (`_ = pdk`), preventing PDK-aware SPICE parsing and priors. | Thread `pdk` through `load_circuit` into SPICE/CktIR loading & session metadata and cover with unit tests. |
| **G5** | `src/cktir_flow/sketch/geom_table.py:resolve_symbol_geometry` (L41) & `src/cktir_flow/sketch/symbols.py:render_symbol_svg` (L143) | Native $10\mathbb{Z}^2$ library lacks controlled sources (`vcvs`, `vccs`, `ccvs`, `cccs`), op-amp/OTA/comparator (`opamp`, `ota`, `comp`), `tcoil`, `varicap`, and `tline` (even compared to `layer_a/device_catalog.py`). | Add exact-on-lattice $10\mathbb{Z}^2$ pin geometries and clean-room monochrome SVG glyphs for controlled sources, op-amp/OTA/comparator, `tcoil`, `varicap`, and `tline` with full $D_4$ orientation tests. |
| **G6** | `docs/sketch-synthesis-prompt.md` (157 lines) | Generic prompt contract only; no topology-specific analog drawing style guide (pitch rules, folded-cascode grouping, dual-rail framing, stub budget) and no portable Agent `SKILL.md` for external MCP hosts. | Author `docs/sketch-style-guide.md` and `docs/skills/cktir-sketch-draw/SKILL.md` (concise, low-token, aligned with `SketchSpec` + 11-point VLM visual review rubric) and expose/reference them from `get_prompt_contract`. |

---

## 3. Parallel-First Wave DAG & Execution Matrix

```text
Wave 0 (Prerequisites)
   ├── PR #213 (merged: Ring 1A/1B architecture + dual-bucket LOC ratchet)
   └── This Plan Gate PR: docs/sketch-m13-plan  ──► User Merge Approval
                                                          │
         ┌────────────────────────────┬───────────────────┴───────────────────┐
         ▼                            ▼                                       ▼
Wave 1 — Track A              Wave 1 — Track B                        Wave 1 — Track C
feat/m13-symbols-and-pdk      feat/m13-corridor-and-diagnostics       docs/m13-style-guide-and-skill
• 10Z^2 symbols (G5)          • corridor.py via suggestions (G3)      • docs/sketch-style-guide.md (G6)
• mcp_server.py pdk fix (G4)  • sketch/diagnostics.py + guard (G3)    • docs/skills/cktir-sketch-draw/SKILL.md
• <= +220 sketch/ LOC         • <= +260 sketch/ LOC                   • 0 src/ LOC
         │                            │                                       │
         └────────────────────────────┴───────────────────┬───────────────────┘
                                                          ▼ (after Wave 1 merges)
Wave 2 — Track D (Join & Integration)
  feat/m13-structural-vlm-loop-and-live-eval
  • live_synth.py multi-round structural VLM -> patch_sketch -> audit loop (G2)
  • mcp_server.py expose structured diagnostics & style guide in get_prompt_contract (G3, G6)
  • eval_sketch_live_benchmark.py routed-wire + compactness + live scorecard runner (G1)
  • <= +180 sketch/ LOC
                                                          │
                                                          ▼
Wave 3 — Live Benchmark Signoff & Archival
  docs/m13-signoff-and-archive
  • Record live frontier-model benchmark scorecard + paired side-by-side comparison vs analog-canvas
  • Archive M13 plan to docs/plans/archive/, update CHANGELOG.md
```

---

## 4. Disjoint Write-Sets & Per-Track LOC Quotas

All Wave 1 tracks touch strictly disjoint production files so they can execute and merge in any order with zero merge conflicts and guaranteed compliance with `MAX_SKETCH_RAW_LOC = 5,000` and `MAX_SKETCH_MODULE_RAW_LOC = 400`:

| Wave / Track | Branch | Parallel? | Disjoint Allowed Write-Set | Forbidden Files | `sketch/` LOC Quota | Risk | CI Impact |
|---|---|---|---|---|---|---|---|
| **W0 Plan Gate** | `docs/sketch-m13-plan` | Serial gate | `docs/plans/sketch-m13-analog-canvas-llm-parity-plan.md` | All `src/`, `tests/` | `0` | Low | Docs-only |
| **W1 Track A** | `feat/m13-symbols-and-pdk` | Parallel (with B, C) | `src/cktir_flow/sketch/geom_table.py`, `src/cktir_flow/sketch/symbols.py`, `src/cktir_flow/sketch/mcp_server.py`, `tests/test_sketch_symbols_parity.py`, `tests/test_sketch_mcp_pdk.py` | `corridor.py`, `guard.py`, `live_synth.py`, `layer_a..d/` | `<= +220` | Low | `+2s` unit |
| **W1 Track B** | `feat/m13-corridor-and-diagnostics` | Parallel (with A, C) | `src/cktir_flow/sketch/corridor.py`, `src/cktir_flow/sketch/diagnostics.py` (new), `src/cktir_flow/sketch/guard.py`, `tests/test_sketch_corridor_and_diagnostics.py` | `geom_table.py`, `symbols.py`, `mcp_server.py`, `live_synth.py`, `layer_a..d/` | `<= +260` | Medium | `+3s` unit |
| **W1 Track C** | `docs/m13-style-guide-and-skill` | Parallel (with A, B) | `docs/sketch-style-guide.md`, `docs/skills/cktir-sketch-draw/SKILL.md`, `docs/sketch-synthesis-prompt.md`, `tests/test_sketch_prompt_and_skill_docs.py` | All `src/` | `0` | Low | `+1s` unit |
| **W2 Track D** | `feat/m13-structural-vlm-loop-and-live-eval` | Join (after W1) | `src/cktir_flow/sketch/live_synth.py`, `src/cktir_flow/sketch/mcp_server.py`, `src/cktir_flow/sketch/__init__.py`, `scripts/eval_sketch_live_benchmark.py`, `tests/test_sketch_vlm_structural_loop.py` | `layer_a..d/`, `pyproject.toml` | `<= +180` | Medium | `+4s` unit |
| **W3 Signoff** | `docs/m13-signoff-and-archive` | Serial close | `docs/plans/archive/...`, `docs/benchmarks/m13-live-llm-scorecard.md`, `CHANGELOG.md` | All `src/` | `0` | Low | Docs-only |

**Steady-State LOC Budget Check:**
- Non-`sketch/` frozen bucket: `23,374 / 23,400` (`+0` delta across all waves).
- Active `sketch/` bucket: `2,845 + <= 660 = <= 3,505 / 5,000` (`>= 1,495` LOC headroom preserved).
- Per-module ceiling: every `sketch/*.py <= 400` raw LOC (`diagnostics.py` split keeps `guard.py <= 340`).

---

## 5. Explicit Interface, Schema & CLI Contracts

1. **$10\mathbb{Z}^2$ Symbol Parity (`src/cktir_flow/sketch/geom_table.py`, `symbols.py`):**
   - Extend `resolve_symbol_geometry(kind, orient, ...)` and `render_symbol_svg(...)` for canonical kinds:
     - 4-terminal controlled sources (`vcvs`/`e`, `vccs`/`g`, `ccvs`/`h`, `cccs`/`f`): pins `NP: (-20, -10)`, `NN: (-20, +10)`, `P: (+20, -10)`, `N: (+20, +10)` (or canonical SPICE aliases `INP`/`INN`/`OUTP`/`OUTN`), body `(-20, -20, +20, +20)`.
     - Op-amp / OTA / Comparator (`opamp`, `ota`, `comp`): pins `INP: (-20, -10)`, `INN: (-20, +10)`, `OUT: (+20, 0)` (optional `VDD: (0, -20)`, `VSS: (0, +20)`), triangle body `(-20, -20, +20, +20)`.
     - `tcoil`: 3-pin center-tap coupled inductor (`P1: (-20, -10)`, `P2: (+20, -10)`, `CT: (0, +20)`).
     - `varicap`: 2-terminal varactor (`P: (0, -20)`, `N: (0, +20)`).
     - `tline`: 4-terminal transmission line (`P1: (-20, -10)`, `N1: (-20, +10)`, `P2: (+20, -10)`, `N2: (+20, +10)`).
   - Every pin under all $D_4$ orientations (`R0`, `R90`, `R180`, `R270`, `MX`, `MY`) must satisfy `x % 10 == 0 and y % 10 == 0`.
2. **MCP `pdk` Propagation (`src/cktir_flow/sketch/mcp_server.py`):**
   - `load_circuit(path?, spice_text?, subckt?, pdk?)` passes `pdk` to SPICE import (when supported by `cktir.import_spice`) and stores `pdk` on `_Session` and in returned `priors["pdk"]`.
3. **Obstacle-Aware Corridor & Suggested `via` (`src/cktir_flow/sketch/corridor.py`):**
   - `route_bounded_corridor(..., max_expanded_nodes: int = 12000)` keeps backward-compatible signature and adds `suggest_clear_via(a, b, net, obstacles, pad_grids=6) -> list[tuple[int, int]] | None` returning a deterministic obstacle-free waypoint list when `direct`/`ortho`/`corridor` fails.
4. **`rustc`-Grade Analog Diagnostics (`src/cktir_flow/sketch/diagnostics.py`):**
   - Dataclass `SketchDiagnostic(code: str, severity: Literal["error", "warning"], message: str, refs: tuple[str, ...], coords: tuple[int, int] | None, suggested_fix: dict[str, Any] | None = None)`.
   - `audit_sketch_analog_diagnostics(module, lock, spec) -> tuple[SketchDiagnostic, ...]` covering high-signal LLM failure modes:
     - `DIAG_FLOATING_GATE` (MOS gate with degree 1 and no port/bias connection)
     - `DIAG_SHORTED_DEVICE` (transistor D==S or 2-terminal P==N short unless explicitly intended diode-connected D==G)
     - `DIAG_LOOKALIKE_NET_NAMES` (case/underscore near-duplicate stub net names such as `v_bias` vs `vbias`)
     - `DIAG_STUB_ONLY_SIGNAL_COLLAPSE` (Tier-1 signal net disconnected across `>= 2` non-rail pins with `0` routed wire segments)
     - `DIAG_LOW_AREA_UTILIZATION` (`area_util < 0.36` or `aspect_ratio > 3.5` on circuits with `>= 4` elements)
     - `DIAG_BLOCKED_ROUTE_SUGGESTED_VIA` (attaches computed clear `via` waypoints from `suggest_clear_via`)
5. **Structural VLM Critique Loop (`src/cktir_flow/sketch/live_synth.py`):**
   - `run_headless_llm_synthesis(..., vlm_polish: bool = False, max_vlm_rounds: int = 2)` accepts VLM JSON responses containing optional `patch` (dispatched through `patch_sketch_spec` + `compile_sketch` + `audit_sketch_lock(check_port_terminals=True)`) and/or `label_overrides`.
   - Candidate mutations are accepted **only** if `audit_sketch_lock` has `0` hard violations (`SVS == equal`), `len(audit_sketch_aesthetics) <= before`, and `sum(label_collisions) <= before`.
   - Never silently swallows transport/parse failures: records `vlm_rounds_attempted`, `vlm_rounds_accepted`, and `vlm_errors` in the returned synthesis report.
6. **Live Benchmark Scorecard (`scripts/eval_sketch_live_benchmark.py`):**
   - Adds `--mode live` structured output fields per circuit: `model`, `first_pass_svs`, `repair_rounds`, `vlm_rounds_accepted`, `wire_count`, `routed_signal_ratio`, `area_utilization`, `aspect_ratio`, `aesthetic_warnings`, `prompt_tokens`, `completion_tokens`, `elapsed_s`.

---

## 6. Non-Goals & Compatibility Guardrails

- **No Interactive Web Editor:** `viewer.py` and `export/static_html.py` remain lightweight read-only offline previews; `cktir-flow` does not replicate `analog-canvas`'s React GUI or browser ngspice runtime.
- **Zero Legacy `P1–P7` Modifications:** No edits to `layer_a/`–`layer_d/`; `MAX_LEGACY_RAW_LOC = 23,400` remains strictly untouched (`+0` LOC).
- **Zero New Core Runtime Dependencies:** Stdlib + `cktir>=4.1.0` only; no edits to `pyproject.toml`.
- **Zero Schema Breakage:** Existing `*.geom.json` (`cktir-flow/sketch-geom/v1`) and `*.sketch.json` lockfiles remain 100% backward compatible and replay in `< 20 ms`.
- **Blind-Set Isolation:** Never reference or leak `why250/cktir-golden-schematics` (`heldout=49`) IDs or images in PRs or plans.

---

## 7. Risks & Mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Structural VLM `patch_sketch` loop oscillates or breaks verified SVS | Medium | High | Strictly gate every VLM round on `audit_sketch_lock(check_port_terminals=True).passed` and non-increasing `aesthetic_warnings` + `label_collisions`; cap at `max_vlm_rounds = 2` and keep best-verified snapshot on rollback. |
| Raising `corridor.py` node cap (`4000 -> 12000`) slows worst-case unit tests | Low | Medium | Keep `pad_grids=4` default window and early Manhattan-bound pruning; assert `< 20 ms` lockfile replay and `< 100 ms` corridor unit test budget. |
| New analog diagnostics trigger false positives on existing `12` touchstones / `8` fixtures | Medium | Medium | Classify advisory diagnostics (`DIAG_LOW_AREA_UTILIZATION`, `DIAG_STUB_ONLY_SIGNAL_COLLAPSE`) as `severity="warning"` (non-blocking for SVS), and verify `0` regressions on all `12` touchstones and `8` benchmarks in Wave 1 Track B. |
| Live LLM API calls cannot run inside deterministic GitHub Actions PR CI | High | Low | Keep `tests/test_sketch_vlm_structural_loop.py` 100% deterministic with scripted transports in CI; run real frontier-model `--mode live` evaluations locally in Wave 3 and commit the reproducible scorecard + paired visual diff report. |

---

## 8. Verification Commands, Quantitative DoD & Per-Track Handoff Packets

### Copy-Pasteable Verification Commands
```bash
# L1: Lint & Dual-Bucket LOC Hygiene (every PR)
ruff check src tests scripts
pytest -q -rs tests/test_packaging_hygiene.py

# Track A: 10Z^2 symbols + MCP pdk propagation
pytest -q -rs tests/test_sketch_symbols_parity.py tests/test_sketch_mcp_pdk.py

# Track B: Corridor suggested-via + analog diagnostics
pytest -q -rs tests/test_sketch_corridor_and_diagnostics.py
python3 scripts/eval_sketch_touchstones.py
python3 scripts/eval_sketch_live_benchmark.py --mode fixture

# Track C: Style guide & Agent SKILL.md hygiene
pytest -q -rs tests/test_sketch_prompt_and_skill_docs.py

# Track D: Structural VLM critique loop + full sketch suite
pytest -q -rs tests/test_sketch*.py

# Wave 3: Live frontier-model benchmark (local with API key)
python3 scripts/eval_sketch_live_benchmark.py --mode live --out /tmp/m13_live_scorecard.json
```

### Before-vs-Target Quantitative Acceptance Dashboard

| Metric | Before (M12 Baseline `@49b4d69`) | M13 Target |
|---|---|---|
| Recorded Live LLM end-to-end runs (`--mode live`) | `0` | **`>= 8` circuits across `>= 1` frontier model** |
| Live LLM first-pass SVS & post-repair SVS pass rate | Unmeasured | **`>= 80%` first-pass, `100%` within `<= 3` repairs** |
| Live benchmark routed signal wires (no stub-only collapse) | SerDes lockfiles `0–2` wires | **`100%` Tier-1 signal nets routed with real wires** |
| Area utilization & aspect ratio on live benchmarks | Unmeasured | **`>= 36%` utilization (`~45%` target), `<= 3.5:1` aspect** |
| VLM critique capability (`--vlm-polish`) | 1-shot label-only, silent `pass` | **Up to 2-round structural `patch_sketch` + label loop, structured telemetry** |
| Actionable analog/visual diagnostic rules in `sketch/` | `8` hard + `4` aesthetic | **`8` hard + `4` aesthetic + `6` analog/routing diagnostics with `suggested_fix`** |
| Corridor A* budget & blocked-route recovery | `4,000` nodes, no `via` hint | **`12,000` nodes + `suggest_clear_via` waypoints** |
| Native $10\mathbb{Z}^2$ symbol families | Missing controlled sources, opamp/OTA, `tcoil`, `varicap`, `tline` | **All `5` families added & $D_4$ lattice-verified** |
| MCP `load_circuit(pdk=...)` handling | Ignored (`_ = pdk`) | **Propagated to loader & session priors** |
| `src/cktir_flow/` dual-bucket LOC | `2,845 / 5,000` `sketch/` + `23,374 / 23,400` legacy | **`<= 3,505 / 5,000` `sketch/` + `<= 23,374 / 23,400` legacy (`+0` legacy)** |

### Independent Per-Track Handoff Packets (Wave 1 Parallel Dispatch)

- **Track A (`feat/m13-symbols-and-pdk`):** Prerequisite `#213` merged. Edit only `sketch/geom_table.py`, `sketch/symbols.py`, `sketch/mcp_server.py`, and new unit tests. Quota: `<= +220` `sketch/` LOC (`0` legacy LOC; every `sketch/*.py <= 400`). Stop if any $D_4$ pin lands off $10\mathbb{Z}^2$ or any existing touchstone regresses.
- **Track B (`feat/m13-corridor-and-diagnostics`):** Prerequisite `#213` merged. Edit only `sketch/corridor.py`, new `sketch/diagnostics.py`, `sketch/guard.py`, and new unit tests. Quota: `<= +260` `sketch/` LOC (`0` legacy LOC; `guard.py <= 340`, `diagnostics.py <= 260`). Stop if `12/12` touchstones or `8/8` fixtures regress.
- **Track C (`docs/m13-style-guide-and-skill`):** Prerequisite `#213` merged (or independent). Edit only `docs/sketch-style-guide.md`, `docs/skills/cktir-sketch-draw/SKILL.md`, `docs/sketch-synthesis-prompt.md`, and doc hygiene test. Quota: `0` `src/` LOC. Stop if `test_readme_links_and_status_hygiene` fails.
- **Track D (`feat/m13-structural-vlm-loop-and-live-eval`, Wave 2):** Prerequisite Wave 1 Tracks A, B, C merged. Edit `sketch/live_synth.py`, `sketch/mcp_server.py`, `sketch/__init__.py`, `scripts/eval_sketch_live_benchmark.py`, and unit tests. Quota: `<= +180` `sketch/` LOC (`0` legacy LOC; `live_synth.py <= 300`, `mcp_server.py <= 280`). Stop if any VLM round can mutate a verified lockfile into an SVS failure.
