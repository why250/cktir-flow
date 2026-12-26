# Relational Schematic Sketching and Deterministic Micro-Kernel Compilation: Next-Generation Neuro-Symbolic Architecture for `cktir-flow`

> **Status:** Foundational Position Paper & Target Architectural Charter (companion to [`docs/architecture.md`](../architecture.md) and `why250/cktir/docs/papers/gauge-invariant-analog-schematic-textualization.md`)
> **Baseline Revision:** `why250/cktir-flow` `v0.28.0` (`0ead691d5f98`, `96` Python modules, `25,902` raw LOC under `MAX_SRC_RAW_LOC = 26,250`), paired with `why250/cktir` `v6.0.0` (`e74e2d008fbc`, `API_VERSION = 2`) and `why250/cktir-eda` (`v0.5.0+`).
> **Scope Note:** In accordance with `why250/cktir/docs/development-workflow.md`, every section explicitly distinguishes **implemented `v0.28.0` / `v6.0.0` baseline capabilities** (cited via exact `file:symbol` references) from **target architectural contracts** guiding the clean-room `src/cktir_flow/sketch/` micro-kernel exploration and staged retirement of `semantic-layout-plan-v1..v3`.

---

## Abstract

Automatic analog and mixed-signal IC schematic generation has remained trapped between two ceilings for decades. **Monolithic graph-drawing heuristics** (orthogonal hypergraph embedding, Sugiyama barycenter sweeps, MILP jog minimization, and congestion-negotiated maze routing—spanning `17,747` raw LOC across `layer_b/` and `layer_c/` in `cktir-flow` `v0.28.0`) deliver millisecond-scale deterministic batch execution and formal `1-WL SVS` hard-gate correctness, yet plateau aesthetically because minimum-wirelength and crossing-count objectives cannot encode circuit physics: differential cancellation, current-mirror ratioing, horizontal pole-splitting compensation axes, and deliberate visual signal-to-noise separation between forward paths and bias rails. Conversely, **ordinal slot sidecars** (`semantic-layout-plan-v1..v3` in `src/cktir_flow/layer_b/semantic_plan.py` and `p4_semantic.py`) enlist an LLM for coarse `(col, tier, flip_x)` assignment while returning concrete geometry and routing to heuristic compilation. That narrow bottleneck discards sub-pitch relative pin alignment, wire homotopy, and explicit stub partitioning while introducing non-local perturbation instability ($\Delta\text{slot} \implies \text{global reroute}$), preventing monotonic visual-feedback convergence.

This paper argues that within CktIR's four-subspace orthogonal decomposition $\mathcal{I}(\mathcal{S}) = \mathcal{E} \oplus \mathcal{M} \oplus \mathcal{T} \oplus \mathcal{G}_{\text{gauge}}$, the layout-intent subspace $\mathcal{T}$ must be reformulated from an ordinal `(col, tier)` spreadsheet into a **gauge-invariant Relational Schematic Sketch algebra ($\mathcal{T}_{\text{sketch}}$)**. Under this charter, circuit aesthetics and relational topology live inside pluggable frontends (either a fast deterministic fallback or an autonomous neuro-symbolic synthesizer), while `cktir-flow`'s core contracts to a **zero-heuristic Deterministic Schematic Micro-Kernel** executing on an **exact-on-lattice $\Lambda = 10\mathbb{Z}^2$ compact symbol system**, emitting a **bidirectional `ModuleGeometryPlan v2` lockfile (`*.geom.json`)** audited end-to-end by zero-trust geometric connectivity verification.

---

## 1. Problem Diagnosis: Information Loss and Non-Locality in `v0.28.0`

Empirical inspection of `cktir-flow` `v0.28.0` (`0ead691d5f98`) and `cktir` `v6.0.0` (`e74e2d008fbc`) isolates three structural root causes behind the quality gap between automatically compiled schematics and publication-grade textbook diagrams.

### 1.1 Off-Lattice Pin Debt in Layer A

In `src/cktir_flow/config.py:GRID_UNIT`, the base discrete lattice is defined as `GRID_UNIT = 20`. However, the baseline symbol emitters in `src/cktir_flow/layer_a/primitives.py` violate lattice alignment at every terminal:

