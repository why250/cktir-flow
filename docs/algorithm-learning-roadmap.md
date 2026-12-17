# Schematic Compilation Algorithm Learning Roadmap (`cktir-flow`)

## Why Publication-Grade Schematic Synthesis Is Five Disciplines Combined

Turning an arbitrary coordinate-free circuit graph (`.ckt.json` / SPICE netlist) into a clean, publication-grade schematic is **not** a standard IC design skill, nor is it solved by a single graph heuristic. At its core, deterministic schematic compilation sits at the intersection of **EDA algorithm engineering, applied mathematics, and compiler design**—specifically combining **five computer-science and mathematics disciplines** with **analog/mixed-signal circuit intuition**:

```text
   Circuit Engineer Intuition (Signal Flow, DC Monotonicity, Symmetry, Readability)
                                        │
        ┌───────────────────────────────┴───────────────────────────────┐
        ▼                                                               ▼
 1. Graph Theory & Groups     2. Kinematics & Linear Algebra     3. Math Optimization (OR)
   • 1-WL Automorphisms         • Affine DOF Coupling              • L-BFGS-B Potential Fields
   • Tarjan SCC Feedback Cuts   • Null-Space Mirror Invariants     • Deterministic highspy MILP
   • SPQR Series/Shunt/Bridge   • Geometric D4 vs Pin-Swap Group   • Min-Cut Band Partitioning
        │                               │                               │
        └───────────────────────────────┼───────────────────────────────┘
                                        ▼
               4. VLSI Physical Design & Graph Learning
                 • Left-Edge Channel Track Allocation
                 • PathFinder Negotiated Congestion A*
                 • Hanan Steiner Tree Simplification
                 • Congestion-to-Placement Tension Feedback
                                        │
                                        ▼
               5. Compiler Architecture & Formal Verification
                 • Immutable P1 -> P7 PassSnapshot Pipeline
                 • Zero-Trust Geometric Connectivity Reconstruction (SVG SVS)
                 • Layer D Semantic Readability Audits & Strict Repair Contracts
```

---

## Five-Discipline Curriculum Mapped to `cktir-flow`

The table below translates each specialized algorithm domain into **circuit-engineer intuition**, shows what already exists in `cktir-flow`, and highlights the open algorithm tracks worth studying next:

| Discipline | Circuit-Engineer Intuition | Implemented in `cktir-flow` Today | Open Learning & Evolution Tracks |
| :--- | :--- | :--- | :--- |
| **1. Graph Theory & Group Automorphism** | *"Recognize symmetric half-circuits and bridge compensation elements purely from connectivity—regardless of reference names."* | • `layer_b/p1_topology.py` (Tarjan SCC feedback cuts)<br>• `layer_b/p2_symmetry.py` (symmetry pairs)<br>• `layer_b/p3_boxing.py` (`QuotientBox` series/RC grouping) | • Bipartite **1-WL color refinement** for arbitrary vertical/horizontal mirror orbits<br>• **3-pole SPQR decomposition** (`SERIES_SPINE` vs `SHUNT_LIMB` vs cross-stage `BRIDGE_CHORD` stacking) |
| **2. Kinematics & Linear Algebra** | *"Couple symmetric pairs like a mechanical linkage so moving left by 1 grid moves right by 1 grid and common-gate bias lines never skew."* | • `layer_a/` (`GRID_UNIT=20` integer lattice, `axis_anchor` channel alignment)<br>• Strict $D_4$ pose vs symmetric 2-pin swap separation<br>• `milp_align.py` multi-fanout gate locking | • **Parametric affine coupling** (`p(q) = A·q + b`) tying mirror partners and bias rows into exact algebraic invariants prior to downstream refinement |
| **3. Operations Research & Numerical Optimization** | *"Use rubber-band tension for coarse direction, then solve discrete integer grid slots that eliminate wire jogs without overlapping devices."* | • `layer_c/lbfgs_refine.py` & `slot_actions.py` (V1/V2/V3 discrete slot search)<br>• `layer_c/milp_align.py` (`highspy` node-capped MILP, `NODE_LIMIT=800`)<br>• `layer_c/corridor_expand.py` (`refine_inter_band_assignment`) | • Multi-column **2D joint MILP** unifying Macro Semantic Plans (`p4_semantic.py`) with vertical alignment and channel spacing<br>• Learned hyperparameter tuning (`scripts/tune_layout_hyperparams.py`) |
| **4. VLSI Physical Design (P&R) & Graph Learning** | *"Borrow IC chip metal-routing algorithms: pre-assign parallel bus lanes, raise congestion cost when nets collide, and open squeezed corridors."* | • `layer_c/router.py` & `ortho_router.py` (`(gx, gy, dir)` state-aware A*, rip-up & reroute)<br>• `layer_c/route_polish.py` (0/1-bend direct polish)<br>• `layer_c/bus_corridor.py` (river routing) | • **Left-Edge channel track packing** for dense multi-net parallel corridors<br>• **PathFinder** historical congestion negotiation + differential-pair co-routing<br>• **Hanan Steiner tree** simplification & 1-pass congestion-to-placement feedback (`tension loop`) |
| **5. Compiler Design & Formal Verification** | *"Enforce deterministic compiler passes and schematic-level LVS: strip wire net names from the SVG and verify reconstructed geometry matches the netlist."* | • `layer_b/snapshot.py` (`P1 -> P7` immutable snapshots)<br>• `layer_b/semantic_plan.py` (`semantic-layout-plan-v1`)<br>• `layer_d/scorer.py` & `semantic_audit.py` (hard gates + DC/input audits) | • Per-pass invariant contracts and automated blame attribution<br>• Expanding universal `Layer D` semantic readability checks (bridge chords, common-gate buses, switch-driver co-location) |

