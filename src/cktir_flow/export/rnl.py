"""Export cktir-flow PassSnapshot geometry to standard RNL 0.4 SPICE+RNL (.rnl.sp)."""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Literal

from cktir.backend import SpiceBackend
from cktir.model import Design, Module

from ..compiler import FlowSchematicCompiler
from ..config import GRID_UNIT, FlowConfig
from ..layer_b.snapshot import PassSnapshot

RnlDialect = Literal["rnl04", "legacy"]

_TWO_PIN = {"P": 1, "A": 1, "+": 1, "POS": 1, "1": 1, "N": 2, "K": 2, "-": 2, "NEG": 2, "2": 2}
_FOUR_PIN_CTL = {"P": 1, "N": 2, "CP": 3, "CN": 4}
_SPICE_PIN_ORDER: dict[str, dict[str, int]] = {
    "nmos": {"D": 1, "G": 2, "S": 3, "B": 4},
    "pmos": {"D": 1, "G": 2, "S": 3, "B": 4},
    "res": _TWO_PIN,
    "cap": _TWO_PIN,
    "ind": _TWO_PIN,
    "diode": _TWO_PIN,
    "vsrc": _TWO_PIN,
    "isrc": _TWO_PIN,
    "npn": {"C": 1, "B": 2, "E": 3, "S": 4},
    "pnp": {"C": 1, "B": 2, "E": 3, "S": 4},
    "vcvs": _FOUR_PIN_CTL,
    "vccs": _FOUR_PIN_CTL,
    "ccvs": {"P": 1, "N": 2},
    "cccs": {"P": 1, "N": 2},
    "switch": _FOUR_PIN_CTL,
    "tcoil": {"P1": 1, "P2": 2, "TAP": 3, "C": 3},
}


def extract_snapshot_geometry(
    snapshot: PassSnapshot,
    *,
    invert_y: bool = False,
) -> tuple[dict[str, tuple[int, int, str, str]], list[tuple[int, int, int, int]]]:
    """Extract normalized (x, y, orient, role) placements and orthogonal wire segments from a PassSnapshot."""
    right_refs = {pair.right_ref for pair in snapshot.symmetry_pairs}
    for group in snapshot.folded_arrays:
        for bank in group.banks:
            if bank.mirrored:
                right_refs.update(bank.member_refs)

    role_map: dict[str, str] = {}
    for motif in snapshot.motifs:
        for idx, ref in enumerate(motif.devices):
            if motif.kind == "diff_pair":
                role_map[ref] = "diff_pair.left" if idx == 0 else "diff_pair.right"
            elif motif.kind == "current_mirror":
                role_map[ref] = "current_mirror.ref" if idx == 0 else f"current_mirror.out_{idx}"
            else:
                role_map[ref] = motif.kind

    vb_x, vb_y, _vb_w, vb_h = snapshot.viewbox
    y_max = vb_y + vb_h

    def _norm_xy(x: float, y: float) -> tuple[int, int]:
        return round(x - vb_x), round((y_max - y) if invert_y else (y - vb_y))

    placements: dict[str, tuple[int, int, str, str]] = {}
    for ref, sym in sorted(snapshot.placed_devs, key=lambda kv: kv[0]):
        nx, ny = _norm_xy((sym.bbox[0] + sym.bbox[2]) / 2.0, (sym.bbox[1] + sym.bbox[3]) / 2.0)
        placements[ref] = (nx, ny, "MY" if ref in right_refs else "R0", role_map.get(ref, "general"))

    for grp in snapshot.parallel_fold_groups:
        if grp.leader_ref in placements:
            for mref in grp.member_refs[1:]:
                placements.setdefault(mref, placements[grp.leader_ref])

    for iname, sym in sorted(snapshot.placed_insts, key=lambda kv: kv[0]):
        nx, ny = _norm_xy((sym.bbox[0] + sym.bbox[2]) / 2.0, (sym.bbox[1] + sym.bbox[3]) / 2.0)
        placements[iname] = (nx, ny, "R0", "instance")

    wires: list[tuple[int, int, int, int]] = []
    seen: set[tuple[int, int, int, int]] = set()
    for x1, y1, x2, y2 in snapshot.wire_segments:
        nx1, ny1 = _norm_xy(x1, y1)
        nx2, ny2 = _norm_xy(x2, y2)
        seg = (nx1, ny1, nx2, ny2)
        if (nx1, ny1) != (nx2, ny2) and seg not in seen:
            seen.add(seg)
            wires.append(seg)
    return placements, wires


def _device_pin_index(kind: str, pin_name: str, sorted_pins: list[str]) -> int:
    table = _SPICE_PIN_ORDER.get(kind.lower())
    if table is not None and pin_name.upper() in table:
        return table[pin_name.upper()]
    return sorted_pins.index(pin_name) + 1