- `draw_mosfet` places `D`/`S` at `(cx ± 16, cy ∓ 34)` and `G` at `(cx ∓ 34, cy)` (`primitives.py:46-53, 100-104`).
- `draw_two_terminal` places terminals at `(cx ± 34, cy)` or `(cx, cy ± 34)` (`primitives.py:124-125, 175-176`).

Because neither `16` nor `34` is an integer multiple of `20`, device pins intrinsically sit off-grid relative to `GRID_UNIT = 20`. Downstream stages absorb this debt via post-hoc channel alignment heuristics (`src/cktir_flow/layer_b/p4_orient.py:_align_vertical_channel_pins`) and inflated default pitches (`semantic_plan_col_pitch = 140`, `semantic_plan_row_pitch = 140` in `config.py:56-57`), depressing area utilization and lengthening inter-device wires.

### 1.2 Four Lost Degrees of Freedom in `semantic-layout-plan-v1..v3`

A complete, publication-readable analog schematic realization is determined by a five-tuple:

$$\mathcal{G} = (\text{Pose},\; \text{RelAlign},\; \text{WireHomotopy},\; \text{StubCutSet},\; \text{LabelCohorts})$$

The baseline `semantic-layout-plan-v1..v3` contract (`src/cktir_flow/layer_b/semantic_plan.py:SemanticDeviceSlot`, `src/cktir_flow/layer_b/p4_semantic.py:place_from_semantic_plan`) exposes only coarse ordinal slots `(col, tier, flip_x, horizontal)` plus optional group orders, locks, and stub lists. That compression loses four essential properties:

1. **Sub-pitch relative pin locking (`RelAlign`):** Ordinal slots cannot express two parallel differential folding tracks separated by a single grid step, nor can they lock a rotated compensation capacitor collinearly onto the exact elevation of an internal folding node.
2. **Wire homotopy and trunk structure (`WireHomotopy`):** Shared common-gate trunks, centered differential tail T-bars, and textbook local diode-connection loops (`D == G`) cannot be declared independently of generic shortest-path orthogonal A\* routing (`src/cktir_flow/layer_c/astar.py`).
3. **Intentional visual SNR partitioning (`StubCutSet`):** Separating crisp continuous signal/compensation wires from background DC bias rails requires deliberate pin-local stub placement. Relying on global distance thresholds (`signal_stub_span_threshold = 520.0`, `flat_stub_span_threshold = 960.0` in `config.py:45,70`) cuts nets by span rather than electrical role.
4. **Local perturbation stability (Lipschitz continuity):** In `src/cktir_flow/layer_b/__init__.py:_run_p4_to_p7` and `p4_semantic.py:_compute_group_col_offsets`, nudging a single slot or adding a group order can shift band offsets, trigger global pitch stepping, or alter A\* congestion rip-up order across the entire canvas. Without locality, iterative visual-feedback refinement (`scripts/vlm_refine_plan.py`) oscillates rather than converging monotonically.

### 1.3 Visual Entropy and Host Audit Coupling

Two rendering-level constraints compound layout defects on dense multi-transistor blocks:

- **Unconditional internal clutter:** `draw_mosfet` (`primitives.py:78-87`) always renders internal dashed bulk lines (`class="bulk"`) and blue `W/L` subtitles (`class="device-value"`), even when `B` connects to the default supply rail (`VDD` for PMOS, `VSS` for NMOS), adding substantial visual noise to 15–30 transistor stages.
- **Theme-coupled host SVG audit:** In `why250/cktir`, the zero-trust geometric connectivity auditor (`src/cktir/schematic/_audit.py:audit_svg_connectivity`, lines `88–125`) currently ties net-label and power-rail recognition to legacy color literals (`fill == "#ecfeff"` for stub pills and `stroke == "#dc2626"` for unified power rails) and reads flat `child.text`, which silently truncates text split across `<tspan>` mathematical subscripts.

---

## 2. Unifying with CktIR Four-Subspace Theory

CktIR's foundational paper (`why250/cktir/docs/papers/gauge-invariant-analog-schematic-textualization.md`) decomposes schematic engineering information into four orthogonal subspaces under **Pure Decoupling (Scheme A)**:

