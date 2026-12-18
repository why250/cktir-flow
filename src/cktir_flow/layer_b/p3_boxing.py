"""Layer B — P3: Rigid quotient boxing, 3-pole SPQR decomposition, and passive array folding."""
from __future__ import annotations

import math
import re
from collections import defaultdict

from cktir.model import Module

from .snapshot import FoldedArrayBank, FoldedArrayGroup, PassSnapshot, QuotientBox
from .spqr_decomp import run_3pole_spqr_decomposition

_INDEX_RE = re.compile(r"(\d+)$")


def _natural_sort_key(ref: str) -> tuple[int, str, int]:
    """Sort array elements naturally (e.g., C_P0, C_P1, ..., C_P7, C_DUMMY_P)."""
    m = _INDEX_RE.search(ref)
    if m:
        return (0, ref[: m.start()], int(m.group(1)))
    return (1, ref, 0)


def _detect_rc_series_boxes(module: Module, all_rails: set[str]) -> list[QuotientBox]:
    """Detect series resistor-capacitor Miller compensation branches (R-C sharing a degree-2 internal net)."""
    net_to_devs: dict[str, list[str]] = defaultdict(list)
    for ref in sorted(module.devices):
        dev = module.devices[ref]
        for net in dev.pins.values():
            if net and net not in all_rails:
                net_to_devs[net].append(ref)

    boxes: list[QuotientBox] = []
    used: set[str] = set()
    for net in sorted(net_to_devs):
        if net in module.ports:
            continue
        devs = sorted(set(net_to_devs[net]))
        if len(devs) != 2:
            continue
        d0, d1 = module.devices[devs[0]], module.devices[devs[1]]
        kinds = {d0.kind.lower(), d1.kind.lower()}
        if kinds == {"res", "cap"} and devs[0] not in used and devs[1] not in used:
            outer_nets = sorted(
                {
                    n
                    for d in (d0, d1)
                    for n in d.pins.values()
                    if n and n != net and n not in all_rails
                }
            )
            boxes.append(
                QuotientBox(
                    box_id=f"qbox_rc_{devs[0]}_{devs[1]}",
                    kind="rc_series",
                    member_refs=(devs[0], devs[1]),
                    terminal_nets=tuple(outer_nets),
                )
            )
            used.update(devs)
    return boxes


def _detect_folded_passive_arrays(
    module: Module,
    all_rails: set[str],
    *,
    min_bank_size: int = 5,
) -> list[FoldedArrayGroup]:
    """Detect high-fanout parallel passive arrays (e.g., CDAC_ARRAY_8B) and fold into multi-row matrices."""
    # Group two-terminal passives by (kind, shared_net)
    net_passives: dict[tuple[str, str], list[str]] = defaultdict(list)
    for ref in sorted(module.devices):
        dev = module.devices[ref]
        kind = dev.kind.lower()
        if kind not in ("cap", "res"):
            continue
        for net in set(dev.pins.values()):
            if net and net not in all_rails:
                net_passives[(kind, net)].append(ref)

    # Select maximal disjoint banks with >= min_bank_size elements
    candidates = sorted(
        ((len(refs), kind, net, sorted(refs, key=_natural_sort_key)) for (kind, net), refs in net_passives.items() if len(refs) >= min_bank_size),
        key=lambda item: (-item[0], item[1], item[2]),
    )
    claimed: set[str] = set()
    banks_by_kind: dict[str, list[FoldedArrayBank]] = defaultdict(list)
    for _, kind, net, refs in candidates:
        avail = [r for r in refs if r not in claimed]
        if len(avail) < min_bank_size:
            continue
        claimed.update(avail)
        n = len(avail)
        # Fold into near-square matrix (e.g. 9 -> 3x3, 8 -> 2x4, 16 -> 4x4)
        cols = max(2, min(4, math.ceil(math.sqrt(n))))
        rows = math.ceil(n / cols)
        bank_idx = len(banks_by_kind[kind])
        banks_by_kind[kind].append(
            FoldedArrayBank(
                bank_id=f"{kind}_bank_{net}",
                common_net=net,
                member_refs=tuple(avail),
                rows=rows,
                cols=cols,
                mirrored=(bank_idx % 2 == 1),
            )
        )

    groups: list[FoldedArrayGroup] = []
    for kind in sorted(banks_by_kind):
        banks = banks_by_kind[kind]
        # Prefer P-bank first, N-bank second for differential symmetry
        banks.sort(key=lambda b: (0 if b.common_net.upper().endswith("P") else 1, b.common_net))
        norm_banks = tuple(
            FoldedArrayBank(
                bank_id=b.bank_id,
                common_net=b.common_net,
                member_refs=b.member_refs,
                rows=b.rows,
                cols=b.cols,
                mirrored=(idx % 2 == 1 and len(banks) == 2),
            )
            for idx, b in enumerate(banks)
        )
        groups.append(
            FoldedArrayGroup(
                group_id=f"folded_{kind}_array",
                device_kind=kind,
                banks=norm_banks,
            )
        )
    return groups


def run_p3_boxing(module: Module, snap: PassSnapshot) -> PassSnapshot:
    """Execute P3: package rigid quotient boxes, run 3-pole SPQR decomposition, and fold passive arrays."""
    all_rails = set(snap.power_rails | snap.ground_rails)
    rc_boxes = _detect_rc_series_boxes(module, all_rails)
    spqr_decomp = run_3pole_spqr_decomposition(
        module,
        power_rails=snap.power_rails,
        ground_rails=snap.ground_rails,
        feedback_cuts=snap.feedback_cuts,
    )
    folded_arrays = _detect_folded_passive_arrays(module, all_rails)
    return snap.evolve(
        "P3",
        quotient_boxes=tuple(rc_boxes),
        spqr_components=spqr_decomp.components,
        folded_arrays=tuple(folded_arrays),
    )
