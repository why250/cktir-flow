"""Top-level SchematicCompilerPlugin implementation for cktir-flow."""
from __future__ import annotations

import importlib.util
from collections.abc import Mapping
from dataclasses import dataclass

from cktir.model import Module
from cktir.motifs import classify_rails
from cktir.schematic import CompiledSchematic

from .config import GRID_UNIT, FlowConfig
from .layer_a import GeometricBox, build_device_box, build_instance_box
from .layer_b import PassSnapshot, run_layer_b_pipeline

# Accept host CLI default ("grid") as well as flow-native solver names.
SUPPORTED_SOLVERS: frozenset[str] = frozenset({"default", "flow", "grid", "milp", "fast", "sketch"})


@dataclass(frozen=True)
class PlacedSymbolPlan:
    """Single placed device or hierarchical instance anchor in Flow coordinate space.

    Coordinates ``(x, y)`` represent the center of the symbol bounding box.
    """

    ref: str
    x: float
    y: float
    orient: str = "R0"
    role: str = "general"
    bbox: tuple[float, float, float, float] | None = None
    pins: tuple[tuple[str, tuple[float, float]], ...] = ()


@dataclass(frozen=True)
class ModuleGeometryPlan:
    """Versioned module placement and routed wire-segment handoff for downstream EDA backends."""

    module_name: str
    grid_step: float
    placements: dict[str, PlacedSymbolPlan]
    wires: dict[str, tuple[tuple[float, float, float, float], ...]]
    geometry_plan_version: int = 1
    viewbox: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    power_rails: frozenset[str] = frozenset()
    ground_rails: frozenset[str] = frozenset()
    local_left_ports: tuple[tuple[str, tuple[float, float]], ...] = ()
    local_right_ports: tuple[tuple[str, tuple[float, float]], ...] = ()
    parallel_fold_groups: tuple[tuple[str, str, tuple[str, ...]], ...] = ()


def has_highspy() -> bool:
    """Return True if the highspy MILP solver backend is installed."""
    return importlib.util.find_spec("highspy") is not None


def _pt_key(x: float, y: float) -> tuple[int, int]:
    return (int(round(x * 10.0)), int(round(y * 10.0)))


def _group_wire_segments_by_net(
    module: Module | None, snap: PassSnapshot,
) -> dict[str, tuple[tuple[float, float, float, float], ...]]:
    """Group axis-aligned wire and stub segments from PassSnapshot by their connected net name."""
    pin_to_net: dict[tuple[int, int], str] = {}
    if module is not None:
        for ref, sym_r in snap.placed_devs:
            dev = module.devices.get(ref)
            if dev is None:
                continue
            for pname, (px, py) in sym_r.pins.items():
                if pname in dev.pins:
                    pin_to_net[_pt_key(px, py)] = dev.pins[pname]
        for iname, sym_r in snap.placed_insts:
            inst = module.instances.get(iname)
            if inst is None:
                continue
            for pname, (px, py) in sym_r.pins.items():
                if pname in inst.pin_bindings:
                    pin_to_net[_pt_key(px, py)] = inst.pin_bindings[pname]

    ortho: list[tuple[tuple[int, int], tuple[int, int], tuple[float, float, float, float]]] = []
    for raw in snap.wire_segments:
        x1, y1, x2, y2 = (round(float(raw[0]), 4), round(float(raw[1]), 4), round(float(raw[2]), 4), round(float(raw[3]), 4))
        if abs(x1 - x2) < 1e-6 and abs(y1 - y2) < 1e-6:
            continue
        if abs(x1 - x2) > 1e-6 and abs(y1 - y2) > 1e-6:
            continue
        ortho.append((_pt_key(x1, y1), _pt_key(x2, y2), (x1, y1, x2, y2)))

    parent: dict[tuple[int, int], tuple[int, int]] = {}

    def _find(pt: tuple[int, int]) -> tuple[int, int]:
        parent.setdefault(pt, pt)
        while parent[pt] != pt:
            parent[pt] = parent[parent[pt]]
            pt = parent[pt]
        return pt

    def _union(a: tuple[int, int], b: tuple[int, int]) -> None:
        ra, rb = _find(a), _find(b)
        if ra != rb:
            parent[rb] = ra

    for p1, p2, _seg in ortho:
        _union(p1, p2)

    all_pts = set(parent.keys()) | set(pin_to_net.keys())
    for (x1, y1), (x2, y2), _seg in ortho:
        lo_x, hi_x = (x1, x2) if x1 <= x2 else (x2, x1)
        lo_y, hi_y = (y1, y2) if y1 <= y2 else (y2, y1)
        for px, py in all_pts:
            if (x1 == x2 == px and lo_y <= py <= hi_y) or (y1 == y2 == py and lo_x <= px <= hi_x):
                _union((x1, y1), (px, py))

    root_to_net: dict[tuple[int, int], str] = {}
    for pt, net in pin_to_net.items():
        r = _find(pt)
        if r not in root_to_net:
            root_to_net[r] = net

    by_net: dict[str, list[tuple[float, float, float, float]]] = {}
    for p1, _p2, seg in ortho:
        net = root_to_net.get(_find(p1), "_unattributed")
        by_net.setdefault(net, []).append(seg)
    return {net: tuple(segs) for net, segs in sorted(by_net.items())}


