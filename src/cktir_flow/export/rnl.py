"""Export cktir-flow PassSnapshot geometry to standard RNL 0.4 SPICE+RNL (.rnl.sp)."""
from __future__ import annotations

from pathlib import Path
from typing import Literal

from cktir.backend import SpiceBackend
from cktir.model import Design, Module

from ..compiler import FlowSchematicCompiler
from ..config import FlowConfig
from ..layer_b.snapshot import PassSnapshot

RnlDialect = Literal["rnl04", "legacy"]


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
        nx = round(x - vb_x)
        ny = round((y_max - y) if invert_y else (y - vb_y))
        return nx, ny

    placements: dict[str, tuple[int, int, str, str]] = {}
    for ref, sym in sorted(snapshot.placed_devs, key=lambda kv: kv[0]):
        cx = (sym.bbox[0] + sym.bbox[2]) / 2.0
        cy = (sym.bbox[1] + sym.bbox[3]) / 2.0
        nx, ny = _norm_xy(cx, cy)
        orient = "MY" if ref in right_refs else "R0"
        role = role_map.get(ref, "general")
        placements[ref] = (nx, ny, orient, role)

    for iname, sym in sorted(snapshot.placed_insts, key=lambda kv: kv[0]):
        cx = (sym.bbox[0] + sym.bbox[2]) / 2.0
        cy = (sym.bbox[1] + sym.bbox[3]) / 2.0
        nx, ny = _norm_xy(cx, cy)
        placements[iname] = (nx, ny, "R0", "instance")

    wires: list[tuple[int, int, int, int]] = []
    seen: set[tuple[int, int, int, int]] = set()
    for x1, y1, x2, y2 in snapshot.wire_segments:
        nx1, ny1 = _norm_xy(x1, y1)
        nx2, ny2 = _norm_xy(x2, y2)
        if (nx1, ny1) == (nx2, ny2):
            continue
        seg = (nx1, ny1, nx2, ny2)
        if seg not in seen:
            seen.add(seg)
            wires.append(seg)

    return placements, wires


def _collect_net_terminals(module: Module) -> dict[str, list[str]]:
    net_terms: dict[str, list[str]] = {}
    for ref in sorted(module.devices):
        dev = module.devices[ref]
        for pin_name in sorted(dev.pins):
            net = dev.pins[pin_name]
            net_terms.setdefault(net, []).append(f"#{ref}:{pin_name}")
    for iname in sorted(module.instances):
        inst = module.instances[iname]
        for pin_name in sorted(inst.pin_bindings):
            net = inst.pin_bindings[pin_name]
            net_terms.setdefault(net, []).append(f"#{iname}:{pin_name}")
    return net_terms


def _emit_rnl04_cell(
    module: Module,
    placements: dict[str, tuple[int, int, str, str]],
    *,
    include_wires: bool,
) -> list[str]:
    lines: list[str] = [f'* @RNL(cell="{module.name}") {{']
    for ref, (gx, gy, orient, _role) in placements.items():
        lines.append(f"*   #{ref} @PLACE({gx}, {gy}) => @ORIENT({orient});")
    if include_wires:
        for net, terms in sorted(_collect_net_terminals(module).items()):
            if len(terms) >= 2:
                joined = " ".join(terms)
                lines.append(f"*   &{net} @WIRE {{ {joined} }};")
    lines.append("* }")
    return lines


def export_snapshot_rnl(
    design: Design,
    *,
    solver: str = "flow",
    include_wires: bool = True,
    invert_y: bool = True,
    dialect: RnlDialect = "rnl04",
    config: FlowConfig | None = None,
) -> str:
    """Compile every module in a CktIR Design with cktir-flow and emit SPICE+RNL."""
    if not design.ok:
        raise ValueError("Cannot export SPICE+RNL for an invalid CktIR Design.")
    if dialect not in ("rnl04", "legacy"):
        raise ValueError(f"Unknown RNL dialect {dialect!r}. Expected 'rnl04' or 'legacy'.")

    compiler = FlowSchematicCompiler(config=config)
    spice_text = SpiceBackend().emit_netlist(design)

    ordered_names = [m for m in sorted(design.modules) if m != design.root.name]
    ordered_names.append(design.root.name)

    if dialect == "legacy":
        header = [
            '*# @VERSION("0.4")',
            '*# @GENERATOR("cktir-flow")',
        ]
        rnl_blocks: list[str] = []
        for mod_name in ordered_names:
            mod = design.modules[mod_name]
            snapshot, _compiled = compiler.compile_with_snapshot(mod, solver=solver)
            placements, wires = extract_snapshot_geometry(snapshot, invert_y=invert_y)
            rnl_blocks.append(f'*# @CELL("{mod.name}")')
            for ref, (x, y, orient, role) in placements.items():
                rnl_blocks.append(f'*# @PLACE("{ref}", x={x}, y={y}, orient="{orient}", role="{role}")')
            if include_wires:
                for x1, y1, x2, y2 in wires:
                    rnl_blocks.append(f"*# @WIRE(x1={x1}, y1={y1}, x2={x2}, y2={y2})")
        return "\n".join(header) + "\n" + spice_text + "\n" + "\n".join(rnl_blocks) + "\n"

    header = [
        '* @RNL(type="header") { @USE-PACKAGE(name="rnl-std-all", version="0.4"); @VERSION("0.4") }',
    ]
    rnl_blocks = []
    for mod_name in ordered_names:
        mod = design.modules[mod_name]
        snapshot, _compiled = compiler.compile_with_snapshot(mod, solver=solver)
        placements, _wires = extract_snapshot_geometry(snapshot, invert_y=invert_y)
        rnl_blocks.extend(_emit_rnl04_cell(mod, placements, include_wires=include_wires))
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
        config: FlowConfig | None = None,
    ) -> None:
        self.solver = solver
        self.include_wires = include_wires
        self.invert_y = invert_y
        self.dialect: RnlDialect = dialect
        self.config = config

    def emit_netlist(self, design: Design) -> str:
        return export_snapshot_rnl(
            design,
            solver=self.solver,
            include_wires=self.include_wires,
            invert_y=self.invert_y,
            dialect=self.dialect,
            config=self.config,
        )

    def materialize(self, design: Design, out_dir: Path) -> list[Path]:
        if not design.ok:
            raise ValueError("Cannot materialize flow-rnl file for invalid design.")
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"{design.root.name}.rnl.sp"
        out_path.write_text(self.emit_netlist(design), encoding="utf-8")
        return [out_path]
