# cktir-flow Architecture

`cktir-flow` is the **pure $\Lambda = 10\mathbb{Z}^2$ headless LLM schematic compiler and stateful MCP server** for [CktIR](https://github.com/why250/cktir)—designed as the LaTeX / browser layout engine for analog and mixed-signal schematics: a deterministic typesetting kernel, zero-trust SVS referee, and multi-EDA geometry compiler that gets more valuable as frontier LLMs/VLMs grow stronger, rather than competing with them on raw aesthetic intuition.

## 1.4 Single-Kernel Target Architecture & Transitional Ring Boundaries

Aligned with `why250/cktir/docs/architecture.md` Section 1.4, `src/cktir_flow/` remains a single Apache-2.0 package within the three-repository ecosystem (`why250/cktir`, `why250/cktir-flow`, `why250/cktir-eda`), pivoting cleanly onto **one sole $\Lambda = 10\mathbb{Z}^2$ foundation (`src/cktir_flow/sketch/`)** while retiring the legacy $20\mathbb{Z}^2$ `P1–P7` heuristic stack (`layer_b/`, `layer_c/`, and legacy `layer_a/` drawing code) across Milestones M13–M14:

- **Ring 1 — Active Single Kernel (`src/cktir_flow/sketch/` + shared CLI/HTML/array-folding shell):** Sole strategic layout, routing, SVS-guard, and rendering kernel on $\Lambda = 10\mathbb{Z}^2$ (`2,845 / 5,000` raw LOC across `15` modules in `sketch/`, governed by `MAX_SKETCH_RAW_LOC = 5,000` and `MAX_SKETCH_MODULE_RAW_LOC = 400`). Owns both the **zero-LLM deterministic fallback** (`sketch/auto_sketch.py`, landing in M13) and **stateful multi-turn Agentic LLM/VLM synthesis** (shared tool runtime powering `cktir-flow mcp` and single-command `cktir-flow render --llm`), emitting `SketchGeometryLock` / `ModuleGeometryPlan v2` (`*.geom.json`) plus multi-theme SVG, DC-OP badges, `[data-net]` highlighting, and offline HTML (`export/static_html.py`).
- **Deprecated Legacy Stack (`layer_a/`–`layer_d/` $20\mathbb{Z}^2$ `P1–P7`, Scheduled for M14 Retirement):** The legacy four-layer heuristic compiler (`21,402` raw LOC across `layer_a/`–`layer_d/`, plus `1,972` raw LOC in root/export = `23,374` non-`sketch/` raw LOC) is **deprecated**—it is **not** a permanent fallback engine. It is locked strictly non-increasing under the transitional `MAX_LEGACY_RAW_LOC = 23,400` ratchet (and `ALLOWED_P4_MODULES` freeze) only while M13 cuts over default `--engine auto`, `--recursive`, and `--rnl`/`--eda-source*` paths to $10\mathbb{Z}^2$. In M14, `layer_b/`, `layer_c/`, and $20\mathbb{Z}^2$ symbol renderers are retired, collapsing the repository to a unified `MAX_SRC_RAW_LOC <= 10,000` single-kernel ceiling.
- **Ring 3 — External EDA Bridges (`why250/cktir-eda`, Migrated & Frozen):** External EDA interchange exporters (`rnl.py`, `canvas_json.py`, `eda_source_v3.py`, plus native Xschem/KiCad/LTspice backends with exact `2.0x` $10\mathbb{Z}^2 \to 20\mathbb{Z}^2$ Xschem scaling landed in `cktir-eda@15cbb036da04`) live in [`why250/cktir-eda`](https://github.com/why250/cktir-eda) (`>=0.5.0`), consuming `ModuleGeometryPlan` natively. Only zero-breakage lazy forwarding shims remain in `src/cktir_flow/export/__init__.py` (`ALLOWED_EXPORT_MODULES`). Format-expansion freeze: `src/cktir_flow/export/` accepts **zero** new external editor or third-party EDA exporters.

### Codebase Footprint & Transitional Hygiene Ratchets (`main@33eb5c9`, post-`#214`)

| Bucket | Files | Raw LOC | Share | Governance & Budget |
|---|---:|---:|---:|---|
| `sketch/` | 15 | 2,845 | 10.9% | **Ring 1 Active Single Kernel** (`<= 5,000` raw LOC; `<= 400` per module) |
| `layer_c/` | 32 | 8,698 | 33.2% | Deprecated $20\mathbb{Z}^2$ stack (scheduled for M14 retirement) |
| `layer_b/` | 21 | 6,801 | 25.9% | Deprecated $20\mathbb{Z}^2$ P1–P7 pipeline (`ALLOWED_P4_MODULES`; M14 retirement) |
| `layer_d/` | 12 | 3,346 | 12.8% | Deprecated scorer/scene (reusable SVG helpers migrate before M14 retirement) |
| `layer_a/` | 12 | 2,557 | 9.8% | Deprecated $20\mathbb{Z}^2$ Box IR/symbols (shared `bus.py` & `subckt_symbol.py` retained) |
| `(root)` + `export/` | 9 | 1,972 | 7.5% | Shared CLI/facade/viewer/HTML shell + Ring-3 `cktir-eda` lazy shims |
| **Non-`sketch/` Subtotal** | **86** | **23,374** | **89.1%** | **Transitional cap (`MAX_LEGACY_RAW_LOC = 23,400`, strictly non-increasing)** |
| **Total `src/cktir_flow/`** | **101** | **26,219** | **100.0%** | **Target post-M14 unified cap: `MAX_SRC_RAW_LOC <= 10,000`** |

### Automated Guardrails & Stopping Rules

- **Transitional Dual-Bucket Ratchets (`tests/test_packaging_hygiene.py`):** Enforces per-module raw LOC `<= 600` (`<= 560` soft), `sketch/*.py <= 400`, `MAX_LEGACY_RAW_LOC = 23,400` (non-`sketch/`, monotonic non-increasing until M14 retirement), `MAX_SKETCH_RAW_LOC = 5,000`, strict allowlists on `layer_b/p4_*.py` (`ALLOWED_P4_MODULES`) and `export/*.py` (`ALLOWED_EXPORT_MODULES`), AST import-graph dead-module checks, and anti-patch guardrails.
- **Legacy Micro-Geometry Loop Stopping Rule:** No new aesthetic heuristic tuning or feature work is accepted on the deprecated `P1–P7` stack; only SVS/hard-gate fixes required during the M13 transition are permitted.

## Active Kernel — Relational Sketch Micro-Kernel (`src/cktir_flow/sketch/`)

The $\Lambda = 10\mathbb{Z}^2$ kernel separates LLM/VLM layout intent ($\mathcal{T}_{\text{sketch}}$) and zero-LLM auto-sketch generation from deterministic geometric execution and formal verification:

1. **Relational Algebra & Sidecar Dispatch (`types.py`, `compiler.py`, `priors.py`):** Declarative `SketchSpec` (`branches`, `mirrors`, `repeats`, `places`, `rails`, `routes`, `stubs`, `markers`) with hierarchical `module.instances` (`resolve_subckt_geometry`), folded `DeviceArray`/`InstanceArray`/`PortBus` parity, and sidecar discovery (`<stem>.{geom,sketch}.json` plus `FlowConfig.sketch_dir/<module_name>.{geom,sketch}.json`).
2. **Exact-on-Lattice Symbols & Local Routing (`geom_table.py`, `symbols.py`, `corridor.py`):** All terminals land strictly on $10\mathbb{Z}^2$ under every dihedral pose; `corridor.py` performs bounded local orthogonal A* detouring against frozen obstacles without non-local global rip-up.
3. **Constructive SVS & Aesthetic Referee (`guard.py`, `labels.py`):** Union-Find SVS hard guard (`audit_sketch_lock`), aesthetic diagnostics (`audit_sketch_aesthetics`), and frozen-topology symmetry-cohort label placement (`solve_cohort_labels`), exposed via the zero-output `cktir-flow audit` CI/CD gate.
4. **Themes, Rendering & Lockfiles (`style.py`, `render_svg.py`, `geom_export.py`, `pipeline.py`):** Four parity themes (`classic`/`textbook-v1`, `paper`, `dark`, `xschem`), themed `<g class="dc-op-badges">` node-voltage pills, interactive `[data-net]` highlighting, `<20 ms` deterministic replay from `*.geom.json` (`ModuleGeometryPlan v2`), and zero-CDN offline HTML (`export/static_html.py`).
5. **Dual Agent Entry Points (`live_synth.py`, `mcp_server.py`):** Stdlib-only CLI synthesis (`--llm`, `--vlm-polish`, `--png`, `--pdf`) and the zero-dependency JSON-RPC 2.0 Stdio MCP server (`cktir-flow mcp`).

## Deprecated Legacy Stack (`layer_a/`–`layer_d/`, Retiring in M14)

Temporarily preserved during M13 strictly for opt-in regression comparison (`--engine p1p7`) before removal in M14:

- **Layer A (`src/cktir_flow/layer_a/`):** $20\mathbb{Z}^2$ Box IR, `device_catalog.py`, `primitives.py`, `theme.py`, `subckt_symbol.py`, and shared `bus.py` (`fold_module_arrays`). Shared array/subckt/theme utilities migrate cleanly into the single-kernel core in M14.
- **Layer B (`src/cktir_flow/layer_b/`):** Immutable `PassSnapshot` pipeline `P1`–`P7` plus `semantics_bridge.py` (whose zero-coordinate `SemanticHints` concept carries forward into `sketch/auto_sketch.py`). Legacy ordinal `semantic-layout-plan-v1..v3` was already retired in M3.
- **Layer C (`src/cktir_flow/layer_c/`):** 2D slot refinement, VPSC legalization, `highspy` MILP jog elimination, and negotiated orthogonal A* routing.
- **Layer D (`src/cktir_flow/layer_d/`):** Single-parse SVG scene (`parse_schematic_svg_once`), 8-axis defect scoring, and hard-gate audits.

## Transitional Engine Dispatch & Dual-MCP Ownership

| Dimension | Relational Sketch Micro-Kernel (`sketch/`, **Sole Target Engine**) | `P1–P7` Pipeline (`layer_a`–`layer_d`, **Deprecated — Retiring M14**) |
| :--- | :--- | :--- |
| **Entry Points** | Sidecar-first `--engine auto` (sibling or `sketch_dir` `.geom.json` / `.sketch.json`; plus `auto_sketch.py` fallback starting M13), explicit `--engine sketch` / `--sketch` / `--geom` / `--llm`, `cktir-flow audit`, `cktir-flow mcp` | Explicit `--engine p1p7` only during M13 transition; removed in M14 |
| **Coordinate Lattice** | $\Lambda = 10\mathbb{Z}^2$ exact-on-lattice symbols, `SketchGeometryLock` (`ModuleGeometryPlan v2`, `<20 ms` replay) | $\Lambda = 20\mathbb{Z}^2$ (`GRID_UNIT = 20`), `ModuleGeometryPlan v1` |
| **Role** | Sole layout, routing, SVS referee, multi-EDA lockfile compiler, and stateful MCP canvas | Transitional diff baseline during M13 cutover only |
| **Status (post-`#214`)** | 4-theme + DC-OP badge + `[data-net]` parity, `cktir-flow audit`, `FlowConfig.sketch_dir`, `12/12` touchstones + `8/8` fixtures + `12/12` SKY130 SerDes + `8/8` SG13G2 lockfiles (`routed_analog_sketch.py` promoted in M13), zero-CDN Pages, Xschem `2.0x` bridge (`cktir-eda@15cbb036da04`) | Deprecated and LOC-frozen (`MAX_LEGACY_RAW_LOC = 23,400`); retired in M14 |

### Dual-MCP Tool Ownership Split

| Server | Command | Owned Scope |
| :--- | :--- | :--- |
| **Host IR & Simulation MCP** | `cktir mcp` (`why250/cktir`) | Circuit IR authoring, ERC, `ngspice`/`Xyce` simulation, PVT/MC sizing, SVS, and single-shot `cktir_render_svg` |
| **Schematic Sketch MCP** | `cktir-flow mcp` (`src/cktir_flow/sketch/mcp_server.py`) | Stateful schematic-canvas tools (`load_circuit`, `compile_and_guard`, `patch_sketch`, `move_labels`, `render_svg` with optional PNG/PDF rasterization, `save_lockfile`, `get_prompt_contract`; expanding with `inspect_pins` and structural VLM loop in M16) |

## M13–M17 Single-Kernel Convergence Roadmap

| Milestone | Scope | Key Exit Gate |
| :--- | :--- | :--- |
| **M13** | Packaged zero-LLM $10\mathbb{Z}^2$ `sketch/auto_sketch.py`, honest `LayoutMetrics` / `audited_metrics`, default `compiler.py` & `cli.py` cutover (`--recursive`, `--rnl`, `--eda-source*` off `PassSnapshot`), CI `cktir-eda@15cbb036da04` pin bump | Host `cktir` L2 bridges (`flow-rnl`, `flow-canvas`, `xschem`, `kicad`, `ltspice`) + L3 `SAR12` strict audit pass on $10\mathbb{Z}^2$ |
| **M14** | Retire legacy $20\mathbb{Z}^2$ `layer_b/`, `layer_c/`, and legacy `layer_a/` drawing modules; preserve `bus.py`/`subckt_symbol.py`/entry-point shims; extract reusable SVG scene checks for `sketch/` | Unified `MAX_SRC_RAW_LOC <= 10,000` (net `~-17k` LOC removed), CI tests green |
| **M15** | Razavi textbook visual contract (power-rail T-taps without dots, crisp typography/stroke hierarchy), analog $10\mathbb{Z}^2$ macro symbols (`opamp`/`ota`, `comp`, `gm`, controlled sources, `tgate`/`cswitch`, `varicap`/`zener`, `no_connect`), trunk/T-tap router, anti-stub-soup (`TIER1_SIGNAL_STUB_ABUSE`) & `TERMINAL_DEPARTURE_VIOLATION` guards | `0` Tier-1 stub-soup violations, `0` backward pin exits, $D_4$ lattice tests pass |
| **M16** | SVS-preserving Virtual Gate & Slice Folding (`virtual_fold.py`) for 30–120+ transistor flat netlists; unified stateful multi-turn Agent runtime sharing `inspect_pins` + `patch_sketch` + PNG + structural VLM critique across `cktir-flow mcp` and single-command `cktir-flow render --llm` | Zero-churn SVS equivalence on folded gates + multi-turn tool-calling CLI/MCP parity |
| **M17** | Re-synthesize all 12 SKY130 SerDes + 8 SG13G2 circuits (committing both `*.sketch.json` and `*.geom.json` with continuous Tier-1 wires & virtual gate folding) + 15–60 device real analog IP live LLM benchmark | Zero-CDN Pages updated (`cktir-flow` + `cktir-eda`), live LLM convergence & visual sign-off |

## Architectural Charter & Historical Plans

- **Target Next-Generation Charter (Position Paper):** [`docs/papers/relational-schematic-sketch-and-microkernel-charter.md`](papers/relational-schematic-sketch-and-microkernel-charter.md) — defines the $\Lambda = 10\mathbb{Z}^2$ exact-on-lattice symbol contract, Relational Schematic Sketch algebra ($\mathcal{T}_{\text{sketch}}$), zero-heuristic `src/cktir_flow/sketch/` micro-kernel, and bidirectional `ModuleGeometryPlan v2` lockfile (companion to `why250/cktir/docs/papers/gauge-invariant-analog-schematic-textualization.md`).
- **Plans & Contracts:** Archived milestone plans live under [`docs/plans/archive/`](plans/archive/); active milestone plans live under [`docs/plans/`](plans/). The canonical relational sketch LLM prompt contract lives at [`docs/sketch-synthesis-prompt.md`](sketch-synthesis-prompt.md).