def geometry_plan_from_snapshot(
    module: Module | None,
    snap: PassSnapshot,
    *,
    grid_step: float = GRID_UNIT,
) -> ModuleGeometryPlan:
    """Convert an internal PassSnapshot into a public versioned ModuleGeometryPlan."""
    right_refs = {pair.right_ref for pair in snap.symmetry_pairs}
    for group in snap.folded_arrays:
        for bank in group.banks:
            if bank.mirrored:
                right_refs.update(bank.member_refs)

    role_map: dict[str, str] = {}
    for motif in snap.motifs:
        for idx, ref in enumerate(motif.devices):
            if motif.kind == "diff_pair":
                role_map[ref] = "diff_pair.left" if idx == 0 else "diff_pair.right"
            elif motif.kind == "current_mirror":
                role_map[ref] = "current_mirror.ref" if idx == 0 else f"current_mirror.out_{idx}"
            else:
                role_map[ref] = motif.kind

    placements: dict[str, PlacedSymbolPlan] = {}
    for ref, sym_r in sorted(snap.placed_devs, key=lambda kv: kv[0]):
        x1, y1, x2, y2 = sym_r.bbox
        cx, cy = round((x1 + x2) * 0.5, 4), round((y1 + y2) * 0.5, 4)
        is_mirrored = (
            ("G" in sym_r.pins and "D" in sym_r.pins and sym_r.pins["G"][0] > sym_r.pins["D"][0])
            or ref in right_refs
        )
        placements[ref] = PlacedSymbolPlan(
            ref=ref,
            x=cx,
            y=cy,
            orient="MY" if is_mirrored else "R0",
            role=role_map.get(ref, "general"),
            bbox=sym_r.bbox,
            pins=tuple(sorted((p, (float(xy[0]), float(xy[1]))) for p, xy in sym_r.pins.items())),
        )

    for grp in snap.parallel_fold_groups:
        leader_plan = placements.get(grp.leader_ref)
        if leader_plan is not None:
            for mref in grp.member_refs[1:]:
                placements.setdefault(
                    mref,
                    PlacedSymbolPlan(
                        ref=mref,
                        x=leader_plan.x,
                        y=leader_plan.y,
                        orient=leader_plan.orient,
                        role=leader_plan.role,
                        bbox=leader_plan.bbox,
                        pins=leader_plan.pins,
                    ),
                )

    for iname, sym_r in sorted(snap.placed_insts, key=lambda kv: kv[0]):
        x1, y1, x2, y2 = sym_r.bbox
        cx, cy = round((x1 + x2) * 0.5, 4), round((y1 + y2) * 0.5, 4)
        placements[iname] = PlacedSymbolPlan(
            ref=iname,
            x=cx,
            y=cy,
            orient="R0",
            role="instance",
            bbox=sym_r.bbox,
            pins=tuple(sorted((p, (float(xy[0]), float(xy[1]))) for p, xy in sym_r.pins.items())),
        )

    wires = _group_wire_segments_by_net(module, snap)
    fold_groups = tuple(
        (grp.group_id, grp.leader_ref, tuple(grp.member_refs)) for grp in snap.parallel_fold_groups
    )
    return ModuleGeometryPlan(
        module_name=module.name if module is not None else snap.module_name,
        grid_step=float(grid_step),
        placements=placements,
        wires=wires,
        geometry_plan_version=1,
        viewbox=snap.viewbox,
        power_rails=frozenset(snap.power_rails),
        ground_rails=frozenset(snap.ground_rails),
        local_left_ports=tuple(snap.local_left_ports),
        local_right_ports=tuple(snap.local_right_ports),
        parallel_fold_groups=fold_groups,
    )


