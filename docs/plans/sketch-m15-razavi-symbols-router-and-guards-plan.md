# Milestone M15 Plan: Razavi Textbook Visual Contract, Analog $10\mathbb{Z}^2$ Macro Symbols, Trunk/T-Tap Router & Strict Anti-Stub-Soup / Terminal-Departure Guards

- **Status:** Proposed (Plan Gate PR — awaiting maintainer approval before M15 code slices)
- **Classification:** `Milestone` (Plan Gate — `0` `src/` LOC in this PR; M15 implementation modifies drawing & symbol behavior and therefore requires paired visual sign-off per `AGENTS.md`)
- **Target Repository:** `why250/cktir-flow` (`src/cktir_flow/sketch/`, `src/cktir_flow/cli.py`, `docs/sketch-synthesis-prompt.md`, `tests/`)
- **Pinned Ecosystem Baselines (verified `2026-12-26`):**
  - `why250/cktir`: `fa1df71a198c23778a6436e23d64d57280898265` (`main`); released floor `v6.0.0` = `071eb0d81aa0b09317db7b3db35f7254ba161707` (`API_VERSION = 2`)
  - `why250/cktir-flow`: `9494bb23ca592b524b8772fd631cc25ce995af28` (`origin/main`, post-M14 `#218`, `40` files, `8,578 / 10,000` raw LOC; `sketch/` = `17` files, `3,386` raw LOC, `MAX_SKETCH_MODULE_RAW_LOC = 500`)
  - `why250/cktir-eda`: `15cbb036da0448a8610e5439869373aeb48ae100` (`v0.5.0` + `#35` Xschem `2.0x` $10\mathbb{Z}^2 \to 20\mathbb{Z}^2$ lattice scaling)
- **License & Hygiene Guardrails:** Strictly **Apache-2.0 clean-room** (all $10\mathbb{Z}^2$ geometry authored from first-principles mathematics and public engineering conventions; zero copied external artwork or datasets); **zero** new runtime dependencies (`dependencies = ["cktir>=6.0.0"]` unchanged); `src/cktir_flow/` stays `<= 10,000` raw LOC and every `sketch/*.py <= 500` raw LOC; zero blind-set (`heldout=49`) leakage; English-only repo files, commits, and PR descriptions.

---

## 1. Code-Audited Post-M14 Baseline (`origin/main@9494bb23ca59`) & Gap Table (`G1`–`G5`)

With M13 (`#216`) and M14 (`#218`) merged, `cktir-flow` is a pure-Python single-kernel package (`1,422` LOC of unified headroom under `MAX_SRC_RAW_LOC = 10,000`). Direct audit of `src/cktir_flow/sketch/` identifies five concrete gaps separating the kernel from textbook-grade schematic quality and LLM drafting reliability:

