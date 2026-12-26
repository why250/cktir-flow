"""Headless sketch synthesis loop and deterministic <20ms *.geom.json lockfile re-renderer."""
from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

from cktir.model import Module
from cktir.schematic import CompiledSchematic

from .compiler import compile_sketch
from .guard import audit_sketch_lock
from .labels import _est_bbox, solve_cohort_labels
from .priors import extract_synthesis_priors
from .render_svg import _passive_value_text, render_sketch_svg
from .types import (
    BranchSpec,
    GuardViolation,
    MarkerSpec,
    MirrorSpec,
    PlaceSpec,
    RailSpec,
    RepeatSpec,
    RouteSpec,
    SketchGeometryLock,
    SketchSpec,
    StubSpec,
)


def _ep(v: Any) -> Any:
    if v is None:
        return None
    if isinstance(v, (list, tuple)) and len(v) == 2:
        return (int(v[0]), int(v[1])) if isinstance(v[0], int) else (str(v[0]), str(v[1]))
    return v


def sketch_spec_from_dict(data: Mapping[str, Any]) -> SketchSpec:
    """Deserialize a JSON-like mapping into a typed ``SketchSpec``."""
    return SketchSpec(
        module_name=str(data["module_name"]),
        branches=tuple(
            BranchSpec(
                str(b["id"]), tuple(str(x) for x in b["items"]), int(b["axis_x"]), int(b["top_y"]),
                int(b.get("gap", 20)), tuple(b.get("orients", ())),
            )
            for b in data.get("branches", ())
        ),
        mirrors=tuple(
            MirrorSpec(
                str(m["id"]), str(m["source_id"]), int(m["symmetry_x"]),
                tuple((str(a), str(b)) for a, b in m.get("ref_map", ())),
            )
            for m in data.get("mirrors", ())
        ),
        places=tuple(
            PlaceSpec(
                str(p["ref"]), p.get("orient", "R0"),
                (int(p["at"][0]), int(p["at"][1])) if p.get("at") is not None else None,
                (str(p["align_pin"][0]), str(p["align_pin"][1]), str(p["align_pin"][2]), int(p["align_pin"][3]), int(p["align_pin"][4]))
                if p.get("align_pin") is not None else None,
                bool(p.get("explicit_bulk", False)),
                p.get("symbol_hint", "box"),
            )
            for p in data.get("places", ())
        ),
        rails=tuple(
            RailSpec(
                str(r["net"]), r["role"], int(r["y"]), (int(r["x_span"][0]), int(r["x_span"][1])),
                int(r["marker_x"]), tuple((str(a), str(b)) for a, b in r.get("taps", ())),
            )
            for r in data.get("rails", ())
        ),
        routes=tuple(
            RouteSpec(
                str(rt["net"]), rt["kind"], _ep(rt.get("a")), _ep(rt.get("b")),
                tuple((int(v[0]), int(v[1])) for v in rt.get("via", ())),
                rt.get("axis", "h"), int(rt.get("coord", 0)), tuple(_ep(t) for t in rt.get("taps", ())),
                str(rt.get("diode_ref", "")), rt.get("diode_side", "inner"),
                rt.get("side", "auto"), int(rt.get("pad_grids", 4)), int(rt.get("max_bends", 4)), bool(rt.get("label", False)),
            )
            for rt in data.get("routes", ())
        ),
        stubs=tuple(
            StubSpec(str(s["ref"]), str(s["pin"]), str(s["net"]), s.get("direction", "left"), int(s.get("length", 20)), None if s.get("show_port_circle") is None else bool(s["show_port_circle"]))
            for s in data.get("stubs", ())
        ),
        markers=tuple(
            MarkerSpec(str(m["ref"]), str(m["pin"]), str(m["net"]), m["role"], m.get("direction", "down"), int(m.get("length", 10)))
            for m in data.get("markers", ())
        ),
        repeats=tuple(
            RepeatSpec(str(rp["id"]), tuple(str(x) for x in rp["refs"]), int(rp["start_x"]), int(rp["start_y"]), int(rp.get("dx", 80)), int(rp.get("dy", 0)), rp.get("orient", "R0"), rp.get("symbol_hint", "box"))
            for rp in data.get("repeats", ())
        ),
    )


def synthesize_sketch_loop(
    module: Module, transport: Callable[[dict[str, Any]], Mapping[str, Any] | SketchSpec], *, max_repairs: int = 2,
    dc_op: Mapping[str, float] | None = None, show_values: bool = False, check_port_terminals: bool = False, theme: str | None = None,
) -> tuple[SketchGeometryLock, CompiledSchematic, tuple[GuardViolation, ...]]:
    """Run generate -> compile -> guard -> repair (<= max_repairs) -> cohort labels -> monochrome SVG."""
    priors = extract_synthesis_priors(module)
    violations: tuple[GuardViolation, ...] = ()
    lock = SketchGeometryLock(module_name=module.name)

    for attempt in range(max_repairs + 1):
        payload: dict[str, Any] = {
            "attempt": attempt,
            "priors": priors,
            "violations": [asdict(v) for v in violations],
        }
        raw_spec = transport(payload)
        if isinstance(raw_spec, SketchSpec):
            spec = raw_spec
        else:
            try:
                spec = sketch_spec_from_dict(raw_spec)
            except (KeyError, TypeError, ValueError) as exc:
                violations = (
                    GuardViolation(
                        "SCHEMA_ERROR",
                        str(exc),
                        hint="Return valid SketchSpec JSON matching docs/sketch-synthesis-prompt.md",
                    ),
                )
                continue
        lock, comp_viols = compile_sketch(module, spec)
        guard_viols = audit_sketch_lock(module, lock, check_port_terminals=check_port_terminals)
        violations = comp_viols + guard_viols
        if not violations:
            break

    pvals = {e.ref: v for e in lock.elements if (d := module.devices.get(e.ref)) and (v := _passive_value_text(d))}
    labels = solve_cohort_labels(lock, device_values=pvals, port_nets=frozenset(module.ports))
    final_lock = replace(lock, labels=labels)
    compiled = render_sketch_svg(module, final_lock, dc_op=dc_op, show_values=show_values, theme=theme)
    return final_lock, compiled, violations