$$\mathcal{I}(\mathcal{S}) = \underbrace{\mathcal{E}}_{\text{Electrical Ontology}} \oplus \underbrace{\mathcal{M}}_{\text{Circuit Mechanism Semantics}} \oplus \underbrace{\mathcal{T}_{\text{sketch}}}_{\text{Relational Schematic Sketch}} \oplus \underbrace{\mathcal{G}_{\text{gauge}}}_{\text{Compiled Geometry Lockfile}}$$

Retiring ordinal `semantic-layout-plan-v1..v3` in favor of $\mathcal{T}_{\text{sketch}}$ sharpens each subspace boundary:

| Subspace | Artifact & Repository Owner | Content & Hard Constraint | `v0.28.0` / `v6.0.0` Status | Target Evolution |
| :--- | :--- | :--- | :--- | :--- |
| **$\mathcal{E}$** | `<module>.ckt.json` (`why250/cktir`) | Connectivity, parameters, devices, instances, `constraints.match`, `@spec`; verified by `1-WL SVS` & Merkle hash | Implemented | Unchanged |
| **$\mathcal{M}$** | `cktir-semantics/v0.2` inside `<module>.ckt.json` (`why250/cktir`) | Strictly **coordinate-free** `rails`, `blocks`, `signal_paths`, `feedback_nets`, `matching`, `intent_notes`; audited over `G_sig` (`src/cktir/semantics.py:audit_semantics`) and stratified via `VisualNetTiers` (`src/cktir/schematic/api.py:classify_visual_nets`) | Implemented | Sole semantic annotation layer; never carries coordinates or grid hints |
| **$\mathcal{T}_{\text{sketch}}$** | Sidecar `<module>.sketch.json` (or ephemeral synthesis stream, `why250/cktir-flow`) | Gauge-invariant **Relational Schematic Sketch** describing KCL branches, reflection axes, pin collinearity, trunk/homotopy routes, and explicit Tier-3 stub cuts | Baseline uses ordinal `plan.json v1..v3` (`1,623` raw LOC) | Replace `plan.json v1..v3` with $\mathcal{T}_{\text{sketch}}$ DSL |
| **$\mathcal{G}_{\text{gauge}}$** | `ModuleGeometryPlan v2` (`*.geom.json`) + SVG (`why250/cktir-flow` $\to$ `why250/cktir-eda`) | Exact $\Lambda = 10\mathbb{Z}^2$ poses, routed segments, junctions, stubs, label anchors, implicit ties | Write-only `ModuleGeometryPlan` v1 (`compiler.py:38-51`) | **Bidirectional lockfile**: `< 20 ms`, zero-token deterministic re-render & cross-EDA handoff |

Because $\mathcal{T}_{\text{sketch}}$ expresses **relational roles** (series current branch, mirror symmetry axis, pin alignment, trunk topology) rather than raw pixel coordinates, the same sketch compiles cleanly onto both `cktir-flow`'s compact textbook SVG lattice and `cktir-eda`'s native PDK symbol grids (for example, Xschem `.sch`).

---

## 3. Exact-on-Lattice Compact Symbol and Typography Contract ($\Lambda = 10\mathbb{Z}^2$)

To eliminate off-grid alignment workarounds permanently, the target clean-room symbol library enforces a single geometric axiom:

> **Fundamental Lattice Invariant:** With base grid unit $g = 10$, every conducting, control, and auxiliary terminal of every symbol—under every dihedral pose $D_4 = \{R_0, R_{90}, R_{180}, R_{270}, M_Y, M_X, \dots\}$—lands strictly on $10\mathbb{Z}^2$.

### 3.1 Canonical Symbol Geometry Table (`R0`, Origin `(0, 0)`)