def _collect_net_terminals(module: Module, design: Design) -> dict[str, list[str]]:
    net_terms: dict[str, list[str]] = {}
    for ref in sorted(module.devices):
        dev = module.devices[ref]
        sorted_pins = sorted(dev.pins)
        for pin_name in sorted_pins:
            pin_idx = _device_pin_index(dev.kind, pin_name, sorted_pins)
            net_terms.setdefault(dev.pins[pin_name], []).append(f"#{ref}:{pin_idx}")
    for iname in sorted(module.instances):
        inst = module.instances[iname]
        target_mod = design.modules.get(inst.module_name)
        port_order = list(target_mod.ports) if target_mod is not None else sorted(inst.pin_bindings)
        port_idx = {pname: idx + 1 for idx, pname in enumerate(port_order)}
        fallback_pins = sorted(inst.pin_bindings)
        for pin_name in fallback_pins:
            pin_idx = port_idx.get(pin_name, fallback_pins.index(pin_name) + 1)
            net_terms.setdefault(inst.pin_bindings[pin_name], []).append(f"#{iname}:{pin_idx}")
    return net_terms


def _snap_grid_unique(nx: int, ny: int, grid_scale: float, occupied: set[tuple[int, int]]) -> tuple[int, int]:
    gx, gy = round(nx / grid_scale), round(ny / grid_scale)
    if (gx, gy) not in occupied:
        occupied.add((gx, gy))
        return gx, gy
    radius = 1
    while True:
        for dx in range(-radius, radius + 1):
            for dy in range(-radius, radius + 1):
                if abs(dx) != radius and abs(dy) != radius:
                    continue
                cand = (gx + dx, gy + dy)
                if cand not in occupied:
                    occupied.add(cand)
                    return cand
        radius += 1


def _reserve_grid_near(gx: int, gy: int, occupied: set[tuple[int, int]]) -> tuple[int, int]:
    if (gx, gy) not in occupied:
        occupied.add((gx, gy))
        return gx, gy
    return _snap_grid_unique(gx, gy, 1.0, occupied)


def _emit_rnl04_cell(
    module: Module,
    design: Design,
    snapshot: PassSnapshot,
    placements: dict[str, tuple[int, int, str, str]],
    *,
    include_wires: bool,
    grid_scale: float,
) -> list[str]:
    lines: list[str] = [f'* @RNL(cell="{module.name}") {{']
    occupied: set[tuple[int, int]] = set()
    ref_grid: dict[str, tuple[int, int]] = {}
    for ref, (nx, ny, orient, _role) in placements.items():
        gx, gy = _snap_grid_unique(nx, ny, grid_scale, occupied)
        ref_grid[ref] = (gx, gy)
        lines.append(f'*   #{ref} @PLACE({gx}, {gy}) => @ORIENT("{orient}");')

    if include_wires:
        net_terms = _collect_net_terminals(module, design)
        power_rails, ground_rails = set(snapshot.power_rails), set(snapshot.ground_rails)
        supply_idx = 0
        for rail in sorted(power_rails):
            if rail in net_terms:
                lines.append(f"*   &{rail} @ADD-TO $SUPPLY_NET_SET;")
                for term in net_terms[rail]:
                    supply_idx += 1
                    ref_name = term[1:].split(":", 1)[0]
                    bx, by = ref_grid.get(ref_name, (0, 0))
                    sx, sy = _reserve_grid_near(bx, by + 2, occupied)
                    sym = f"%s{supply_idx}"
                    lines.append(
                        f"*   {sym} = $SUPPLY @ATTACH {term}::net => @PLACE({sx}, {sy}); "
                        f"{term}::net @WIRE {{{term} {sym}:p}};"
                    )
        ground_idx = 0
        for rail in sorted(ground_rails - power_rails):
            if rail in net_terms:
                for term in net_terms[rail]:
                    ground_idx += 1
                    ref_name = term[1:].split(":", 1)[0]
                    bx, by = ref_grid.get(ref_name, (0, 0))
                    gx_pos, gy_pos = _reserve_grid_near(bx, by - 2, occupied)
                    sym = f"%g{ground_idx}"
                    lines.append(
                        f"*   {sym} = $GROUND @ATTACH {term}::net => @PLACE({gx_pos}, {gy_pos}); "
                        f"{term}::net @WIRE {{{term} {sym}:p}};"
                    )
        for net, terms in sorted(net_terms.items()):
            if net not in power_rails and net not in ground_rails and len(terms) >= 2:
                lines.append(f"*   &{net} @WIRE {{ {' '.join(terms)} }};")

    lines.append("* }")
    return lines


