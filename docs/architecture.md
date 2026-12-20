# cktir-flow Architecture

`cktir-flow` compiles coordinate-free `cktir.model.Module` graphs and SPICE netlists into deterministic, zero-trust-audited SVG schematics and multi-EDA geometry plans through four strictly decoupled layers.

## Layer A — Geometric Box IR & Device Catalog (`src/cktir_flow/layer_a/`)

- **Integer Grid**: All coordinates snap to $\Lambda = 20 \cdot \mathbb{Z}^2$ (`GRID_UNIT = 20`).
- **Device Catalog (`device_catalog.py`)**: Single source of truth for active/passive device classification, conducting pins, eccentric `axis_anchor` offsets for MOSFET/BJT stacks, default symbol IDs, and SPICE pin ordering across renderers and exporters.
- **Symbol Rendering & Pose Contract (`primitives.py`, `symbols.py`, `box.py`)**: `SymbolRender` carries explicit pose metadata (`cx`, `cy`, `flip_x`, `horizontal`, `swap_pn`) and is updated exclusively through `rerender_symbol()`, keeping geometric orientation ($D_4$) strictly separated from electrical pin swaps (allowed only on ideal symmetric 2-terminal passives).
- **Themes & Subcircuit Blocks (`themes.py`, `subckt.py`)**: Supports `classic`, `paper`, `dark`, and `xschem` themes, plus deterministic hierarchical block geometry (`compute_subckt_geometry`).

## Layer B — 7-Stage Immutable Pipeline (`src/cktir_flow/layer_b/`)

The pipeline evolves an immutable `PassSnapshot` (`snapshot.py`) monotonically from `P1` to `P7`:

1. **P1 (`p1_topology.py`)**: Canonical ordering, rail classification, and symmetry-safe Tarjan SCC feedback edge cuts.
2. **P2 (`p2_symmetry.py`)**: Differential-pair / mirror symmetry axes and `hints.flow` propagation.
3. **P3 (`p3_boxing.py`)**: Passive quotient boxing, parallel-finger folding, and multi-row differential array folding.
4. **P4 (`p4_placement.py`, `p4_semantic.py`, `p4_hierarchy.py`, `p4_cmos_comb.py`, `p4_orient.py`)**: Causal DAG / CMOS combinational / hierarchical / `semantic-layout-plan-v1..v3` placement with declarative `density` presets, progressive override legalizer, and orientation optimization.
5. **P5 (`p5_shunts.py`)**: Local shunts and substrate ties.
6. **P6 (`p6_closure.py`, `p6_svg_emit.py`)**: Feedback corridor closure, VDD-label-safe routing, port-badge placement, and SVG wire emission.
7. **P7 (`p7_annotate.py`)**: Single-pass SVG assembly (`_build_svg`), label collision reflow, and in-place header score patching (`_patch_header_score`).

Shared netlist/geometry queries live in `layer_b/netlist_query.py`, and coordinate-free semantic plan parsing/serialization/rulebooks live in `semantic_plan.py`, `semantic_plan_io.py`, and `rulebook.py`.

## Layer C — Discrete Optimization & Negotiated Routing (`src/cktir_flow/layer_c/`)

- **Placement Refinement (`grid_placer.py`, `slot_actions.py`, `milp_align.py`, `vpsc.py`)**: Constrained 2D slot refinement, VPSC overlap legalization, and deterministic `highspy` MILP vertical jog elimination bounded by `mip_max_nodes` (never wall-clock time).
- **Acyclic Orthogonal Routing (`ortho_geom.py`, `ortho_router.py`, `astar.py`, `stubs.py`, `bus_corridor.py`, `port_bundles.py`, `route_polish.py`, `router.py`)**: Unified segment-clearance geometry engine (`ortho_geom.py`), state-aware orthogonal A\* with congestion rip-up & reroute, 0/1-bend direct polish, and trunk-and-branch bus corridors.

## Layer D — Single-Parse Scene, Scoring & Audits (`src/cktir_flow/layer_d/`)

- **Single-Parse Scene (`scene.py`)**: `parse_schematic_svg_once(svg) -> ParsedSchematicScene` parses the SVG DOM once (including `<tspan>` elements, affine `<g transform>` matrices, unified text bounding boxes, and structured wire/rail/device elements).
- **Zero-Defect Scoring & Audits (`scorer.py`, `defects.py`, `visual_audit.py`, `routing_aesthetics.py`, `micro_geometry_audit.py`, `orientation_audit.py`, `semantic_audit.py`, `golden_metrics.py`)**: Evaluates 8 orthogonal defect dimensions (`wire`, `align`, `flow`, `power`, `struct`, `space`, `text`, `conv`) and hard gates (opens, shorts, overlaps, clipping, VDD crossings) without redundant XML parsing.

## Historical Plans

Milestone design plans from `v0.8` through `v0.32+` are archived under [`docs/plans/archive/`](plans/archive/). The canonical LLM semantic-plan prompt contract lives at [`docs/semantic-layout-plan-prompt.md`](semantic-layout-plan-prompt.md).