def _host_supports_sketch_svg_audit() -> bool:
    """Return True when the installed host cktir supports <tspan> textbook SVG auditing (PR #157+)."""
    try:
        from cktir.schematic import audit_svg_connectivity
        return "_vis_label" in audit_svg_connectivity.__globals__
    except Exception:
        return True


class FlowSchematicCompiler:
    """Official heavy deterministic schematic compiler plugin for CktIR.

    Discovered automatically via the ``cktir.schematic_compilers`` entry-point group
    under the name ``"flow"``.
    """

    name: str = "flow"

    def __init__(self, config: FlowConfig | None = None) -> None:
        self.config = config or FlowConfig()

    def build_layer_a_boxes(self, module: Module) -> dict[str, GeometricBox]:
        """Construct Layer A well-formed GeometricBox descriptors for all devices and instances."""
        power_rails, ground_rails = classify_rails(module)
        boxes: dict[str, GeometricBox] = {}
        for ref in sorted(module.devices):
            boxes[ref] = build_device_box(module.devices[ref])
        for iname in sorted(module.instances):
            boxes[f"inst:{iname}"] = build_instance_box(
                module.instances[iname],
                power_rails=power_rails,
                ground_rails=ground_rails,
            )
        return boxes

    def compile_with_snapshot(
        self,
        module: Module,
        *,
        dc_op: Mapping[str, float] | None = None,
        solver: str = "default",
        instance_prefix: str = "",
        max_stub_span_x: float | None = None,
        use_cktir_semantics: bool = False,
    ) -> tuple[PassSnapshot, CompiledSchematic]:
        """Execute Layer A -> Layer B (P1..P7) -> Layer D and return both PassSnapshot and CompiledSchematic."""
        s_key = (solver or "default").strip().lower()
        if s_key not in SUPPORTED_SOLVERS:
            raise ValueError(
                f"Unknown flow solver '{solver}'. Expected one of: {sorted(SUPPORTED_SOLVERS)}."
            )
        if self.config.engine == "sketch" or s_key == "sketch":
            raise ValueError("compile_with_snapshot requires P1-P7 PassSnapshot; use compile() or compile_geometry() for sketch engine.")
        if s_key == "milp" and not has_highspy():
            raise RuntimeError("solver='milp' requested, but 'highspy' is not installed.")

        effective_hints = None
        if use_cktir_semantics:
            from .layer_b.semantics_bridge import seed_hints_from_semantics

            effective_hints = seed_hints_from_semantics(module)
        # Layer B (P1 -> P7) + Layer D full audit (single-pass when candidate_search_k == 1)
        if self.config.candidate_search_k <= 1:
            return run_layer_b_pipeline(
                module,
                dc_op=dc_op,
                solver=s_key,
                instance_prefix=instance_prefix,
                max_stub_span_x=max_stub_span_x,
                config=self.config,
                semantic_hints=effective_hints,
            )

        from .layer_b.candidates import (
            CandidateResult,
            build_candidate_configs,
            compute_combined_score,
            select_best_candidate,
        )

        results: list[CandidateResult] = []
        for label, cand_cfg in build_candidate_configs(self.config, self.config.candidate_search_k):
            snap, comp = run_layer_b_pipeline(
                module,
                dc_op=dc_op,
                solver=s_key,
                instance_prefix=instance_prefix,
                max_stub_span_x=max_stub_span_x,
                config=cand_cfg,
                semantic_hints=effective_hints,
            )
            results.append(CandidateResult(label, cand_cfg, snap, comp, compute_combined_score(comp)))
        best = select_best_candidate(results)
        return best.snapshot, best.compiled

    def _try_compile_sketch_sidecar(self, module: Module, *, dc_op: Mapping[str, float] | None = None, solver: str = "default", instance_prefix: str = "", use_cktir_semantics: bool = False) -> tuple[object, CompiledSchematic] | None:
        s_key = (solver or "default").strip().lower()
        if s_key not in SUPPORTED_SOLVERS:
            raise ValueError(f"Unknown flow solver '{solver}'. Expected one of: {sorted(SUPPORTED_SOLVERS)}.")
        explicit = self.config.engine == "sketch" or s_key == "sketch"
        if not (explicit or (self.config.engine == "auto" and s_key not in {"milp", "fast"})):
            return None
        import json
        from dataclasses import replace

        from . import sketch as sk
        from .sketch.render_svg import _passive_value_text

        show_vals = self.config.label_style == "verbose"
        sidecar = sk.discover_sketch_sidecar(getattr(module, "source_path", None), module_name=module.name, sketch_dir=self.config.sketch_dir)
        if sidecar is None:
            if not explicit and not _host_supports_sketch_svg_audit():
                return None
            return sk.compile_auto_sketch(module, dc_op=dc_op, show_values=show_vals, theme=self.config.theme, instance_prefix=instance_prefix, use_cktir_semantics=use_cktir_semantics)
        kind, path = sidecar
        raw = json.loads(path.read_text(encoding="utf-8"))
        if kind == "geom":
            lock, viols = sk.SketchGeometryLock.from_dict(raw), ()
            viols = sk.audit_sketch_lock(module, lock)
        else:
            lock, cv = sk.compile_sketch(module, sk.sketch_spec_from_dict(raw))
            viols = cv + sk.audit_sketch_lock(module, lock)
            pvals = {e.ref: v for e in lock.elements if (d := module.devices.get(e.ref)) and (v := _passive_value_text(d))}
            lock = replace(lock, labels=sk.solve_cohort_labels(lock, device_values=pvals, port_nets=frozenset(module.ports)))
        if viols:
            raise ValueError(f"Sketch sidecar {path} failed audit: {viols[0].code}: {viols[0].message}")
        return lock, sk.render_sketch_svg(module, lock, dc_op=dc_op, show_values=show_vals, theme=self.config.theme, instance_prefix=instance_prefix)

    def compile_with_geometry(
        self,
        module: Module,
        *,
        dc_op: Mapping[str, float] | None = None,
        solver: str = "default",
        instance_prefix: str = "",
        max_stub_span_x: float | None = None,
        use_cktir_semantics: bool = False,
    ) -> tuple[ModuleGeometryPlan, CompiledSchematic]:
        """Compile once and return both public ModuleGeometryPlan and CompiledSchematic."""
        if (side := self._try_compile_sketch_sidecar(module, dc_op=dc_op, solver=solver, instance_prefix=instance_prefix, use_cktir_semantics=use_cktir_semantics)) is not None:
            from .sketch import lock_to_geometry_plan
            return lock_to_geometry_plan(module, side[0]), side[1]  # type: ignore[arg-type]
        snap, compiled = self.compile_with_snapshot(
            module, dc_op=dc_op, solver=solver, instance_prefix=instance_prefix,
            max_stub_span_x=max_stub_span_x, use_cktir_semantics=use_cktir_semantics,
        )
        return geometry_plan_from_snapshot(module, snap, grid_step=float(self.config.grid_unit)), compiled

    def compile(
        self,
        module: Module,
        *,
        dc_op: Mapping[str, float] | None = None,
        solver: str = "default",
        instance_prefix: str = "",
        max_stub_span_x: float | None = None,
        use_cktir_semantics: bool = False,
    ) -> CompiledSchematic:
        """Compile a coordinate-free CktIR Module into a zero-trust audited schematic."""
        return self.compile_with_geometry(
            module, dc_op=dc_op, solver=solver, instance_prefix=instance_prefix,
            max_stub_span_x=max_stub_span_x, use_cktir_semantics=use_cktir_semantics,
        )[1]

    def compile_geometry(self, module: Module, *, solver: str = "default", use_cktir_semantics: bool = False) -> ModuleGeometryPlan:
        """Return complete, deterministic module placement and routed wire-segment geometry."""
        return self.compile_with_geometry(module, solver=solver, use_cktir_semantics=use_cktir_semantics)[0]
