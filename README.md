# cktir-flow

Official deterministic schematic compiler plugin for [CktIR](https://github.com/why250/cktir).

> **Live Interactive Showcase (zero-install):** [Compare Human Golden vs. `cktir-flow` (including 3-Way Semantic Plan view) & explore StrongARM, RRIO OpAmp, and 8-Bit SAR ADC schematics in your browser](https://why250.github.io/cktir-flow/).

`cktir-flow` compiles coordinate-free `cktir.model.Module` graphs (and SPICE netlists) into publication-grade, zero-trust-audited SVG schematics via a four-layer decoupled architecture — deterministically out of the box, or guided by coordinate-free `semantic-layout-plan-v1` sidecar plans.

## Long-Term Vision & Positioning

`cktir-flow` is designed to be **the LaTeX / browser layout engine for analog & mixed-signal schematics**—a deterministic typesetting kernel, SVS referee, and multi-EDA geometry compiler that gets **more valuable as frontier LLMs/VLMs grow stronger**, rather than competing with them on raw aesthetic intuition:

- **Upward-Open Control (3-Level Progressive Override):** Smoothly scales from zero-coordinate macro semantics (`Level 1`), to optional fine-grained geometric/routing overrides where `cktir-flow` acts as a Legalizer + Completer (`Level 2`), to VLM-in-the-loop visual critique & incremental refinement (`Level 3`).
- **Deterministic Guarantees That Models Cannot Replace:** Strict integer-grid snapping (`GRID_UNIT = 20`), zero-overlap legalization, negotiated orthogonal routing, zero-trust Layer D SVS verification (`0` opens / `0` shorts / `0` crossings), and deterministic `ModuleGeometryPlan` handoff into real EDA tools (KiCad, Xschem, LTspice, RNL).

See [v0.27+ Progressive Override & VLM-in-the-Loop Roadmap](docs/v027-progressive-override-and-vlm-loop-plan.md).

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

- **Declared floor (`pyproject.toml`):** `cktir>=4.1.0`, covering CktIR schematic API v2 (`4.x`, `5.x`). API v1 (`3.8.x`) support was dropped in `0.20.3` after the pinned host-3.8.0 wheel job failed design validation in `export_eda_source_v3`.
- **Upper-bound decision:** `pyproject.toml` deliberately omits a hard upper bound on `cktir` so patch and minor host releases install cleanly without artificial resolver conflicts. Instead, `cktir-flow` relies on the explicit runtime `API_VERSION` contract check (`API_VERSION == 2`) and CI matrix gating so any future incompatible `API_VERSION` bump (e.g., API v3) fails fast and visibly.
- **CI verification:** Paired wheel CI tests pinned host wheels for the API v2 floor (`4.1.0`) and the current released host pair (`5.3.0`), plus moving host `main` and a negative resolver test verifying that `cktir<4.1.0` is rejected because of `cktir>=4.1.0`.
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
- `"default"` / `"flow"` / `"grid"`: Full deterministic flow pipeline (L-BFGS-B + constrained 2D slot refinement + `highspy` MILP jog elimination + negotiated routing).
- `"milp"`: Forces `highspy` MILP vertical alignment (fails fast if `highspy` is unavailable).
- `"fast"`: Skips MILP and runs deterministic slot refinement + negotiated routing.

### Sidecar Semantic Layout Plans (`semantic-layout-plan-v1`) & LLM Loop

`cktir-flow` supports coordinate-free `semantic-layout-plan-v1` JSON plans for flat, hierarchical, and mixed device+instance modules while keeping `.ckt.json` 100% free of layout metadata:

```bash
# Auto-discovers sibling dut.plan.json when present (use --no-auto-plan to ignore)
cktir-flow render dut.ckt.json -o dut.svg --strict-plan --strict --json

# Explicit plan override, or per-module sidecars for recursive HTML builds
cktir-flow render sar_adc_top.ckt.json --plan sar_adc_top.plan.json --strict-plan --strict -o sar.svg
cktir-flow render top.sp --recursive --plan-dir ./plans --html top.html

# Generate, verify, and 1-turn repair a sidecar plan via an OpenAI-compatible or Gemini REST LLM
python scripts/generate_semantic_plan.py dut.sp -o dut.plan.json --render-svg dut.svg --max-repairs 1
```

See [docs/semantic-layout-plan-prompt.md](docs/semantic-layout-plan-prompt.md) for the exact LLM system prompt and `--strict-plan --json` error-feedback contract.

### Geometry Handoff (`compile_geometry`)

External EDA backends (such as `cktir-eda` via `cktir materialize --layout-compiler flow`) consume deterministic Flow placement and routing through `FlowSchematicCompiler.compile_geometry`:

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
   - Monotonic `PassSnapshot` evolution: canonical ordering & symmetry-safe Tarjan SCC feedback cuts (`P1`), symmetry axes & `hints.flow` (`P2`), passive quotient boxing & multi-row differential array folding (`P3`), causal DAG / CMOS combinational / `semantic-layout-plan-v1..v3` (with declarative `density` presets & override legalizer) / hierarchical placement (`P4`), local shunts & substrate ties (`P5`), feedback corridor closure, VDD-label-safe routing & port-badge placement (`P6`), and audited SVG assembly (`P7`).
3. **Layer C (`cktir_flow.layer_c`) — Discrete Optimization & Negotiated Routing**
   - Topology-driven general flow backbone + motif signal-flow ordering + constrained 2D slot refinement (V1/V2/V3) + VPSC overlap legalization + inter-band cut minimization.
   - Deterministic `highspy` MILP vertical jog elimination bounded by `NODE_LIMIT = 800` (never wall-clock time) with selective MOSFET unlocking.
   - State-aware orthogonal A\* `(gx, gy, incoming_dir)` with Layer D aesthetic cost feedback (parallel double-line proximity & short-jog snap penalties), multi-pass congestion rip-up & reroute, 0/1-bend direct polish, and trunk-and-branch bus corridors.
4. **Layer D (`cktir_flow.layer_d`) — 8-Dimensional Zero-Defect Scoring, Aesthetic Audits & Golden Calibration**
   - Non-negative defect rates (`wire`, `align`, `flow`, `power`, `struct`, `space`, `text`, `conv`) where zero defects = 100.0, paired with zero-floor hard gates (opens, shorts, overlaps, label/VDD text crossings, inverted devices above VDD, floating ports, `viewBox` clipping).
   - Micro-geometry, orientation, semantic, and routing-aesthetics audits (`short_jog_stubs`, `parallel_double_lines`) calibrated against the 165-circuit CC0-1.0 [Human Golden Schematic Corpus](https://github.com/why250/cktir-golden-schematics).

## Benchmarks & Golden Calibration (`v0.23.0`)

| Evaluation Suite | Result | Key Metrics |
| :--- | :--- | :--- |
| **Internal Core (`analog_ip` + `sar_adc`)** | **`23/23` pass** | 100% hard gates, 0 overlaps, 0 clipping, 0 VDD crossings |
| **Internal Tier 2 & Tier 3 (`sar12`, mixed-signal)** | **`16/16` pass** | `12/12` Tier 2 + `4/4` Tier 3 (`39/39` total internal suite) |
| **Held-Out Golden Calibration (`n=49`, CC0-1.0)** | **`93.9%` pairwise** | Calibrated against `why250/cktir-golden-schematics` (`Mean Gap +16.85`) |
| **Hierarchical Semantic Plan (`sar_adc_top`, 7 insts)** | **`hard_gates_passed`** | `0` overlaps, column-directed ports via `semantic-layout-plan-v1` |
| **15T OpAmp Semantic Plan (`ss2hsg8c7j`)** | **`-30.0%` wire** | `6530 -> 4574 px`, `AR 1.35`, `91.2` internal score, `0` overlaps |

## License

Apache-2.0

## Architecture Plans & Roadmap

- [Four-Layer Architecture Improvement Plan (`v0.32+`)](docs/four-layer-architecture-improvement-plan.md)
- [v0.27+ 3-Level Progressive Override & VLM-in-the-Loop Roadmap](docs/v027-progressive-override-and-vlm-loop-plan.md)
- [v0.26 Semantic Layout Plan v2, Structured Rulebook & Golden Prompt Eval Plan](docs/v026-semantic-plan-v2-rulebook-and-golden-eval-plan.md)
- [Semantic Readability & Plan Integrity (post-v0.25)](docs/semantic-readability-and-plan-integrity-plan.md)
- [Autonomous Golden-Driven Schematic Improvement Loop (`v0.26+` Architecture Plan)](docs/autonomous-golden-improvement-loop-plan.md)
- [Algorithm Learning Roadmap: Five Disciplines Behind Publication-Grade Schematic Synthesis](docs/algorithm-learning-roadmap.md)
- [v0.25 Semantic–MILP Unification, Layer D Circuit Audits & Anti-Patch Plan](docs/v025-semantic-milp-unification-and-anti-patch-plan.md)
- [v0.23 Sidecar Auto-Discovery, LLM Loop & Hierarchical Semantic Plans (`v0.23.0`)](docs/v023-sidecar-llm-loop-and-hierarchy-plan.md)
- [v0.22 Coordinate-Free `semantic-layout-plan-v1` Hybrid Compiler (`v0.22.0`)](docs/v022-semantic-layout-plan-and-hybrid-compiler-plan.md)
- [v0.21 Motif Signal-Flow Ordering, CMOS Combinational Placer & Inter-Band Min-Cut (`v0.21.3`)](docs/v021-motif-order-cmos-comb-and-interband-plan.md)
- [SAR12 Routing & Host Compatibility Plan](docs/sar12-routing-and-compatibility-plan.md)
- [Analog Canvas Geometry Bridge (`flow-rnl` & `flow-canvas`)](docs/analog-canvas-bridge-plan.md)
