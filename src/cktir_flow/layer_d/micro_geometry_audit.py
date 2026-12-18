"""Layer D — Deterministic micro-geometry readability audits for compiled schematics."""
from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from cktir.model import Module

from ..layer_a.primitives import SymbolRender

_ACTIVE_KINDS: frozenset[str] = frozenset({"nmos", "pmos", "npn", "pnp"})
_TWO_TERM_KINDS: frozenset[str] = frozenset({"res", "cap", "ind", "diode", "isrc", "vsrc"})
_PASSIVE_KINDS: frozenset[str] = frozenset({"res", "cap", "ind"})
_PATH_D_RE = re.compile(r'<path[^>]*\bd="([^"]+)"')
_TOKEN_RE = re.compile(r"[ML]\s*(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)")


@dataclass(frozen=True)
class MicroGeometryAuditReport:
    """Deterministic micro-geometry readability audit for a compiled schematic."""

    port_immediate_bends: tuple[str, ...] = ()
    unbridged_mirror_gates: tuple[tuple[str, str], ...] = ()
    misaligned_vertical_stacks: tuple[tuple[str, str], ...] = ()
    off_span_shunt_passives: tuple[str, ...] = ()

    @property
    def total_defects(self) -> int:
        return (
            len(self.port_immediate_bends)
            + len(self.unbridged_mirror_gates)
            + len(self.misaligned_vertical_stacks)
            + len(self.off_span_shunt_passives)
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "port_immediate_bends": list(self.port_immediate_bends),
            "unbridged_mirror_gates": [list(p) for p in self.unbridged_mirror_gates],
            "misaligned_vertical_stacks": [list(p) for p in self.misaligned_vertical_stacks],
            "off_span_shunt_passives": list(self.off_span_shunt_passives),
            "total_defects": self.total_defects,
        }


def extract_svg_wire_segments(svg_text: str) -> list[tuple[float, float, float, float]]:
    """Extract orthogonal wire segments from ``data-net`` SVG ``<path>`` elements."""
    segs: list[tuple[float, float, float, float]] = []
    for line in svg_text.splitlines():
        if "data-net=" not in line or "<path" not in line:
            continue
        m = _PATH_D_RE.search(line)
        if not m:
            continue
        d_attr = m.group(1)
        cur: tuple[float, float] | None = None
        for part in re.finditer(r"([ML])\s*(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)", d_attr):
            cmd, xs, ys = part.group(1), float(part.group(2)), float(part.group(3))
            if cmd == "M":
                cur = (xs, ys)
            elif cmd == "L" and cur is not None:
                if abs(cur[0] - xs) >= 0.5 or abs(cur[1] - ys) >= 0.5:
                    segs.append((cur[0], cur[1], xs, ys))
                cur = (xs, ys)
    return segs


def _is_vertical_two_term(sym: SymbolRender) -> bool:
    return (
        "P" in sym.pins
        and "N" in sym.pins
        and abs(sym.pins["P"][0] - sym.pins["N"][0]) < 1.0
    )


def _pt_near(a: tuple[float, float], b: tuple[float, float], tol: float = 1.0) -> bool:
    return abs(a[0] - b[0]) <= tol and abs(a[1] - b[1]) <= tol


def audit_port_immediate_bends(
    wire_segments: Sequence[tuple[float, float, float, float]],
    port_anchors: Mapping[str, tuple[float, float]],
    *,
    max_stub_px: float = 24.0,
) -> tuple[str, ...]:
    """Flag edge ports that bend vertically immediately upon exiting their port badge."""
    if not port_anchors or not wire_segments:
        return ()
    flagged: list[str] = []
    for pname in sorted(port_anchors):
        anchor = port_anchors[pname]
        touching_v = False
        short_h_ends: list[tuple[float, float]] = []
        long_h = False
        for x1, y1, x2, y2 in wire_segments:
            p1, p2 = (x1, y1), (x2, y2)
            if _pt_near(p1, anchor):
                other = p2
            elif _pt_near(p2, anchor):
                other = p1
            else:
                continue
            if abs(x1 - x2) < 0.5 and abs(y1 - y2) >= 4.0:
                touching_v = True
            elif abs(y1 - y2) < 0.5:
                if abs(x1 - x2) > max_stub_px:
                    long_h = True
                elif abs(x1 - x2) >= 1.0:
                    short_h_ends.append(other)
        if long_h:
            continue
        if touching_v:
            flagged.append(pname)
            continue
        if short_h_ends:
            has_turn = any(
                abs(x1 - x2) < 0.5
                and abs(y1 - y2) >= 4.0
                and (_pt_near((x1, y1), end) or _pt_near((x2, y2), end))
                for end in short_h_ends
                for x1, y1, x2, y2 in wire_segments
            )
            if has_turn:
                flagged.append(pname)
    return tuple(flagged)


