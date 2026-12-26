# cktir-flow Architecture

`cktir-flow` is the **headless LLM schematic compiler and stateful MCP tool** for [CktIR](https://github.com/why250/cktir)—designed as the LaTeX / browser layout engine for analog and mixed-signal schematics: a deterministic typesetting kernel, zero-trust SVS referee, and multi-EDA geometry compiler that gets more valuable as frontier LLMs/VLMs grow stronger, rather than competing with them on raw aesthetic intuition.

## 1.4 Three-Ring In-Repo Architecture Boundary

Aligned with `why250/cktir/docs/architecture.md` Section 1.4, `src/cktir_flow/` remains a single Apache-2.0 package within the three-repository ecosystem (`why250/cktir`, `why250/cktir-flow`, `why250/cktir-eda`), while internal modules are governed in three explicit rings that separate the active $10\mathbb{Z}^2$ LLM micro-kernel from the frozen $20\mathbb{Z}^2$ zero-LLM fallback stack:

- **Ring 1A — Active Core (`src/cktir_flow/sketch/` + shared CLI/HTML shell):** The primary investment zone (`2,845` raw LOC across `15` modules in `sketch/`, governed by `MAX_SKETCH_RAW_LOC = 5,000` and `MAX_SKETCH_MODULE_RAW_LOC = 400`). Owns the exact-on-lattice $\Lambda = 10\mathbb{Z}^2$ relational sketch algebra (`SketchSpec`: `branches`, `mirrors`, `repeats`, `places`, `rails`, `routes`, `stubs`, `markers`), bounded local corridor routing (`corridor.py`), constructive Union-Find SVS and aesthetic guards (`guard.py`), symmetry-cohort label solver (`labels.py`), multi-theme SVG + DC-OP badge + `[data-net]` renderer (`render_svg.py`, `style.py`), bidirectional `ModuleGeometryPlan v2` lockfiles (`*.geom.json`, `geom_export.py`), headless LLM/VLM synthesis (`live_synth.py`), and the 7-tool zero-dependency Stdio MCP server (`mcp_server.py`, `cktir-flow mcp`), together with the shared CLI/facade/offline HTML shell (`cli.py`, `compiler.py`, `config.py`, `export/static_html.py`).
- **Ring 1B & Ring 2 — Zero-LLM Deterministic Fallback Engine (`layer_a/`–`layer_d/`, `P1–P7` on $20\mathbb{Z}^2$, Maintenance-Frozen):** The legacy four-layer `P1–P7` compiler (`21,402` raw LOC across `layer_a/`–`layer_d/`, plus `1,972` raw LOC in root/export = `23,374` non-`sketch/` raw LOC, frozen under `MAX_LEGACY_RAW_LOC = 23,400`). Explicitly demoted to a **millisecond-scale zero-LLM / zero-sidecar deterministic fallback** (`--engine p1p7`, or `--engine auto` when no `.geom.json` / `.sketch.json` sidecar is present) and historical regression baseline. Scope-frozen and LOC-frozen: zero new topology-specific `layer_b/p4_*.py` modules (`ALLOWED_P4_MODULES`), zero new aesthetic heuristic tuning; maintained strictly for SVS and hard-gate reliability (`0` opens / `0` shorts / `0` overlaps).
- **Ring 3 — External Editor Format Bridges & Corpus Calibration Tooling (Format-Frozen & Migrated):** External EDA interchange exporters (`rnl.py`, `canvas_json.py`, `eda_source_v3.py`, plus native Xschem/KiCad/LTspice backends with exact `2.0x` $10\mathbb{Z}^2 \to 20\mathbb{Z}^2$ Xschem scaling) live in [`why250/cktir-eda`](https://github.com/why250/cktir-eda) (`>=0.5.0`), leaving only zero-breakage lazy forwarding shims in `src/cktir_flow/export/__init__.py` (`ALLOWED_EXPORT_MODULES`) alongside `layer_d/golden_calibration.py`, `layer_d/golden_metrics.py`, and `scripts/*`. Format-expansion freeze: `src/cktir_flow/export/` accepts **zero** new external editor or third-party EDA exporters.

### Codebase Footprint & Dual-Bucket Hygiene Ratchets (`main@49b4d69`, `v0.29.0` RC)

| Bucket | Files | Raw LOC | Share | Governance & Budget |
|---|---:|---:|---:|---|
| `sketch/` | 15 | 2,845 | 10.9% | **Ring 1A Active Core** (`<= 5,000` raw LOC; `<= 400` per module) |
| `layer_c/` | 32 | 8,698 | 33.2% | Ring 1B Fallback ($20\mathbb{Z}^2$ MILP, VPSC, negotiated A*) |
| `layer_b/` | 21 | 6,801 | 25.9% | Ring 1B/2 Fallback ($20\mathbb{Z}^2$ P1–P7 pipeline; `ALLOWED_P4_MODULES` frozen) |
| `layer_d/` | 12 | 3,346 | 12.8% | Ring 1B Fallback (single-parse scene, 8-axis scoring & audits) |
| `layer_a/` | 12 | 2,557 | 9.8% | Ring 1B Fallback ($20\mathbb{Z}^2$ Box IR, catalog, themes, shared array folding) |
| `(root)` + `export/` | 9 | 1,972 | 7.5% | Shared CLI/facade/viewer/HTML shell + Ring-3 `cktir-eda` lazy shims |
| **Non-`sketch/` Subtotal** | **86** | **23,374** | **89.1%** | **Frozen bucket (`MAX_LEGACY_RAW_LOC = 23,400`, monotonic non-increasing)** |
| **Total `src/cktir_flow/`** | **101** | **26,219** | **100.0%** | **Per-module hard cap `<= 600` (`<= 560` soft)** |

### Automated Guardrails & Stopping Rules

- **Dual-Bucket Hygiene Ratchets (`tests/test_packaging_hygiene.py`):** Enforces per-module raw LOC `<= 600` (`<= 560` soft), `sketch/*.py <= 400`, decoupled dual-bucket raw LOC ceilings (`MAX_LEGACY_RAW_LOC = 23,400` for non-`sketch/` code and `MAX_SKETCH_RAW_LOC = 5,000` for `sketch/`), strict allowlists on `layer_b/p4_*.py` (`ALLOWED_P4_MODULES`) and `export/*.py` (`ALLOWED_EXPORT_MODULES`), AST import-graph dead-module checks, and anti-patch guardrails.
- **Autonomous Micro-Geometry Loop Stopping Rule:** Scheduled micro-geometry runs on the fallback `P1–P7` stack may open a PR **only** when triggered by a hard-gate failure (`hard_gates_passed == False`), an SVS defect, or a cross-circuit readability regression (`min_support >= 3` calibration circuits). Zero-regression runs exit cleanly as a no-op report.

## Ring 1A — Relational Sketch Micro-Kernel (`src/cktir_flow/sketch/`)

The active $\Lambda = 10\mathbb{Z}^2$ compiler separates LLM/VLM layout intent ($\mathcal{T}_{\text{sketch}}$) from deterministic geometric execution and formal verification:

1. **Relational Algebra (`types.py`, `compiler.py`, `priors.py`):** Declarative `SketchSpec` (`branches`, `mirrors`, `repeats`, `places`, `rails`, `routes`, `stubs`, `markers`) with hierarchical `module.instances` (`resolve_subckt_geometry`), folded `DeviceArray`/`InstanceArray`/`PortBus` parity, and sidecar discovery (`<stem>.{geom,sketch}.json` plus `FlowConfig.sketch_dir/<module_name>.{geom,sketch}.json`).
2. **Exact-on-Lattice Symbols & Local Routing (`geom_table.py`, `symbols.py`, `corridor.py`):** All terminals land strictly on $10\mathbb{Z}^2$ under every dihedral pose; `corridor.py` performs bounded local orthogonal A* detouring against frozen obstacles without non-local global rip-up.
3. **Constructive SVS & Aesthetic Referee (`guard.py`, `labels.py`):** Union-Find SVS hard guard (`audit_sketch_lock`), non-blocking aesthetic checks (`audit_sketch_aesthetics`), and frozen-topology symmetry-cohort label placement (`solve_cohort_labels`), exposed via the zero-output `cktir-flow audit` CI/CD gate.
4. **Themes, Rendering & Lockfiles (`style.py`, `render_svg.py`, `geom_export.py`, `pipeline.py`):** Four parity themes (`classic`/`textbook-v1`, `paper`, `dark`, `xschem`), themed `<g class="dc-op-badges">` node-voltage pills, interactive `[data-net]` highlighting, `<20 ms` deterministic replay from `*.geom.json` (`ModuleGeometryPlan v2`), and zero-CDN offline HTML (`export/static_html.py`).
5. **Headless LLM/VLM & MCP Entry Points (`live_synth.py`, `mcp_server.py`):** Stdlib-only CLI synthesis (`--llm`, `--vlm-polish`, `--png`, `--pdf`) and the zero-dependency JSON-RPC 2.0 Stdio MCP server (`cktir-flow mcp`).

## Ring 1B — Zero-LLM Fallback Stack (`layer_a/`–`layer_d/`, Frozen)

Preserved strictly as a zero-LLM fallback (`--engine p1p7`) and historical baseline on $\Lambda = 20\mathbb{Z}^2$ (`GRID_UNIT = 20`):

- **Layer A (`src/cktir_flow/layer_a/`):** $20\mathbb{Z}^2$ Box IR, `device_catalog.py`, `primitives.py`, `theme.py`, `subckt_symbol.py`, and shared `bus.py` (`fold_module_arrays`).
- **Layer B (`src/cktir_flow/layer_b/`):** Immutable `PassSnapshot` pipeline `P1`–`P7` (topology, symmetry, passive boxing, placement/orientation, 3-tier net closure, SVG annotation) plus zero-coordinate `SemanticHints` (`semantics_bridge.py`). Legacy ordinal `semantic-layout-plan-v1..v3` was retired in M3.
- **Layer C (`src/cktir_flow/layer_c/`):** 2D slot refinement, VPSC legalization, deterministic `highspy` MILP jog elimination, and negotiated orthogonal A* routing.
- **Layer D (`src/cktir_flow/layer_d/`):** Single-parse SVG scene (`parse_schematic_svg_once`), 8-axis defect scoring, and hard-gate audits.

## Dual-Engine (`sketch/` vs. `P1–P7`) & Dual-MCP Ownership

| Dimension | Relational Sketch Micro-Kernel (`sketch/`, **Primary**) | `P1–P7` Pipeline (`layer_a`–`layer_d`, **Fallback**) |
| :--- | :--- | :--- |
| **Entry Points** | Sidecar-first `--engine auto` (sibling or `sketch_dir` `.geom.json` / `.sketch.json`), explicit `--engine sketch` / `--sketch` / `--geom` / `--llm`, `cktir-flow audit`, `cktir-flow mcp` | Zero-sidecar `--engine auto` fallback, explicit `--engine p1p7`, `--use-cktir-semantics` |
| **Coordinate Lattice** | $\Lambda = 10\mathbb{Z}^2$ exact-on-lattice symbols, `SketchGeometryLock` (`ModuleGeometryPlan v2`, `<20 ms` replay) | $\Lambda = 20\mathbb{Z}^2$ (`GRID_UNIT = 20`), `ModuleGeometryPlan v1` |
| **Primary Role** | Headless LLM/VLM schematic typesetting kernel, SVS referee, multi-EDA lockfile compiler, and stateful MCP canvas | Millisecond zero-LLM fallback compiler and historical `cktir.semantics` regression baseline |
| **Current Status (M12)** | 4-theme + DC-OP badge + `[data-net]` parity, `cktir-flow audit`, `FlowConfig.sketch_dir`, `12/12` touchstones + `8/8` fixtures + `12/12` SKY130 SerDes 5G lockfiles (`max=7.17 ms`), zero-CDN Pages, Xschem `2.0x` bridge in `cktir-eda` | Scope-frozen (`ALLOWED_P4_MODULES`) and LOC-frozen (`MAX_LEGACY_RAW_LOC = 23,400`); bug-fix / SVS maintenance only |

### Dual-MCP Tool Ownership Split

| Server | Command | Owned Scope |
| :--- | :--- | :--- |
| **Host IR & Simulation MCP** | `cktir mcp` (`why250/cktir`) | Circuit IR authoring, ERC, `ngspice`/`Xyce` simulation, PVT/MC sizing, SVS, and single-shot `cktir_render_svg` |
| **Schematic Sketch MCP** | `cktir-flow mcp` (`src/cktir_flow/sketch/mcp_server.py`) | Stateful schematic-canvas tools (`load_circuit`, `compile_and_guard`, `patch_sketch`, `move_labels`, `render_svg` with optional PNG/PDF rasterization, `save_lockfile`, `get_prompt_contract`) for iterative LLM/VLM refinement |

## Forward Direction (Post-M12 North Star)

With `sketch/` cleanly decoupled from the frozen `P1–P7` budget, future milestones focus strictly on elevating `cktir-flow` as a headless LLM schematic compiler rather than building an interactive Web GUI:

1. **Live End-to-End LLM Benchmarking:** Establish real frontier-model `pass@k`, repair-iteration, area-utilization, and blind visual parity baselines via `cktir-flow mcp` / `--mode live` on circuits with real multi-segment signal routing (not only pre-baked lockfiles or stub-only nets).
2. **`rustc`-Grade Actionable Diagnostics & Local Routing:** Expand `guard.py` and `corridor.py` with analog LLM failure-mode checks, obstacle-aware suggested `via` waypoints, executable repair hints, and active `pdk` propagation in `load_circuit`.
3. **Structural VLM Critique Loop:** Upgrade `--vlm-polish` from 1-shot frozen-topology label nudging to a bounded multi-round visual review loop driving `patch_sketch` structural fixes under strict SVS/aesthetic gating.
4. **$10\mathbb{Z}^2$ Symbol Parity & Agent Knowledge:** Close remaining analog/RF symbol gaps in `sketch/` (controlled sources, op-amp/OTA/comparator, `tcoil`, `varicap`, `tline`) and ship concise topology style guides / agent skills.

## Architectural Charter & Historical Plans

- **Target Next-Generation Charter (Position Paper):** [`docs/papers/relational-schematic-sketch-and-microkernel-charter.md`](papers/relational-schematic-sketch-and-microkernel-charter.md) — defines the $\Lambda = 10\mathbb{Z}^2$ exact-on-lattice symbol contract, Relational Schematic Sketch algebra ($\mathcal{T}_{\text{sketch}}$), zero-heuristic `src/cktir_flow/sketch/` micro-kernel, and bidirectional `ModuleGeometryPlan v2` lockfile (companion to `why250/cktir/docs/papers/gauge-invariant-analog-schematic-textualization.md`).
- **Plans & Contracts:** Archived milestone plans live under [`docs/plans/archive/`](plans/archive/); active milestone plans live under [`docs/plans/`](plans/). The canonical relational sketch LLM prompt contract lives at [`docs/sketch-synthesis-prompt.md`](sketch-synthesis-prompt.md).