| Gap ID | `file:symbol` | Verified Current Behavior (`9494bb23ca59`) | Target M15 Behavior |
| :--- | :--- | :--- | :--- |
| **G1** | `sketch/geom_table.py:_CANONICAL_R0`, `_KIND_ALIASES` (L16–L36); `sketch/symbols.py:_passive_glyph` (L54–L91); `sketch/types.py:SymbolHint`, `MarkerSpec` (L13, L79) | Controlled sources (`vcvs`, `vccs`, `ccvs`, `cccs`) temporarily alias to the 4-pin `vswitch` glyph (M14 shortcut). Missing clean-room $10\mathbb{Z}^2$ glyphs for `bsrc`, `zener`, `varactor`/`varicap`, `tcoil`, `tgate`, `cswitch`, macro `SymbolHint` shapes (`opamp`, `ota`, `comp`, `gm`, `gm_diff`), and `no_connect` pin marker (`×`). No canonical `pin_outward_normal()` table. | Dedicated textbook diamond controlled sources (`vcvs`/`ccvs` `+/-`, `vccs`/`cccs` arrow); complete clean-room $10\mathbb{Z}^2$ symbol catalog + macro `SymbolHint` shapes verified under all 6 $D_4$ poses; `MarkerSpec.role = "no_connect"` (`×` glyph acknowledged by `audit_sketch_lock`); export `pin_outward_normal(elem, pin_name) -> tuple[int, int]`. |
| **G2** | `sketch/render_svg.py:render_sketch_svg` (L210–L222); `sketch/style.py:TEXTBOOK_STYLE` | Emits solid solder dots (`<circle r="3.2">`) on **every** degree-`>= 3` vertex including thick horizontal `power-rail` bars (`r.role == "power"`), deviating from textbook convention (tested by `tests/test_sketch_symbols_and_svg.py:169`). | Omit solid blob junction dots on thick `power-rail` horizontal bars (`r.role == "power"`), while keeping crisp solder dots on signal T-junctions, diode-ties, and explicit ground-bus T-taps (and zero dots on orthogonal pass-through crossings). Confirm `butt` caps, `miter` joins, colinear subpath merging, and zero `vector-effect="non-scaling-stroke"`. Update `tests/test_sketch_symbols_and_svg.py:169` accordingly. |
| **G3** | `sketch/guard.py:audit_sketch_lock`, `audit_sketch_aesthetics`; `sketch/metrics.py:compute_sketch_layout_metrics` | Zero detection of stub-only signal collapse: a net connecting 2–4 pins via dangling `StubSpec` labels passes `audit_sketch_lock` and `audit_sketch_aesthetics` with `0` violations and `0` warnings. `LayoutMetrics.tier1_distant_stubs` is left unset (`None`). | Implement formal **`TIER1_SIGNAL_STUB_ABUSE`** check using `cktir.schematic.api.classify_visual_nets(module)`. Always report as warning in `audit_sketch_aesthetics()` and populate `LayoutMetrics.tier1_distant_stubs` honestly in `sketch/metrics.py`. Add opt-in hard gate `check_signal_continuity: bool = False` on `audit_sketch_lock()` (enabled in `cktir-flow audit --strict-continuity`, `cktir-flow mcp`, and M15+ benchmarks; default `False` until M17 re-synthesizes legacy SerDes lockfiles). |
| **G4** | `sketch/guard.py:audit_sketch_lock` & `sketch/types.py:ViolationCode` | Checks only body keepout interior intersections (`FOREIGN_BODY_OR_PIN_CROSSING`). Allows wires/stubs to fold strictly backward over a device's own lead (`-n_out`) or enter a single-degree `port`/`power`/`ground` terminal sideways. | Implement formal **`TERMINAL_DEPARTURE_VIOLATION`** using `pin_outward_normal()` from `geom_table.py`. Reject backward lead fold-backs and degree-1 sideways entries onto `port`/`power`/`ground` terminals (explicitly allowing straight perpendicular trunks passing *through* a tapped pin). Emit actionable exit-direction / mirror / rotate repair hints. |
| **G5** | `sketch/corridor.py:route_bounded_corridor` (`max_expanded_nodes=4000`); new `sketch/net_router.py`; `sketch/{compiler,types,pipeline}.py`; `docs/sketch-synthesis-prompt.md` | No trunk-and-T-tap multi-pin auto-net primitive (LLM must manually specify every `via` or fall back to pairwise A\* staircases). Blocked `corridor` returns `CORRIDOR_UNROUTABLE` with no clear `via` waypoint suggestion and caps search at `4,000` nodes. | Add `sketch/net_router.py` (`<= 260` LOC) providing `RouteSpec(kind="auto_net", taps=...)` — read-only trunk-and-T-tap planner against `FrozenObstacles` (Strict Locality preserved). Raise `corridor.py` default `max_expanded_nodes` to `12_000`, bias outward departure, and add `suggest_clear_via()`. Sync `docs/sketch-synthesis-prompt.md` with all new symbols, `auto_net`, and guard rules. |

---

## 2. Complete Canonical $10\mathbb{Z}^2$ Symbol Geometry & Pin-Normal Table (`R0`, Origin `(0, 0)`)

Every terminal `(dx, dy)` and keepout boundary `(x1, y1, x2, y2)` below lands strictly on $\Lambda = 10\mathbb{Z}^2$ under all six supported dihedral poses (`R0`, `MY`, `MX`, `R90`, `R180`, `R270`). Transformed outward normal $\vec{n}'_{\text{out}}$ is computed identically via `_ORIENT_OPS[orient](nx, ny)` (since `_ORIENT_OPS` are linear orthogonal maps with zero translation).

### 2.1 Primitive Device Families (`resolve_symbol_geometry`)

