# cktir-flow

Official heavy deterministic schematic compiler plugin for [CktIR](https://github.com/why250/cktir) (`cktir>=3.0.0`).

`cktir-flow` compiles coordinate-free `cktir.model.Module` graphs (50–300+ device analog and mixed-signal pages) into publication-grade, zero-trust-audited SVG schematics via a four-layer decoupled architecture.

## Installation

```bash
pip install cktir-flow
```

For local development alongside a checkout of `cktir`:

```bash
pip install -e /path/to/cktir
pip install -e ".[dev]"
```

Verify plugin auto-discovery via `entry_points`:

```bash
cktir info
# Registered schematic compilers: builtin, flow
```

## Usage

```bash
# Render any .ckt.json file with the flow compiler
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
- `"default"` / `"flow"`: Full deterministic flow pipeline (L-BFGS-B + slot refinement + `highspy` MILP jog elimination + negotiated A\* routing).
- `"milp"`: Forces `highspy` MILP vertical alignment (fails fast if `highspy` is unavailable).
- `"fast"`: Skips MILP and runs deterministic slot alignment + negotiated A\* routing.

## Four-Layer Architecture

1. **Layer A (`cktir_flow.layer_a`) — Well-Formed Geometric Box IR & Group Separation**
   - Discrete integer grid $\Lambda = 20 \cdot \mathbb{Z}^2$ (`GRID_UNIT = 20`).
   - Explicit keepout boxes, outward pin normals, and eccentric conducting-channel `axis_anchor` alignment for MOSFET/BJT stacks.
   - Strict separation between geometric orientation group $D_4$ (pin-to-net bindings invariant) and electrical pin-swap group (permitted only on ideal symmetric 2-terminal passives).
2. **Layer B (`cktir_flow.layer_b`) — 7-Stage Immutable Pipeline (`P1 -> P7`)**
   - Monotonic `PassSnapshot` evolution: canonical ordering & symmetry-safe Tarjan SCC feedback cuts (`P1`), symmetry axes & `hints.flow` (`P2`), passive quotient boxing & multi-row array folding (`P3`), causal DAG column assignment & 45° X-crossings (`P4`), local shunts & substrate ties (`P5`), feedback corridor closure & full-extrema `viewBox` (`P6`), and 3-tier collision-free annotation (`P7`).
3. **Layer C (`cktir_flow.layer_c`) — Discrete Optimization & Negotiated Routing**
   - L-BFGS-B continuous prior + zero-regression constrained slot search ($K \le 8$).
   - Deterministic `highspy` MILP vertical jog elimination bounded by `NODE_LIMIT = 800` (never wall-clock time) with locked MOSFET Y coordinates.
   - State-aware orthogonal A\* `(gx, gy, incoming_dir)` with multi-pass congestion rip-up & reroute and multi-instance bus corridors.
4. **Layer D (`cktir_flow.layer_d`) — 8-Dimensional Zero-Defect Scoring & 3-Tier Asymmetric Gating**
   - Non-negative defect rates (`wire`, `align`, `flow`, `power`, `struct`, `space`, `text`, `conv`) where zero defects = 100.0.
   - Zero-floor hard gates (opens, shorts, overlaps, label/VDD text crossings, inverted devices above VDD, floating ports, `viewBox` clipping).

## License

Apache-2.0
