# cktir-flow Architecture

`cktir-flow` compiles coordinate-free `cktir.model.Module` graphs and SPICE netlists into deterministic, zero-trust-audited SVG schematics and multi-EDA geometry plans through four strictly decoupled layers.

## 1.4 Three-Ring In-Repo Architecture Boundary

Aligned with `why250/cktir/docs/architecture.md` Section 1.4, `src/cktir_flow/` remains a single Apache-2.0 package within the three-repository ecosystem (`why250/cktir`, `why250/cktir-flow`, `why250/cktir-eda`), while internal modules are governed in three concentric rings:

- **Ring 1 — Core Layout Engine, Semantic Protocol & Zero-Trust Verification (Active Core):** Deterministic Box IR (`layer_a/*`), compiler facade and solver plugins (`compiler.py`, `config.py`, `solvers.py`), offline SVG/HTML preview (`viewer.py`, `viewer_js.py`, `export/static_html.py`), core immutable pipeline (`layer_b/{__init__,snapshot,netlist_query,p1_topology,p2_symmetry,p3_boxing,p4_placement,p4_orient,p4_hierarchical,p4_parallel_fold,p6_*,p7_annotate,semantics_bridge,candidates}`), $10\mathbb{Z}^2$ relational sketch micro-kernel (`sketch/*`), core discrete optimization and routing (`layer_c/*`), and single-parse scene/defect verification (`layer_d/{__init__,scene,scorer*,defects,visual_audit,routing_aesthetics,micro_geometry_audit,semantic_audit,orientation_audit}`). Primary investment zone: strengthen the zero-coordinate `cktir.semantics` (`SemanticHints`) + `sketch/` relational micro-kernel -> deterministic legalization & routing -> `SVG` / `ModuleGeometryPlan` backbone rather than adding ad-hoc topology recognizers.
- **Ring 2 — Zero-Hint Topology Auto-Placer Stdlib (Scope-Frozen):** `layer_b/p4_cmos_comb.py`, `layer_b/p4_digital.py`, `layer_b/p4_arrays.py`, and side-docking (`layer_b/p4_side_dock.py`). Vertical domain-expansion freeze: `src/cktir_flow/layer_b/` accepts **zero** new topology-specific `p4_*.py` files; Ring-2 modules are maintained strictly for hard-gate correctness (`0` opens / `0` shorts / `0` overlaps / SVS parity). Complex or non-standard layout intents must be expressed declaratively via `cktir.semantics` (`SemanticHints`) or relational `SketchSpec` (`sketch/`).
- **Ring 3 — External Editor Format Bridges & Corpus Calibration Tooling (Format-Frozen & Migrated):** External EDA interchange exporters (`rnl.py`, `canvas_json.py`, `eda_source_v3.py`) have completed migration to [`why250/cktir-eda`](https://github.com/why250/cktir-eda) (`>=0.5.0`, PR `#126`), leaving only zero-breakage lazy forwarding shims in `src/cktir_flow/export/__init__.py` alongside `layer_d/golden_calibration.py`, `layer_d/golden_metrics.py`, and `scripts/*`. Format-expansion freeze: `src/cktir_flow/export/` accepts **zero** new external editor or third-party EDA exporters.

### Automated Guardrails & Weekly Loop Stopping Rule

- **Automated Hygiene Ratchets (`tests/test_packaging_hygiene.py`):** Enforces per-module raw LOC `<= 600` (`<= 560` soft cap), aggregate `src/cktir_flow/` raw LOC budget (`MAX_SRC_RAW_LOC`), and strict allowlists on `layer_b/p4_*.py` (`ALLOWED_P4_MODULES`) and `export/*.py` (`ALLOWED_EXPORT_MODULES`).
- **Autonomous Micro-Geometry Loop Stopping Rule:** Scheduled weekly micro-geometry runs may open a compiler PR **only** when triggered by a hard-gate failure (`hard_gates_passed == False`), an SVS defect, or a cross-circuit readability regression (`min_support >= 3` calibration circuits) surfaced by real end-to-end designs or `cktir.semantics` workflows. Runs finding zero qualifying regressions exit cleanly as a no-op report rather than tuning heuristic weights for fractional score gains.

## Layer A — Geometric Box IR & Device Catalog (`src/cktir_flow/layer_a/`)

- **Integer Grid**: All coordinates snap to $\Lambda = 20 \cdot \mathbb{Z}^2$ (`GRID_UNIT = 20`).
- **Device Catalog (`device_catalog.py`)**: Single source of truth for active/passive device classification, conducting pins, eccentric `axis_anchor` offsets for MOSFET/BJT stacks, default symbol IDs, and SPICE pin ordering across renderers and exporters.
- **Symbol Rendering & Pose Contract (`primitives.py`, `symbols.py`, `box.py`)**: `SymbolRender` carries explicit pose metadata (`cx`, `cy`, `flip_x`, `horizontal`, `swap_pn`) and is updated exclusively through `rerender_symbol()`, keeping geometric orientation ($D_4$) strictly separated from electrical pin swaps (allowed only on ideal symmetric 2-terminal passives).
- **Themes, Subcircuit Blocks & Folded Bus Arrays (`theme.py`, `subckt_symbol.py`, `bus.py`)**: Supports `classic`, `paper`, `dark`, and `xschem` themes, deterministic hierarchical block geometry (`compute_subckt_geometry`), and folded `DeviceArray` / `InstanceArray` / pure `PortBus` vector symbols (`fold_module_arrays`).

## Layer B — Immutable Flow Pipeline (`src/cktir_flow/layer_b/`)

The pipeline evolves an immutable `PassSnapshot` (`snapshot.py`) monotonically from `P1` to `P7`:

1. **P1 (`p1_topology.py`)**: Canonical ordering, rail classification, and symmetry-safe Tarjan SCC feedback edge cuts.
2. **P2 (`p2_symmetry.py`)**: Differential-pair / mirror symmetry axes and `hints.flow` propagation.
3. **P3 (`p3_boxing.py`)**: Passive quotient boxing, parallel-finger folding, and multi-row differential array folding.
4. **P4 (`p4_placement.py`, `p4_hierarchical.py`, `p4_cmos_comb.py`, `p4_orient.py`)**: Causal DAG / CMOS combinational / hierarchical placement with optional zero-coordinate `SemanticHints` stage-band spacing (`semantics_bridge.py`), side-docking for dummy/tap devices, and orientation optimization.
5. **P6 (`p6_closure.py`, `p6_ports.py`, `p6_tension.py`, `p6_svg_emit.py`)**: 3-tier CMOS visual net stratification (Tier-1 signal wires, Tier-2 local pin micro-tie L-hooks retaining nearest-neighbor endpoints, and Tier-3 substrate/well/clock stubs compatible with folded arrays while protecting vector bus signals), feedback corridor closure, VDD-label-safe routing, port-badge placement, and SVG wire emission.
6. **P7 (`p7_annotate.py`)**: Single-pass SVG assembly (`_build_svg`), label collision reflow, and in-place header score patching (`_patch_header_score`).

Shared netlist/geometry queries live in `layer_b/netlist_query.py`, and optional zero-coordinate `cktir.semantics` seeding (`SemanticHints`) lives in `layer_b/semantics_bridge.py`.

## Layer C — Discrete Optimization & Negotiated Routing (`src/cktir_flow/layer_c/`)

- **Placement Refinement (`grid_placer.py`, `slot_actions.py`, `milp_align.py`, `vpsc_legalize.py`)**: Constrained 2D slot refinement, VPSC overlap legalization, and deterministic `highspy` MILP vertical jog elimination bounded by `mip_max_nodes` (never wall-clock time).
- **Acyclic Orthogonal Routing (`ortho_geom.py`, `ortho_router.py`, `astar.py`, `stubs.py`, `bus_corridor.py`, `port_bundles.py`, `route_polish.py`, `router.py`)**: Unified segment-clearance geometry engine (`ortho_geom.py`), state-aware orthogonal A\* with congestion rip-up & reroute, 0/1-bend direct polish, and trunk-and-branch bus corridors.

## Layer D — Single-Parse Scene, Scoring & Audits (`src/cktir_flow/layer_d/`)

- **Single-Parse Scene (`scene.py`)**: `parse_schematic_svg_once(svg) -> ParsedSchematicScene` parses the SVG DOM once (including `<tspan>` elements, affine `<g transform>` matrices, unified text bounding boxes, and structured wire/rail/device elements).
- **Zero-Defect Scoring & Audits (`scorer.py`, `defects.py`, `visual_audit.py`, `routing_aesthetics.py`, `micro_geometry_audit.py`, `orientation_audit.py`, `semantic_audit.py`, `golden_metrics.py`)**: Evaluates 8 orthogonal defect dimensions (`wire`, `align`, `flow`, `power`, `struct`, `space`, `text`, `conv`) and hard gates (opens, shorts, overlaps, clipping, VDD crossings) without redundant XML parsing.

## Architectural Charter & Historical Plans

- **Target Next-Generation Charter (Position Paper):** [`docs/papers/relational-schematic-sketch-and-microkernel-charter.md`](papers/relational-schematic-sketch-and-microkernel-charter.md) — defines the $\Lambda = 10\mathbb{Z}^2$ exact-on-lattice symbol contract, Relational Schematic Sketch algebra ($\mathcal{T}_{\text{sketch}}$), zero-heuristic `src/cktir_flow/sketch/` micro-kernel, and bidirectional `ModuleGeometryPlan v2` lockfile (companion to `why250/cktir/docs/papers/gauge-invariant-analog-schematic-textualization.md`).
- **Plans:** Milestone design plans from `v0.8` through `v0.32+` are archived under [`docs/plans/archive/`](plans/archive/). Active architecture plans live under [`docs/plans/`](plans/). The legacy ordinal `semantic-layout-plan-v1..v3` stack has been retired (Milestone M3); `layer_b/semantics_bridge.py` provides zero-coordinate `SemanticHints` (`use_cktir_semantics=True`). The canonical relational sketch prompt contract lives at [`docs/sketch-synthesis-prompt.md`](sketch-synthesis-prompt.md).

## Milestone M3 Status (`src/cktir_flow/sketch/`)

- Supports hierarchical `module.instances` (`resolve_subckt_geometry`) and folded `DeviceArray`/`InstanceArray`/`PortBus` parity with `(f"inst:{ref}", pin)` `pin_coords` for `audit_svg_connectivity`.
- Exposes zero-dependency stdlib JSON-RPC 2.0 Stdio MCP server (`mcp_server.py`, `serve_stdio`, `cktir-flow mcp`).

## Dual-Engine (`P1–P7` vs. `sketch/`) & Dual-MCP Boundary & Convergence Policy

| Dimension | `P1–P7` Pipeline (`layer_a`–`layer_d`) | Relational Sketch Micro-Kernel (`sketch/`) |
| :--- | :--- | :--- |
| **Default Entry Points** | Zero-sidecar circuits (`--engine auto`, default) or explicit `--engine p1p7`, `--use-cktir-semantics`, `--rnl` / `--eda-source*` | Sidecar-first default (`--engine auto` when sibling `.geom.json` / `.sketch.json` exists), explicit `--engine sketch` / `--sketch` / `--geom`, `cktir-flow mcp` |
| **Coordinate Lattice** | $\Lambda = 20\mathbb{Z}^2$ (`GRID_UNIT = 20`), `ModuleGeometryPlan v1` | $\Lambda = 10\mathbb{Z}^2$ exact-on-lattice symbols, `SketchGeometryLock` (`*.geom.json`, `<20ms` re-render) |
| **Primary Role** | Zero-LLM deterministic compiler, 20-module `cktir.semantics` ratchet, and multi-EDA geometry handoff (`cktir-eda`) | LLM/agent-driven declarative relational placement (`SketchSpec`), constructive SVS guard, and iterative refinement |
| **Convergence Status (M11)** | Scope-frozen on topology heuristics (`ALLOWED_P4_MODULES`); maintained for hard-gate/SVS reliability | `ModuleGeometryPlan v2` bridge (`sketch/geom_export.py`), 4-theme + DC-OP badge + `[data-net]` + `label_style` parity (`SKETCH_THEMES`), `cktir-flow audit` CI gate, MCP offline HTML export, `0` crossings / `0` label overlaps / `0` label-wire hits / `0` missing port terminals / `0` `audit_sketch_aesthetics` warnings across `12` touchstones & `8` benchmarks |

### Dual-MCP Tool Ownership Split

| Server | Command | Owned Scope |
| :--- | :--- | :--- |
| **Host IR & Simulation MCP** | `cktir mcp` (`why250/cktir`) | Circuit IR authoring, ERC, `ngspice`/`Xyce` simulation, PVT/MC sizing, SVS, and single-shot `cktir_render_svg` |
| **Schematic Sketch MCP** | `cktir-flow mcp` (`src/cktir_flow/sketch/mcp_server.py`) | Strictly the 7 stateful schematic-canvas tools (`load_circuit`, `compile_and_guard`, `patch_sketch`, `move_labels`, `render_svg` with optional PNG/PDF rasterization, `save_lockfile`, `get_prompt_contract`) for iterative layout refinement |
