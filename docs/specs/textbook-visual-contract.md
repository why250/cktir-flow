# Textbook Visual Contract (`textbook-v1`)

Status: `accepted`

Owners: `src/cktir_flow/sketch/{style,types,symbols,labels,compiler,guard,render_svg}.py`, `tests/test_sketch*.py`, `cktir/src/cktir/schematic/_audit.py`

Clean-room visual, typographic, interface, and zero-trust audit parity contract for `cktir-flow`'s relational schematic sketch micro-kernel (`Lambda = 10·Z^2`).

## 1. Provenance and Clean-Room Boundary

- **License & Clean-Room Rule**: `cktir-flow` and `cktir` are licensed under `Apache-2.0`. This contract adopts general analog IC textbook drafting conventions (high-contrast monochrome ink, clear stroke hierarchy, bold italic mathematical identifiers, analog-only PMOS source arrows, and contract-first verification) in clean-room form. Zero code, path coordinates, or symbol bytes may be copied or derived from `AGPL-3.0` or `CC BY-SA 4.0` sources.
- **Single Source of Visual Truth**: `src/cktir_flow/sketch/style.py` (`TEXTBOOK_STYLE`) owns all visual tokens (colors, stroke widths, linecaps, linejoins, miter limit, junction dot radius, font family, font size, font weight, subscript metrics, and character advance widths). `symbols.py`, `labels.py`, and `render_svg.py` must not hardcode visual constants.
- **No Benchmark Special Cases**: Every rule here is topology- and role-general. No circuit ID, module name, or corpus-specific coordinate/label hack is permitted (enforced by `test_anti_patch_guardrails_no_benchmark_special_cases`).

## 2. Grid, Construction, and Conductor Geometry

- **Terminal Lattice (`10·Z^2`)**: All symbol pin anchors, wire vertices, stub endpoints, junction centers, and local power/ground marker origins lie strictly on integer multiples of `GRID_STEP = 10`. Internal symbol geometry (MOS gate oxide spacing, arrows, ground bars) may use sub-unit decimals.
- **Canonical Analog Family Bodies**: Each device family (`nmos`/`pmos`, `npn`/`pnp`, `res`/`cap`/`ind`/`diode`/`vsrc`/`isrc`, `port`, `power`, `ground`) defines one canonical local-space body.
  - **Analog PMOS Rule**: PMOS uses the analog textbook inward-pointing source arrow on the top source leg and **no** digital gate inversion bubble.
  - Orientation transforms (`R0`, `MY`, `MX`, `R90`, `R180`, `R270`) never alter pin semantics.
- **Continuous Conductor Runs**: Colinear overlapping or abutting orthogonal segments on the same net are coalesced into minimal spans and emitted as a single `<path>` per net so adjoining segments leave no rendering seams.
- **Scaling**: Geometry and stroke widths scale together. Never emit `vector-effect="non-scaling-stroke"`.

## 3. Style Profile (`textbook-v1`)

| Visual Role | Token (`StyleProfile`) | Value | Notes |
| :--- | :--- | :--- | :--- |
| Canvas / Ink | `bg` / `fg` | `#ffffff` / `#000000` | High-contrast monochrome; no decorative colors or drop shadows |
| Line Cap / Join | `linecap` / `linejoin` / `miterlimit` | `butt` / `miter` / `4` | Crisp textbook corners; never `stroke-linecap="round"` |
| Conductors & Leads | `stroke_wire` | `1.6` | Wires, net stubs, MOS/BJT/passive terminal leads, rail tap drops |
| Symbol Emphasis | `stroke_body` | `2.4` | MOS gate/channel bars, capacitor plates, BJT base bar |
| Passive & Port Outlines | `stroke_passive` | `1.6` | Resistor zigzag, inductor arcs, diode, sources, port circles |
| Supply Bus & Bar | `stroke_power_bar` | `3.2` | Full horizontal `VDD` bus bar and local `VDD` cap bar |
| Ground Marker Bars | `stroke_ground` | `2.6` | Three descending horizontal ground bars |
| Confirmed Branch Dot | `junction_radius` | `3.5` | Filled `#000000` circle |
| Identifier Typography | `font_family` / `font_size` / `font_weight` | `DejaVu Sans, Helvetica Neue, Helvetica, Arial, sans-serif` / `14.5` / `700` | Bold italic stem + bold upright subscript (`sub_scale=0.74`, `sub_dy=3.6`) |
| Passive Value Sublabel | `value_font_size` / `value_fg` | `12.5` / `#000000` | Bold upright value stacked directly below passive device label |