| Device Family | Exact Pin Offsets `(dx, dy)` on $10\mathbb{Z}^2$ | Body Keepout `(x1, y1, x2, y2)` | Structural & Alignment Properties |
| :--- | :--- | :--- | :--- |
| **NMOS** | `D: (+10, -20)`, `G: (-20, 0)`, `S: (+10, +20)`<br/>*(optional explicit `B: (+20, 0)`)* | `(-20, -20, +16, +20)` | Height `40`; series stack center pitch `60` yields a clean `20`-unit straight wire |
| **PMOS** | `S: (+10, -20)`, `G: (-20, 0)`, `D: (+10, +20)`<br/>*(optional explicit `B: (+20, 0)`)* | `(-20, -20, +16, +20)` | Gate inversion circle inset inside `[-14, -8]`; identical pin lattice to NMOS so CMOS stacks share `cx + 10` (`R0`) or `cx - 10` (`MY`) with zero jogs |
| **BJT (NPN / PNP)** | `C/E: (+10, ∓20)`, `B: (-20, 0)` | `(-20, -20, +16, +20)` | Matches MOS channel eccentricity `+10` for zero-jog BiCMOS columns |
| **2-Terminal Passive / Source** (`R`, `C`, `L`, `D`, `V`, `I`) | Vertical (`R0`): `P: (0, -20)`, `N: (0, +20)`<br/>Horizontal (`R90`): `P: (-20, 0)`, `N: (+20, 0)` | Vert: `(-8, -20, +8, +20)`<br/>Horiz: `(-20, -8, +20, +8)` | Span `40` matches MOS height; when in series with a MOS axis $x_{\text{axis}} \in 10\mathbb{Z}$, place passive at $cx = x_{\text{axis}}$ and MOS at $cx = x_{\text{axis}} \mp 10$ |
| **Port / Supply / Ground** | Single anchor `P: (0, 0)` | Compact glyph around `P` | Hollow circle (signal port), heavy horizontal bar (`VDD`), or 3-bar glyph (`VSS`/`GND`) anchored directly on rail tap or lead end |

### 3.2 Canonical Spacing & Utilization Targets

| Relationship | Target Center / Span Spacing ($g = 10$) | Rationale |
| :--- | :--- | :--- |
| Vertically stacked devices on one branch | `60` (`20`-unit S–D/P–N lead) | Compact DC headroom scan with zero wasted height |
| Adjacent parallel branches | `80–100` | Clears branch labels without crowding wires |
| Facing common-gate mirror / cascode pair | `120–140` (`80–100` gate-to-gate span) | Leaves clean center pocket for shared bias label and inner names |
| Stage-to-stage horizontal gap | `120–160` | Separates input, core, and output stages without empty-sheet spans |
| Area utilization target | `35%–45%` | Dense, textbook-balanced aspect ratio (avoiding strips $> 3.5:1$) |

### 3.3 Visual SNR, Implicit Bulk Ties, and Mathematical Typography

1. **Implicit Default Bulk Rendering (3-Tier Net Stratification):** Aligned with `cktir.schematic.api.classify_visual_nets`, MOS devices whose `B` pin connects to the default supply rail (PMOS `B == VDD`, NMOS `B == VSS`) omit internal bulk wiring in textbook view while keeping full electrical bindings inside `ModuleGeometryPlan` and `1-WL SVS`. `B == S` ties render as compact Tier-2 local micro-hooks; non-default well/substrate biases expose `B = (±20, 0)` explicitly.
2. **Role-Based Mathematical Identifier Typesetting:** Clean-room text emission parses electrical identifiers into an italic leading variable letter plus upright `0.75em` `<tspan>` subscript (e.g., `XM3C` → *M*<sub>3C</sub>, `vbp` → *v*<sub>bp</sub>, `vin+` → *v*<sub>in+</sub>, `VDD` → *V*<sub>DD</sub>, `iref` → *i*<sub>ref</sub>), stripping redundant SPICE subcircuit `X` prefixes in display text only while keeping electrical names untouched. Raw `W/L/nf` sizing strings are suppressed in textbook mode and preserved in SVG `<title>` tooltips and offline HTML inspectors.
3. **Monochrome Stroke Hierarchy & Strict Contact Semantics:** Publication rendering uses high-contrast monochrome ink (`#000000` on `#ffffff`), crisp miter joins with merged colinear net `<path>` subpaths (eliminating segment seams), heavier stroke weight on supply bars and ground glyphs, and strict branch-contact dot rules: a filled solid junction dot is drawn **if and only if** confirmed conductor branch degree is $\ge 3$ (never at L-bends, unconnected pins, or flat non-joining crossings).

---

## 4. Target Architecture: Deterministic Micro-Kernel and Dual Frontends

The target `cktir-flow` architecture cleanly separates **aesthetic layout synthesis** (pluggable frontends) from **zero-heuristic geometric execution and formal verification** (the micro-kernel):

