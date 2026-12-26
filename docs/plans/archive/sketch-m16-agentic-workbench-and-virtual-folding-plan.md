# Milestone M16 Plan: Stateful Multi-Turn Agentic Workbench (`inspect_pins`, Structural VLM Loop, `pdk` Propagation) & SVS-Preserving Virtual Gate Folding

- **Status:** Proposed (Plan Gate PR — awaiting maintainer approval before M16 code slices)
- **Classification:** `Milestone` (Plan Gate — `0` `src/` LOC in this PR)
- **Target Repository:** `why250/cktir-flow` (`src/cktir_flow/sketch/`, `src/cktir_flow/layer_d/`, `src/cktir_flow/cli.py`, `docs/sketch-synthesis-prompt.md`, `tests/`)
- **Pinned Ecosystem Baselines (verified `2026-12-26`):**
  - `why250/cktir`: `fa1df71a198c23778a6436e23d64d57280898265` (`main`); released floor `v6.0.0` = `071eb0d81aa0b09317db7b3db35f7254ba161707` (`API_VERSION = 2`)
  - `why250/cktir-flow`: `971a41ec524e3cc5202ff3bd68425f1511cf43d1` (`origin/main`, post-M15 `#220`, `41` files, `9,290 / 10,000` raw LOC; `sketch/` = `18` files, `4,097` raw LOC, max `guard.py = 487 / 500`, `layer_d/` = `9` files, `2,602` raw LOC)
  - `why250/cktir-eda`: `15cbb036da0448a8610e5439869373aeb48ae100` (`v0.5.0` + `#35` Xschem `2.0x` $10\mathbb{Z}^2 \to 20\mathbb{Z}^2$ lattice scaling)
- **License & Hygiene Guardrails:** Strictly Apache-2.0 clean-room; **zero** new runtime dependencies (`dependencies = ["cktir>=6.0.0"]` unchanged); `src/cktir_flow/` stays `<= 10,000` raw LOC and every `sketch/*.py <= 500` raw LOC (`sketch/guard.py` remains untouched at `487 / 500`); zero blind-set (`heldout=49`) leakage; zero circuit-ID or device-count hardcoding; English-only repo files, commits, and PR descriptions.

---

## 1. Code-Audited Post-M15 Baseline (`origin/main@971a41ec524e`) & Gap Table (`G1`–`G5`)

M15 (`#220`) delivered clean-room $10\mathbb{Z}^2$ analog symbols & macro `SymbolHint`s, dotless power-rail T-taps, `TIER1_SIGNAL_STUB_ABUSE`, `TERMINAL_DEPARTURE_VIOLATION`, `RouteSpec(kind="auto_net")`, and `corridor.suggest_clear_via()`. Direct inspection of `mcp_server.py`, `live_synth.py`, `cli.py`, and `layer_d/` identifies the five remaining gaps standing between `cktir-flow` and `analog-canvas`-grade multi-turn LLM drafting:

