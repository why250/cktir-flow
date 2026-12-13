"""Layer A: Semantic SchematicBox IR builder folding motifs, devices, and instances."""
from __future__ import annotations

from dataclasses import dataclass

from cktir.model import Module
from cktir.motifs import Motif, classify_rails, detect_motifs


@dataclass(frozen=True)
class SchematicBox:
    """Box IR unit folding a motif, single device, or submodule into a semantic placement block."""

    box_id: str
    kind: str
    lane: str  # "signal" | "stack" | "bias" | "latch"
    devices: tuple[str, ...] = ()
    instances: tuple[str, ...] = ()
    external_nets: tuple[str, ...] = ()
    internal_45_cross: bool = False
    motif: Motif | None = None


def build_box_ir(module: Module, motifs: list[Motif] | None = None) -> list[SchematicBox]:
    """Fold detected motifs, devices, and instances into Box IR for P2-P4 placement."""
    power_rails, ground_rails = classify_rails(module)
    all_rails = power_rails | ground_rails
    detected = motifs if motifs is not None else detect_motifs(module)

    boxes: list[SchematicBox] = []
    assigned: set[str] = set()

    def _ext_nets(refs: tuple[str, ...]) -> tuple[str, ...]:
        nets: set[str] = set()
        for ref in refs:
            dev = module.devices.get(ref)
            if dev:
                for net in dev.pins.values():
                    if net not in all_rails:
                        nets.add(net)
        return tuple(sorted(nets))

    lane_map = {
        "cross_coupled_pair": "latch",
        "diff_pair": "signal",
        "current_mirror": "bias",
        "tail_source": "bias",
        "cascode": "stack",
        "transmission_gate": "signal",
        "resistor_ladder": "bias",
    }
    priority = (
        "cross_coupled_pair",
        "diff_pair",
        "current_mirror",
        "tail_source",
        "cascode",
        "transmission_gate",
        "resistor_ladder",
    )
    box_idx = 0
    for kind in priority:
        for m in detected:
            if m.kind != kind:
                continue
            if any(r in assigned for r in m.devices):
                continue
            box_idx += 1
            boxes.append(
                SchematicBox(
                    box_id=f"B{box_idx}_{kind}",
                    kind=kind,
                    lane=lane_map[kind],
                    devices=m.devices,
                    external_nets=_ext_nets(m.devices),
                    internal_45_cross=(kind == "cross_coupled_pair"),
                    motif=m,
                )
            )
            assigned.update(m.devices)

    for inst in module.instances.values():
        box_idx += 1
        ext = tuple(sorted(n for n in inst.pin_bindings.values() if n not in all_rails))
        boxes.append(
            SchematicBox(
                box_id=f"B{box_idx}_inst_{inst.name}",
                kind="instance",
                lane="signal",
                instances=(inst.name,),
                external_nets=ext,
            )
        )

    for ref, dev in module.devices.items():
        if ref in assigned:
            continue
        box_idx += 1
        role = (dev.params.get("role") or "").lower()
        lane = "bias" if any(k in role for k in ("bias", "tail", "rst", "mirror")) else "signal"
        boxes.append(
            SchematicBox(
                box_id=f"B{box_idx}_dev_{ref}",
                kind="device",
                lane=lane,
                devices=(ref,),
                external_nets=_ext_nets((ref,)),
            )
        )
        assigned.add(ref)

    return boxes