```mermaid
flowchart TD
    IN["Input: SPICE / CktIR Module"] --> PRIORS["Structural & Semantic Priors (P1/P2 + G_sig + VisualNetTiers)"]
    PRIORS --> FE_A["Frontend A: Zero-LLM Auto-Placer (<100 ms fallback)"]
    PRIORS --> FE_B["Frontend B: Autonomous Neuro-Symbolic Synthesizer (CLI / Local Stdio MCP)"]
    FE_A --> KERNEL
    FE_B <-->|"Incremental T_sketch actions + coordinate counterexamples"| KERNEL
    subgraph KERNEL["Deterministic Schematic Micro-Kernel (src/cktir_flow/sketch/)"]
        K1["1. Relational Sketch Algebra (branch / mirror / place / rail / route / stub)"]
        K2["2. Constructive Invariant Guard (Strict Locality + SVS Diff)"]
        K3["3. Frozen-Topology Symmetry-Cohort Label Solver"]
    end
    KERNEL --> LOCK["Bidirectional ModuleGeometryPlan v2 (*.geom.json)"]
    LOCK --> SVG["Exact-on-Lattice Publication SVG & HTML (--dc-op)"]
    LOCK --> EDA["cktir-eda Materializer (Xschem .sch / KiCad / LTspice)"]
    SVG --> AUDIT["Zero-Trust Audit (Layer D + Host audit_svg_connectivity)"]
```

### 4.1 Six Orthogonal Relational Sketch Primitives ($\mathcal{T}_{\text{sketch}}$ DSL)

To prevent LLM arithmetic errors on eccentric device pins while preserving full geometric freedom, the micro-kernel exposes exactly **six orthogonal declarative primitives**:

1. **`branch(id, items, axis_x, top_y, gap=20)`** — Places a vertical KCL series stack aligned on conducting channel axis $x = \text{axis\_x} \in 10\mathbb{Z}$. Automatically offsets each `R0` MOS to `axis_x - 10`, each `MY` MOS to `axis_x + 10`, and each vertical passive to `axis_x`, emitting clean straight series leads of length `gap`.
2. **`mirror(id, source_id, symmetry_x)`** — Constructs the exact dihedral reflection of a device or an entire `branch` across vertical axis $x = \text{symmetry\_x}$ (reflecting coordinates and toggling `R0 <-> MY`). Guarantees zero-asymmetry differential pairs, folded cores, and regenerative latches by construction.
3. **`place(ref, at | align_pin, orient)`** — Places an individual cross-stage device (e.g., a rotated compensation capacitor) or port either at an explicit lattice point or locked relative to an existing pin via `align_pin=(pin, target_ref_pin, dx, dy)`.
4. **`rail(net, role="power"|"ground", y, x_span, marker_x)`** — Emits a horizontal `VDD` or `VSS` supply bus with supply/ground marker anchored at `(marker_x, y)` and automatically generates vertical tap drops to aligned same-net terminals.
5. **`route(net, kind="direct"|"ortho"|"trunk"|"diode"|"corridor", ...)`** — Encodes explicit wire homotopy without opaque global maze routing:
   - `direct(a, b)`: permits only a 0-bend straight line or an unobstructed 1-bend L-route (refuses multi-bend detours);
   - `ortho(a, b, via=[...])`: explicit lattice waypoints for parallel folding tracks, compensation loops, and return corridors;
   - `trunk(axis, coord, taps=[...])`: shared common-gate horizontal line or centered tail T-bar with explicit tap junctions;
   - `diode(ref, side="above"|"below"|"inner")`: textbook Tier-2 local drain-gate closure loop (`D == G`);
   - `corridor(a, b, side="auto"|"top"|"bottom"|"left"|"right", pad_grids=4, max_bends=4)`: single-net bounded read-only obstacle detour on $10\mathbb{Z}^2$ searching strictly within the endpoint envelope expanded by `pad_grids` (or an outer perimeter feedback corridor 30–40 units past placed keepouts) while treating all placed devices, foreign pins, and existing wires as frozen read-only obstacles (preserving Strict Locality with zero rip-up).