| Gap ID | `file:symbol` | Verified Current Behavior (`971a41ec524e`) | Target M16 Behavior |
| :--- | :--- | :--- | :--- |
| **G1** | New `src/cktir_flow/sketch/virtual_fold.py` (`<= 230` LOC) | No SVS-preserving virtual cell folding for 30–120+ transistor flat netlists (e.g., programmable `pfd_5g` 112 devs, `cp_v5` 73 devs, `lf_5g` 43 devs), forcing either huge sprawl or stub collapse. | Pure netlist-graph pattern matching (`detect_virtual_cells`, `fold_virtual_cells`, `verify_virtual_fold_svs`) folding CMOS `inv`, `tgate`, `nand2`, `nor2` into compact virtual `Instance`s + transistor-level `sub_modules` drill-down sheets while **never** folding any device inside an analog motif (`diff_pair`, `current_mirror`, `cascode`, `cross_coupled_pair`) and strictly proving flattened `1-WL SVS == equal`. |
| **G2** | `src/cktir_flow/sketch/mcp_server.py:SketchMCPServer` (L113 `_ = pdk`, `226` LOC) | `load_circuit` discards `pdk` (`_ = pdk`). Only 7 tools exist: LLMs must mentally compute eccentric MOS/BJT/subckt pin coordinates because no `inspect_pins` tool exists, and cannot fold flat CMOS cells or export recursive folded HTML sub-sheets. | Thread `pdk` cleanly into PDK-aware SPICE import; add **Tool #8 `inspect_pins`** (resolved $10\mathbb{Z}^2$ pin coords, outward normals, `unconnected_nets`, `clear_lanes` — supporting placement-only specs prior to routing) and **Tool #9 `fold_virtual_cells`**; emit recursive `sub_modules` drill-down HTML in `save_lockfile(html_path=...)`. |
| **G3** | New `src/cktir_flow/sketch/agent_loop.py` (`<= 230` LOC); `src/cktir_flow/sketch/live_synth.py:run_headless_llm_synthesis` (L96–L126, `126` LOC) | `--llm` forces single-shot blind full-JSON synthesis; `--vlm-polish` is 1-shot, frozen-topology, label-only (`label_overrides`), and silently swallows errors (`except Exception: pass` on L124). | Unify `cktir-flow mcp` and `cktir-flow render --llm` on one stateful in-process tool-calling workbench (`run_agentic_sketch_synthesis` driving `SketchMCPServer`): optional Phase-0 `fold_virtual_cells` → Phase-1 placement + `inspect_pins` readback (preserving 1-shot fast-path) → Phase-2 incremental `patch_sketch` routing & repair under `check_signal_continuity=True` → Phase-3 bounded multi-round (`max_vlm_rounds=2`) **structural VLM critique (`patch` + `label_overrides`)** with strict monotonic SVS rollback and structured `vlm_telemetry` (zero silent `except Exception: pass`). |
| **G4** | `src/cktir_flow/cli.py` (`490` LOC); `docs/sketch-synthesis-prompt.md` | CLI lacks `--auto-fold` and `--max-vlm-rounds`, omits VLM structural telemetry from JSON output, and does not pass folded `sub_modules` into `--html`. Prompt contract still describes only single-shot JSON + label-only VLM polish. | Add `--auto-fold` and `--max-vlm-rounds` (default `2`) to `cktir-flow render --llm`, surface `vlm_rounds`, `vlm_accepted_patches`, `vlm_errors`, `virtual_cells_folded`, and emit recursive `--html` sub-sheets. Update `docs/sketch-synthesis-prompt.md` with the 2-phase `place -> inspect_pins -> auto_net/patch` workflow, `fold_virtual_cells`, and Phase-3 structural VLM schema. |
| **G5** | `src/cktir_flow/layer_d/*.py` (`9` files, `2,602` LOC — 28% of repo) | Total `src/cktir_flow/` is `9,290 / 10,000` (`710` LOC headroom); adding `virtual_fold.py`, `agent_loop.py`, and MCP/CLI upgrades (`~+615` LOC) would leave `< 100` LOC margin for M17. | Run AST zero-caller pruning across `src/cktir_flow/layer_d/` to reclaim **`>= 250` raw LOC** of strictly dead legacy $20\mathbb{Z}^2$ helpers (preserving all `layer_d/__init__.py` exports used by `scripts/` or `tests/`), keeping post-M16 `src/` at **`~9,655 / 10,000`** (`~345` headroom) with `sketch/guard.py` untouched at `487 / 500`. |

---

## 2. Exact Contracts, Tool Schemas & Agentic State Machine

### 2.1 Virtual Gate & Slice Folding Contract (`src/cktir_flow/sketch/virtual_fold.py`)

```python
@dataclass(frozen=True)
class VirtualCellGroup:
    inst_name: str
    subckt_name: str
    kind: Literal["inv", "tgate", "nand2", "nor2"]
    symbol_hint: Literal["inv", "box"]
    member_refs: tuple[str, ...]
    pin_bindings: tuple[tuple[str, str], ...]

@dataclass(frozen=True)
class VirtualFoldResult:
    top_module: Module
    sub_modules: dict[str, Module]
    folded_groups: tuple[VirtualCellGroup, ...]
    summary: dict[str, int]  # e.g. {"inv": 12, "tgate": 4, "nand2": 2, "nor2": 1}
```