---

## How Circuit Engineers and Algorithm Developers Collaborate Here

You do **not** need to master all five mathematical domains to steer or contribute effectively to `cktir-flow`. Instead, the repository works best with a **clean two-role contract**:

1. **Analog / Mixed-Signal Circuit Engineers (Own Semantics, Aesthetics & Hard Physics Invariants):**
   - Identify recurring layout readability defects in terms of circuit principles (e.g., inverted VDD-to-VSS conduction paths, Miller caps pushed outside the stage they compensate, misaligned differential/bias mirrors, separated switch-driver clusters).
   - Author sidecar `semantic-layout-plan-v1` exemplars (`docs/semantic-layout-plan-prompt.md`) and propose general domain rules for `src/cktir_flow/layer_d/semantic_audit.py`.
2. **EDA Algorithm / Compiler Engineers (Own Solvers, Routing & Formal Gates):**
   - Translate those circuit invariants into coordinate-free graph decompositions (SPQR, 1-WL), mathematical constraints (affine groups, MILP), negotiated routing cost models (`PathFinder`, Steiner cleanups), and deterministic compiler passes—without adding circuit-specific special cases.

---

## Recommended Study References by Track

For contributors interested in learning the algorithms behind `Layer C` and `Layer D`:

- **Weisfeiler-Lehman Graph Isomorphism & Automorphism:** Douglas (2011), *The Weisfeiler-Lehman Method and Graph Isomorphism Testing* (basis for template-free mirror pair discovery).
- **SPQR Trees & Series-Parallel Graph Decomposition:** Di Battista & Tamassia (1996), *On-line Planarity Testing* (conceptual basis for separating spine, shunt, and bridge-chord two-terminal subnets).
- **MILP Symbolic / Constraint Placement:** Hifi / HiGHS solver documentation (`highspy`, branch-and-bound node-capped deterministic integer optimization).
- **Negotiated-Congestion Routing (PathFinder) & Channel Allocation:** McMurchie & Ebeling (1995), *PathFinder: A Negotiation-Based Performance-Driven Router for FPGAs*; Hashimoto & Stevens (1971), *Wire Routing by Optimizing Channel Assignment within Large Apertures* (Left-Edge algorithm).
- **Compiler Pass Pipelines & Verification:** Multi-pass immutable IR lowering paired with zero-trust LVS-style connectivity checks (`layer_d/scorer.py`).