6. **`stub(pin, net, dir, length=20)`** — Declares an intentional Tier-3 pin-local lead terminating in a bound net label (suppressing cluttering cross-sheet bias wires while retaining full electrical equivalence).

### 4.2 Constructive Invariant Guard (Strict Locality)

The micro-kernel **never silently invokes global MILP relocation or rip-up rerouting** behind a caller's back. Every mutation obeys **Strict Locality** ($\Delta\text{Action} \implies \Delta\text{Local Geometry}$) and runs deterministic pre-commit checks returning coordinate-grounded counterexamples:

- **`KEEP_OUT_COLLISION`**: overlapping symbol body keepout boxes, citing both refs and overlap coordinates.
- **`FOREIGN_BODY_OR_PIN_CROSSING`**: a wire segment crossing an unrelated device body or touching a foreign-net pin, returning the exact crossing coordinates and suggested safe lane offsets.
- **`UNDECLARED_WIRE_SHORT_OR_TAP`**: colinear overlap or crossing onto an existing conductor without an explicit tap/junction declaration.
- **`SVS_NET_DIFF`**: structural mismatch against the authoritative CktIR `Module`, pinpointing exact floating, missing, or shorted `ref.pin` endpoints.

### 4.3 Frozen-Topology Symmetry-Cohort Label Solver

Label placement runs **strictly after** `1-WL SVS == equal` and `0` wire/body defects, with all symbol poses and wire paths **frozen**:

- Evaluates candidate anchor pockets around each owner using exact `<tspan>` subscript bounding boxes (no wire strike-through, no overlap with foreign text or junction dots).
- Constrains mirrored/aligned cohorts declared via `mirror` or `branch` to symmetric inner/outer slot choices so labels read cleanly and symmetrically.
- Any optional final VLM visual review pass may invoke **only topology-preserving micro-actions** (`move_label`, `slide_segment`), guaranteeing zero churn to verified electrical connectivity.

---

## 5. Coordinated Tri-Repository Contracts (`why250/cktir` & `why250/cktir-eda`)

Realizing the target architecture requires only three minimal, backward-compatible extensions in `why250/cktir` (`API_VERSION = 2`, zero breaking changes):

1. **Theme-Neutral & `<tspan>`-Aware Zero-Trust SVG Audit (`why250/cktir`: `src/cktir/schematic/_audit.py:audit_svg_connectivity`):**
   - Lands first as **Wave 0** (`<= +22` net non-blank LOC within `cktir` Ring-1 `9,207 / 9,240`).
   - Replace flat `child.text` reads (lines `94, 110, 123`) with recursive text extraction (`"".join(child.itertext()).strip()`), honoring optional `data-net` / `data-port` attributes only when anti-spoofing visible-text consistency holds (`attr.replace("_", "") == visible.replace("_", "")`), so mathematically typeset `<tspan>` subscripts audit accurately without enabling hidden-attribute spoofing.
   - Recognize semantic SVG classes—pill-free bound net stubs (`class="net-stub"` anchored on a segment endpoint within tolerance), monochrome supply rails (`class="power-rail"` / `class="rail power"`), and hollow-circle ports (`class="port"` / `class="port-badge"`)—while keeping legacy `#ecfeff` / `#dc2626` matching for full backward compatibility.
2. **Structured Synthesis Priors (`cktir.schematic.api.classify_visual_nets` + Motifs + Port Roles):**
   - Combine existing `VisualNetTiers` (Tier-1 solid signal nets, Tier-2 self micro-ties, Tier-3 rail/bias stubs) with `cktir.motifs.detect_motifs` and topological port-role classification (`signal_in`, `signal_out`, `bias_in`, `rail`) as the deterministic structured context passed to Frontend B.
3. **Bidirectional `ModuleGeometryPlan v2` (`geometry_plan_version = 2`):**
   - Retain `placements` and `wires` unchanged for existing `cktir-eda` consumers while adding optional `stubs`, `junctions`, `labels`, and `implicit_ties` records so `*.geom.json` serves as a lossless schematic lockfile.

---

## 6. Exploration Strategy, Codebase Slimming, and Governance