- **Pure Graph Pattern Rules (Zero Circuit-ID Special Cases):**
  - **`inv`**: 1 PMOS (`S == VDD`, `G == A`, `D == Y`) + 1 NMOS (`S == VSS`, `G == A`, `D == Y`), with default bulk (`B` in `{S, VDD}` / `{S, VSS}`) and `A != Y`. Emits virtual `Instance` with `symbol_hint="inv"` and pins `{"A": A, "Y": Y, "VDD": VDD, "VSS": VSS}`.
  - **`tgate`**: 1 PMOS + 1 NMOS sharing both conducting endpoints `{D, S} == {A, B}` with distinct control gates `EN` (NMOS) and `ENB` (PMOS), non-rail `A, B`. Emits virtual `Instance` with pins `{"A": A, "B": B, "EN": EN, "ENB": ENB, "VDD": VDD, "VSS": VSS}`.
  - **`nand2`**: 2 PMOS in parallel (`S == VDD`, `D == Y`, gates `A, B`) + 2 NMOS in series (`M_top.D == Y`, `M_top.S == mid == M_bot.D`, `M_bot.S == VSS`, gates `{A, B}`, internal `mid` degree-2 only). Emits virtual `Instance` with pins `{"A": A, "B": B, "Y": Y, "VDD": VDD, "VSS": VSS}`.
  - **`nor2`**: 2 NMOS in parallel (`S == VSS`, `D == Y`, gates `A, B`) + 2 PMOS in series (`M_top.S == VDD`, `M_top.D == mid == M_bot.S`, `M_bot.D == Y`, gates `{A, B}`, internal `mid` degree-2 only). Emits virtual `Instance` with pins `{"A": A, "B": B, "Y": Y, "VDD": VDD, "VSS": VSS}`.
- **Analog Motif Protection Invariant:** Every device belonging to any detected motif (`diff_pair`, `current_mirror`, `cascode`, `cross_coupled_pair` via `cktir.motifs.detect_motifs(module)`) is **strictly excluded** from folding so analog signal cores stay 100% transistor-level.
- **Zero-Trust Equivalence Proof (`verify_virtual_fold_svs`):** Flattens `result.top_module` + `result.sub_modules` back to primitive devices and asserts exact 1-to-1 device kind, params, and pin-to-net bijection against `orig_module` (plus host `1-WL SVS` check). Any mismatch raises `ValueError` and refuses to commit the fold.

### 2.2 New MCP Tool Schemas (`src/cktir_flow/sketch/mcp_server.py`)

**Tool #8 — `inspect_pins`**
```json
// Input
{
  "session_id": "abc123def456",
  "refs": ["M1", "M2"]  // optional; omit to inspect all placed elements
}
// Output
{
  "ok": true,
  "elements": {
    "M1": {
      "kind": "nmos", "x": 110, "y": 140, "orient": "R0",
      "keepout": [90, 120, 126, 160],
      "pins": {
        "D": {"x": 120, "y": 120, "net": "n1", "outward": [0, -1], "dir": "up"},
        "G": {"x": 90, "y": 140, "net": "vinp", "outward": [-1, 0], "dir": "left"},
        "S": {"x": 120, "y": 160, "net": "tail", "outward": [0, 1], "dir": "down"}
      }
    }
  },
  "unconnected_nets": [{"net": "tail", "pins": [["M1", "S"], ["M2", "S"], ["M5", "D"]]}],
  "clear_lanes": {"horizontal_y": [60, 100, 180], "vertical_x": [60, 160, 240]}
}
```
*(Works immediately after a placement-only `compile_and_guard` with `routes=[]`, `stubs=[]` — even while `SVS_NET_DIFF` reports open nets — so the LLM never has to guess eccentric pin offsets before wiring!)*

**Tool #9 — `fold_virtual_cells`**
```json
// Input
{
  "session_id": "abc123def456",
  "kinds": ["inv", "tgate", "nand2", "nor2"]  // optional default
}
// Output
{
  "ok": true,
  "svs_verified": true,
  "folded_summary": {"inv": 12, "tgate": 4, "nand2": 0, "nor2": 0},
  "device_count_before": 52,
  "element_count_after": 24,
  "sub_modules": ["_virt_inv_0", "..."],
  "priors": { "...": "compact priors for top_module" }
}
```

### 2.3 Unified Stateful Multi-Turn Agent Loop (`src/cktir_flow/sketch/agent_loop.py`)