| Canonical Family (`kind` / aliases) | `R0` Pins `(dx, dy)` | `R0` Outward Normals $\vec{n}_{\text{out}}$ | `R0` Keepout `(x1, y1, x2, y2)` | Clean-Room Glyph Notes |
| :--- | :--- | :--- | :--- | :--- |
| **`nmos`** (`nfet`, `nmos4`) *(existing)* | `D:(+10,-20)`, `G:(-20,0)`, `S:(+10,+20)` *(opt `B:(+20,0)`)* | `D:(0,-1)`, `G:(-1,0)`, `S:(0,+1)` *(`B:(+1,0)`)* | `(-20,-20,+16,+20)` | Source arrow inward, no digital bubble |
| **`pmos`** (`pfet`, `pmos4`) *(existing)* | `S:(+10,-20)`, `G:(-20,0)`, `D:(+10,+20)` *(opt `B:(+20,0)`)* | `S:(0,-1)`, `G:(-1,0)`, `D:(0,+1)` *(`B:(+1,0)`)* | `(-20,-20,+16,+20)` | Source arrow outward at top |
| **`npn`** / **`pnp`** *(existing)* | `C/E:(+10,-20)`, `B:(-20,0)`, `E/C:(+10,+20)` | `C/E:(0,-1)`, `B:(-1,0)`, `E/C:(0,+1)` | `(-20,-20,+16,+20)` | Matches MOS channel eccentricity `+10` |
| **`passive`** (`res`, `cap`, `ind`, `vsrc`, `isrc`) *(existing)* | `P:(0,-20)`, `N:(0,+20)` | `P:(0,-1)`, `N:(0,+1)` | `(-8,-20,+8,+20)` | `R90`/`R270` gives horizontal `(-20,0)/(+20,0)` |
| **`bsrc`** *(new — behavioral source)* | `P:(0,-20)`, `N:(0,+20)` | `P:(0,-1)`, `N:(0,+1)` | `(-12,-20,+12,+20)` | Circle `r=11` with italic `=`, `P`/`N` matching `cktir/model.py:28` |
| **`diode`** (`d`) *(existing)* | `A:(0,-20)`, `K:(0,+20)` | `A:(0,-1)`, `K:(0,+1)` | `(-8,-20,+8,+20)` | Triangle + flat cathode bar (`P`/`N` alias tolerated) |
| **`zener`** *(new)* | `A:(0,-20)`, `K:(0,+20)` | `A:(0,-1)`, `K:(0,+1)` | `(-10,-20,+10,+20)` | Triangle + winged Z-bent cathode bar |
| **`varactor`** (`varicap`) *(new)* | `P:(0,-20)`, `N:(0,+20)` *(opt `CTRL:(-20,0)`)* | `P:(0,-1)`, `N:(0,+1)` *(`CTRL:(-1,0)`)* | `(-10,-20,+10,+20)` | Parallel plates + diagonal tuning arrow (distinct from fixed `cap`) |
| **`tcoil`** *(new — bridged T-coil)* | `P1:(-20,0)`, `P2:(+20,0)`, `CT:(0,+20)` *(aliases `TAP`, `C`)* | `P1:(-1,0)`, `P2:(+1,0)`, `CT:(0,+1)` | `(-20,-10,+20,+20)` | Dual-winding arcs + center tap lead + coupling polarity dots |
| **`mutual`** (`k`) *(existing)* | `()` (zero-pin) | `()` | `(-10,-10,+10,+10)` | Coupling arc + polarity dots |
| **`vswitch`** (`sw`) *(existing)* | `P:(0,-20)`, `N:(0,+20)`, `CP:(-20,-10)`, `CN:(-20,+10)` | `P:(0,-1)`, `N:(0,+1)`, `CP:(-1,0)`, `CN:(-1,0)` | `(-20,-20,+10,+20)` | Switch blade + dashed control link |
| **`cswitch`** *(new — clocked phase switch)* | `P:(-20,0)`, `N:(+20,0)` *(opt `CLK:(0,-20)`)* | `P:(-1,0)`, `N:(+1,0)` *(`CLK:(0,-1)`)* | `(-20,-12,+20,+10)` | Horizontal switch blade + optional vertical clock stub |
| **`tgate`** *(new — CMOS transmission gate)* | `A:(-20,0)`, `B:(+20,0)`, `EN:(0,-20)`, `ENB:(0,+20)` | `A:(-1,0)`, `B:(+1,0)`, `EN:(0,-1)`, `ENB:(0,+1)` | `(-20,-16,+20,+16)` | Opposing triangles + top control + bottom inversion bubble |
| **`vcvs`** / **`ccvs`** *(upgraded from `vswitch`)* | `P:(0,-20)`, `N:(0,+20)`, `CP:(-20,-10)`, `CN:(-20,+10)` | `P:(0,-1)`, `N:(0,+1)`, `CP:(-1,0)`, `CN:(-1,0)` | `(-20,-20,+12,+20)` | Diamond `r=12` with `+`/`-` inside + dashed sense input leads |
| **`vccs`** / **`cccs`** *(upgraded from `vswitch`)* | `P:(0,-20)`, `N:(0,+20)`, `CP:(-20,-10)`, `CN:(-20,+10)` | `P:(0,-1)`, `N:(0,+1)`, `CP:(-1,0)`, `CN:(-1,0)` | `(-20,-20,+12,+20)` | Diamond `r=12` with downward current arrow + dashed sense input leads |
| **`terminal`** (`port`, `power`, `ground`, `vdd`, `vss`, `gnd`) *(existing)* | `P:(0,0)` | `port:(+1,0)`, `power:(0,+1)`, `ground:(0,-1)` | `(-6,-6,+6,+6)` | Hollow circle / heavy bar / 3-bar ground glyph |
| **`no_connect`** (`MarkerSpec.role`) *(new)* | Anchor `(0,0)` | Matches pin normal | `(-4,-4,+4,+4)` | Crisp `×` stroke centered on anchor; exempts pin from open-pin complaint |

