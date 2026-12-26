# cktir-flow Architecture

`cktir-flow` is the **pure $\Lambda = 10\mathbb{Z}^2$ headless LLM schematic compiler and stateful MCP server** for [CktIR](https://github.com/why250/cktir)—designed as the LaTeX / browser layout engine for analog and mixed-signal schematics: a deterministic typesetting kernel, zero-trust SVS referee, and multi-EDA geometry compiler that gets more valuable as frontier LLMs/VLMs grow stronger, rather than competing with them on raw aesthetic intuition.

## 1.4 Single-Kernel Architecture & Ring Boundaries (Post-M14)

Aligned with `why250/cktir/docs/architecture.md` Section 1.4, `src/cktir_flow/` is a single pure-Python Apache-2.0 package (`dependencies = ["cktir>=6.0.0"]`, zero `numpy`/`highspy` runtime deps) built exclusively on **one sole $\Lambda = 10\mathbb{Z}^2$ foundation (`src/cktir_flow/sketch/`)** after retiring the legacy $20\mathbb{Z}^2$ `P1–P7` heuristic stack (`layer_b/`, `layer_c/`, and legacy `layer_a/`/`layer_d/` drawing/scoring modules) in Milestone M14:

- **Ring 1 — Active Single Kernel (`src/cktir_flow/sketch/` + `semantics.py` + shared shell):** Sole layout, routing, SVS-guard, and rendering kernel on $\Lambda = 10\mathbb{Z}^2$ (`GRID_UNIT = 10`). Owns both the **zero-LLM deterministic fallback** (`sketch/auto_sketch.py`, cut over in M13) and **stateful multi-turn Agentic LLM/VLM synthesis** (shared tool runtime powering `cktir-flow mcp` and single-command `cktir-flow render --llm`), emitting `SketchGeometryLock` / `ModuleGeometryPlan v2` (`*.geom.json`) plus multi-theme SVG, DC-OP badges, `[data-net]` highlighting, and offline HTML (`export/static_html.py`).
- **Shared Support Modules (`layer_a/`, `layer_d/`, `semantics.py`):** Minimal retained utilities supporting the $10\mathbb{Z}^2$ kernel — array/bus folding (`layer_a/bus.py`), hierarchical subcircuit symbol boxes (`layer_a/subckt_symbol.py`), 4-theme palettes (`layer_a/theme.py`), coordinate-free `SemanticHints` projection (`semantics.py`), and single-parse SVG scene/micro-geometry/semantic audits (`layer_d/scene.py`, `micro_geometry_audit.py`, `semantic_audit.py`, `metrics.py`).
- **Ring 3 — External EDA Bridges (`why250/cktir-eda`, Migrated & Frozen):** External EDA interchange exporters (`rnl.py`, `canvas_json.py`, `eda_source_v3.py`, plus native Xschem/KiCad/LTspice backends with exact `2.0x` $10\mathbb{Z}^2 \to 20\mathbb{Z}^2$ Xschem scaling landed in `cktir-eda@15cbb036da04`) live in [`why250/cktir-eda`](https://github.com/why250/cktir-eda) (`>=0.5.0`), consuming `ModuleGeometryPlan v2` natively. Only zero-breakage lazy forwarding shims remain in `src/cktir_flow/export/__init__.py` (`ALLOWED_EXPORT_MODULES`). Format-expansion freeze: `src/cktir_flow/export/` accepts **zero** new external editor or third-party EDA exporters.

### Codebase Footprint & Unified Hygiene Ratchets (Post-M14)

- **Unified Total Cap (`tests/test_packaging_hygiene.py`):** `MAX_SRC_RAW_LOC = 10_000` across all of `src/cktir_flow/` (down ~68% from ~26.7k pre-M14 LOC to ~8.5k LOC across 40 Python modules).
- **Per-Module Caps:** `MAX_SKETCH_MODULE_RAW_LOC = 500` for `src/cktir_flow/sketch/*.py` and `600` (`560` soft) for remaining modules.
- **Retirement & Boundary Guards:** `test_legacy_layer_b_and_layer_c_retired()` forbids reintroducing `layer_b/` or `layer_c/`; `ALLOWED_EXPORT_MODULES` freezes `export/`; AST import-graph checks enforce zero dead modules and strict public `cktir` API v2 boundaries.

## Active Kernel — Relational Sketch Micro-Kernel (`src/cktir_flow/sketch/`)

The $\Lambda = 10\mathbb{Z}^2$ kernel separates LLM/VLM layout intent ($\mathcal{T}_{\text{sketch}}$) and zero-LLM `auto_sketch` generation from deterministic geometric execution and formal verification:

1. **Relational Algebra, Auto-Sketch & Sidecar Dispatch (`types.py`, `compiler.py`, `auto_sketch.py`, `priors.py`):** Declarative `SketchSpec` (`branches`, `mirrors`, `repeats`, `places`, `rails`, `routes`, `stubs`, `markers`) with hierarchical `module.instances` (`resolve_subckt_geometry`), folded `DeviceArray`/`InstanceArray`/`PortBus` parity, sidecar discovery (`<stem>.{geom,sketch}.json` plus `FlowConfig.sketch_dir/<module_name>.{geom,sketch}.json`), and deterministic zero-LLM `auto_sketch` fallback seeded from `cktir_flow.semantics`.
2. **Exact-on-Lattice Symbols & Local Routing (`geom_table.py`, `symbols.py`, `corridor.py`):** All terminals land strictly on $10\mathbb{Z}^2$ under every dihedral pose; `corridor.py` performs bounded local orthogonal A* detouring against frozen obstacles without non-local global rip-up.
3. **Constructive SVS, Honest Metrics & Aesthetic Referee (`guard.py`, `metrics.py`, `labels.py`):** Union-Find SVS hard guard (`audit_sketch_lock`), honest `LayoutMetrics` (`compute_sketch_layout_metrics`), aesthetic diagnostics (`audit_sketch_aesthetics`), and frozen-topology symmetry-cohort label placement (`solve_cohort_labels`), exposed via the zero-output `cktir-flow audit` CI/CD gate.
4. **Themes, Rendering & Lockfiles (`style.py`, `render_svg.py`, `geom_export.py`, `pipeline.py`):** Four parity themes (`classic`/`textbook-v1`, `paper`, `dark`, `xschem`), themed `<g class="dc-op-badges">` node-voltage pills, interactive `[data-net]` highlighting, `<20 ms` deterministic replay from `*.geom.json` (`ModuleGeometryPlan v2`), and zero-CDN offline HTML (`export/static_html.py`).
5. **Dual Agent Entry Points (`live_synth.py`, `mcp_server.py`):** Stdlib-only CLI synthesis (`--llm`, `--vlm-polish`, `--png`, `--pdf`) and the zero-dependency JSON-RPC 2.0 Stdio MCP server (`cktir-flow mcp`).

### Dual-MCP Tool Ownership Split

| Server | Command | Owned Scope |
| :--- | :--- | :--- |
| **Host IR & Simulation MCP** | `cktir mcp` (`why250/cktir`) | Circuit IR authoring, ERC, `ngspice`/`Xyce` simulation, PVT/MC sizing, SVS, and single-shot `cktir_render_svg` |
| **Schematic Sketch MCP** | `cktir-flow mcp` (`src/cktir_flow/sketch/mcp_server.py`) | Stateful schematic-canvas tools (`load_circuit`, `compile_and_guard`, `patch_sketch`, `move_labels`, `render_svg` with optional PNG/PDF rasterization, `save_lockfile`, `get_prompt_contract`; expanding with `inspect_pins` and structural VLM loop in M16) |

## M13–M17 Single-Kernel Convergence Roadmap

| Milestone | Scope | Status / Exit Gate |
| :--- | :--- | :--- |
| **M13** | Packaged zero-LLM $10\mathbb{Z}^2$ `sketch/auto_sketch.py`, honest `LayoutMetrics` / `audited_metrics`, default `compiler.py` & `cli.py` cutover, CI `cktir-eda@15cbb036da04` pin bump | **Done (`#216`)** — L2 bridges + 37/37 benchmark sweep + `SAR12` strict audit pass on $10\mathbb{Z}^2$ |
| **M14** | Retire legacy $20\mathbb{Z}^2$ `layer_b/`, `layer_c/`, and legacy `layer_a/`/`layer_d/` modules; drop `numpy`/`highspy`; raise host floor to `cktir>=6.0.0`; collapse LOC ratchet to unified `MAX_SRC_RAW_LOC = 10_000` | **Active** — Pure-Python $10\mathbb{Z}^2$ single kernel (`~8.5k` LOC), `0 / N` visual diff vs. post-M13 |
| **M15** | Razavi textbook visual contract (power-rail T-taps without dots, crisp typography/stroke hierarchy), analog $10\mathbb{Z}^2$ macro symbols (`opamp`/`ota`, `comp`, `gm`, controlled sources, `tgate`/`cswitch`, `varicap`/`zener`, `no_connect`), trunk/T-tap router, anti-stub-soup (`TIER1_SIGNAL_STUB_ABUSE`) & `TERMINAL_DEPARTURE_VIOLATION` guards | `0` Tier-1 stub-soup violations, `0` backward pin exits, $D_4$ lattice tests pass |
| **M16** | SVS-preserving Virtual Gate & Slice Folding (`virtual_fold.py`) for 30–120+ transistor flat netlists; unified stateful multi-turn Agent runtime sharing `inspect_pins` + `patch_sketch` + PNG + structural VLM critique across `cktir-flow mcp` and single-command `cktir-flow render --llm` | Zero-churn SVS equivalence on folded gates + multi-turn tool-calling CLI/MCP parity |
| **M17** | Re-synthesize all 12 SKY130 SerDes + 8 SG13G2 circuits (committing both `*.sketch.json` and `*.geom.json` with continuous Tier-1 wires & virtual gate folding) + 15–60 device real analog IP live LLM benchmark | Zero-CDN Pages updated (`cktir-flow` + `cktir-eda`), live LLM convergence & visual sign-off |

## Architectural Charter & Historical Plans

- **Target Next-Generation Charter (Position Paper):** [`docs/papers/relational-schematic-sketch-and-microkernel-charter.md`](papers/relational-schematic-sketch-and-microkernel-charter.md) — defines the $\Lambda = 10\mathbb{Z}^2$ exact-on-lattice symbol contract, Relational Schematic Sketch algebra ($\mathcal{T}_{\text{sketch}}$), zero-heuristic `src/cktir_flow/sketch/` micro-kernel, and bidirectional `ModuleGeometryPlan v2` lockfile (companion to `why250/cktir/docs/papers/gauge-invariant-analog-schematic-textualization.md`).
- **Plans & Contracts:** Archived milestone plans live under [`docs/plans/archive/`](plans/archive/); active milestone plans live under [`docs/plans/`](plans/). The canonical relational sketch LLM prompt contract lives at [`docs/sketch-synthesis-prompt.md`](sketch-synthesis-prompt.md).