```mermaid
flowchart TD
    START["load_circuit(pdk=pdk)"] --> FOLD{"auto_fold=True?"}
    FOLD -->|"Yes"| F["fold_virtual_cells() + verify_virtual_fold_svs()"]
    FOLD -->|"No"| P1
    F --> P1["Phase 1: LLM Placement / 1-Shot Spec"]
    P1 --> CG["compile_and_guard(check_port_terminals=True, check_signal_continuity=True)"]
    CG -->|"Placement-only or open nets"| IP["inspect_pins() -> exact coords, normals, clear_lanes"]
    IP --> P2["Phase 2: LLM incremental patch_sketch (auto_net / trunk / via) <= max_repairs"]
    P2 --> CG
    CG -->|"0 hard violations & SVS equal"| VLM{"vlm_polish & round < max_vlm_rounds?"}
    VLM -->|"Yes"| R["render_svg(png) + metrics + aesthetic_warnings + inspect_pins summary"]
    R --> CRIT["VLM Critique: {patch?, label_overrides?, done?}"]
    CRIT -->|"done=true or empty"| DONE["save_lockfile(geom, svg, html w/ sub_modules)"]
    CRIT -->|"candidate mutation"| GATE{"0 hard viols & SVS ok & non-regressing warnings/labels?"}
    GATE -->|"Accept"| VLM
    GATE -->|"Reject & rollback + record vlm_errors"| VLM
    VLM -->|"No"| DONE
```

**Phase-3 Structural VLM Response Schema:**
```json
{
  "done": false,
  "rationale": "Widen diff-pair spacing by +20 to clear M1/M2 label pocket and route vout via auto_net",
  "patch": {
    "upsert": {
      "mirrors": [{"id": "right", "source_id": "left", "symmetry_x": 180, "ref_map": [["M1", "M2"]]}]
    }
  },
  "label_overrides": {
    "M1": {"x": 85, "y": 144, "anchor": "end"}
  }
}
```
- Every VLM error (transport failure, invalid JSON, schema error, rejected SVS regression, rejected aesthetic regression) is recorded in `vlm_telemetry["errors"]` — **zero silent `except Exception: pass`**.
- **1-Shot Fast-Path Compatibility:** If an LLM transport returns a complete valid `SketchSpec` JSON on turn 0 passing `compile_and_guard` with `0` violations, Phase 2 is skipped immediately (100% compatible with existing `tests/test_sketch_live_synth.py` scripted transports).

---

## 3. Atomic Slice Execution Plan (Single Milestone PR `feat/m16-agentic-workbench-and-virtual-folding`)

```text
Slice 1 (G5 Prep):  git mv docs/plans/sketch-m15-razavi-symbols-router-and-guards-plan.md docs/plans/archive/
                    AST zero-caller pruning in src/cktir_flow/layer_d/ (>= -250 raw LOC, zero behavior change)
        │
        ▼
Slice 2 (G1):       Add src/cktir_flow/sketch/virtual_fold.py (inv, tgate, nand2, nor2 + motif guard + SVS proof)
                    + tests/test_sketch_m16_virtual_fold.py
        │
        ▼
Slice 3 (G2):       Upgrade src/cktir_flow/sketch/mcp_server.py:
                    pdk propagation + Tool #8 inspect_pins + Tool #9 fold_virtual_cells + recursive HTML sub-sheets
                    + tests/test_sketch_m16_mcp_workbench.py
        │
        ▼
Slice 4 (G3 + G4):  Add src/cktir_flow/sketch/agent_loop.py (multi-turn MCP-backed loop + structural VLM critique)
                    Delegate live_synth.py:run_headless_llm_synthesis() cleanly to agent_loop.py
                    Expose --auto-fold & --max-vlm-rounds in cli.py + sync docs/sketch-synthesis-prompt.md
                    + tests/test_sketch_m16_agent_loop.py
```

### Raw LOC Budget Estimate (Post-M15 Baseline: `9,290 / 10,000`)

| File / Area | Current LOC | Est. Delta | Post-M16 Est. | Cap |
| :--- | ---: | :---: | ---: | :---: |
| `src/cktir_flow/layer_d/` (dead-code trim `G5`) | `2,602` | **`-250`** | `2,352` | `<= 600`/file |
| `src/cktir_flow/sketch/virtual_fold.py` *(new)* | `0` | `+230` | `230` | `500` |
| `src/cktir_flow/sketch/agent_loop.py` *(new)* | `0` | `+230` | `230` | `500` |
| `src/cktir_flow/sketch/mcp_server.py` | `226` | `+95` | `321` | `500` |
| `src/cktir_flow/sketch/live_synth.py` | `126` | `+35` | `161` | `500` |
| `src/cktir_flow/sketch/__init__.py` & `cli.py` | `562` | `+25` | `587` | `<= 500` / `<= 600` |
| `src/cktir_flow/sketch/guard.py` *(untouched)* | `487` | `0` | `487` | `500` |
| **`src/cktir_flow/` TOTAL** | **`9,290`** | **`+365` net** | **`~9,655`** | **`10,000` (`~345` headroom)** |

