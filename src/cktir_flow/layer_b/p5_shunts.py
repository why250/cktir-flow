"""Layer B — P5: Shunt/bypass corridor attachment and local substrate tie identification."""
from __future__ import annotations

from cktir.model import Module

from .snapshot import PassSnapshot


def run_p5_shunts(module: Module, snap: PassSnapshot) -> PassSnapshot:
    """Execute P5: identify shunt/bypass passives and local MOSFET/BJT substrate ties."""
    all_rails = set(snap.power_rails | snap.ground_rails)
    shunts: list[tuple[str, str]] = []
    substrate_ties: list[tuple[str, str]] = []

    # Map each non-rail net to active host devices
    net_hosts: dict[str, list[str]] = {}
    for ref in snap.device_order:
        dev = module.devices[ref]
        kind = dev.kind.lower()
        if kind in ("nmos", "pmos", "npn", "pnp"):
            for pname in ("D", "G", "S", "C", "B", "E"):
                net = dev.pins.get(pname)
                if net and net not in all_rails:
                    net_hosts.setdefault(net, []).append(ref)
            # Record local substrate tie (B/SUB connected to S or rail)
            body_net = dev.pins.get("B") or dev.pins.get("SUB")
            if body_net:
                substrate_ties.append((ref, body_net))

    # Identify two-terminal passives with one pin on a rail and one pin on a signal node
    for ref in snap.device_order:
        dev = module.devices[ref]
        if dev.kind.lower() not in ("cap", "res", "ind") or "CTRL" in dev.pins:
            continue
        nets = [n for n in (dev.pins.get("P"), dev.pins.get("N")) if n]
        if len(nets) != 2:
            continue
        rail_pins = [n for n in nets if n in all_rails]
        sig_pins = [n for n in nets if n not in all_rails]
        if len(rail_pins) == 1 and len(sig_pins) == 1:
            hosts = net_hosts.get(sig_pins[0], [])
            if hosts:
                shunts.append((ref, hosts[0]))

    return snap.evolve(
        "P5",
        shunt_attachments=tuple(sorted(shunts)),
        substrate_ties=tuple(sorted(substrate_ties)),
    )
