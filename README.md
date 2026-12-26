# cktir-flow

Official deterministic schematic compiler plugin for [CktIR](https://github.com/why250/cktir).

> **Live Interactive Showcase (zero-install):** [Compare Human Golden vs. `cktir-flow` (including 3-Way Semantic Plan view) & explore StrongARM, RRIO OpAmp, and 8-Bit SAR ADC schematics in your browser](https://why250.github.io/cktir-flow/).

> **Foundational Charter:** Read the position paper on **gauge-invariant analog schematic textualization** (`I(S) = E (+) M (+) T (+) G_gauge`, analog visual grammar axioms, and PR semantic/visual diff contracts) in [`why250/cktir`](https://github.com/why250/cktir/blob/main/docs/papers/gauge-invariant-analog-schematic-textualization.md).

`cktir-flow` compiles coordinate-free `cktir.model.Module` graphs (and SPICE netlists) into publication-grade, zero-trust-audited SVG schematics via a four-layer decoupled architecture — via **Sidecar-First default engine dispatch** (`--engine auto`, default): sibling `<stem>.geom.json` / `<stem>.sketch.json` sidecars dispatch automatically to the $10\mathbb{Z}^2$ relational sketch micro-kernel (`<20ms`, `ModuleGeometryPlan v2`), while zero-sidecar circuits compile deterministically on `P1–P7` ($20\mathbb{Z}^2$, with optional `--use-cktir-semantics`).

## Three-Repository Ecosystem

| Repository | Subspace / Role | Core Responsibility | Install |
|---|---|---|---|
| **[`why250/cktir`](https://github.com/why250/cktir)** | $\mathcal{E} \oplus \mathcal{M}$ · Language Kernel & Contracts | Coordinate-free Circuit IR (`cktir/v0.2`), zero-hash `semantics` & `G_sig` verification, `1-WL SVS`, `ngspice`/`Xyce` `@spec` signoff kernel, MCP server (`11` core / `21` full), and `API_VERSION = 2` plugin protocols (zero runtime deps; built-in `spice`, `sky130`, `rnl`) | `pip install cktir` |
| **[`why250/cktir-flow`](https://github.com/why250/cktir-flow)** *(this repo)* | $\mathcal{T} \to \mathcal{G}_{\text{gauge}}$ · Schematic Compiler | Deterministic analog/mixed-signal schematic placement (`P1–P7` + MILP), negotiated orthogonal routing, zero-trust Layer D auditing, `ModuleGeometryPlan` handoff, and interactive Web Viewer | `pip install "cktir[schematic]"` |
| **[`why250/cktir-eda`](https://github.com/why250/cktir-eda)** | Ring-3 · Native EDA & Interchange Bridges | Bidirectional `Xschem`, `KiCad`, and `LTspice` frontends/backends, `VLSIR` & physical `layout_constraints`, plus `flow-rnl` / `flow-canvas` / `eda_source_v3` geometry exporters | `pip install "cktir[eda]"` |

## Long-Term Vision & Positioning

`cktir-flow` is designed to be **the LaTeX / browser layout engine for analog & mixed-signal schematics**—a deterministic typesetting kernel, SVS referee, and multi-EDA geometry compiler that gets **more valuable as frontier LLMs/VLMs grow stronger**, rather than competing with them on raw aesthetic intuition:

- **Upward-Open Control (3-Level Progressive Override):** Smoothly scales from zero-coordinate macro semantics (`Level 1`), to optional fine-grained geometric/routing overrides where `cktir-flow` acts as a Legalizer + Completer (`Level 2`), to VLM-in-the-loop visual critique & incremental refinement (`Level 3`).
- **Deterministic Guarantees That Models Cannot Replace:** Strict integer-grid snapping (`GRID_UNIT = 20`), zero-overlap legalization, negotiated orthogonal routing, zero-trust Layer D SVS verification (`0` opens / `0` shorts / `0` crossings), and deterministic `ModuleGeometryPlan` handoff into real EDA tools (`Xschem`, `KiCad`, `LTspice`, `RNL`, `Canvas JSON`).
- **Scope & Ring-3 Boundary (`post-M12`, `2026-12-26`):** `cktir-flow` is converging onto a **single $\Lambda = 10\mathbb{Z}^2$ `sketch/` kernel** (`M13`–`M17`): retiring the deprecated $20\mathbb{Z}^2$ `P1–P7` stack in `M14` (`<= 10,000` target unified raw LOC) once `sketch/auto_sketch.py` cuts over in `M13`. During the `M13` transition, a dual-bucket raw LOC ratchet governs `src/cktir_flow/` (`2,845 / 5,000` active `sketch/` micro-kernel + `23,374 / 23,400` deprecated non-`sketch/` stack across `101` files). External EDA interchange exporters (`flow-rnl`, `flow-canvas`, and `eda_source_v3`) live in [`why250/cktir-eda`](https://github.com/why250/cktir-eda) (`>=0.5.0`), with lazy forwarding shims kept in `cktir_flow.export` for backward compatibility.

See [Architecture Overview](docs/architecture.md), [CLI & Export Formats](docs/cli-and-exports.md), and the archived [v0.27+ Progressive Override & VLM-in-the-Loop Roadmap](docs/plans/archive/v027-progressive-override-and-vlm-loop-plan.md).

## Installation

```bash
# Install with CktIR via the official schematic extra
pip install "cktir[schematic]"

# Or install the plugin directly (pulls cktir>=4.1.0)
pip install cktir-flow
```

For local development, install both packages in editable mode and verify the public interface:

```bash
pip install -e /path/to/cktir
pip install -e ".[dev]"
python -c "from cktir.schematic.api import API_VERSION; assert API_VERSION == 2"
```

Verify plugin auto-discovery via `entry_points`:

```bash
cktir info
# Look for flow in the registered compilers. CktIR 4.x+ removed builtin.
```

## Host Compatibility Policy

- **Declared floor (`pyproject.toml`):** `cktir>=4.1.0`, covering CktIR schematic API v2 (`4.x`, `5.x`, `6.x`). API v1 (`3.8.x`) support was dropped in `0.20.3` after the pinned host-3.8.0 wheel job failed design validation in `export_eda_source_v3`.
- **Upper-bound decision:** `pyproject.toml` deliberately omits a hard upper bound on `cktir` so patch, minor, and API-v2-compatible major host releases (`6.0.0+`) install cleanly without artificial resolver conflicts. Instead, `cktir-flow` relies on the explicit runtime `API_VERSION` contract check (`API_VERSION == 2`) and CI matrix gating so any future incompatible `API_VERSION` bump (e.g., API v3) fails fast and visibly.
- **CI verification:** Paired wheel CI tests pinned host wheels for the API v2 floor (`4.1.0`) and the current released host pair (`6.0.0`), plus moving host `main` and a negative resolver test verifying that `cktir<4.1.0` is rejected because of `cktir>=4.1.0`.
- **When the floor moves:** The `cktir>=4.1.0` floor is raised only when `cktir-flow` drops support for the oldest verified host or adopts a required host API introduced in a newer `cktir` release; `pyproject.toml`, this policy section, and the unsupported-host CI check are updated together (enforced by `tests/test_packaging_hygiene.py`).

## Usage

```bash
# Standalone CLI: compile SPICE (.sp/.spice/.cir/.net/.cdl) or .ckt.json directly to SVG & offline HTML
cktir-flow render path/to/netlist.sp -o out.svg --html out.html --strict
cktir-flow render path/to/circuit.ckt.json -o out.svg --html out.html

# Or invoke through the host cktir CLI
cktir render path/to/circuit.ckt.json --compiler flow -o out.svg
```

Programmatic usage through the host `cktir` API:

```python
from cktir import load_design
from cktir.schematic import compile_schematic

design = load_design("benchmarks/analog_ip/05_rrio_opamp.ckt.json")
result = compile_schematic(design.root, compiler="flow", solver="flow")
assert result.metrics.hard_gates_passed
```

Supported `solver` modes:
- `"default"` / `"flow"` / `"grid"`: Full deterministic flow pipeline (constrained 2D slot refinement + `highspy` MILP jog elimination + negotiated routing).
- `"milp"`: Forces `highspy` MILP vertical alignment (fails fast if `highspy` is unavailable).
- `"fast"`: Skips MILP and runs deterministic slot refinement + negotiated routing.
- `"sketch"`: Forces the $10\mathbb{Z}^2$ relational sketch micro-kernel (requires a sibling `.geom.json` or `.sketch.json` sidecar).

### `Module.semantics` Seeding & Relational Sketch Workflow (`--sketch`, `--geom`, `cktir-flow mcp`)

`cktir-flow` keeps `.ckt.json` 100% free of layout coordinates while offering two complementary workflows:

- **Deterministic `P1–P7` + zero-coordinate `SemanticHints`**: Pass `--use-cktir-semantics` to seed rail, symmetry, stage-band, and signal-flow hints directly from fresh `cktir.semantics` overlays (`layer_b/semantics_bridge.py`).
- **Relational Sketch Micro-Kernel ($10\mathbb{Z}^2$)**: Author or synthesize a declarative `*.sketch.json` (`SketchSpec`), compile and SVS-guard it into a deterministic `*.geom.json` lockfile (`--save-lock`), re-render lockfiles in `<20ms` (`--geom`), or refine interactively over stdio MCP (`cktir-flow mcp`).

```bash
# Deterministic P1-P7 flow seeded from fresh cktir Module.semantics (propagated across submodules)
cktir-flow render dut.ckt.json --use-cktir-semantics --strict -o dut.svg
cktir-flow render top.sp --recursive --use-cktir-semantics --html top.html

# Compile a relational sketch spec, emit audited SVG, and save a deterministic lockfile
cktir-flow render dut.ckt.json --sketch dut.sketch.json --save-lock dut.geom.json -o dut.svg

# Fast deterministic re-render from a saved lockfile (<20ms)
cktir-flow render dut.ckt.json --geom dut.geom.json -o dut.svg

# Synthesize, verify, and repair a relational sketch directly from the packaged CLI (with optional PNG/PDF)
cktir-flow render dut.ckt.json --llm --save-lock dut.geom.json -o dut.svg --png dut.png --strict

# Start the zero-dependency JSON-RPC 2.0 Stdio MCP server for iterative sketch refinement
cktir-flow mcp
```

See [docs/sketch-synthesis-prompt.md](docs/sketch-synthesis-prompt.md) for the clean-room relational sketch LLM prompt contract and `scripts/synthesize_sketch.py`.

### Geometry Handoff (`compile_geometry`)

External EDA backends (such as `cktir-eda` via `cktir materialize --layout-compiler flow`) consume deterministic Flow placement and routing through `FlowSchematicCompiler.compile_geometry`, which also accepts the optional zero-coordinate `use_cktir_semantics` keyword argument:

```python
from cktir import load_design
from cktir_flow import FlowSchematicCompiler

design = load_design("benchmarks/sar_adc/sar_adc_top.ckt.json")
plan = FlowSchematicCompiler().compile_geometry(design.root)
assert plan.geometry_plan_version == 1
assert len(plan.placements) == len(design.root.devices) + len(design.root.instances)
```

- `PlacedSymbolPlan(ref, x, y, orient="R0")`: Covers both leaf devices (`snap.placed_devs`) and hierarchical instances (`snap.placed_insts`) using center-of-bbox coordinates in Flow's grid space (`grid_step` from `FlowConfig.grid_unit`). Devices report `R0` or `MY`; instances report `R0` unless pin geometry indicates a mirror.
- `ModuleGeometryPlan(module_name, grid_step, placements, wires, geometry_plan_version=1)`: `wires` maps each net name to deterministic orthogonal `(x1, y1, x2, y2)` segments sourced from `PassSnapshot.wire_segments` (including stub segments for labeled/stubbed nets).

### DC Overlays for a Single Instance

```bash
cktir render ota.ckt.json --compiler flow --dc-op bench.dc_op.json --instance XT.X1 -o ota.svg
```

For a sidecar with `{"nodes":{"XT.X1.N1":0.421,"XT.X10.N1":0.987,"VDD":1.8}}`, Flow shows local `N1` at 421 mV and keeps `VDD`, excluding sibling instances. Prefix matching operates on complete dot-separated segments (case-insensitive) and strips the selected prefix once, including inside `V(...)`, `I(...)`, `Id(...)`, `Ib(...)`, `Ic(...)`, and `Ie(...)`. Omit `--instance` to retain the complete overlay.

## Four-Layer Architecture

1. **Layer A (`cktir_flow.layer_a`) — Well-Formed Geometric Box IR & Group Separation**
   - Discrete integer grid $\Lambda = 20 \cdot \mathbb{Z}^2$ (`GRID_UNIT = 20`).
   - Explicit keepout boxes, outward pin normals, RF/subcircuit symbols, and eccentric conducting-channel `axis_anchor` alignment for MOSFET/BJT stacks.
   - Strict separation between geometric orientation group $D_4$ (pin-to-net bindings invariant) and electrical pin-swap group (permitted only on ideal symmetric 2-terminal passives).
2. **Layer B (`cktir_flow.layer_b`) — 7-Stage Immutable Pipeline (`P1 -> P7`)**
   - Monotonic `PassSnapshot` evolution: canonical ordering & symmetry-safe Tarjan SCC feedback cuts (`P1`), symmetry axes & `hints.flow` (`P2`), passive quotient boxing & multi-row differential array folding (`P3`), causal DAG / CMOS combinational / zero-coordinate `SemanticHints` (`semantics_bridge.py`) / hierarchical placement (`P4`), local shunts & substrate ties (`P5`), feedback corridor closure, VDD-label-safe routing & port-badge placement (`P6`), and single-pass audited SVG assembly (`P7`).
3. **Layer C (`cktir_flow.layer_c`) — Discrete Optimization & Negotiated Routing**
   - Topology-driven general flow backbone + motif signal-flow ordering + constrained 2D slot refinement (V1/V2/V3) + VPSC overlap legalization + inter-band cut minimization.
   - Deterministic `highspy` MILP vertical jog elimination bounded by `NODE_LIMIT = 800` (never wall-clock time) with selective MOSFET unlocking.
   - State-aware orthogonal A\* `(gx, gy, incoming_dir)` with Layer D aesthetic cost feedback (parallel double-line proximity & short-jog snap penalties), multi-pass congestion rip-up & reroute, 0/1-bend direct polish, and trunk-and-branch bus corridors.
4. **Layer D (`cktir_flow.layer_d`) — 8-Dimensional Zero-Defect Scoring, Aesthetic Audits & Golden Calibration**
   - Single-parse `ParsedSchematicScene` (`layer_d/scene.py`) powering non-negative defect rates (`wire`, `align`, `flow`, `power`, `struct`, `space`, `text`, `conv`) where zero defects = 100.0, paired with zero-floor hard gates (opens, shorts, overlaps, label/VDD text crossings, inverted devices above VDD, floating ports, `viewBox` clipping).
   - Micro-geometry, orientation, semantic, and routing-aesthetics audits (`short_jog_stubs`, `parallel_double_lines`) calibrated against the 165-circuit CC0-1.0 [Human Golden Schematic Corpus](https://github.com/why250/cktir-golden-schematics).

## Benchmarks & Golden Calibration

### Current Release (`v0.29.0`, `2026-12-25`)

| Evaluation Suite | Scope / Sample Size | Result | Key Metrics |
| :--- | :---: | :--- | :--- |
| **Sketch Touchstone Suite (`M11`)** | `n=12` | **`12/12` pass** | `0` crossings, `0` label-label overlaps, `0` label-wire hits, `0` `MISSING_PORT_TERMINAL`, `0` `audit_sketch_aesthetics` warnings, 4-theme + DC-OP badge + `[data-net]` parity, `cktir-flow audit` CI gate, `<1 ms` median lockfile re-render |
| **8-Circuit Sketch Benchmark (`fixture`, `M9`)** | `n=8` | **`8/8` pass (`100%` first-pass)** | `0` violations (`check_port_terminals=True`), `8/8` `audit_svg_connectivity` pass, `0` `audit_sketch_aesthetics` warnings across all 8 circuits, 4-theme (`classic`/`paper`/`dark`/`xschem`) parity + Pages `sketch_showcase.html`, `<10 ms` max lockfile re-render |
| **Hierarchical Sketch & MCP E2E (`SAR_ADC_8B_TOP`, `M3`)** | `n=1` (`7` instances) | **`hard_gates_passed`** | `0` overlaps, hierarchical `module.instances` + folded arrays on $10\mathbb{Z}^2$ via `cktir-flow mcp` |

### Historical Release Baseline (`v0.28.0`, `2026-12-17`)

| Evaluation Suite | Scope / Sample Size | Result | Key Metrics |
| :--- | :---: | :--- | :--- |
| **Internal Core (`analog_ip` + `sar_adc`)** | `n=23` | **`23/23` pass** | 100% hard gates, 0 overlaps, 0 clipping, 0 VDD crossings |
| **Internal Tier 2 & Tier 3 (`sar12`, mixed-signal)** | `n=16` (`12` + `4`) | **`16/16` pass** | `39/39` total internal suite pass |
| **Real-World Semantics Closed Loop (`external_rf`)** | `n=20` (`12` + `8`) | **`20/20` modules** | `12` SKY130 SerDes 5G + `8` SG13G2 FPLL driven by SSOT `cktir.semantics` overlays (`cktir#138`, `cktir-flow#128–#129`) |
| **Held-Out Golden Calibration (CC0-1.0)** | `n=49` | **`93.9%` pairwise** | Calibrated against `why250/cktir-golden-schematics` (`Mean Gap +16.85`) |

## License

Apache-2.0

## Documentation & Archived Plans

- [Relational Schematic Sketching & Micro-Kernel Architectural Charter (Position Paper)](docs/papers/relational-schematic-sketch-and-microkernel-charter.md)
- [Architecture Overview](docs/architecture.md)
- [CLI & Export Formats](docs/cli-and-exports.md)
- [Relational Sketch Synthesis Prompt Contract](docs/sketch-synthesis-prompt.md)
- [Codebase Audit & Refactoring Plan](docs/codebase-audit-and-refactoring-plan.md)
- [Four-Layer Architecture Improvement Plan (`v0.32+`, archived)](docs/plans/archive/four-layer-architecture-improvement-plan.md)
- [v0.27+ 3-Level Progressive Override & VLM-in-the-Loop Roadmap (archived)](docs/plans/archive/v027-progressive-override-and-vlm-loop-plan.md)
- [v0.26 Semantic Layout Plan v2, Structured Rulebook & Golden Prompt Eval Plan (archived)](docs/plans/archive/v026-semantic-plan-v2-rulebook-and-golden-eval-plan.md)
- [Algorithm Learning Roadmap (archived)](docs/plans/archive/algorithm-learning-roadmap.md)
- [SAR12 Routing & Host Compatibility Plan (archived)](docs/plans/archive/sar12-routing-and-compatibility-plan.md)
- [Milestone M11 `cktir-flow audit` CI Gate, Interactive `[data-net]` Highlighting, Pages DC-OP Toggle & `v0.29.0` Changelog Plan (archived)](docs/plans/archive/sketch-m11-audit-cli-interactive-datanet-and-v029-changelog-plan.md)
- [Milestone M10 DC-OP Visual Badges, Full Theme/Label-Style Propagation & MCP Offline HTML Parity Plan (archived)](docs/plans/archive/sketch-m10-dcop-badges-theme-parity-and-mcp-html-plan.md)
- [Milestone M9 Multi-Theme Sketch Parity, Zero-Warning Aesthetic Ratchet & Pages Showcase Plan (archived)](docs/plans/archive/sketch-m9-themes-aesthetics-ratchet-and-pages-showcase-plan.md)
- [Milestone M8 Dual-Entry Agent MCP & Packaged CLI `--llm` Synthesis Plan (archived)](docs/plans/archive/sketch-m8-dual-entry-mcp-png-and-cli-llm-plan.md)
- [Milestone M7 Analog Canvas Visual Parity & SKY130 SerDes Primitives Plan (archived)](docs/plans/archive/sketch-m7-analog-canvas-visual-parity-and-serdes-primitives-plan.md)
- [Analog Canvas Geometry Bridge (`flow-rnl` & `flow-canvas`, archived)](docs/plans/archive/analog-canvas-bridge-plan.md)

### Milestone M3 Quickstart (`cktir-flow mcp` & Hierarchical Sketch)

- **Zero-dependency Stdio MCP Server:** Run `cktir-flow mcp` to expose 7 stateful JSON-RPC 2.0 tools (`load_circuit`, `compile_and_guard`, `patch_sketch`, `move_labels`, `render_svg` with optional PNG/PDF rasterization, `save_lockfile`, `get_prompt_contract`).
- **Hierarchical & Folded Arrays:** `cktir_flow.sketch` supports `module.instances` (`resolve_subckt_geometry`), `DeviceArray`/`InstanceArray`/`PortBus` folding, and thickened vector-bus leads on the $10\mathbb{Z}^2$ lattice.
- **Retired Legacy Plan Stack & Single-Kernel Roadmap:** All 9 ordinal `semantic-layout-plan-v1..v3` modules have been retired in favor of zero-coordinate `SemanticHints` (`use_cktir_semantics=True`). Under the transitional `M13` dual-bucket ratchet (`MAX_LEGACY_RAW_LOC = 23,400` deprecated + `MAX_SKETCH_RAW_LOC = 5,000` active), `cktir-flow` is converging onto a pure $\Lambda = 10\mathbb{Z}^2$ single-kernel architecture (`M13`–`M17`, target `<= 10,000` raw LOC after `M14` retires `P1–P7`).