def _span_covered_horizontally(
    x_lo: float,
    x_hi: float,
    y: float,
    wire_segments: Sequence[tuple[float, float, float, float]],
    tol: float = 1.0,
) -> bool:
    intervals: list[tuple[float, float]] = []
    for x1, y1, x2, y2 in wire_segments:
        if abs(y1 - y) <= tol and abs(y2 - y) <= tol:
            a, b = (x1, x2) if x1 <= x2 else (x2, x1)
            if b >= x_lo - tol and a <= x_hi + tol:
                intervals.append((max(a, x_lo), min(b, x_hi)))
    if not intervals:
        return False
    intervals.sort()
    cur_lo, cur_hi = intervals[0]
    if cur_lo > x_lo + tol:
        return False
    for a, b in intervals[1:]:
        if a > cur_hi + tol:
            return False
        cur_hi = max(cur_hi, b)
    return cur_hi >= x_hi - tol


def audit_unbridged_mirror_gates(
    module: Module,
    placed_devs: Mapping[str, SymbolRender],
    wire_segments: Sequence[tuple[float, float, float, float]],
    power_rails: Collection[str],
    ground_rails: Collection[str],
) -> tuple[tuple[str, str], ...]:
    """Flag facing collinear active-device gates on the same net that lack a direct 0-bend horizontal spine."""
    all_rails = set(power_rails) | set(ground_rails)
    net_gates: dict[str, list[tuple[str, float, float, int]]] = defaultdict(list)
    for ref, sym in placed_devs.items():
        dev = module.devices.get(ref)
        if dev is None or dev.kind not in _ACTIVE_KINDS:
            continue
        cx = 0.5 * (sym.bbox[0] + sym.bbox[2])
        for pn in ("G", "B"):
            if pn not in sym.pins:
                continue
            net = dev.pins.get(pn, "")
            if net and net not in all_rails:
                gx, gy = sym.pins[pn]
                facing = 1 if gx > cx else -1
                net_gates[net].append((ref, gx, gy, facing))

    unbridged: set[tuple[str, str]] = set()
    for entries in net_gates.values():
        if len(entries) < 2:
            continue
        for i in range(len(entries)):
            r1, x1, y1, f1 = entries[i]
            for j in range(i + 1, len(entries)):
                r2, x2, y2, f2 = entries[j]
                if r1 == r2 or abs(y1 - y2) >= 1.0 or abs(x1 - x2) < 16.0:
                    continue
                left_f, right_f = (f1, f2) if x1 < x2 else (f2, f1)
                if not (left_f == 1 and right_f == -1):
                    continue
                x_lo, x_hi = (x1, x2) if x1 < x2 else (x2, x1)
                blocked = any(
                    oref not in (r1, r2)
                    and sr.bbox[0] < x_hi - 2.0
                    and sr.bbox[2] > x_lo + 2.0
                    and sr.bbox[1] + 2.0 < y1 < sr.bbox[3] - 2.0
                    for oref, sr in placed_devs.items()
                )
                if blocked:
                    continue
                if not _span_covered_horizontally(x_lo, x_hi, y1, wire_segments):
                    unbridged.add((min(r1, r2), max(r1, r2)))
    return tuple(sorted(unbridged))


def audit_misaligned_vertical_stacks(
    module: Module,
    placed_devs: Mapping[str, SymbolRender],
    power_rails: Collection[str],
    ground_rails: Collection[str],
) -> tuple[tuple[str, str], ...]:
    """Flag vertically stacked channel/2-terminal device pairs sharing a net with a 0.5..48 px x-offset."""
    all_rails = set(power_rails) | set(ground_rails)
    channel_pins = {"D", "S", "C", "E"}
    net_chan: dict[str, list[tuple[str, float, float]]] = defaultdict(list)
    for ref, sym in placed_devs.items():
        dev = module.devices.get(ref)
        if dev is None:
            continue
        if dev.kind in _ACTIVE_KINDS:
            for pn, pt in sym.pins.items():
                if pn in channel_pins:
                    net = dev.pins.get(pn, "")
                    if net and net not in all_rails:
                        net_chan[net].append((ref, pt[0], pt[1]))
        elif dev.kind in _TWO_TERM_KINDS and _is_vertical_two_term(sym):
            for pn in ("P", "N"):
                net = dev.pins.get(pn, "")
                if net and net not in all_rails:
                    pt = sym.pins[pn]
                    net_chan[net].append((ref, pt[0], pt[1]))

    misaligned: set[tuple[str, str]] = set()
    for entries in net_chan.values():
        if len(entries) < 2:
            continue
        for i in range(len(entries)):
            r1, x1, y1 = entries[i]
            for j in range(i + 1, len(entries)):
                r2, x2, y2 = entries[j]
                if r1 != r2 and abs(y1 - y2) >= 40.0 and 0.5 < abs(x1 - x2) <= 48.0:
                    misaligned.add((min(r1, r2), max(r1, r2)))
    return tuple(sorted(misaligned))