1. **Isolated Clean-Room Subpackage (`src/cktir_flow/sketch/`):**
   - Prototype and validate the entire micro-kernel inside a self-contained subpackage (`6–7` cohesive modules, target `< 2,000` total raw LOC, `<= 400` raw LOC/module, zero runtime dependencies beyond `cktir>=4.1.0` and Python stdlib).
   - Keep existing `Layer B/C` passes and the full regression test suite untouched during exploration so all comparisons are strictly apples-to-apples.
2. **Zero-Bloat LOC Ratchet & Staged Retirement:**
   - Current baseline footprint is **`25,902 / 26,250` raw LOC** (`tests/test_packaging_hygiene.py:MAX_SRC_RAW_LOC`), leaving only `348` raw LOC of headroom.
   - During dual-stack coexistence, enforce a **dual-bucket transitional hygiene ratchet**: `MAX_LEGACY_SRC_RAW_LOC = 26_250` (covering `src/cktir_flow/` excluding `sketch/`, preventing legacy pipeline growth) plus `MAX_SKETCH_RAW_LOC = 2_000` (with `<= 400` raw LOC/module for `src/cktir_flow/sketch/`).
   - Once `src/cktir_flow/sketch/` demonstrates parity across flat and hierarchical modules, retire the legacy ordinal plan stack (`semantic_plan.py` `551` + `semantic_plan_io.py` `92` + `p4_semantic.py` `367` + `plan_overrides.py` `339` + `plan_flows.py` `110` + `rulebook.py` `164` = **`1,623` measured raw LOC**) and collapse back to the unified `MAX_SRC_RAW_LOC <= 26_250` ceiling, driving steady-state `src/cktir_flow/` core size **downward** while keeping Ring 2 frozen and Ring 3 hosted in `why250/cktir-eda`.
3. **Apache-2.0 Clean-Room & Anti-Patch Discipline:**
   - All geometry constants, symbol paths, typography logic, and algorithms are authored strictly clean-room under Apache-2.0 from first-principles mathematics and public engineering conventions.
   - Maintain strict anti-patch invariants (`tests/test_packaging_hygiene.py:test_anti_patch_guardrails_no_benchmark_special_cases`): zero circuit-ID branches, zero narrow device-count hacks, and strict isolation of blind held-out splits (`heldout=49` in `why250/cktir-golden-schematics`).

---

## 7. Falsifiable Evaluation Matrix

Even as an exploratory research effort, the `sketch/` micro-kernel is validated against a concrete, falsifiable matrix of **12–16 non-blind canonical analog/RF circuits** spanning basic current mirrors, 5-transistor OTA, folded-cascode OTA, Ahuja-compensated two-stage folded-cascode OTA, Miller two-stage OTA with nulling resistor, StrongARM regenerative comparator, CMOS bandgap reference with startup, and real open-PDK blocks from `why250/SG13G2_2.4GHz_LC_VCO_FPLL` (`lc_vco`, `loop_filter`) and `why250/serdes_sky130` (`ctle_5g`, `ldo_hv18`).

| Evaluation Axis | Falsifiable Acceptance Criterion | Measurement Method |
| :--- | :--- | :--- |
| **1. Zero-Trust Formal Correctness** | `100%` pass on `audit_svg_connectivity` & `1-WL SVS` (`0` opens, `0` shorts, `0` overlaps, `0` wire-through-body crossings, `0` text overlaps) | Automated Layer D + host `audit_svg_connectivity` |
| **2. Convergence & Locality** | Average `<= 2` constructive-guard repair iterations to reach `SVS == equal`; strictly `0` device/wire coordinate mutations during Phase-3 label refinement | Headless synthesis trace & diff check |
| **3. Compactness & Visual SNR** | Area utilization in `[0.35, 0.45]`, `0` broken Tier-1 signal/compensation nets, and blind side-by-side maintainer review vs. legacy `Auto` and `semantic-layout-plan-v3` | Quantitative geometry stats + paired PNG inspection |
| **4. Reproducibility & Cross-EDA Handoff** | `< 20 ms`, zero-token deterministic SVG re-render (with optional `--dc-op` overlay) from locked `*.geom.json`; `1-WL SVS`-verified Xschem `.sch` materialization via `cktir-eda` | Timed CLI rerun + `verify_xschem_extraction` |

---

## References