def _resolve_precompiled_snapshot(
    compiled_snapshots: Mapping[str, PassSnapshot | tuple[Module, PassSnapshot]] | None,
    mod_name: str,
) -> PassSnapshot | None:
    if not compiled_snapshots or mod_name not in compiled_snapshots:
        return None
    entry = compiled_snapshots[mod_name]
    return entry[1] if isinstance(entry, tuple) else entry


def export_snapshot_rnl(
    design: Design,
    *,
    solver: str = "flow",
    include_wires: bool = True,
    invert_y: bool = True,
    dialect: RnlDialect = "rnl04",
    grid_scale: float = GRID_UNIT,
    config: FlowConfig | None = None,
    compiled_snapshots: Mapping[str, PassSnapshot | tuple[Module, PassSnapshot]] | None = None,
) -> str:
    """Compile every module in a CktIR Design with cktir-flow and emit SPICE+RNL."""
    if not design.ok:
        raise ValueError("Cannot export SPICE+RNL for an invalid CktIR Design.")
    if dialect not in ("rnl04", "legacy"):
        raise ValueError(f"Unknown RNL dialect {dialect!r}. Expected 'rnl04' or 'legacy'.")
    if grid_scale <= 0:
        raise ValueError(f"grid_scale must be positive, got {grid_scale!r}.")

    compiler: FlowSchematicCompiler | None = None
    spice_text = SpiceBackend().emit_netlist(design)
    ordered_names = [m for m in sorted(design.modules) if m != design.root.name] + [design.root.name]

    def _get_snapshot(mod_name: str, mod: Module) -> PassSnapshot:
        nonlocal compiler
        pre = _resolve_precompiled_snapshot(compiled_snapshots, mod_name)
        if pre is not None:
            return pre
        if compiler is None:
            compiler = FlowSchematicCompiler(config=config)
        snap, _compiled = compiler.compile_with_snapshot(mod, solver=solver)
        return snap

    if dialect == "legacy":
        header = ['*# @VERSION("0.4")', '*# @GENERATOR("cktir-flow")']
        rnl_blocks: list[str] = []
        for mod_name in ordered_names:
            mod = design.modules[mod_name]
            snapshot = _get_snapshot(mod_name, mod)
            placements, wires = extract_snapshot_geometry(snapshot, invert_y=invert_y)
            rnl_blocks.append(f'*# @CELL("{mod.name}")')
            for ref, (x, y, orient, role) in placements.items():
                rnl_blocks.append(f'*# @PLACE("{ref}", x={x}, y={y}, orient="{orient}", role="{role}")')
            if include_wires:
                rnl_blocks.extend(f"*# @WIRE(x1={x1}, y1={y1}, x2={x2}, y2={y2})" for x1, y1, x2, y2 in wires)
        return "\n".join(header) + "\n" + spice_text + "\n" + "\n".join(rnl_blocks) + "\n"

    header = ['* @RNL(type="header") { @USE-PACKAGE(name="rnl-std-all", version="0.4"); @VERSION("0.4") }']
    rnl_blocks = []
    for mod_name in ordered_names:
        mod = design.modules[mod_name]
        snapshot = _get_snapshot(mod_name, mod)
        placements, _wires = extract_snapshot_geometry(snapshot, invert_y=invert_y)
        rnl_blocks.extend(
            _emit_rnl04_cell(mod, design, snapshot, placements, include_wires=include_wires, grid_scale=grid_scale)
        )
    return "\n".join(header) + "\n" + spice_text + "\n" + "\n".join(rnl_blocks) + "\n"


class FlowRnlBackend:
    """CktIR backend plugin (`flow-rnl`) exporting cktir-flow geometry as SPICE+RNL (.rnl.sp)."""

    name: str = "flow-rnl"

    def __init__(
        self,
        *,
        solver: str = "flow",
        include_wires: bool = True,
        invert_y: bool = True,
        dialect: RnlDialect = "rnl04",
        grid_scale: float = GRID_UNIT,
        config: FlowConfig | None = None,
    ) -> None:
        self.solver = solver
        self.include_wires = include_wires
        self.invert_y = invert_y
        self.dialect: RnlDialect = dialect
        self.grid_scale = grid_scale
        self.config = config

    def emit_netlist(self, design: Design) -> str:
        return export_snapshot_rnl(
            design,
            solver=self.solver,
            include_wires=self.include_wires,
            invert_y=self.invert_y,
            dialect=self.dialect,
            grid_scale=self.grid_scale,
            config=self.config,
        )

    def materialize(self, design: Design, out_dir: Path) -> list[Path]:
        if not design.ok:
            raise ValueError("Cannot materialize flow-rnl file for invalid design.")
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"{design.root.name}.rnl.sp"
        out_path.write_text(self.emit_netlist(design), encoding="utf-8")
        return [out_path]
