# Analog Canvas Protocol Compliance & Bus Corridor Headroom Plan (`v0.13.0 -> v0.13.1`)

> **Baseline:** `main@92f98b0` (`v0.13.0`, live on PyPI; `50` Python files in `src/cktir_flow/`, `9,927` non-blank/non-comment SLOC / `11,241` raw lines; `0` files over `600` raw lines, largest file `src/cktir_flow/layer_c/bus_corridor.py` at `593` raw / `526` SLOC; `ruff check src tests` `0` errors; `pytest -q` `114 passed`; paired host `why250/cktir` `main@c1311a4` `v5.4.1`).
> **Objective:** Close the two verified protocol-conformance gaps between `cktir-flow v0.13.0` and `analog-canvas`'s real open import specifications (`eda-source-v3` JSON Schema: `107 -> 0` validation errors; RNL 0.4 syntax alignment) while restoring comfortable line-count headroom on `layer_c/bus_corridor.py`, keeping 100% Apache-2.0 clean-room separation and zero regression across all 23 benchmarks.
> **Related Docs:** [`docs/rendering-themes-viewer-and-canvas-interop-plan.md`](rendering-themes-viewer-and-canvas-interop-plan.md) · [`docs/analog-canvas-bridge-plan.md`](analog-canvas-bridge-plan.md).

## 1. Code-Audited Gaps

| ID | Gap Area | Current Code Evidence (`file:symbol`) | Target Production Standard |
|---|---|---|---|
| **G1** | `export_eda_source_v3` fails real `eda-source-v3.schema.json` (`107` errors on `01_five_t_ota`) | `src/cktir_flow/export/canvas_json.py:export_eda_source_v3` (`L286`) & `_orient_to_transform` (`L272`) omit required circuit keys (`instanceGroups`, `sourceGeometry`, `extractionDiagnostics`), emit `mirrorX` instead of `mirror` in `sourceTransform`, and emit `ref`/`cellName`/`kind`/`pins(dict)` on instances instead of schema-required `id`, `reference`, `deviceClass`, `sourceTarget`, `sourceInvocationKind`, and `pins[{pinName, sourcePinName, netId, sourcePoint}]`. | Emit a strictly schema-compliant `analog-canvas-eda-source-v3` payload (`0` `jsonschema` Draft-2020-12 errors on `01_five_t_ota`, `cdac_array_8b`, and hierarchical `sar_adc_top`), preserving deterministic ordering and `netId` referential integrity. |
| **G2** | `export_snapshot_rnl` (`dialect="rnl04"`) diverges from strict RNL 0.4 grammar in 4 places | `src/cktir_flow/export/rnl.py:_collect_net_terminals` (`L77`), `_emit_rnl04_cell` (`L92`), and `export_snapshot_rnl` (`L110`) emit (1) unquoted `@ORIENT(R0)`/`@ORIENT(MY)`, (2) raw pixel coordinates `@PLACE(199, 223)` instead of logical grid units, (3) symbolic pin names `#M1:D` instead of SPICE positional indices `#M1:1`/`#M1:2`/`#M1:3`, and (4) full-net `@WIRE` on power/ground rails instead of `@ADD-TO $SUPPLY_NET_SET` / `$SUPPLY` / `$GROUND` rail attachments. | Emit strict RNL 0.4 syntax: quoted `@ORIENT("R0")`/`@ORIENT("MY")`, logical grid coordinates (`round(px / GRID_UNIT)`), SPICE positional pin indices per device kind, and `$SUPPLY_NET_SET` / `$SUPPLY` / `$GROUND` rail attachments while keeping `import_spice_file` + `check_svs` 100% equivalent and preserving `dialect="legacy"`. |
| **G3** | `bus_corridor.py` has only `7` raw lines of headroom under the `600`-line guardrail | `src/cktir_flow/layer_c/bus_corridor.py` is `593` raw lines (`526` SLOC); `route_port_bundles` (`L406–L593`, `~188` lines) is self-contained and only shares `_find_clear_vertical_x` / `_validate_candidate_segments`. | Extract `route_port_bundles` into `src/cktir_flow/layer_c/port_bundles.py` (re-exported from `bus_corridor.py` for zero caller churn), reducing `bus_corridor.py` to `~415` raw lines (`<= 370` SLOC) and max file size repo-wide to `<= 555` raw lines. |

## 2. Execution Matrix (Dependencies, Risk & Budget)

| PR | Target Version | Fixes | Depends On | Parallelizable With | Est. Runtime SLOC | Test SLOC | Risk | CI Impact |
|---|---|---|---|---|---:|---:|---|---|
| **P1** | `v0.13.1` | G1, G2, G3 | None | Independent | `+140` (net after split) | `+120` | Low | `< 3s` |

*(Can be landed as a single focused patch PR `v0.13.1`, or split into `P1a` [G1+G2] and `P1b` [G3] if preferred.)*

## 3. Detailed Specifications