## 4. Interface Symbols, Power/Ground Markers, and Node Semantics

### 4.1 Semantic Presentation Table

| Object | SVG Class | Presentation | Connectivity Semantics |
| :--- | :--- | :--- | :--- |
| External Port | `port` | Hollow circle (`r=3.2`, white fill, `stroke_passive`) + label | Explicit external interface anchored at `(x, y)` |
| Confirmed Branch | — | Solid dot (`r=3.5`, black fill) | Emitted only at same-net orthogonal degree `>= 3`; never at bends, crossings, or valid bus-rail contacts |
| Full-Width Bus Rail | `power-rail` / `rail ground` | Bold horizontal bus (`stroke_power_bar`) + tap drops (`stroke_wire`) + `<text data-net>` | Shared horizontal supply/ground rail (`RailSpec`) |
| Local Pin Marker | `power-flag` / `ground-flag` | Short pin lead + `VDD` bar or 3-bar `GND` symbol (see §4.2 for label rule) | Per-pin local supply/ground tie (`MarkerSpec`), eliminating long cross-schematic vertical drop wires |
| Route Midpoint Label | — (in `<g class="labels">`) | Bold italic net label anchored along a continuous wired route (`RouteSpec.label=True`) | Human readability annotation on an already-connected wire; eliminates unnecessary stub antennas |
| Named Net Stub / Port Stub | `net-stub` | Short orthogonal stub + `<text data-net>`; if `net in module.ports`, adds hollow circle (`class="port-terminal"`, `r=port_radius`, white fill, `stroke_passive`) at tip `(tx, ty)` | Visually distinguishes external module I/O ports from internal named net ties while preserving `data-net` audit parity |

### 4.2 Supply Bus vs. Local Ground Default & Label Policy (Option B)

- **Default Rail vs. Marker Convention**: Top supply rails (`VDD`) default to a shared full-width bold horizontal bus (`RailSpec(..., role="power")`), reserving local `power-flag` markers for isolated interior taps. Ground (`VSS`/`GND`) defaults to per-pin local 3-bar markers (`MarkerSpec(..., role="ground")`) directly beneath grounded terminals rather than drawing an unnecessary full-width bottom bus bar.

- **Single-Ground Designs**: When a module has strictly one ground rail (verified by `cktir.motifs.classify_rails(module)`), local `<g class="ground-flag">` markers emit only the crisp 3-bar ground symbol anchored at `(ax, ay)` with **zero** repeated text labels. `cktir.schematic.audit_svg_connectivity` binds unmarked `<g class="ground-flag">` groups to the module's sole ground rail unambiguously.
- **Multi-Ground Designs & Power Flags**: When a module has two or more ground rails (e.g., `AGND` + `DGND`), or for any `<g class="power-flag">`, every marker carries a visible `<text data-net="<net>">` placed by the unified label collision solver (`labels.py`). Hidden or transparent `<text>` (`opacity="0"`, `display="none"`, white fill) is strictly forbidden.

## 5. Renderer-Invariant Typography and Subscript Grammar

### 5.1 Renderer-Invariant Subscript Positioning

