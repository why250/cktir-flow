"""Layer A — Unified indexed bus-bit parser & folded DeviceArray/InstanceArray/PortBus normalizer."""
from __future__ import annotations

import re
from contextlib import suppress
from dataclasses import replace

from cktir.model import Device, Instance, Module, Port

_BRACKET_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_]*)\[(0|[1-9]\d*)\]$")
_ANGLE_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_]*)<(0|[1-9]\d*)>$")
_SUFFIX_RE = re.compile(r"^([A-Za-z_]+?)(0|[1-9]\d*)$")
_VECTOR_SLICE_RE = re.compile(r"(?:<[0-9]+:[0-9]+>|\[[0-9]+:[0-9]+\])$")


def is_vector_bus_name(name: str) -> bool:
    """Return True when ``name`` carries a vector slice suffix such as ``<0:7>`` or ``[11:0]``."""
    return bool(name and _VECTOR_SLICE_RE.search(name))


def split_bus_bit(name: str) -> tuple[str, int, str] | None:
    """Parse an indexed bus net name into ``(stem, index, syntax)``."""
    if not name:
        return None
    m = _BRACKET_RE.match(name)
    if m:
        return (m.group(1), int(m.group(2)), "bracket")
    m = _ANGLE_RE.match(name)
    if m:
        return (m.group(1), int(m.group(2)), "angle")
    m = _SUFFIX_RE.match(name)
    if m:
        return (m.group(1), int(m.group(2)), "suffix")
    return None


def fold_module_arrays(module: Module) -> Module:
    """Collapse expanded DeviceArray/InstanceArray/PortBus members into compact folded symbols.

    Returns ``module`` unchanged when no vector array descriptors are present (or on older cktir
    host versions that do not expose ``device_arrays`` / ``instance_arrays``).
    """
    dev_arrays = tuple(getattr(module, "device_arrays", ()) or ())
    inst_arrays = tuple(getattr(module, "instance_arrays", ()) or ())
    port_buses = tuple(getattr(module, "port_buses", ()) or ())
    if not dev_arrays and not inst_arrays and not port_buses:
        return module

    folded_dev_members = {m for arr in dev_arrays for m in arr.members}
    folded_inst_members = {m for arr in inst_arrays for m in arr.members}

    new_devices = {ref: dev for ref, dev in module.devices.items() if ref not in folded_dev_members}
    for arr in dev_arrays:
        params = dict(arr.params)
        if getattr(arr, "weight_mode", "uniform") == "binary_weighted" and "weight" not in params:
            params["weight"] = "2^k"
        new_devices[arr.raw_ref] = Device(
            ref=arr.raw_ref,
            kind=arr.kind,
            variant=arr.variant,
            pins=dict(arr.pin_bindings),
            value=arr.value,
            params=params,
        )

    new_instances = {name: inst for name, inst in module.instances.items() if name not in folded_inst_members}
    for arr in inst_arrays:
        new_instances[arr.raw_name] = Instance(
            name=arr.raw_name,
            module_name=arr.module_name,
            pin_bindings=dict(arr.pin_bindings),
            param_bindings=dict(arr.param_bindings),
        )

    referenced_nets = {
        net for dev in new_devices.values() for net in dev.pins.values() if net
    } | {
        net for inst in new_instances.values() for net in inst.pin_bindings.values() if net
    }
    new_ports = dict(module.ports)
    for bus in port_buses:
        if bus.raw_name in referenced_nets:
            for member in bus.members:
                if member not in referenced_nets:
                    new_ports.pop(member, None)
            new_ports[bus.raw_name] = Port(name=bus.raw_name, direction=bus.direction, category=bus.category)

    if not dev_arrays and not inst_arrays and new_ports == module.ports:
        return module
    folded = replace(module, ports=new_ports, devices=new_devices, instances=new_instances)
    for attr, val in (("port_buses", port_buses), ("device_arrays", dev_arrays), ("instance_arrays", inst_arrays)):
        with suppress(AttributeError):
            setattr(folded, attr, val)
    return folded