---

## 4. Non-Goals (Deferred to M17)

- **No re-synthesis of the 12 SKY130 SerDes / 8 SG13G2 lockfiles in M16** (scheduled in **M17** using M16's `virtual_fold` + `inspect_pins` + `auto_net`).
- **No live API-key LLM calls inside deterministic PR CI** (all M16 CI tests use deterministic scripted transports; real frontier-model `--mode live` scorecards run in **M17**).
- **No edits to `pyproject.toml` or new runtime dependencies.**

---

## 5. Risks, Mitigations & Rollback

| Risk | Likelihood | Impact | Mitigation |
| :--- | :--- | :--- | :--- |
| `virtual_fold.py` accidentally folds part of an analog differential pair or current mirror | Medium | High | Strictly exclude every device appearing in `cktir.motifs.detect_motifs(module)` plus verify exact non-folding in unit tests on 5T OTA & folded-cascode OTA |
| `virtual_fold.py` produces a subtle net/param discrepancy | Low | High | Mandatory `verify_virtual_fold_svs()` flattening check raises immediately on any bijection or param mismatch |
| Structural VLM `patch_sketch` turn introduces an SVS violation or regresses aesthetics | Medium | Medium | Strict snapshot-and-rollback transaction inside `agent_loop.py`: reject candidate unless `0` hard violations, `audit_svg_connectivity().passed`, and non-regressing `label_collisions` + `aesthetic_warnings`; record exact reason in `vlm_telemetry["errors"]` |
| `layer_d/` dead-code pruning removes a function referenced dynamically by `scripts/` or `cktir-eda` | Low | Medium | Keep every symbol in `layer_d/__init__.py` used by `src/`, `scripts/`, or `tests/`; run full `pytest` suite (`L1`) and AST import scan before removing any function |
| `cli.py` (`490` LOC) crosses `560` soft cap | Low | Low | Limit `cli.py` delta to `<= +20` LOC (final `<= 510 / 560`) |

**Rollback:** All new MCP tools (`inspect_pins`, `fold_virtual_cells`), CLI flags (`--auto-fold`, `--max-vlm-rounds`), and structural VLM behavior are backward-compatible additions preserving existing 1-shot callers; reverting the single M16 Milestone PR restores post-M15 behavior cleanly.

---

## 6. Verification Commands & Quantitative Acceptance Dashboard

```bash
# L1: Lint, hygiene, and full unit suite (pure Python + cktir>=6.0.0)
ruff check src tests scripts
pytest -n 2 -q -rs

# L2: Cross-repo bridges
CKTIR_REQUIRE_FLOW_BRIDGES=1 pytest -q -rs ../cktir/tests/test_flow_bridge_integration.py

# L3: Benchmarks & SAR12 strict audit
python ../cktir/benchmarks/run_bench.py --suite all --compiler flow --benchmarks-root ../cktir/benchmarks
python ../cktir/benchmarks/external_pdk/audit_sar12_top.py --compiler flow --strict --out /tmp/m16_sar12_flow
```

| Metric | Post-M15 Baseline (`971a41ec524e`) | M16 Target |
| :--- | :---: | :---: |
| `cktir-flow mcp` tools | `7` (`pdk` ignored at L113) | **`9`** (`+ inspect_pins`, `+ fold_virtual_cells`, `pdk` active) |
| `render --llm` synthesis workflow | Single-shot blind JSON | **Unified multi-turn `SketchMCPServer` loop (placement -> `inspect_pins` -> `patch_sketch` + 1-shot fast-path)** |
| `--vlm-polish` capability | 1-shot label-only, silent `except: pass` | **Multi-round (`max_vlm_rounds=2`) structural `patch_sketch` + `label_overrides`, strict SVS rollback, structured `vlm_telemetry`** |
| Virtual gate/cell folding (`virtual_fold.py`) | Absent | **`inv`, `tgate`, `nand2`, `nor2` + analog-motif protection + flattened SVS proof + HTML drill-down** |
| `layer_d/` raw LOC (headroom trim) | `2,602` | **`<= 2,352` (`>= 250` LOC reclaimed)** |
| `src/cktir_flow/` total raw LOC (`cap 10,000`) | `9,290` (`710` headroom) | **`<= 9,750` (`>= 250` headroom; `guard.py` untouched at `487 / 500`)** |
| `L1` / `L2` / `L3` (`37/37` + `SAR12` + `5/5` bridges) | PASS | **100% PASS** |