- **Forbidden Pattern**: Never emit `<text text-anchor="end|middle">` containing `<tspan dy="...">` children. `cairosvg` anchors each `<tspan>` independently to `x`, causing vertical character stacking on right- and center-aligned labels.
- **Required Pattern**: `style.py` measures bold stem and subscript widths using a calibrated sans-serif advance table, computes the left start coordinate `x0` for `start` / `middle` / `end` anchors, and emits left-anchored (`text-anchor="start"`) bold SVG text positioned explicitly (`x0` for italic stem, `x0 + stem_w + gap` and `dy="3.6"` for upright subscript). This renders identically across Chrome, Inkscape, and `cairosvg`, while keeping `<text>` recursive `.itertext()` intact for `cktir._audit.py:_vis_label`.

### 5.2 Identifier Splitting (`split_math_identifier`)

- **`device` role**: Strip a leading SPICE subcircuit prefix `X`/`x` when followed by an alphabetic character, then apply in order:
  1. Explicit underscore: split on first `_`, strip remaining `_` in subscript (`M_bias` → `M` + `bias`).
  2. Single-letter canonical device class (`M`, `Q`, `R`, `C`, `L`, `D`, `V`, `I`) followed by 1+ characters: split first letter as stem and remainder as subscript (`XMBC` → `M` + `BC`, `XM3C` → `M` + `3C`, `XMT` → `M` + `T`, `CC` → `C` + `C`, `CBB` → `C` + `BB`, `RCP` → `R` + `CP`).
  3. General alphanumeric fallback: `^([A-Za-z]+)([0-9].*)$`.
- **`net`, `port`, `power` roles**: Preserve the **Character-Preservation Invariant** verbatim: `raw.replace("_", "") == (stem + subscript).replace("_", "")` (`vinp` → `v` + `inp`, `vbp` → `v` + `bp`, `VDD` → `V` + `DD`).

## 6. Unified Label Collision Solver & Passive Values

- `labels.py:solve_cohort_labels` is the **sole** placer for all label roles: `device`, `port`, `rail`, `marker`, `stub`, and `route`.
- Passive devices (`res`, `cap`, `ind`) with a primary value parameter reserve vertical height in their bounding box so the stacked 2-line block (`C_C` / `3.3pF`, `R_CP` / `10kΩ`) avoids wires, keepouts, and neighboring labels.
- All roles score candidate slots against the same obstacle set: wire segments, stub segments, marker leads, symbol keepout boxes, marker/rail glyph boxes, junction dot boxes, and already-placed label bounding boxes.

## 7. Constructive-to-SVG Audit Parity & Geometry Guard Invariant

- **Parity Contract**: For every `Module` and `SketchGeometryLock`,
  $$\text{audit\_sketch\_lock}(\text{module}, \text{lock}) = () \implies \text{audit\_svg\_connectivity}(\text{render\_sketch\_svg}(\text{module}, \text{lock}), \text{module}).\text{passed} = \text{True}.$$
- **Full Conductor Keepout Guard**: `guard.py` enforces `FOREIGN_BODY_OR_PIN_CROSSING` and `UNDECLARED_WIRE_SHORT_OR_TAP` uniformly across all wires, stubs, and marker leads. Boundary pins on device keepouts do **not** exempt segments that travel inward through the device's open interior; only pins strictly inside a keepout (such as a centered `port` terminal) are exempted.

## 8. Failure Behavior and Verification Gates

- Off-lattice coordinates, keepout collisions, foreign/inward body or pin crossings, undeclared wire shorts, SVS net diffs, or `audit_svg_connectivity` failures block acceptance.
- Regression suite enforces:
  1. `MAX_SKETCH_RAW_LOC <= 2_000` and `<= 400` raw LOC/module (`tests/test_packaging_hygiene.py`); legacy bucket `+0` LOC.
  2. Static SVG contract checks: `stroke-linecap="butt"`, `stroke-linejoin="miter"`, bold sans-serif typography, analog PMOS without digital gate bubble, zero `<text text-anchor="end|middle">` + `<tspan dy>`, and single-ground unmarked `ground-flag`.
  3. Zero label-to-label and label-to-wire/symbol collisions on touchstone circuits.
  4. Visual raster verification via `cairosvg` on `ahuja_ota` (`9gywtcdpjz`).
