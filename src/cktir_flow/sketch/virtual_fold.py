"""SVS-preserving virtual CMOS cell folding (inv, tgate, nand2, nor2) with analog-motif protection."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass, replace
from typing import Literal

from cktir.model import Design, Device, Instance, Module, Port
from cktir.motifs import classify_rails, detect_motifs
from cktir.svs import check_svs

VirtualCellKind = Literal["inv", "tgate", "nand2", "nor2"]
_ALL_KINDS: tuple[VirtualCellKind, ...] = ("nand2", "nor2", "inv", "tgate")
_CORE_MOTIFS = frozenset({"diff_pair", "current_mirror", "cross_coupled_pair"})
_Match = tuple[VirtualCellKind, tuple[str, ...], dict[str, str], dict[str, dict[str, str]]]


@dataclass(frozen=True)
class VirtualCellGroup:
    inst_name: str
    subckt_name: str
    kind: VirtualCellKind
    symbol_hint: Literal["inv", "box"]
    member_refs: tuple[str, ...]
    pin_bindings: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class VirtualFoldResult:
    top_module: Module
    sub_modules: dict[str, Module]
    folded_groups: tuple[VirtualCellGroup, ...]
    summary: dict[str, int]


def _bulk_ok(dev: Device, rails: frozenset[str]) -> bool:
    b = dev.pins.get("B")
    return b is None or b in rails or b == dev.pins.get("S")


def _bpin(dev: Device, rail_port: str, src_port: str, rails: frozenset[str]) -> dict[str, str]:
    return {} if "B" not in dev.pins else {"B": rail_port if dev.pins["B"] in rails else src_port}


def _net_degrees(module: Module) -> dict[str, int]:
    deg: dict[str, int] = defaultdict(int)
    for p in module.ports:
        deg[p] += 1
    for dev in module.devices.values():
        for net in dev.pins.values():
            deg[net] += 1
    for inst in module.instances.values():
        for net in inst.pin_bindings.values():
            deg[net] += 1
    return deg


def _fresh_name(prefix: str, taken: set[str]) -> str:
    idx = 0
    while f"{prefix}_{idx}" in taken:
        idx += 1
    name = f"{prefix}_{idx}"
    taken.add(name)
    return name


def _detect_series_parallel(
    kind: Literal["nand2", "nor2"], par_devs: list[Device], ser_devs: list[Device],
    used: set[str], par_rails: frozenset[str], ser_rails: frozenset[str],
    rails: frozenset[str], deg: dict[str, int], ports: frozenset[str],
) -> list[_Match]:
    found: list[_Match] = []
    par_by_ys: dict[tuple[str, str], list[Device]] = defaultdict(list)
    for d in par_devs:
        s, y, g = d.pins.get("S"), d.pins.get("D"), d.pins.get("G")
        if d.ref not in used and s in par_rails and y and y not in rails and g and _bulk_ok(d, par_rails):
            par_by_ys[(y, s)].append(d)
    par_rp, ser_rp = ("VDD", "VSS") if kind == "nand2" else ("VSS", "VDD")
    for (y, prail), plist in sorted(par_by_ys.items()):
        if len(plist) < 2:
            continue
        for s_y in [d for d in ser_devs if d.ref not in used and d.pins.get("D") == y and _bulk_ok(d, ser_rails)]:
            mid = s_y.pins.get("S")
            if not mid or mid in rails or mid in ports or deg.get(mid, 0) != 2:
                continue
            for s_r in ser_devs:
                if s_y.ref in used or s_r.ref in used or s_r.ref == s_y.ref:
                    continue
                if s_r.pins.get("D") != mid or s_r.pins.get("S") not in ser_rails or not _bulk_ok(s_r, ser_rails):
                    continue
                ga, gb, srail = s_y.pins.get("G", ""), s_r.pins.get("G", ""), s_r.pins["S"]
                if not ga or not gb:
                    continue
                cand_p = [p for p in plist if p.ref not in used]
                pa = next((p for p in cand_p if p.pins.get("G") == ga), None)
                pb = next((p for p in cand_p if pa and p.ref != pa.ref and p.pins.get("G") == gb), None)
                if pa is None or pb is None:
                    continue
                refs = (pa.ref, pb.ref, s_y.ref, s_r.ref)
                used.update(refs)
                pmap = {
                    pa.ref: {"D": "Y", "G": "A", "S": par_rp, **_bpin(pa, par_rp, par_rp, par_rails)},
                    pb.ref: {"D": "Y", "G": "B", "S": par_rp, **_bpin(pb, par_rp, par_rp, par_rails)},
                    s_y.ref: {"D": "Y", "G": "A", "S": "_mid", **_bpin(s_y, ser_rp, "_mid", ser_rails)},
                    s_r.ref: {"D": "_mid", "G": "B", "S": ser_rp, **_bpin(s_r, ser_rp, ser_rp, ser_rails)},
                }
                found.append((kind, refs, {"A": ga, "B": gb, "Y": y, par_rp: prail, ser_rp: srail}, pmap))
                break
    return found


def _detect_inv(
    pmos: list[Device], nmos: list[Device], used: set[str],
    p_rails: frozenset[str], g_rails: frozenset[str], rails: frozenset[str],
) -> list[_Match]:
    found: list[_Match] = []
    n_by_gy: dict[tuple[str, str], list[Device]] = defaultdict(list)
    for n in nmos:
        g, y, s = n.pins.get("G"), n.pins.get("D"), n.pins.get("S")
        if n.ref not in used and s in g_rails and g and y and g != y and g not in rails and y not in rails and _bulk_ok(n, g_rails):
            n_by_gy[(g, y)].append(n)
    for p in pmos:
        g, y, s = p.pins.get("G"), p.pins.get("D"), p.pins.get("S")
        if p.ref in used or s not in p_rails or not g or not y or g == y or g in rails or y in rails or not _bulk_ok(p, p_rails):
            continue
        n = next((c for c in n_by_gy.get((g, y), ()) if c.ref not in used), None)
        if n is None:
            continue
        used.update((p.ref, n.ref))
        pmap = {
            p.ref: {"S": "VDD", "G": "A", "D": "Y", **_bpin(p, "VDD", "VDD", p_rails)},
            n.ref: {"D": "Y", "G": "A", "S": "VSS", **_bpin(n, "VSS", "VSS", g_rails)},
        }
        found.append(("inv", (p.ref, n.ref), {"A": g, "Y": y, "VDD": s, "VSS": n.pins["S"]}, pmap))
    return found


def _detect_tgate(
    pmos: list[Device], nmos: list[Device], used: set[str],
    p_rails: frozenset[str], g_rails: frozenset[str], rails: frozenset[str],
) -> list[_Match]:
    found: list[_Match] = []
    n_by_ds: dict[frozenset[str], list[Device]] = defaultdict(list)
    for n in nmos:
        dn, sn, gn = n.pins.get("D"), n.pins.get("S"), n.pins.get("G")
        if n.ref not in used and dn and sn and gn and dn != sn and dn not in rails and sn not in rails:
            n_by_ds[frozenset((dn, sn))].append(n)
    for p in pmos:
        dn, sn, enb = p.pins.get("D"), p.pins.get("S"), p.pins.get("G")
        if p.ref in used or not dn or not sn or not enb or dn == sn or dn in rails or sn in rails:
            continue
        n = next((c for c in n_by_ds.get(frozenset((dn, sn)), ()) if c.ref not in used and c.pins.get("G") != enb), None)
        if n is None:
            continue
        a_net, b_net = sorted((dn, sn))
        vdd = p.pins.get("B") if p.pins.get("B") in p_rails else (sorted(p_rails)[0] if p_rails else "VDD")
        vss = n.pins.get("B") if n.pins.get("B") in g_rails else (sorted(g_rails)[0] if g_rails else "VSS")
        if ("B" in p.pins and p.pins["B"] not in {a_net, b_net, vdd}) or ("B" in n.pins and n.pins["B"] not in {a_net, b_net, vss}):
            continue
        used.update((p.ref, n.ref))
        em = {a_net: "A", b_net: "B"}
        pmap = {
            p.ref: {"D": em[p.pins["D"]], "S": em[p.pins["S"]], "G": "ENB", **({"B": "VDD" if p.pins["B"] == vdd else em[p.pins["B"]]} if "B" in p.pins else {})},
            n.ref: {"D": em[n.pins["D"]], "S": em[n.pins["S"]], "G": "EN", **({"B": "VSS" if n.pins["B"] == vss else em[n.pins["B"]]} if "B" in n.pins else {})},
        }
        found.append(("tgate", (p.ref, n.ref), {"A": a_net, "B": b_net, "EN": n.pins["G"], "ENB": enb, "VDD": vdd, "VSS": vss}, pmap))
    return found


def detect_virtual_cells(module: Module, *, kinds: Collection[VirtualCellKind] = _ALL_KINDS) -> tuple[VirtualCellGroup, ...]:
    """Detect disjoint CMOS inv/tgate/nand2/nor2 cells while strictly protecting analog motifs."""
    return fold_virtual_cells(module, kinds=kinds, verify=False).folded_groups


def verify_virtual_fold_svs(orig_module: Module, result: VirtualFoldResult) -> bool:
    """Prove exact primitive bijection and host 1-WL SVS equality between original and folded modules."""
    flat_devs: dict[str, Device] = dict(result.top_module.devices)
    for inst in result.top_module.instances.values():
        sub = result.sub_modules.get(inst.module_name)
        if sub is None:
            continue
        for ref, dev in sub.devices.items():
            if ref in flat_devs:
                raise ValueError(f"Duplicate flattened device ref {ref!r}")
            flat_devs[ref] = replace(dev, pins={p: inst.pin_bindings.get(n, f"{inst.name}__{n}") for p, n in dev.pins.items()})
    if set(flat_devs) != set(orig_module.devices):
        raise ValueError("Flattened device set does not match original module")
    for ref, orig_dev in orig_module.devices.items():
        fdev = flat_devs[ref]
        if (fdev.kind, fdev.variant, fdev.value, fdev.params) != (orig_dev.kind, orig_dev.variant, orig_dev.value, orig_dev.params) or set(fdev.pins) != set(orig_dev.pins):
            raise ValueError(f"Device metadata or pin mismatch on {ref!r}")
    svs = check_svs(
        Design(root=orig_module, modules={orig_module.name: orig_module}),
        Design(root=result.top_module, modules={result.top_module.name: result.top_module, **result.sub_modules}),
    )
    if not svs.equivalent:
        raise ValueError(f"Virtual fold failed host 1-WL SVS check: {svs.summary}")
    return True


def fold_virtual_cells(
    module: Module, *, kinds: Collection[VirtualCellKind] = _ALL_KINDS, verify: bool = True,
) -> VirtualFoldResult:
    """Fold non-analog CMOS gates into virtual Instances + drill-down sub_modules with SVS proof."""
    enabled = set(kinds)
    p_rails, g_rails = classify_rails(module)
    rails, motifs = p_rails | g_rails, detect_motifs(module)
    used: set[str] = {r for m in motifs if str(m.kind) in _CORE_MOTIFS for r in m.devices}
    cascode_refs = {r for m in motifs if str(m.kind) == "cascode" for r in m.devices}
    deg, port_names = _net_degrees(module), frozenset(module.ports)
    pmos = [d for _, d in sorted(module.devices.items()) if str(d.kind).lower() == "pmos"]
    nmos = [d for _, d in sorted(module.devices.items()) if str(d.kind).lower() == "nmos"]

    matches: list[_Match] = []
    if "nand2" in enabled:
        matches.extend(_detect_series_parallel("nand2", pmos, nmos, used, p_rails, g_rails, rails, deg, port_names))
    if "nor2" in enabled:
        matches.extend(_detect_series_parallel("nor2", nmos, pmos, used, g_rails, p_rails, rails, deg, port_names))
    used.update(cascode_refs)
    if "inv" in enabled:
        matches.extend(_detect_inv(pmos, nmos, used, p_rails, g_rails, rails))
    if "tgate" in enabled:
        matches.extend(_detect_tgate(pmos, nmos, used, p_rails, g_rails, rails))

    taken_insts, taken_subs = set(module.instances) | set(module.devices), {module.name}
    rem_devs, new_insts, sub_modules = dict(module.devices), dict(module.instances), {}
    groups: list[VirtualCellGroup] = []
    summary: dict[str, int] = {"inv": 0, "tgate": 0, "nand2": 0, "nor2": 0}
    for kind, refs, bindings, pin_maps in matches:
        iname, sname = _fresh_name(f"XV_{kind.upper()}", taken_insts), _fresh_name(f"_virt_{kind}", taken_subs)
        hint: Literal["inv", "box"] = "inv" if kind == "inv" else "box"
        sub_modules[sname] = Module(name=sname, ports={pn: Port(name=pn, direction="inout") for pn in bindings}, devices={r: replace(module.devices[r], pins=pin_maps[r]) for r in refs})
        new_insts[iname] = Instance(name=iname, module_name=sname, pin_bindings=dict(bindings))
        for r in refs:
            rem_devs.pop(r, None)
        groups.append(VirtualCellGroup(iname, sname, kind, hint, refs, tuple(bindings.items())))
        summary[kind] += 1

    result = VirtualFoldResult(replace(module, devices=rem_devs, instances=new_insts), sub_modules, tuple(groups), summary)
    if verify and groups:
        verify_virtual_fold_svs(module, result)
    return result


__all__ = ["VirtualCellGroup", "VirtualCellKind", "VirtualFoldResult", "detect_virtual_cells", "fold_virtual_cells", "verify_virtual_fold_svs"]