### G1: Strict `analog-canvas-eda-source-v3` Serializer (`export/canvas_json.py`)
- **Target File:** `src/cktir_flow/export/canvas_json.py` (keep `<= 480` raw lines; extract `export_eda_source_v3` to `src/cktir_flow/export/eda_source_v3.py` if total exceeds `450` raw lines, re-exporting from `canvas_json.py` and `export/__init__.py`).
- **Schema Contract:**
  - Top-level: `{"schema": "analog-canvas-eda-source-v3", "circuits": [...]}` (strictly matching top-level schema keys).
  - Each `circuit` entry includes all 8 required properties:
    - `cellName`, `sourceDocumentId`
    - `nets`: `[{"id": ..., "name": ..., "netlistName": ..., "scope": "local" | "global", "aliases": []}]`
    - `ports`: `[{"id": ..., "name": ..., "direction": "input" | "output" | "inout", "sourceDirection": ..., "members": [{"id": ..., "name": ..., "netId": ...}]}]`
    - `instances`: `[{"id": ..., "reference": ..., "deviceClass": ..., "sourceTarget": ..., "sourceInvocationKind": "primitive" | "subcircuit", "sourcePosition": {"x": int, "y": int}, "sourceTransform": {"rotation": int, "mirror": "none" | "x" | "y"}, "pins": [{"pinName": ..., "sourcePinName": ..., "netId": ..., "sourcePoint": {"x": int, "y": int}}], ...}]`
    - `instanceGroups`: `[]` (or motif groups when applicable)
    - `sourceGeometry`: `{"wires": [...], "junctions": [], "labels": []}` (cleanly populated from orthogonal routed segments with `netId`)
    - `extractionDiagnostics`: `[]`
- **Risk & Mitigation:** Add a clean-room structural contract test in `tests/test_export_canvas_json.py` verifying every required key, `netId` referential integrity, and—when `jsonschema` and the optional local schema fixture are present—`0` Draft-2020-12 schema validation errors.

### G2: Strict RNL 0.4 Dialect Alignment (`export/rnl.py`)
- **Target File:** `src/cktir_flow/export/rnl.py` (`<= 260` raw lines).
- **Interface & Syntax Contract:**
  - Keep `export_snapshot_rnl(design, *, solver="flow", include_wires=True, invert_y=True, dialect="rnl04", grid_scale=GRID_UNIT, config=None) -> str` backward-compatible.
  - Quoted orientations: `@ORIENT("R0")` / `@ORIENT("MY")` (omit redundant `@ORIENT("R0")` or emit consistently quoted).
  - Logical grid placement: `gx = round(nx / grid_scale)`, `gy = round(ny / grid_scale)`.
  - SPICE positional pin indices via deterministic device-kind pin order table (`nmos`/`pmos`: `D->1, G->2, S->3, B->4`; `res`/`cap`/`ind`/`diode`/`vsrc`/`isrc`: `P/A/+ -> 1, N/K/- -> 2`; `npn`/`pnp`: `C->1, B->2, E->3`; `subckt`: positional port index).
  - Power/ground rails: emit `&<rail> @ADD-TO $SUPPLY_NET_SET;` for power rails and `$SUPPLY`/`$GROUND` local attachment statements rather than monolithic full-net rail wires.
- **Risk & Mitigation:** Retain `import_spice_file` + `check_svs` (`equivalent is True`) round-trip regression across both flat (`01_five_t_ota`) and hierarchical (`sar_adc_top`) benchmarks.

### G3: `bus_corridor.py` Headroom Refactor (`layer_c/`)
- **Target Files:** `src/cktir_flow/layer_c/bus_corridor.py` (`593 -> ~415` raw lines) + new `src/cktir_flow/layer_c/port_bundles.py` (`~205` raw lines).
- **Compatibility:** Re-export `route_port_bundles` from `bus_corridor.py` so existing imports in `layer_b/p6_closure.py` and tests require zero changes; verify byte-identical SVG output across all 23 benchmarks.

## 4. Non-Goals & Compatibility Guardrails
- **Clean-Room Apache-2.0 Boundary:** Zero code, schema file, or symbol asset copied from AGPL-3.0 `analog-canvas`; `cktir-flow` remains 100% Apache-2.0 with zero new runtime dependencies.
- **Zero Benchmark Regression:** `23/23` hard gates pass, `23/23 >= 85.0`, byte-identical SVG outputs, and `0` files over `600` raw lines (max file `<= 555` raw lines).

## 5. Verification Commands & Acceptance Dashboard

```bash
ruff check src tests
pytest -q
python3 -c 'from pathlib import Path; bad=[(str(p), len(p.read_text().splitlines())) for p in Path("src/cktir_flow").rglob("*.py") if len(p.read_text().splitlines())>560]; assert not bad, bad; print("All <= 560 raw lines")'
cktir-flow render ../cktir/benchmarks/analog_ip/01_five_t_ota.ckt.json --rnl /tmp/ota_v0131.rnl.sp --eda-source /tmp/ota_v0131.eda.json --strict
```

| Metric | Baseline (`v0.13.0`) | Target (`v0.13.1`) |
|---|---|---|
| `eda-source-v3.schema.json` validation errors (`01_five_t_ota`) | `107` | **`0`** |
| RNL 0.4 grammar conformance (quoted orient, grid coords, pin indices, rail set) | 4 mismatches | **4/4 compliant + SVS equivalent** |
| Largest file in `src/cktir_flow/` (`raw` / `SLOC`) | `bus_corridor.py` (`593` / `526`) | **`<= 555` raw (`<= 480` SLOC)** |
| Test & lint gates | `114 passed`, `ruff` 0 errors | **`>= 122 passed`, `23/23 >= 85.0`, `ruff` 0 errors** |