- [`docs/architecture.md`](../architecture.md) — Current `v0.28.0` Three-Ring in-repo architecture and automated guardrails.
- `why250/cktir/docs/papers/gauge-invariant-analog-schematic-textualization.md` — Foundational CktIR four-subspace decomposition paper ($\mathcal{E} \oplus \mathcal{M} \oplus \mathcal{T} \oplus \mathcal{G}_{\text{gauge}}$).
- [`docs/plans/architecture-boundary-freeze-and-slimming-plan.md`](../plans/architecture-boundary-freeze-and-slimming-plan.md) — Three-Ring boundary freeze and Ring-3 migration record.
- [`docs/plans/real-world-semantics-closed-loop-plan.md`](../plans/real-world-semantics-closed-loop-plan.md) — 20-module open-PDK semantics benchmark exposing ordinal-plan regressions (`G3`–`G5`).

## Milestone M3 Completion Note

- All 9 legacy ordinal `semantic-layout-plan-v1..v3` modules have been retired and replaced by zero-coordinate `SemanticHints`, restoring the unified `MAX_SRC_RAW_LOC = 26,250` ceiling.
- `cktir_flow.sketch` supports hierarchical `module.instances` (`resolve_subckt_geometry`), folded arrays (`fold_module_arrays`), and vector-bus lead rendering on $\Lambda = 10\mathbb{Z}^2$.
- `cktir-flow mcp` (`serve_stdio`) provides a zero-dependency stdlib JSON-RPC 2.0 Stdio MCP server covering the full `load_circuit` → `compile_and_guard` → `move_labels` → `render_svg` → `save_lockfile` workflow.

## Post-M12 Single-Kernel Convergence Decision (`M13`–`M17`)

Following maintainer review after Milestone M12 (`main@33eb5c965311`), `cktir-flow` formally commits to completing the single-kernel pivot onto $\Lambda = 10\mathbb{Z}^2$:

1. **Retire the Legacy $20\mathbb{Z}^2$ `P1–P7` Stack (`M13`–`M14`):** Instead of maintaining `layer_b/` and `layer_c/` (`~21.4k` raw LOC) indefinitely as a second layout engine, Frontend A becomes a compact deterministic $10\mathbb{Z}^2$ auto-sketch generator (`sketch/auto_sketch.py`, promoted from `scripts/_common/routed_analog_sketch.py` in `M13`). Once default `--engine auto`, `--recursive`, and `--rnl`/`--eda-source*` paths cut over to $10\mathbb{Z}^2$, `M14` retires `layer_b/`, `layer_c/`, and legacy $20\mathbb{Z}^2$ symbol rendering, collapsing `src/cktir_flow/` from `26,219` to `<= 10,000` raw LOC.
2. **Hard Anti-Stub-Soup & Terminal-Departure Invariants (`M15`):** Extend `sketch/guard.py` with `TIER1_SIGNAL_STUB_ABUSE` (forbidding stub-only collapse on Tier-1 signal and passive coupling networks) and `TERMINAL_DEPARTURE_VIOLATION` (enforcing outward pin exit normals), align power-rail T-taps to the Razavi textbook visual contract (no solder dots on `power-rail` bars), add trunk-and-T-tap routing, and expand $10\mathbb{Z}^2$ analog macro symbols (`opamp`/`ota`, `comp`, `gm`, `vcvs`/`vccs`/`cccs`/`ccvs`, `tgate`/`cswitch`, `varicap`/`zener`, `no_connect`).
3. **Unified Stateful Multi-Turn Agent Workbench & Virtual Gate Folding (`M16`):** Unify `cktir-flow mcp` and single-command `cktir-flow render --llm` onto one stateful multi-turn tool-calling runtime adding `inspect_pins` (eliminating LLM pin-offset arithmetic), bounded structural VLM critique (`patch_sketch` + `move_labels`), and SVS-preserving Virtual Gate & Slice Folding (`virtual_fold.py`) for 30–120+ transistor flat netlists.
4. **Real Multi-Wire & Live LLM Proof (`M17`):** Re-synthesize all 12 SKY130 SerDes and 8 SG13G2 modules (committing both readable `*.sketch.json` sources and `*.geom.json` lockfiles with continuous Tier-1 signal wires) and validate `cktir-flow render --llm` on a 15–60 device live analog IP benchmark.