def render_from_lockfile(
    module: Module, lock_path: Path, *, dc_op: Mapping[str, float] | None = None, show_values: bool = False,
    theme: str | None = None,
) -> CompiledSchematic:
    """Deterministically load, audit, and render a locked ``*.geom.json`` with zero LLM tokens."""
    data = json.loads(Path(lock_path).read_text(encoding="utf-8"))
    lock = SketchGeometryLock.from_dict(data)
    viols = audit_sketch_lock(module, lock)
    if viols:
        summary = "; ".join(f"{v.code}: {v.message}" for v in viols[:3])
        raise ValueError(f"Lockfile {lock_path} failed sketch guard audit: {summary}")
    return render_sketch_svg(module, lock, dc_op=dc_op, show_values=show_values, theme=theme)


def apply_label_overrides(lock: SketchGeometryLock, overrides: Mapping[str, Any]) -> SketchGeometryLock:
    """Update only matching LabelPlacement entries while keeping all non-label geometry bit-identical."""
    if not overrides:
        return lock
    updated = []
    for lb in lock.labels:
        ov = overrides.get(lb.owner)
        if ov is None:
            updated.append(lb)
            continue
        if isinstance(ov, Mapping):
            if not any(k in ov for k in ("x", "y", "dx", "dy", "anchor")):
                raise ValueError(f"Invalid label override for {lb.owner!r}: {ov!r}")
            nx = int(ov["x"]) if "x" in ov else lb.x + int(ov.get("dx", 0))
            ny = int(ov["y"]) if "y" in ov else lb.y + int(ov.get("dy", 0))
            nanc = ov.get("anchor", lb.anchor)
            if nanc not in ("start", "middle", "end"):
                raise ValueError(f"Invalid label anchor for {lb.owner!r}: {nanc!r}")
        elif isinstance(ov, (list, tuple)) and len(ov) == 2:
            nx, ny, nanc = int(ov[0]), int(ov[1]), lb.anchor
        else:
            raise ValueError(f"Invalid label override for {lb.owner!r}: {ov!r}")
        updated.append(replace(lb, x=nx, y=ny, anchor=nanc, bbox=_est_bbox(lb.text, lb.role, nx, ny, nanc)))
    return replace(lock, labels=tuple(updated))


_PATCH_COLLS = ("branches", "mirrors", "repeats", "places", "rails", "routes", "stubs", "markers")


def _spec_item_id(coll: str, item: Any) -> Any:
    if coll in ("branches", "mirrors", "repeats"):
        return item.id
    if coll == "places":
        return item.ref
    if coll == "rails":
        return item.net
    if coll in ("stubs", "markers"):
        return (item.ref, item.pin, item.net)
    return (item.net, item.kind, item.a, item.b, item.diode_ref, item.coord, item.taps)


def patch_sketch_spec(base: SketchSpec, patch: Mapping[str, Any]) -> SketchSpec:
    """Apply deterministic upsert/remove patch onto a SketchSpec without mutating base."""
    if not isinstance(patch, Mapping) or (set(patch) - {"upsert", "remove"}):
        raise ValueError(f"Unknown patch keys: {sorted(set(patch) - {'upsert', 'remove'}) if isinstance(patch, Mapping) else type(patch).__name__}")
    updated: dict[str, tuple[Any, ...]] = {c: getattr(base, c) for c in _PATCH_COLLS}
    for op in ("remove", "upsert"):
        section = patch.get(op)
        if section is None:
            continue
        if not isinstance(section, Mapping) or (set(section) - set(_PATCH_COLLS)):
            raise ValueError(f"Invalid collection in patch.{op}")
        for coll, entries in section.items():
            if not isinstance(entries, (list, tuple)):
                raise ValueError(f"patch.{op}.{coll} must be a list")
            cur = list(updated[coll])
            if op == "remove":
                idx_rm = {e for e in entries if isinstance(e, int) and coll in ("routes", "stubs", "markers")}
                key_rm = {tuple(e) if isinstance(e, list) else e for e in entries if not (isinstance(e, int) and coll in ("routes", "stubs", "markers"))}
                cur = [it for i, it in enumerate(cur) if i not in idx_rm and _spec_item_id(coll, it) not in key_rm]
            else:
                try:
                    parsed = getattr(sketch_spec_from_dict({"module_name": base.module_name, coll: entries}), coll)
                except (KeyError, TypeError, ValueError) as exc:
                    raise ValueError(f"Invalid patch.upsert.{coll}: {exc}") from exc
                by_id = {_spec_item_id(coll, it): i for i, it in enumerate(cur)}
                for new_it in parsed:
                    key = _spec_item_id(coll, new_it)
                    if key in by_id:
                        cur[by_id[key]] = new_it
                    else:
                        by_id[key] = len(cur)
                        cur.append(new_it)
            updated[coll] = tuple(cur)
    return replace(base, **updated)