def audit_off_span_shunt_passives(
    module: Module,
    placed_devs: Mapping[str, SymbolRender],
    power_rails: Collection[str],
    ground_rails: Collection[str],
) -> tuple[str, ...]:
    """Flag vertical shunt passives sitting outside their connected horizontal net span."""
    all_rails = set(power_rails) | set(ground_rails)
    net_pins: dict[str, list[tuple[str, float, float]]] = defaultdict(list)
    for ref, sym in placed_devs.items():
        dev = module.devices.get(ref)
        if dev is None:
            continue
        for pn, pt in sym.pins.items():
            net = dev.pins.get(pn, "")
            if net and net not in all_rails:
                net_pins[net].append((ref, pt[0], pt[1]))

    flagged: list[str] = []
    for ref in sorted(placed_devs):
        sym = placed_devs[ref]
        dev = module.devices.get(ref)
        if dev is None or dev.kind not in _PASSIVE_KINDS or not _is_vertical_two_term(sym):
            continue
        cur_x = sym.pins["P"][0]
        cur_y = 0.5 * (sym.pins["P"][1] + sym.pins["N"][1])
        already_aligned = any(
            oref != ref and abs(ox - cur_x) < 1.0 and abs(oy - sym.pins[pn][1]) >= 24.0
            for pn in ("P", "N")
            for oref, ox, oy in net_pins.get(dev.pins.get(pn, ""), ())
            if dev.pins.get(pn, "") not in all_rails
        )
        if already_aligned:
            continue
        off_span = False
        for pn in ("P", "N"):
            net = dev.pins.get(pn, "")
            if not net or net in all_rails:
                continue
            others = [(ox, oy) for oref, ox, oy in net_pins.get(net, ()) if oref != ref]
            for i in range(len(others)):
                x1, y1 = others[i]
                for j in range(i + 1, len(others)):
                    x2, y2 = others[j]
                    if abs(y1 - y2) >= 1.0 or abs(cur_y - y1) < 40.0:
                        continue
                    x_lo, x_hi = (x1, x2) if x1 < x2 else (x2, x1)
                    if x_hi - x_lo < 24.0:
                        continue
                    if not (x_lo + 8.0 <= cur_x <= x_hi - 8.0) and abs(0.5 * (x_lo + x_hi) - cur_x) <= 96.0:
                        off_span = True
                        break
                if off_span:
                    break
            if off_span:
                break
        if off_span:
            flagged.append(ref)
    return tuple(flagged)


def audit_micro_geometry(
    module: Module,
    placed_devs: Mapping[str, SymbolRender],
    wire_segments: Sequence[tuple[float, float, float, float]],
    port_anchors: Mapping[str, tuple[float, float]],
    power_rails: Collection[str],
    ground_rails: Collection[str],
) -> MicroGeometryAuditReport:
    """Run all 4 deterministic micro-geometry readability audits on a compiled schematic."""
    return MicroGeometryAuditReport(
        port_immediate_bends=audit_port_immediate_bends(wire_segments, port_anchors),
        unbridged_mirror_gates=audit_unbridged_mirror_gates(
            module, placed_devs, wire_segments, power_rails, ground_rails
        ),
        misaligned_vertical_stacks=audit_misaligned_vertical_stacks(
            module, placed_devs, power_rails, ground_rails
        ),
        off_span_shunt_passives=audit_off_span_shunt_passives(
            module, placed_devs, power_rails, ground_rails
        ),
    )


__all__ = [
    "MicroGeometryAuditReport",
    "audit_micro_geometry",
    "audit_misaligned_vertical_stacks",
    "audit_off_span_shunt_passives",
    "audit_port_immediate_bends",
    "audit_unbridged_mirror_gates",
    "extract_svg_wire_segments",
]