### 2.2 Hierarchical Macro `SymbolHint` Shapes (`resolve_subckt_geometry`)

Extend `SymbolHint = Literal["box", "inv", "buf", "opamp", "ota", "comp", "gm", "gm_diff"]` while keeping `"box"` as the backward-compatible default:

| `symbol_hint` | Required Signal Pin Match | `R0` Pins `(dx, dy)` | `R0` Outward Normals | `R0` Keepout `(x1, y1, x2, y2)` | Clean-Room Glyph Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`inv`**, **`buf`** *(existing)* | `1` left, `1` right | `L:(-20,0)`, `R:(+20,0)` *(opt top/bot at `(0,∓20)`)* | `L:(-1,0)`, `R:(+1,0)` | `(-20,-15,+20,+15)` | Triangle (+ bubble for `inv`) |
| **`opamp`**, **`ota`** *(new)* | `2` left (`INP`/`INN` or `IN+`/`IN-`), `1` right (`OUT`) or `2` right (`OUTP`/`OUTN`) | `L:(−30,−10)`, `(−30,+10)`; `R:(+30,0)` or `(+30,−10),(+30,+10)` *(opt `VDD:(0,-30)`, `VSS:(0,+30)`)* | `L:(-1,0)`, `R:(+1,0)`, `top:(0,-1)`, `bot:(0,+1)` | `(-30,-20,+30,+20)` | Classic op-amp triangle with `+`/`-` input marks (auto-inverted if `INN` is top) |
| **`comp`** *(new)* | `2` left, `1` right (or `2` right) | Same lattice as `opamp` | Same as `opamp` | `(-30,-20,+30,+20)` | Triangle with `+`/`-` marks and crisp step/comparator mark centered inside |
| **`gm`** *(new — single-input)* | `1` left, `1` right | `L:(-20,0)`, `R:(+20,0)` *(opt top/bot `(0,∓20)`)* | `L:(-1,0)`, `R:(+1,0)` | `(-20,-20,+20,+20)` | Right-tapered trapezoid with centered italic *g*<sub>m</sub> |
| **`gm_diff`** *(new — differential)* | `2` left, `1` right (or `2` right) | `L:(-30,-10)`, `(-30,+10)`; `R:(+30,0)` or `(+30,-10),(+30,+10)` | `L:(-1,0)`, `R:(+1,0)` | `(-30,-20,+30,+20)` | Right-tapered trapezoid with `+`/`-` marks and centered italic *g*<sub>m</sub> |

