# cktir-flow CLI & Export Formats

`cktir-flow` provides both a standalone CLI (`cktir-flow`) and entry-point plugins for the host `cktir` CLI (`cktir render --compiler flow`, `cktir materialize --layout-compiler flow`).

## Standalone CLI (`cktir-flow render`)

Compile a SPICE netlist (`.sp`, `.spice`, `.cir`, `.net`, `.cdl`) or `.ckt.json` design in a **single root compilation** while sharing the compiled `PassSnapshot` across all requested outputs:

```bash
# Render SVG + offline interactive HTML viewer with strict hard-gate enforcement
cktir-flow render path/to/netlist.sp -o out.svg --html out.html --strict

# Render SVG + RNL 0.4 + Analog Canvas EDA source v3 in one pass
cktir-flow render path/to/circuit.ckt.json \
  --theme paper --no-header \
  -o out.svg --rnl out.rnl.sp --eda-source out.eda.json --strict

# Recursive hierarchical HTML viewer with per-module sidecar plans
cktir-flow render top.sp --recursive --plan-dir ./plans --html top.html --strict --json
```

### Key Flags

| Flag | Description |
| :--- | :--- |
| `--solver {flow,default,grid,milp,fast}` | Placement/routing solver mode (`flow` runs full slot refinement + `highspy` MILP + negotiated routing; `fast` skips MILP). |
| `--theme {classic,paper,dark,xschem}` | SVG color and styling theme. |
| `--no-header` | Omit the schematic title/score header banner (`minimal_frame=True`). |
| `--plan PATH` / `--plan-dir DIR` | Explicit `semantic-layout-plan-v1..v3` JSON sidecar or directory of `<module>.plan.json` files (sibling `<stem>.plan.json` is auto-discovered unless `--no-auto-plan` is passed). |
| `--no-auto-plan` | Disable automatic sibling `<stem>.plan.json` sidecar discovery. |
| `--use-cktir-semantics` | Opt in to seeding an anchor-free partial `semantic-layout-plan-v3` (`placements: []`) from fresh `Module.semantics` whenever no explicit `--plan` / sidecar applies (propagated across root, `--recursive --html`, `--rnl`, and `--eda-source*` submodule compilations). |
| `--strict-plan` | Fail with structured JSON diagnostics if the semantic plan violates schema or coverage rules. |
| `--export-plan PATH` | Export the compiled schematic baseline as a round-trippable `semantic-layout-plan-v3` JSON file. |
| `--strict` | Exit non-zero if any Layer D hard gate fails. |
| `--module NAME` | Select a specific subcircuit cell for rendering or `--eda-source` export. |
| `--eda-source PATH` / `--eda-source-dir DIR` | Export single-cell or batch per-cell `analog-canvas-eda-source-v3` JSON files. |
| `--rnl PATH` | Export strict RNL 0.4 annotated SPICE netlist. |
| `--html PATH` / `--recursive` | Emit a 100% offline, zero-CDN interactive single-file HTML viewer (with hierarchical drill-down when `--recursive` is enabled). |
| `--dc-op PATH` / `--instance PREFIX` | Overlay DC operating-point voltages/currents (optionally scoped to one hierarchical instance prefix). |
| `--json` | Emit machine-readable compilation metrics and paths to stdout. |

## Export Backends & Python API

- **Offline Interactive HTML (`cktir_flow.export.build_static_html`)**: Zero-CDN single-file HTML viewer sharing pan/zoom and `[data-net]` click highlighting (`cktir_flow.viewer_js`) with the local workbench (`cktir_flow.viewer`).
- **Portable Canvas JSON (`FlowCanvasJsonBackend` / `export_snapshot_canvas_json`)**: Deterministic JSON bundle of cell components, pins, ports, nets, and orthogonal wire routes with configurable `symbol_map` and `invert_y`.
- **Analog Canvas EDA Source v3 (`export_eda_source_v3`)**: Schema-compliant `analog-canvas-eda-source-v3` exporter supporting `precompiled=` snapshots and `module_name=` cell selection.
- **RNL 0.4 (`FlowRnlBackend` / `export_snapshot_rnl`)**: Strict RNL 0.4 (`@PLACE`, quoted `@ORIENT`, positional SPICE pin indices, `$SUPPLY`/`$GROUND` attachments) and optional `dialect="legacy"` mode, preserving full SPICE SVS round-trip equivalence.
- **Geometry Handoff (`FlowSchematicCompiler.compile_geometry`)**: Returns `ModuleGeometryPlan(geometry_plan_version=1)` (with optional zero-coordinate `use_cktir_semantics` kwarg; legacy ordinal `semantic_plan`/`strict_semantic_plan` retired in M3) consumed by external EDA backends such as `cktir-eda` (KiCad, Xschem, LTspice).

## Stdio MCP Server (`cktir-flow mcp`)

Run `cktir-flow mcp` to start the zero-dependency JSON-RPC 2.0 stdio server (`protocolVersion: "2024-11-05"`) exposing `load_circuit`, `compile_and_guard`, `move_labels`, `render_svg`, `save_lockfile`, and `get_prompt_contract`.
