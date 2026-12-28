# Large Mixed-Signal $10\mathbb{Z}^2$ Sketch Authoring Playbook (Apache-2.0)

Practical patterns distilled from authoring **19 textbook-readable SKY130A 5 Gb/s SerDes core schematics** (6 to 112 devices, 0 `audit_sketch_lock` violations, zero `auto_sketch` fallback).

---

## 1. Pin Outward Direction Reference (`10*Z^2` Lattice)

Always align `MarkerSpec` and `StubSpec` directions with the pin's outward normal (and keep `length` a multiple of `10`: `10`, `20`, or `30` to avoid `OFF_LATTICE_COORD`).

### MOSFETs (`nmos` / `pmos`)
| Orientation | `G` (Gate) | NMOS `D` / `S` | PMOS `S` / `D` | Typical Use |
| :---: | :---: | :---: | :---: | :--- |
| `R0` | `left` | `D: up`, `S: down` | `S: up`, `D: down` | Left half of differential pair / standard inverter |
| `MY` | `right` | `D: up`, `S: down` | `S: up`, `D: down` | Right half of mirrored differential pair / cross-coupled latch |
| `R90` | `down` | `D: left`, `S: right` | `S: left`, `D: right` | Horizontal pass transistor (gate pointing down) |
| `R270` | `up` | `D: right`, `S: left` | `S: right`, `D: left` | Horizontal pass transistor (gate pointing up) |

> **Horizontal CMOS Transmission Gate Tip**: Because NMOS and PMOS swap `D`/`S` in `R90` vs `R270`, verify which side each terminal lands on before pairing a horizontal PMOS + NMOS switch. When both devices share the same left/right signal nets (e.g., an equalizer or pass gate), matching their `D`/`S` sides eliminates unnecessary cross-overs between the two transistors.

### Two-Terminal Passives (`res`, `cap`, `ind`)
| Orientation | `P` / `1` | `N` / `2` |
| :---: | :---: | :---: |
| `R0` | `up` | `down` |
| `R180` | `down` | `up` |
| `R90` | `left` | `right` |
| `R270` | `right` | `left` |

### Generic Standard Cell Subckts (`sky130_fd_sc_hd__*`)
- `vdd` / `vpwr` exits `up`; `vss` / `vgnd` exits `down`.
- Without an explicit `SubcktPinLayout`, all signal pins (`P1..P9`) exit `left` under `R0` and `right` under `MY`.
- **Recommended pattern**: Stack cascaded stdcells vertically in columns with `orient="R0"` and `dy >= 180` (200 preferred) so all inter-stage wires share an unobstructed left routing channel without brushing adjacent `vdd`/`vss` markers.

---

## 2. High-Fanout Nets & `TIER1_SIGNAL_STUB_ABUSE` Guard

- `audit_sketch_lock()` flags `TIER1_SIGNAL_STUB_ABUSE` whenever a signal net with **`2 <= len(pins) <= 4`** is broken into stub-only islands instead of wired.
- **Rule of thumb for 40–120 device sheets**:
  - **`2 <= fanout <= 4`**: Always route continuously (`RouteSpec(kind="auto_net", ...)` or explicit `kind="trunk"` / `kind="ortho"`).
  - **`fanout >= 5`** (e.g., global clocks, mode enables, bias voltages, multi-bit DAC control buses): Use clean named local `StubSpec`s (`length=20`) with `show_port_circle=True` on one primary anchor if the net is a module port.
  - **1-pin / external port nets**: Attach a single `StubSpec(..., show_port_circle=True)` so `MISSING_PORT_TERMINAL` never triggers.

---

## 3. Multi-Zone Floorplanning for Large Sheets (`>= 40` Devices)

1. **Partition by signal flow into horizontal rows / functional zones** (leaving `120–160` grid units of open corridor between rows):
   - *Example (`pfd_5g_prog_pdk`, 112 devs)*: Row 1 = UP DFF, Row 2 = DN DFF, Row 3a = Reset NAND + 3-stage delay chain, Row 3b = 4:1 T-Gate mux, Row 4 = 2-to-4 delay select decoder.
   - *Example (`sspd_5g_pdk`, 66 devs + 24 stdcells)*: Row 1 = RF pre-amps + AC-coupled buffers + samplers, Row 2 = sampling OTA + pulser switches + dummy buffer, Row 3 = 3 vertical stdcell columns (Control FSM, Pulser Clock, Sample Clock).
2. **Use explicit `RouteSpec(kind="trunk")` or `kind="ortho"` for cross-zone 2–4 pin buses**:
   - Don't let `auto_net` hunt across 1,000+ grid units with `pad_grids=12, max_bends=8` — keep `pad_grids=6, max_bends=6` for local auto-routing, and place long 2–4 pin control nets (`ref`, `ref_b`, `sspd_active`, `pul`, `pul_b`) on dedicated 10-grid tracks inside the inter-row corridors.
3. **Avoid `vdd`/`vss` marker collisions**:
   - Leave at least `180–200` vertical grid units between stacked rows of stdcells or transistors so horizontal corridor tracks stay clear of `±10` power/ground marker T-bars.
4. **Always inspect rendered 1400px+ PNGs**:
   - Passing `audit_sketch_lock` with `0` violations guarantees electrical SVS and geometric hygiene; a quick visual contact-sheet pass catches readability/symmetry opportunities (e.g., mirroring differential loads, aligning bypass T-gates above decoder inverters).
