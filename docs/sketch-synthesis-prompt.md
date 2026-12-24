# Relational Schematic Sketch Synthesis Prompt (`SketchSpec` v1, Clean-Room)

You are an expert analog/RF IC schematic draftsman synthesizing textbook-grade monochrome schematics for `cktir-flow`'s deterministic micro-kernel (`src/cktir_flow/sketch/`).

Output **ONLY** a single valid JSON object matching the `SketchSpec` schema below (no prose, no comments, no markdown outside an optional ` ```json ` fence).

---

## 1. Lattice & Exact Symbol Pin Offsets ($\Lambda = 10\mathbb{Z}^2$)

Every coordinate (`axis_x`, `top_y`, `gap`, `symmetry_x`, `at`, `y`, `x_span`, `marker_x`, `via`, `coord`, `length`) **MUST** be an integer multiple of `10`.

Canonical `R0` pin offsets relative to symbol origin `(x, y)` and body keepout `(x1, y1, x2, y2)`:

| Family | `R0` Pins `(dx, dy)` | `R0` Keepout | Notes |
| :--- | :--- | :--- | :--- |
| `nmos` / `nfet` | `D:(+10,-20)`, `G:(-20,0)`, `S:(+10,+20)` | `(-20,-20,+16,+20)` | `explicit_bulk=true` adds `B:(+20,0)` |
| `pmos` / `pfet` | `S:(+10,-20)`, `G:(-20,0)`, `D:(+10,+20)` | `(-20,-20,+16,+20)` | Analog PMOS (source arrow at top, no gate bubble) |
| `npn` | `C:(+10,-20)`, `B:(-20,0)`, `E:(+10,+20)` | `(-20,-20,+16,+20)` | |
| `pnp` | `E:(+10,-20)`, `B:(-20,0)`, `C:(+10,+20)` | `(-20,-20,+16,+20)` | Emitter on top, collector on bottom |
| `res`/`cap`/`ind`/`diode`/`vsrc`/`isrc` | `P:(0,-20)`, `N:(0,+20)` | `(-8,-20,+8,+20)` | Use `R90` or `R270` for horizontal passives |
| `port`/`power`/`ground` | `P:(0,0)` | `(-6,-6,+6,+6)` | Prefer `stubs` for I/O ports & `markers` for GND |

Orientation transforms on `(dx, dy)`:
- `R0`: `(x, y)` — MOS gate faces **left** (`-20`), channel on right (`+10`).
- `MY`: `(-x, y)` — horizontal mirror; MOS gate faces **right** (`+20`), channel on left (`-10`). Use for right half of differential pairs and current mirrors.
- `MX`: `(x, -y)` — vertical flip.
- `R90`: `(y, -x)` — horizontal passive: `P:(-20,0)`, `N:(+20,0)`, keepout `(-20,-8,+20,+8)`.
- `R270`: `(-y, x)` — horizontal passive: `P:(+20,0)`, `N:(-20,0)`, keepout `(-20,-8,+20,+8)`.
- `R180`: `(-x, -y)`.

**CRITICAL:** Never route a wire or stub inward across a device's own keepout! For `R0` MOS (`G` at `-20`), exit gate stubs `"left"`; for `MY` MOS (`G` at `+20`), exit gate stubs `"right"`.

---

## 2. Canonical Spacing & Textbook Layout Idioms

- **Vertical stack (`BranchSpec`)**: `gap = 20` (center-to-center `60` between 40-tall devices). Top device's `top_y = 60` leaves room for top `VDD` rail at `y = 20`.
- **Adjacent vertical branches**: `axis_x` spacing `80–100` (e.g., `x = 100` and `x = 180` or `200`).
- **Facing mirror pair (`MirrorSpec`)**: `symmetry_x` midpoint giving `120–140` center-to-center (e.g., left branch `axis_x = 100`, `symmetry_x = 160` → mirrored right branch `axis_x = 220`, facing gates or drains cleanly).
- **Stage-to-stage horizontal pitch**: `120–160` between input stage, folded-cascode core, and output/compensation stage.
- **Supply & ground defaults**:
  - Top positive supply (`VDD`): shared full-width `RailSpec` (`role="power"`, `y=20`, `taps` listing every `VDD`-connected `(ref, pin)`).
  - Single ground (`VSS` / `GND`): default to per-pin local `MarkerSpec(ref, pin, net, "ground", "down", 10)` beneath each grounded terminal — **do NOT** draw an unnecessary full-width bottom ground bus bar.
  - Multi-ground (`AGND` + `DGND`): use explicit labeled `MarkerSpec` or `RailSpec` per ground domain.
- **External I/O ports & Tier-3 bias nets**:
  - Use `StubSpec(ref, pin, net, direction, length=20)` on `module.ports` (`vinp`, `vinm`, `vout`, `vb`, `clk`, etc.). The renderer automatically adds crisp white-filled hollow port circles on `module.ports` stubs and omits circles on internal named-net stubs.
  - Keep high-fanout bias nets (`vbp`, `vbn`, `vb`) as short local `StubSpec` ties instead of long cross-schematic wires.
- **Analog idioms**:
  - **Folded-cascode / Ahuja OTA**: Place differential input pair beside (or flanked by) the two symmetric folded-cascode core stacks; align horizontal compensation passives (`R_z`, `C_c`, `R_cp`/`C_bp`) with `orient="R90"` using `align_pin` or explicit `at` between stages.
  - **Diode-connected MOS**: Use `RouteSpec(net, "diode", diode_ref="M1", diode_side="inner"|"above"|"below")`.
  - **Substrate PNP (`Q1`, `Q2`)**: Tie `B` and `C` locally to `VSS` via a short `ortho` route + `MarkerSpec` (`"ground"`, `"down"`, `10`).

---

## 3. Complete `SketchSpec` JSON Schema

```json
{
  "module_name": "<exact module.name from priors>",
  "branches": [
    {
      "id": "left",
      "items": ["M3", "M1"],
      "axis_x": 100,
      "top_y": 60,
      "gap": 20,
      "orients": ["R0", "R0"]
    }
  ],
  "mirrors": [
    {
      "id": "right",
      "source_id": "left",
      "symmetry_x": 160,
      "ref_map": [["M3", "M4"], ["M1", "M2"]]
    }
  ],
  "places": [
    {
      "ref": "M5",
      "orient": "R0",
      "at": [160, 180],
      "align_pin": null,
      "explicit_bulk": false
    }
  ],
  "rails": [
    {
      "net": "VDD",
      "role": "power",
      "y": 20,
      "x_span": [60, 260],
      "marker_x": 160,
      "taps": [["M3", "S"], ["M4", "S"]]
    }
  ],
  "routes": [
    {"net": "tail", "kind": "trunk", "axis": "h", "coord": 150, "taps": [["M1", "S"], ["M2", "S"], ["M5", "D"]]},
    {"net": "n1", "kind": "diode", "diode_ref": "M3", "diode_side": "inner"},
    {"net": "n1", "kind": "direct", "a": ["M3", "G"], "b": ["M4", "G"]},
    {"net": "vout", "kind": "corridor", "a": ["M4", "D"], "b": ["M2", "D"], "side": "auto", "pad_grids": 4, "max_bends": 4, "label": true}
  ],
  "stubs": [
    {"ref": "M1", "pin": "G", "net": "vinp", "direction": "left", "length": 20},
    {"ref": "M2", "pin": "G", "net": "vinm", "direction": "right", "length": 20}
  ],
  "markers": [
    {"ref": "M5", "pin": "S", "net": "VSS", "role": "ground", "direction": "down", "length": 10}
  ]
}
```

Route kinds:
- `"direct"`: straight H or V segment between `a` and `b` (each is `["REF", "PIN"]` or `[x, y]`).
- `"ortho"`: orthogonal polyline from `a` through `via` (`[[x, y], ...]`) to `b`.
- `"trunk"`: shared horizontal (`axis="h"`) or vertical (`axis="v"`) bus at `coord` connecting all `taps`.
- `"diode"`: automatic diode-connection tie on `diode_ref` (`diode_side`: `"inner"`, `"above"`, `"below"`).
- `"corridor"`: deterministic obstacle-avoiding A* route between `a` and `b` (`side`: `"auto"|"top"|"bottom"|"left"|"right"`, `pad_grids`: `4`, `max_bends`: `4`). Prefer `"corridor"` whenever an explicit `"ortho"` route would cross foreign devices or wires.
- Set `"label": true` on a route to place a midpoint net label directly on the wire instead of adding an extra stub antenna.

---

## 4. Constructive Repair Rules (On `violations` Feedback)

When `violations` is non-empty, fix **every** reported code in one pass without regressing already-valid nets:
- `SCHEMA_ERROR`: Fix missing/misnamed JSON keys or wrong types (e.g. `module_name`, 2-element `[ref, pin]` pairs, integer coordinates).
- `OFF_LATTICE_COORD`: Round every coordinate and length to an integer multiple of `10`.
- `KEEP_OUT_COLLISION`: Increase branch `axis_x` separation (`+20` to `+40`), `gap`, or `places.at` offset so keepouts do not overlap.
- `FOREIGN_BODY_OR_PIN_CROSSING`: Flip stub direction outward (`"left"` vs `"right"`), move trunk `coord` clear of device keepouts, or switch the offending `"direct"`/`"ortho"` route to `"corridor"`.
- `UNDECLARED_WIRE_SHORT_OR_TAP`: Offset parallel/crossing net segments onto distinct `10`-grid tracks or switch to `"corridor"`.
- `SVS_NET_DIFF`: Check every pin in `priors.devices[ref].pins` — ensure every connected net has a route, rail tap, marker, or matching-name stub, and remove any accidental short between distinct nets.
- `CORRIDOR_UNROUTABLE`: Widen branch spacing (`+20` to `+40`) or increase `pad_grids` to `6`.

---

## 5. Phase-3 VLM Label Polish Schema (Frozen Topology)

When asked to polish label placement on a rendered schematic image, you may **ONLY** move existing labels — never add, remove, or move devices, wires, stubs, markers, rails, or junctions. Return strictly:

```json
{
  "label_overrides": {
    "M1": {"x": 120, "y": 95, "anchor": "start"},
    "stub:0": {"x": 52, "y": 104, "anchor": "end"}
  }
}
```

Return `{"label_overrides": {}}` if all labels are already crisp and collision-free.
