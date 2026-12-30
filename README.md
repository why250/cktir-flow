# cktir-flow

Official deterministic schematic compiler plugin for [CktIR](https://github.com/why250/cktir).

> **Ultimate Tri-Repo Mission:** Turn **pure netlist input** (LLM-generated or open-source) into real native EDA projects that human engineers can read, drill down, and verify against real PDK business specs. Within this shared mission, `cktir-flow` (Post-M18 Maintenance Mode) compiles semantic circuit graphs from [`why250/cktir`](https://github.com/why250/cktir/blob/main/docs/architecture.md#tri-repository-ultimate-mission-the-lean-proof-gap) into deterministic, readable schematic geometry for [`why250/cktir-eda`](https://github.com/why250/cktir-eda/blob/main/docs/ACCEPTANCE_STANDARD.md).

> **Live Interactive Showcase (zero-install):** [Compare Human Golden vs. `cktir-flow` & explore StrongARM, RRIO OpAmp, and 8-Bit SAR ADC schematics in your browser](https://why250.github.io/cktir-flow/).

> **Foundational Charter:** Read the position paper on **gauge-invariant analog schematic textualization** (`I(S) = E (+) M (+) T (+) G_gauge`, analog visual grammar axioms, and PR semantic/visual diff contracts) in [`why250/cktir`](https://github.com/why250/cktir/blob/main/docs/papers/gauge-invariant-analog-schematic-textualization.md).

`cktir-flow` compiles coordinate-free `cktir.model.Module` graphs (and SPICE netlists) into deterministic, zero-trust-audited SVG schematics on a **single pure-Python $\Lambda = 10\mathbb{Z}^2$ relational sketch micro-kernel** (`GRID_UNIT = 10`, zero heavy third-party dependencies — only `cktir>=6.0.0`). In default `--engine auto` mode, sibling `<stem>.geom.json` / `<stem>.sketch.json` sidecars replay or compile directly (`<20 ms`, `ModuleGeometryPlan v2`), while zero-sidecar circuits compile deterministically through `sketch/auto_sketch.py` (with optional `--use-cktir-semantics`).

## Three-Repository Ecosystem

| Repository | Subspace / Role | Core Responsibility | Install |
|---|---|---|---|
| **[`why250/cktir`](https://github.com/why250/cktir)** | $\mathcal{E} \oplus \mathcal{M}$ · Language Kernel & Contracts | Coordinate-free Circuit IR (`cktir/v0.2`), zero-hash `semantics` & `G_sig` verification, `1-WL SVS`, `ngspice`/`Xyce` `@spec` signoff kernel, MCP server (`11` core / `21` full), and `API_VERSION = 2` plugin protocols (zero runtime deps; built-in `spice`, `sky130`, `rnl`) | `pip install cktir` |
| **[`why250/cktir-flow`](https://github.com/why250/cktir-flow)** *(this repo)* | $\mathcal{T} \to \mathcal{G}_{\text{gauge}}$ · Schematic Compiler | Pure-Python $\Lambda = 10\mathbb{Z}^2$ schematic compiler, zero-LLM `auto_sketch`, stateful MCP & `--llm` synthesis, Union-Find SVS & SVG connectivity referee, `ModuleGeometryPlan v2` handoff, and offline Web Viewer | `pip install "cktir[schematic]"` |
| **[`why250/cktir-eda`](https://github.com/why250/cktir-eda)** | Ring-3 · Native EDA & Interchange Bridges | Bidirectional `Xschem`, `KiCad`, and `LTspice` frontends/backends, `VLSIR` & physical `layout_constraints`, plus `flow-rnl` / `flow-canvas` / `eda_source_v3` geometry exporters | `pip install "cktir[eda]"` |

## Strategic Positioning & Post-M18 Maintenance Mode

Per the [CktIR Ecosystem Strategic Positioning Charter](https://github.com/why250/cktir/blob/main/docs/architecture.md#strategic-positioning-differentiation-and-anti-wheel-reinvention), `cktir-flow` serves a focused infrastructure role (**<= 10% ecosystem effort**, entering **Maintenance Mode** upon M18 closure):

- **What `cktir-flow` owns:** An Apache-2.0, pure-Python, zero-GUI headless schematic layout kernel (`10Z^2`, `0` violations, deterministic topology readability) supporting `cktir` CI verification and `cktir-eda` coordinate handoff (e.g., Xschem `.sch` generation).
- **What `cktir-flow` explicitly stops pursuing:** Competing with interactive web canvas editors such as `analog-canvas` on publication-grade Razavi typesetting, multi-turn VLM visual polish milestones (`M19+`), or interactive editing UX. Interactive schematic refinement and gallery publishing belong in external frontends (`xschem`, `analog-canvas`) connected via `cktir-eda`.

## Architectural Role (Deterministic Headless Layout & Geometry Kernel)

Following M18 closure, `cktir-flow` operates as a **frozen Post-M18 pure-Python $\Lambda = 10\mathbb{Z}^2$ headless layout kernel, SVS referee, and `ModuleGeometryPlan v2` geometry producer** serving `cktir` CI and `cktir-eda` — rather than an active publication-typesetting competitor to interactive editors such as `analog-canvas` or `xschem`:

- **Upward-Open Control (3-Level Progressive Override):** Smoothly scales from zero-coordinate macro semantics (`--use-cktir-semantics`), to relational `*.sketch.json` / `*.geom.json` specifications where `cktir-flow` acts as a Legalizer + Completer, to interactive MCP / `--llm` synthesis with VLM visual critique & incremental refinement.
- **Deterministic Guarantees That Models Cannot Replace:** Strict integer-lattice snapping ($\Lambda = 10\mathbb{Z}^2$, `GRID_UNIT = 10`), zero-overlap legalization, bounded local orthogonal routing, zero-trust Union-Find SVS + SVG connectivity verification, and deterministic `ModuleGeometryPlan v2` handoff into real EDA tools (`Xschem`, `KiCad`, `LTspice`, `RNL`, `Canvas JSON`).
- **Single-Kernel Scope & Ring-3 Boundary (`post-M14`):** Following M13 single-kernel cutover and M14 legacy `P1–P7` retirement, `src/cktir_flow/` runs exclusively on the $\Lambda = 10\mathbb{Z}^2$ kernel under a unified `MAX_SRC_RAW_LOC = 10,000` ceiling with zero `numpy`/`highspy` runtime dependencies. External EDA interchange exporters (`flow-rnl`, `flow-canvas`, and `eda_source_v3`) live in [`why250/cktir-eda`](https://github.com/why250/cktir-eda) (`>=0.5.0`), with lazy forwarding shims kept in `cktir_flow.export` for backward compatibility.

See [Architecture Overview](docs/architecture.md), [CLI & Export Formats](docs/cli-and-exports.md), and the archived [v0.27+ Progressive Override & VLM-in-the-Loop Roadmap](docs/plans/archive/v027-progressive-override-and-vlm-loop-plan.md).

## Installation

```bash
# Install with CktIR via the official schematic extra
pip install "cktir[schematic]"

# Or install the plugin directly (pure Python; pulls only cktir>=6.0.0)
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
# Look for flow in the registered compilers.
```

## Host Compatibility Policy

- **Declared floor (`pyproject.toml`):** `cktir>=6.0.0`, covering CktIR schematic API v2 (`6.x+`) with native `ModuleGeometryPlan v2` (`grid_step=10.0`) and `10*Z^2` schematic host contracts. Legacy `4.x`/`5.x` support was retired in Milestone M14 alongside the `P1–P7` $20\mathbb{Z}^2$ stack.
- **Upper-bound decision:** `pyproject.toml` deliberately omits a hard upper bound on `cktir` so patch, minor, and API-v2-compatible major host releases (`6.0.0+`) install cleanly without artificial resolver conflicts. Instead, `cktir-flow` relies on the explicit runtime `API_VERSION` contract check (`API_VERSION == 2`) and CI matrix gating so any future incompatible `API_VERSION` bump (e.g., API v3) fails fast and visibly.
- **CI verification:** Paired wheel CI tests the pinned current released host wheel (`6.0.0`, `071eb0d81aa0`), moving host `main`, and a negative resolver test verifying that `cktir<6.0.0` (`cktir==5.6.0`) is rejected because of `cktir>=6.0.0`.
- **When the floor moves:** The `cktir>=6.0.0` floor is raised only when `cktir-flow` drops support for the oldest verified host or adopts a required host API introduced in a newer `cktir` release; `pyproject.toml`, this policy section, and the unsupported-host CI check are updated together (enforced by `tests/test_packaging_hygiene.py`).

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

Supported `solver` aliases (all dispatch onto the deterministic $10\mathbb{Z}^2$ single kernel):
- `"default"` / `"flow"` / `"grid"`: Sidecar-first dispatch (`*.geom.json` / `*.sketch.json`) with deterministic `auto_sketch` fallback.
- `"sketch"`: Explicit $10\mathbb{Z}^2$ sketch mode (sidecar-first with `auto_sketch` fallback).

### `Module.semantics` Seeding & Relational Sketch Workflow (`--sketch`, `--geom`, `cktir-flow mcp`)

`cktir-flow` keeps `.ckt.json` 100% free of layout coordinates while offering two complementary workflows on the same $\Lambda = 10\mathbb{Z}^2$ kernel:

- **Zero-LLM Deterministic `auto_sketch` + zero-coordinate `SemanticHints`**: Pass `--use-cktir-semantics` to seed rail, symmetry, stage-band, and signal-flow hints directly from fresh `cktir.semantics` overlays (`cktir_flow.semantics`).
- **Relational Sketch Authoring & Agentic Synthesis**: Author or synthesize a declarative `*.sketch.json` (`SketchSpec`), compile and SVS-guard it into a deterministic `*.geom.json` lockfile (`--save-lock`), re-render lockfiles in `<20ms` (`--geom`), or refine interactively over stdio MCP (`cktir-flow mcp`).

```bash
# Deterministic 10Z^2 auto-sketch seeded from fresh cktir Module.semantics (propagated across submodules)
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

External EDA backends (such as `cktir-eda` via `cktir materialize --layout-compiler flow`) consume deterministic $10\mathbb{Z}^2$ placement and routing through `FlowSchematicCompiler.compile_geometry`, which also accepts the optional zero-coordinate `use_cktir_semantics` keyword argument:

```python
from cktir import load_design
from cktir_flow import FlowSchematicCompiler

design = load_design("benchmarks/sar_adc/sar_adc_top.ckt.json")
plan = FlowSchematicCompiler().compile_geometry(design.root)
assert plan.geometry_plan_version == 2
assert plan.grid_step == 10.0
assert len(plan.placements) == len(design.root.devices) + len(design.root.instances)
```

- `PlacedSymbolPlan(ref, x, y, orient="R0")`: Covers both leaf devices and hierarchical instances on $\Lambda = 10\mathbb{Z}^2$ (`grid_step=10.0`).
- `ModuleGeometryPlan(module_name, grid_step=10.0, placements, wires, geometry_plan_version=2)`: `wires` maps each net name to deterministic orthogonal `(x1, y1, x2, y2)` segments on the $10\mathbb{Z}^2$ lattice.

### DC Overlays for a Single Instance

```bash
cktir render ota.ckt.json --compiler flow --dc-op bench.dc_op.json --instance XT.X1 -o ota.svg
```

For a sidecar with `{"nodes":{"XT.X1.N1":0.421,"XT.X10.N1":0.987,"VDD":1.8}}`, Flow shows local `N1` at 421 mV and keeps `VDD`, excluding sibling instances. Prefix matching operates on complete dot-separated segments (case-insensitive) and strips the selected prefix once, including inside `V(...)`, `I(...)`, `Id(...)`, `Ib(...)`, `Ic(...)`, and `Ie(...)`. Omit `--instance` to retain the complete overlay.

## Single-Kernel Architecture ($\Lambda = 10\mathbb{Z}^2$)

1. **Relational Sketch Micro-Kernel (`cktir_flow.sketch`)**: Declarative `SketchSpec` compiler, deterministic zero-LLM `auto_sketch.py`, exact-on-lattice $10\mathbb{Z}^2$ symbols & dihedral poses (`geom_table.py`, `symbols.py`), bounded local orthogonal A* detouring (`corridor.py`), Union-Find SVS & aesthetic guard (`guard.py`, `metrics.py`), cohort label placement (`labels.py`), multi-theme SVG & DC-OP rendering (`render_svg.py`, `style.py`), `ModuleGeometryPlan v2` export (`geom_export.py`), and dual Agent entry points (`live_synth.py`, `mcp_server.py`).
2. **Zero-Coordinate Semantics (`cktir_flow.semantics`)**: Projects `cktir.semantics` overlays into coordinate-free `SemanticHints` (`rails`, `groups`, `stage_order`, `signal_flow`) consumed directly by `sketch/auto_sketch.py`.
3. **Shared Shell (`cktir_flow.layer_a`, `cktir_flow.layer_d`, `cktir_flow.export`)**: Array/bus folding (`layer_a/bus.py`), subcircuit symbol boxes (`layer_a/subckt_symbol.py`), theme palettes (`layer_a/theme.py`), single-parse SVG scene auditing (`layer_d/scene.py`, `micro_geometry_audit.py`, `semantic_audit.py`), zero-CDN offline HTML viewer (`export/static_html.py`), and Ring-3 lazy forwarding shims to `why250/cktir-eda`.

## Benchmarks & Golden Calibration

### Current Release (`v0.30.0` — Pure $10\mathbb{Z}^2$ Single-Kernel, M13–M17)

| Evaluation Suite | Scope / Sample Size | Result | Key Metrics |
| :--- | :---: | :--- | :--- |
| **Host Benchmark Sweep (`run_bench.py --suite all --compiler flow`)** | `n=37` | **`37/37` pass** | 100% hard gates on pure $10\mathbb{Z}^2$ single kernel + `audit_sar12_top.py --strict` PASS |
| **Sketch Touchstone Suite (`M11`)** | `n=12` | **`12/12` pass** | `0` crossings, `0` label-label overlaps, `0` label-wire hits, `0` `MISSING_PORT_TERMINAL`, `0` `audit_sketch_aesthetics` warnings, 4-theme + DC-OP badge + `[data-net]` parity, `<1 ms` median lockfile re-render |
| **8-Circuit Sketch Benchmark (`fixture`, `M9`)** | `n=8` | **`8/8` pass (`100%` first-pass)** | `0` violations (`check_port_terminals=True`), `8/8` `audit_svg_connectivity` pass, `0` `audit_sketch_aesthetics` warnings across all 8 circuits |
| **Hierarchical Sketch & MCP E2E (`SAR_ADC_8B_TOP`, `M3`)** | `n=1` (`7` instances) | **`hard_gates_passed`** | `0` overlaps, hierarchical `module.instances` + folded arrays on $10\mathbb{Z}^2$ via `cktir-flow mcp` |

## External High-Fidelity Frontends (Optional)

`cktir-flow` is intentionally scoped as an **Apache-2.0, pure-Python, zero-GUI deterministic layout kernel** (baseline SVG + `ModuleGeometryPlan v2` `.geom.json` export for CI verification and `cktir-eda` / Xschem handoff). It does **not** bundle Node.js runtimes, interactive canvas editors, or AGPL-3.0 code.

When you want publication-grade HarfBuzz vector renders or interactive canvas refinement on top of deterministic `cktir-flow` layouts, treat `.geom.json` as a **process-isolated handoff contract** to an external frontend—for example, the standalone AGPL-3.0 fork [`why250/analog-canvas`](https://github.com/why250/analog-canvas) (`scripts/import_cktir_geom.py`):

```bash
# 1. Compile and audit a 0-violation .geom.json in cktir-flow (Apache-2.0, pure Python)
# 2. Hand off .geom.json to an externally installed frontend process (independent license/runtime)
python3 /path/to/analog-canvas/scripts/import_cktir_geom.py path/to/sheet.geom.json --out-dir out_renders/
```

Two recommended workflows (see [Large Mixed-Signal Playbook](docs/guides/large-mixed-signal-10z2-sketch-playbook.md#4-external-high-fidelity-frontends-via-geomjson-optional)):
- **Batch documentation sync**: Chip repositories invoke the external CLI optionally via an environment variable (e.g., `ANALOG_CANVAS_CLI`), while CI runs only pure-Python `cktir-flow` audits.
- **Cold-start native refinement**: Use `.geom.json` to generate an initial `.icproj.json` draft in seconds, then refine natively inside the external editor/MCP canvas without overwriting from `.geom.json` afterward so native symbols, annotations, and layout tools remain unconstrained.

## License

Apache-2.0

## Documentation & Archived Plans

- [Relational Schematic Sketching & Micro-Kernel Architectural Charter (Position Paper)](docs/papers/relational-schematic-sketch-and-microkernel-charter.md)
- [Architecture Overview](docs/architecture.md)
- [CLI & Export Formats](docs/cli-and-exports.md)
- [Relational Sketch Synthesis Prompt Contract](docs/sketch-synthesis-prompt.md)
- [Codebase Audit & Refactoring Plan](docs/codebase-audit-and-refactoring-plan.md)
- [Large Mixed-Signal $10\mathbb{Z}^2$ Sketch Authoring Playbook](docs/guides/large-mixed-signal-10z2-sketch-playbook.md)
- [Post-M18 Complex Mixed-Signal Sketch Improvements RFC](docs/plans/post-m18-complex-mixed-signal-sketch-improvements.md)
- [Archived Milestone Plans](docs/plans/archive/)