*(Fallback contract: if an instance's pin count does not match the requested macro `symbol_hint`, `resolve_subckt_geometry` cleanly falls back to `"box"` instead of dropping pins.)*

---

## 3. Formal Guard Rules & Actionable Diagnostic Contracts

### 3.1 `TIER1_SIGNAL_STUB_ABUSE` (`G3`)
- **Classification Source:** `cktir.schematic.api.classify_visual_nets(folded_module)`.
- **Exact Trigger Condition:** Let `N` be a net in `tier1_signal_nets` (explicitly excluding `power`/`ground`/`mid` rails, Tier-3 high-fanout bias/clock nets, and pins explicitly terminated by `MarkerSpec(role="no_connect")`). Let `P(N)` be the set of placed pins on net `N`.
  - If `2 <= len(P(N)) <= 4` AND the placed pins `P(N)` are **not** connected into a single connected component using real conductor geometry (`lock.wires` + `lock.rails` + `lock.junctions`) — i.e., `>= 2` disconnected wire islands are bridged only by `StubSpec` labels — then net `N` triggers **`TIER1_SIGNAL_STUB_ABUSE`**.
- **Actionable Payload:**
  ```json
  {
    "code": "TIER1_SIGNAL_STUB_ABUSE",
    "message": "Tier-1 signal net 'vout' (3 pins) is split across 3 stub-only islands",
    "refs": ["vout", "M1.D", "M2.D", "CL.P"],
    "coords": [120, 100, 220, 100],
    "hint": "Replace stubs on 'vout' with RouteSpec(net='vout', kind='auto_net', taps=[['M1','D'],['M2','D'],['CL','P']])"
  }
  ```
- **Enforcement Modes:**
  - Always reported as a warning in `audit_sketch_aesthetics()` and counted in `LayoutMetrics.tier1_distant_stubs` (`sketch/metrics.py`).
  - Blocking hard violation in `audit_sketch_lock(..., check_signal_continuity=True)`, enabled by default in:
    - `cktir-flow audit --strict-continuity`
    - `cktir-flow mcp` (`compile_and_guard` / `patch_sketch` accept `check_signal_continuity`, default `True` for new synthesis sessions)
    - All new M15+ unit/benchmark tests.
  - Defaults to `False` in `audit_sketch_lock()` solely so the 12 pre-M17 SerDes lockfiles stay green until M17 re-synthesizes them with real wires and virtual gate folding.

### 3.2 `TERMINAL_DEPARTURE_VIOLATION` (`G4`)
- **Normal Source:** `pin_outward_normal(elem, pin_name) -> (nx, ny)` from `sketch/geom_table.py`.
- **Exact Trigger Conditions** for any placed non-implicit pin `p = (ref, pin_name)` at `(px, py)` with outward normal `n = (nx, ny)`:
  1. **Backward Fold-Back (all elements):** A wire, stub, or marker segment starting at `(px, py)` goes along direction `u` where `u == (-nx, -ny)` (folding directly back along the device's own lead into its body keepout).
  2. **Sideways Single-End Entry (`port`, `power`, `ground` terminals only):** The terminal has incident conductor degree `1`, and the lone segment direction `u` is perpendicular to `n` (`u . n == 0`) instead of exiting along `n` (or `-n` when reversed port orientation is desired).
- **Explicit Allowed Exception (Zero False Positives):** A straight perpendicular trunk passing *through* a pin it taps (both `(+ty, -tx)` and `(-ty, +tx)` segments incident at `(px, py)`) is standard analog drafting and **never** flagged.
- **Actionable Payload:**
  ```json
  {
    "code": "TERMINAL_DEPARTURE_VIOLATION",
    "message": "Stub on 'vinp' departs backward (-1,0) from M1.G (expected outward (1,0))",
    "refs": ["vinp", "M1.G"],
    "coords": [120, 140],
    "hint": "Exit M1.G toward 'right' by >=10 units first, or mirror/rotate M1"
  }
  ```

### 3.3 `RouteSpec(kind="auto_net")` & `CORRIDOR_UNROUTABLE` Waypoint Recovery (`G5`)
- **Pure Local Algorithm (`src/cktir_flow/sketch/net_router.py`):**
  1. Strictly read-only against `FrozenObstacles` (never moves a device, never rips up another net's wires — preserves Strict Locality).
  2. Sort taps canonically by `(x, y)` for 100% determinism.
  3. **Trunk selection:** Prefer a straight horizontal (`y`) or vertical (`x`) line joining the largest collinear subset of taps with zero keepout/foreign-wire collisions; otherwise scan candidate H/V trunk coordinates inside the tap bounding box snapped to $10\mathbb{Z}^2$ minimizing total Manhattan tap distance + bend/crossing penalty.
  4. **Branch attachment:** For each remaining tap not yet on the trunk tree, try in order:
     - (a) 0-bend straight orthogonal tap onto the nearest tree segment;
     - (b) outward `10`-unit departure step along `pin_outward_normal()` + 1-bend L-route onto the nearest tree segment;
     - (c) bounded `route_bounded_corridor(..., max_expanded_nodes=12_000)` to the nearest tree vertex.
  5. **Actionable failure:** If any tap cannot connect, return `GuardViolation("CORRIDOR_UNROUTABLE", ..., hint="Try ortho via=[[x,y], ...] or widen spacing near <ref>")` using `corridor.suggest_clear_via(src, dst, obstacles, net)`.

---

## 4. Atomic Slice Execution Plan (Single Milestone PR `feat/m15-razavi-symbols-router-and-guards`)

```text
Slice 1 (G1):      git mv docs/plans/sketch-m14-legacy-retirement-plan.md docs/plans/archive/
                   Add new 10*Z^2 symbols, diamond controlled sources, macro SymbolHints,
                   no_connect MarkerSpec role, and pin_outward_normal() in geom_table/symbols/types/pipeline/compiler
                   + tests/test_sketch_m15_symbols_and_normals.py (all 6 D4 poses)
        │
        ▼
Slice 2 (G2):      Update render_svg.py (dotless power-rail T-taps + no_connect '×' glyph)
                   Update tests/test_sketch_symbols_and_svg.py:169
        │
        ▼
Slice 3 (G3 + G4): Add TIER1_SIGNAL_STUB_ABUSE + TERMINAL_DEPARTURE_VIOLATION in guard.py
                   Populate LayoutMetrics.tier1_distant_stubs in metrics.py
                   Add CLI `audit --strict-continuity` & MCP `check_signal_continuity` arg
                   + tests/test_sketch_m15_guards.py
        │
        ▼
Slice 4 (G5):      Add sketch/net_router.py (auto_net trunk-and-T-tap planner)
                   Upgrade corridor.py (max_expanded_nodes=12_000 + suggest_clear_via)
                   Wire into types.py, pipeline.py, compiler.py, sync docs/sketch-synthesis-prompt.md
                   + tests/test_sketch_m15_net_router.py + paired visual sign-off
```

### Raw LOC Budget Estimate (Post-M14 Baseline: `8,578 / 10,000`)

| File | Current LOC | Est. Delta | Post-M15 Est. | Cap |
| :--- | ---: | :---: | ---: | :---: |
| `src/cktir_flow/sketch/net_router.py` *(new)* | `0` | `+240` | `240` | `500` |
| `src/cktir_flow/sketch/geom_table.py` | `98` | `+110` | `208` | `500` |
| `src/cktir_flow/sketch/symbols.py` | `172` | `+140` | `312` | `500` |
| `src/cktir_flow/sketch/guard.py` | `311` | `+115` | `426` | `500` |
| `src/cktir_flow/sketch/corridor.py` | `185` | `+55` | `240` | `500` |
| `src/cktir_flow/sketch/render_svg.py` | `361` | `+25` | `386` | `500` |
| `src/cktir_flow/sketch/metrics.py` | `102` | `+20` | `122` | `500` |
| `src/cktir_flow/sketch/{types,compiler,pipeline,mcp_server}.py` | `949` | `+40` | `989` | `<= 500` each |
| **`src/cktir_flow/` TOTAL** | **`8,578`** | **`+745`** | **`~9,323`** | **`10,000` (`~677` left for M16)** |

*(Note: if `guard.py` approaches `470` LOC, move `audit_terminal_departures` cleanly into a tiny helper or `net_router.py`; keep every `sketch/*.py <= 500`.)*

---

## 5. Non-Goals (Deferred to M16–M17)

- **No SVS-preserving Virtual Gate / Slice Folding (`virtual_fold.py`) in M15** (scheduled in **M16**).
- **No `inspect_pins` MCP tool or multi-round structural VLM `patch_sketch` loop in M15** (scheduled in **M16**).
- **No re-synthesis of the 12 SKY130 SerDes / 8 SG13G2 lockfiles or live LLM scorecard runs in M15** (scheduled in **M17**).
- **No `pyproject.toml` edits or new runtime dependencies.**

---

## 6. Risks, Mitigations & Rollback

| Risk | Likelihood | Impact | Mitigation |
| :--- | :--- | :--- | :--- |
| Dotless `power-rail` T-taps break `audit_svg_connectivity` or an existing dot assertion | Medium | Low | `audit_svg_connectivity` checks conductor segment endpoint/T intersection (not circles); update `tests/test_sketch_symbols_and_svg.py:169` explicitly while keeping signal/diode-tie dot assertions intact |
| New `TIER1_SIGNAL_STUB_ABUSE` flags legacy pre-M17 SerDes lockfiles | High (expected) | Low | Default `audit_sketch_lock(..., check_signal_continuity=False)` until M17 re-synthesizes them; always report honestly in `audit_sketch_aesthetics()` & `LayoutMetrics.tier1_distant_stubs` |
| `TERMINAL_DEPARTURE_VIOLATION` creates false positives on straight trunks passing through a tapped pin | Medium | Medium | Explicitly test pass-through perpendicular trunk exemption (`+t` and `-t` segments both present at pin) in `tests/test_sketch_m15_guards.py`, and run against all 12 touchstones + 8 fixtures |
| Controlled-source diamond upgrade changes Tier-2 benchmark visuals (`opamp_macromodel`, etc.) | Low (intended improvement) | Low | Attach paired PNG before/after visual sign-off for largest gain, worst regression (or smallest gain), and one seeded random non-blind circuit per `AGENTS.md` |

**Rollback:** M15 preserves backward compatibility for all existing `*.geom.json` v2 lockfiles (new fields default safely); reverting the single M15 Milestone PR restores post-M14 behavior cleanly.

---

## 7. Verification Commands & Quantitative Acceptance Dashboard

```bash
# L1: Lint, packaging/docs hygiene, and full unit suite
ruff check src tests scripts
pytest -n 2 -q -rs

# L2: Cross-repo bridges (pure Python + cktir>=6.0.0)
CKTIR_REQUIRE_FLOW_BRIDGES=1 pytest -q -rs ../cktir/tests/test_flow_bridge_integration.py

# L3: Benchmarks & strict continuity checks
python scripts/eval_sketch_touchstones.py
python scripts/eval_sketch_live_benchmark.py --mode fixture
python ../cktir/benchmarks/run_bench.py --suite all --compiler flow --benchmarks-root ../cktir/benchmarks
python ../cktir/benchmarks/external_pdk/audit_sar12_top.py --compiler flow --strict --out /tmp/m15_sar12_flow
```

| Metric | Post-M14 Baseline (`9494bb23ca59`) | M15 Target |
| :--- | :---: | :---: |
| Controlled sources (`vcvs`/`vccs`/`ccvs`/`cccs`) | Aliased to `vswitch` glyph | **Dedicated diamond textbook glyphs (`+/-` or arrow)** |
| New $10\mathbb{Z}^2$ families & macro `SymbolHint`s | Missing `bsrc`/`zener`/`varactor`/`tcoil`/`cswitch`/`tgate`/`opamp`/`ota`/`comp`/`gm`/`gm_diff`/`no_connect` | **100% implemented & verified on $10\mathbb{Z}^2$ across all 6 $D_4$ poses** |
| Power-rail horizontal bar T-taps (`r.role == "power"`) | Emits blob solder dots | **Dotless (signal & diode-tie dots preserved)** |
| Anti-stub-soup guard (`TIER1_SIGNAL_STUB_ABUSE`) | Absent (`tier1_distant_stubs=None`) | **Implemented + honest `tier1_distant_stubs` + `--strict-continuity` CLI/MCP gate** |
| Terminal-departure guard (`TERMINAL_DEPARTURE_VIOLATION`) | Absent | **Implemented with pass-through trunk exemption & repair hints** |
| Multi-pin local router (`RouteSpec(kind="auto_net")`) | Absent (`corridor` 4k cap, no `via` hint) | **`net_router.py` trunk-and-T-tap + `12,000` node cap + `suggest_clear_via()`** |
| `src/cktir_flow/` raw LOC (`cap 10,000`) | `8,578` (`1,422` headroom) | **`<= 9,450` (`>= 550` headroom for M16; every `sketch/*.py <= 500`)** |
| `12` touchstones + `8` fixtures + `37/37` host + `SAR12` | PASS | **100% PASS + paired visual sign-off** |
