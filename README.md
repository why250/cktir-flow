# cktir-flow

Official heavy deterministic schematic compiler plugin for [CktIR](https://github.com/why250/cktir).

> **Live Interactive Demo (zero-install):** [Explore StrongARM, RRIO OpAmp & 8-Bit SAR ADC schematics in your browser](https://why250.github.io/cktir-flow/) (zoom, pan, and search nets — generated via `cktir-flow render --html`).

`cktir-flow` compiles coordinate-free `cktir.model.Module` graphs (50–300+ device analog and mixed-signal pages) into publication-grade, zero-trust-audited SVG schematics via a four-layer decoupled architecture.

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
- `"default"` / `"flow"` / `"grid"`: Full deterministic flow pipeline (L-BFGS-B + slot refinement + `highspy` MILP jog elimination + negotiated routing).
- `"milp"`: Forces `highspy` MILP vertical alignment (fails fast if `highspy` is unavailable).
- `"fast"`: Skips MILP and runs deterministic slot refinement + negotiated routing.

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

### DC overlays for a single instance

```bash
cktir render ota.ckt.json --compiler flow --dc-op bench.dc_op.json --instance XT.X1 -o ota.svg
```

For a sidecar with `{"nodes":{"XT.X1.N1":0.421,"XT.X10.N1":0.987,"VDD":1.8}}`,
Flow shows local `N1` at 421 mV and keeps `VDD`. The sibling voltage is excluded.
The prefix matches complete dot-separated segments, ignoring case and trailing dots.
Flow strips the selected prefix once, including inside `V(...)`, `I(...)`, `Id(...)`,
`Ib(...)`, `Ic(...)` and `Ie(...)`. Descendant paths remain relative to that instance.
Selected keys override equivalent unqualified keys (case insensitive). Unqualified
keys remain visible even if no path matches. With a prefix, dots denote hierarchy.
Omit `--instance` to retain the complete overlay, including literal dotted names.

## Four-Layer Architecture

1. **Layer A (`cktir_flow.layer_a`) — Well-Formed Geometric Box IR & Group Separation**
   - Discrete integer grid $\Lambda = 20 \cdot \mathbb{Z}^2$ (`GRID_UNIT = 20`).
   - Explicit keepout boxes, outward pin normals, and eccentric conducting-channel `axis_anchor` alignment for MOSFET/BJT stacks.
   - Strict separation between geometric orientation group $D_4$ (pin-to-net bindings invariant) and electrical pin-swap group (permitted only on ideal symmetric 2-terminal passives).
2. **Layer B (`cktir_flow.layer_b`) — 7-Stage Immutable Pipeline (`P1 -> P7`)**
   - Monotonic `PassSnapshot` evolution: canonical ordering & symmetry-safe Tarjan SCC feedback cuts (`P1`), symmetry axes & `hints.flow` (`P2`), passive quotient boxing & multi-row differential array folding (`P3`), causal DAG column assignment, bit-slice matrix, CMOS dual-row sequential cell, testbench & top-chip placement with 45° X-crossings (`P4`), local shunts & substrate ties (`P5`), feedback corridor closure, VDD-label-safe routing & full-extrema `viewBox` (`P6`), and audited SVG assembly (`P7`).
3. **Layer C (`cktir_flow.layer_c`) — Discrete Optimization & Negotiated Routing**
   - L-BFGS-B continuous prior + zero-regression constrained slot search ($K \le 8$).
   - Deterministic `highspy` MILP vertical jog elimination bounded by `NODE_LIMIT = 800` (never wall-clock time) with locked MOSFET Y coordinates.
   - State-aware orthogonal A\* `(gx, gy, incoming_dir)` with multi-pass congestion rip-up & reroute and facing-channel / bottom multi-instance bus corridors.
4. **Layer D (`cktir_flow.layer_d`) — 8-Dimensional Zero-Defect Scoring & 3-Tier Asymmetric Gating**
   - Non-negative defect rates (`wire`, `align`, `flow`, `power`, `struct`, `space`, `text`, `conv`) where zero defects = 100.0.
   - Zero-floor hard gates (opens, shorts, overlaps, label/VDD text crossings, inverted devices above VDD, floating ports, `viewBox` clipping).

## Historical 23-Benchmark Comparison (`cktir v3.0.0 builtin` vs `cktir-flow v0.4.0`)

For the current comparison, see the [shared connectivity checks and routing measurements](docs/sar12-routing-and-compatibility-plan.md#4-quantitative-acceptance-dashboard). The older scores below use compiler-specific formulas.

| Benchmark / Suite | `cktir builtin` | `cktir-flow` (`v0.4.0`) | Key Improvement |
| :--- | :--- | :--- | :--- |
| `sar_adc/cdac_array_8b.ckt.json` | `score=0.0`, `ar=43.74` | `score=99.1`, `ar=2.47`, `stubs=0` | Multi-row differential matrix folding |
| `sar_adc/sar_logic_8b.ckt.json` | `score=58.2`, `ar=6.04`, `stubs=52` | `score=93.1`, `ar=1.30`, `stubs=0` | 4×8 bit-slice matrix + bus corridors + U/Z jog collapse |
| `sar_adc/sar_adc_tb.ckt.json` | `score=70.3`, `ar=5.53` | `score=92.8`, `ar=1.83`, `stubs=0` | Stimulus-left / DUT-center / load-right testbench |
| `sar_adc/sar_adc_top.ckt.json` | `score=76.6`, `stubs=7` | `score=90.6`, `ar=1.19`, `clip=0` | Inter-column pin alignment + facing-channel bus routing |
| `sar_adc/sar_seq_stage.ckt.json` | `score=64.7`, `stubs=11` | `score=90.2`, `ar=2.34`, `stubs=0` | Dual-row CMOS latch/gate clustering + 45° X-crossings |
| `analog_ip/07_beta_multiplier_ref` | `score=77.8` | `score=92.2`, `bends=9`, `stubs=0` | Direct 0/1-bend L-routing & U/Z staircase simplification |
| `analog_ip/04_folded_cascode_ota` | `score=85.3` | `score=92.9`, `vddx=0`, `clip=0` | Zero VDD label crossings & U/Z jog elimination |
| `analog_ip/05_rrio_opamp` | `score=85.4` | `score=92.5`, `vddx=0`, `clip=0` | Zero VDD label crossings & U/Z jog elimination |
| **Pillar 1 (`analog_ip`, 12)** | avg `89.03` | avg **`94.63`** (`12/12` >= 91.5) | `+5.60` avg, 100% hard gates, 0 stubs |
| **Pillar 2 (`sar_adc`, 11)** | avg `66.25` | avg **`91.57`** (`11/11` >= 87.1) | `+25.32` avg, 100% hard gates |
| **All 23 Benchmarks** | avg `78.13` | avg **`93.17`** (**`23/23` >= 85.0**) | **`+15.04` avg**, 0 clipping, 0 VDD crossings |

## License

Apache-2.0

## Roadmap & Interactive Editor Bridge

- The completed [Geometry handoff completeness & version-compat CI plan (`v0.10.0`)](docs/geometry-handoff-and-compat-ci-plan.md) completes `compile_geometry` across devices, hierarchical instances, and routed orthogonal wires (`ModuleGeometryPlan`/`PlacedSymbolPlan`), adds the pinned `cktir@5.3.0` current-pair wheel CI job, fixes the unsupported-host (`<3.8.0`) resolver check, and codifies the Host Compatibility Policy.
- The completed [Standalone SPICE-to-SVG/HTML CLI plan (`v0.9.0`)](docs/standalone-spice-cli-and-html-export-plan.md) adds the standalone `cktir-flow render` CLI (supporting direct `.sp`/`.spice`/`.cir`/`.net`/`.cdl` and `.ckt.json` inputs) and zero-CDN offline single-file HTML export (`build_static_html`).
- The completed [PyPI sync, release gate & docs hygiene plan (`v0.8.2`)](docs/pypi-sync-and-docs-hygiene-plan.md) synchronizes PyPI distribution with `cktir==4.3.2`, adds an isolated wheel smoke test to `.github/workflows/publish.yml`, and enforces packaging/docs hygiene.
- The completed [API v2 regression and paired CI plan (`v0.8.1`)](docs/api-v2-regression-plan.md) migrated all tests to `cktir.schematic.api`, verified solver discovery and the 23-page gate, and added pinned API v1/v2 host wheel CI matrix checks following the [renderer migration (`v0.8.0`)](docs/v0.8-self-contained-renderer-plan.md).
- The earlier [SAR12 routing and host compatibility plan](docs/sar12-routing-and-compatibility-plan.md) covers the 11-instance `SAR_ADC_12bit` top-level routing gate and placement/routing improvements.
- The [geometry bridge plan](docs/analog-canvas-bridge-plan.md) describes the `flow-rnl` and `flow-canvas` exporters and the clean-room boundary with the optional editor.
