# cktir-flow CLI & Export Formats

`cktir-flow` provides both a standalone CLI (`cktir-flow`) and entry-point plugins for the host `cktir` CLI (`cktir render --compiler flow`, `cktir materialize --layout-compiler flow`).

## Standalone CLI (`cktir-flow render`)

Compile a SPICE netlist (`.sp`, `.spice`, `.cir`, `.net`, `.cdl`) or `.ckt.json` design in a **single root compilation** on the $\Lambda = 10\mathbb{Z}^2$ kernel while sharing the compiled `SketchGeometryLock` / `ModuleGeometryPlan v2` across all requested outputs:

```bash
# Render SVG + offline interactive HTML viewer with strict hard-gate enforcement
cktir-flow render path/to/netlist.sp -o out.svg --html out.html --strict

# Render SVG + RNL 0.4 + Analog Canvas EDA source v3 in one pass
cktir-flow render path/to/circuit.ckt.json \
  --theme paper --no-header \
  -o out.svg --rnl out.rnl.sp --eda-source out.eda.json --strict

# Recursive hierarchical HTML viewer seeded from fresh cktir Module.semantics
cktir-flow render top.sp --recursive --use-cktir-semantics --html top.html --strict --json

# Compile a relational sketch spec (10*Z^2), save lockfile, or fast re-render from lockfile
cktir-flow render dut.ckt.json --sketch dut.sketch.json --save-lock dut.geom.json -o dut.svg
cktir-flow render dut.ckt.json --geom dut.geom.json -o dut.svg --png dut.png

# Synthesize a relational sketch directly via packaged --llm loop (with optional PNG/PDF)
cktir-flow render dut.ckt.json --llm --save-lock dut.geom.json -o dut.svg --png dut.png --pdf dut.pdf --strict

# Audit a circuit + sidecar (or explicit --geom / --sketch) against all 4 zero-trust gates without emitting files
cktir-flow audit dut.ckt.json --fail-on-warnings --json
```

### Key Flags

| Flag | Description |
| :--- | :--- |
| `--engine {auto,sketch}` | Engine dispatch policy (`auto` = sidecar-first `.geom.json`/`.sketch.json` dispatch with deterministic `auto_sketch` fallback; `sketch` = explicit $10\mathbb{Z}^2$ sketch mode). |
| `--solver {flow,sketch,default,grid}` | Deterministic $10\mathbb{Z}^2$ solver alias (all modes dispatch onto the single kernel). |
| `--theme {classic,paper,dark,xschem}` | SVG color and styling theme across all $10\mathbb{Z}^2$ render modes (`auto`, `--sketch`, `--geom`, `--llm`). |
| `--no-header` | Omit the schematic title/score header banner (`minimal_frame=True`). |
| `--label-style {compact,verbose}` | Device label density style (`compact` textbook or `verbose` full PDK text / device parameters). |
| `--candidates {1,2,3,4}` | Retained CLI option for compatibility (single-kernel deterministic dispatch). |
| `--subckt NAME` / `--pdk {auto,sky130,gf180mcu,ihp_sg13g2}` | Target subcircuit/module name and optional PDK profile for SPICE import. |
| `--use-cktir-semantics` | Opt in to seeding zero-coordinate `SemanticHints` (`cktir_flow.semantics`) from fresh `Module.semantics` (propagated across root, `--recursive --html`, `--rnl`, and `--eda-source*` submodule compilations). |
| `--sketch PATH` / `--save-lock PATH` | Compile a relational `*.sketch.json` (`SketchSpec`) through the $10\mathbb{Z}^2$ sketch micro-kernel and optionally save the compiled `SketchGeometryLock` (`*.geom.json`). |
| `--geom PATH` | Deterministically re-render an existing `*.geom.json` sketch lockfile directly (`<20ms`). |
| `--llm` / `--vlm-polish` | Run packaged stdlib headless LLM/VLM sketch synthesis loop directly inside `cktir-flow render` (`--provider`, `--model`, `--base-url`, `--max-repairs`). |
| `--png PATH` / `--pdf PATH` | Export rasterized PNG or vector PDF via packaged `rasterize_svg` (`cairosvg` / `rsvg-convert` / `resvg` / headless Chromium). |
| `--strict` | Exit non-zero if any hard gate fails. |
| `--module NAME` | Select a specific subcircuit cell for `--eda-source` export. |
| `--eda-source PATH` / `--eda-source-dir DIR` | Export single-cell or batch per-cell `analog-canvas-eda-source-v3` JSON files (delegated to `cktir-eda` via lazy shims). |
| `--rnl PATH` | Export strict RNL 0.4 annotated SPICE netlist (delegated to `cktir-eda` via lazy shims). |
| `--html PATH` / `--recursive` | Emit a 100% offline, zero-CDN interactive single-file HTML viewer (with hierarchical drill-down when `--recursive` is enabled). |
| `--dc-op PATH` / `--instance PREFIX` | Overlay DC operating-point voltages/currents (themed `<g class="dc-op-badges">` voltage pills on $10\mathbb{Z}^2$ sketch SVGs, optionally scoped to one hierarchical instance prefix). |
| `--json` | Emit machine-readable compilation metrics and paths to stdout. |

## Export Backends & Python API

- **Offline Interactive HTML (`cktir_flow.export.build_static_html`)**: Zero-CDN single-file HTML viewer sharing pan/zoom and `[data-net]` click highlighting (`cktir_flow.viewer_js`) with the local workbench (`cktir_flow.viewer`).
- **External EDA Exporters (`why250/cktir-eda >= 0.5.0`)**: `FlowCanvasJsonBackend` / `export_snapshot_canvas_json`, `export_eda_source_v3`, and `FlowRnlBackend` / `export_snapshot_rnl` live in `why250/cktir-eda`, with lazy forwarding shims retained in `cktir_flow.export` for backward compatibility.
- **Geometry Handoff (`FlowSchematicCompiler.compile_geometry`)**: Returns `ModuleGeometryPlan(geometry_plan_version=2, grid_step=10.0)` on the $10\mathbb{Z}^2$ lattice (with optional zero-coordinate `use_cktir_semantics` kwarg) consumed by external EDA backends such as `cktir-eda` (KiCad, Xschem, LTspice).

## Stdio MCP Server (`cktir-flow mcp`) & Dual-MCP Boundary

Run `cktir-flow mcp` to start the zero-dependency JSON-RPC 2.0 stdio server (`protocolVersion: "2024-11-05"`). Tool ownership is strictly partitioned between the host and schematic-canvas servers:

| Server | Owned Tools / Scope |
| :--- | :--- |
| **`cktir mcp`** (`why250/cktir`) | Circuit IR authoring, ERC, `ngspice`/`Xyce` simulation, PVT/MC sizing, SVS, and single-shot `cktir_render_svg`. |
| **`cktir-flow mcp`** (`why250/cktir-flow`) | Stateful $10\mathbb{Z}^2$ schematic-canvas refinement only: `load_circuit`, `compile_and_guard`, `patch_sketch`, `move_labels`, `render_svg` (with optional `theme` and PNG/PDF rasterization), `save_lockfile` (with optional `theme`, `show_values`, `dc_op`, and zero-CDN `html_path`), and `get_prompt_contract`. |
