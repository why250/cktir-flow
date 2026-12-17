#!/usr/bin/env python3
"""Level 3 VLM-in-the-Loop visual critique and bounded JSON-patch refinement CLI (v0.28.0, G4).

Compiles an existing ``semantic-layout-plan-v1/v2/v3`` file to SVG (optionally rasterized to PNG
if ``rsvg-convert`` or ``cairosvg`` is available), sends the rendered schematic + Layer D metrics
to a multimodal VLM endpoint via stdlib ``urllib.request``, and applies ONLY bounded JSON delta
patches gated monotonically by Layer D SVS & aesthetic scoring.

Example:
    python scripts/vlm_refine_plan.py dut.ckt.json --plan dut.plan.json \\
        -o dut.refined.plan.json --render-svg dut.svg --max-iters 2
"""
from __future__ import annotations

import argparse
import base64
import copy
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from cktir.import_spice import import_spice_file
from cktir.model import Module
from cktir.parser import load_design

from cktir_flow.compiler import FlowSchematicCompiler
from cktir_flow.layer_b.semantic_plan import (
    SEMANTIC_PLAN_SCHEMA,
    SEMANTIC_PLAN_V2_SCHEMA,
    SemanticPlanError,
)
from cktir_flow.layer_d import audit_page

SPICE_SUFFIXES = frozenset({".sp", ".spice", ".cir", ".net", ".cdl"})
_USER_AGENT = "cktir-flow-vlm-refine-plan/0.28"
_ALLOWED_PATCH_KEYS: frozenset[str] = frozenset(
    {"set_placements", "add_stub_nets", "add_groups", "set_waypoints", "set_port_sides", "rationale"}
)
_VLM_SYSTEM_PROMPT = (
    "You are an analog IC schematic visual critic. Inspect the rendered schematic and Layer D metrics, "
    "then output ONLY a compact JSON patch object with optional keys: "
    "`set_placements` (list of partial placement updates by `ref`), "
    "`add_stub_nets` (list of bias/control/high-fanout net names), "
    "`add_groups` (list of {id, refs, order}), "
    "`set_waypoints` (list of {net, points: [[gx, gy], ...]}), "
    "`set_port_sides` ({left/right/top/bottom: [...]}), and `rationale` (short string). "
    "Return `{}` if no improvement is needed. Output JSON only without markdown prose."
)

# Transport receives (image_bytes, image_mime, prompt_payload_dict) and returns raw text response
VlmTransport = Callable[[bytes, str, dict[str, Any]], str]


@dataclass(frozen=True)
class VlmRefineIteration:
    """Audit record for a single VLM visual refinement iteration."""

    iteration: int
    accepted: bool
    reason: str
    score_before: float
    score_after: float
    defects_before: int
    defects_after: int
    patch: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class VlmRefineResult:
    """Final outcome of a bounded VLM-in-the-loop visual refinement run."""

    final_plan: dict[str, Any]
    final_svg: str
    initial_score: float
    final_score: float
    initial_defects: int
    final_defects: int
    accepted_count: int
    history: tuple[VlmRefineIteration, ...]


def load_target_module(input_path: Path, *, subckt: str | None = None) -> Module:
    """Load a target Module from a ``.ckt.json`` or SPICE file."""
    if input_path.suffix.lower() in SPICE_SUFFIXES:
        with tempfile.TemporaryDirectory(prefix="cktir_vlm_mod_") as tmp:
            written = import_spice_file(input_path, Path(tmp))
            if not written:
                raise ValueError(f"No modules imported from SPICE file: {input_path}")
            all_mods: dict[str, Module] = {}
            root_mod: Module | None = None
            for ckt_file in written:
                d = load_design(ckt_file)
                all_mods.update(d.modules)
                root_mod = d.root
            assert root_mod is not None
            return all_mods.get(subckt, root_mod) if subckt else root_mod
    design = load_design(input_path)
    return design.modules.get(subckt, design.root) if subckt else design.root


def extract_json_object(raw_text: str) -> dict[str, Any]:
    """Parse a JSON object from VLM output, stripping optional markdown fences."""
    cleaned = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence:
        cleaned = fence.group(1).strip()
    elif "{" in cleaned and "}" in cleaned:
        cleaned = cleaned[cleaned.index("{") : cleaned.rindex("}") + 1]
    obj = json.loads(cleaned)
    if not isinstance(obj, dict):
        raise ValueError(f"Expected JSON object from VLM, got {type(obj).__name__}.")
    return obj


def rasterize_svg_optional(svg_text: str) -> tuple[bytes, str]:
    """Convert SVG to PNG via optional ``rsvg-convert`` or ``cairosvg``, falling back to SVG bytes."""
    rsvg = shutil.which("rsvg-convert")
    if rsvg:
        try:
            proc = subprocess.run(
                [rsvg, "-f", "png", "-w", "1400"],
                input=svg_text.encode("utf-8"),
                capture_output=True,
                check=True,
                timeout=15,
            )
            if proc.stdout:
                return proc.stdout, "image/png"
        except Exception:
            pass
    try:
        import cairosvg  # type: ignore[import-not-found]

        png_bytes = cairosvg.svg2png(bytestring=svg_text.encode("utf-8"), output_width=1400)
        if png_bytes:
            return bytes(png_bytes), "image/png"
    except Exception:
        pass
    return svg_text.encode("utf-8"), "image/svg+xml"


def apply_vlm_patch(plan: Mapping[str, Any], patch: Mapping[str, Any]) -> dict[str, Any]:
    """Apply a bounded VLM JSON delta patch onto a deep copy of ``plan``."""
    unknown = sorted(set(patch.keys()) - _ALLOWED_PATCH_KEYS)
    if unknown:
        raise ValueError(f"Unknown VLM patch key(s): {', '.join(unknown)}.")

    updated: dict[str, Any] = copy.deepcopy(dict(plan))
    needs_v2 = False

    if "set_placements" in patch and patch["set_placements"] is not None:
        raw_pl = patch["set_placements"]
        if not isinstance(raw_pl, list):
            raise ValueError("'set_placements' must be a list of placement update objects.")
        by_ref = {str(item.get("ref")): item for item in updated.get("placements", []) if isinstance(item, dict)}
        for upd in raw_pl:
            if not isinstance(upd, Mapping) or not upd.get("ref"):
                raise ValueError(f"Invalid set_placements entry: {upd!r}.")
            ref = str(upd["ref"])
            if ref not in by_ref:
                raise ValueError(f"set_placements references unknown ref {ref!r}.")
            target = by_ref[ref]
            for k, v in upd.items():
                if k == "ref":
                    continue
                if k in ("grid_dx", "grid_dy", "grid_xy"):
                    needs_v2 = True
                    if k == "grid_xy":
                        target.pop("grid_dx", None)
                        target.pop("grid_dy", None)
                    else:
                        target.pop("grid_xy", None)
                target[k] = v

    if "add_stub_nets" in patch and patch["add_stub_nets"] is not None:
        raw_stubs = patch["add_stub_nets"]
        if not isinstance(raw_stubs, list):
            raise ValueError("'add_stub_nets' must be a list of net names.")
        if raw_stubs:
            needs_v2 = True
            hints = updated.setdefault("net_hints", {})
            cur_stubs = list(hints.get("stub_nets", []))
            for net in raw_stubs:
                if isinstance(net, str) and net.strip() and net.strip() not in cur_stubs:
                    cur_stubs.append(net.strip())
            hints["stub_nets"] = cur_stubs

    if "add_groups" in patch and patch["add_groups"] is not None:
        raw_groups = patch["add_groups"]
        if not isinstance(raw_groups, list):
            raise ValueError("'add_groups' must be a list of group objects.")
        if raw_groups:
            needs_v2 = True
            cur_groups: list[dict[str, Any]] = list(updated.get("groups", []))
            by_gid = {str(g.get("id")): idx for idx, g in enumerate(cur_groups) if isinstance(g, dict)}
            for grp in raw_groups:
                if not isinstance(grp, Mapping) or not grp.get("id"):
                    raise ValueError(f"Invalid add_groups entry: {grp!r}.")
                gid = str(grp["id"])
                if gid in by_gid:
                    cur_groups[by_gid[gid]] = dict(grp)
                else:
                    by_gid[gid] = len(cur_groups)
                    cur_groups.append(dict(grp))
            updated["groups"] = cur_groups

    if "set_waypoints" in patch and patch["set_waypoints"] is not None:
        raw_wp = patch["set_waypoints"]
        if not isinstance(raw_wp, list):
            raise ValueError("'set_waypoints' must be a list of {net, points} objects.")
        if raw_wp:
            needs_v2 = True
            hints = updated.setdefault("net_hints", {})
            cur_wp: list[dict[str, Any]] = list(hints.get("waypoints", []))
            by_net = {str(w.get("net")): idx for idx, w in enumerate(cur_wp) if isinstance(w, dict)}
            for entry in raw_wp:
                if not isinstance(entry, Mapping) or not entry.get("net"):
                    raise ValueError(f"Invalid set_waypoints entry: {entry!r}.")
                wnet = str(entry["net"])
                if wnet in by_net:
                    cur_wp[by_net[wnet]] = dict(entry)
                else:
                    by_net[wnet] = len(cur_wp)
                    cur_wp.append(dict(entry))
            hints["waypoints"] = cur_wp

    if "set_port_sides" in patch and patch["set_port_sides"] is not None:
        raw_ps = patch["set_port_sides"]
        if not isinstance(raw_ps, Mapping):
            raise ValueError("'set_port_sides' must be a JSON object.")
        if raw_ps:
            needs_v2 = True
            cur_ps = dict(updated.get("port_sides", {}))
            for side, ports in raw_ps.items():
                cur_ps[str(side)] = list(ports)
            updated["port_sides"] = cur_ps

    if needs_v2 and updated.get("schema", SEMANTIC_PLAN_SCHEMA) == SEMANTIC_PLAN_SCHEMA:
        updated["schema"] = SEMANTIC_PLAN_V2_SCHEMA
    return updated


def _evaluate_plan(
    compiler: FlowSchematicCompiler,
    module: Module,
    plan: Mapping[str, Any],
) -> tuple[str, bool, float, int, dict[str, Any]]:
    page = compiler.compile(module, semantic_plan=plan, strict_semantic_plan=True)
    audit = audit_page(page, module)
    defects = (
        int(page.metrics.device_overlaps)
        + int(page.metrics.wire_device_crossings)
        + int(page.metrics.label_collisions)
        + sum(int(v) for v in audit.values())
    )
    passed = bool(page.metrics.hard_gates_passed) and all(v == 0 for v in audit.values())
    metrics_dict = {
        "layout_score": round(float(page.metrics.layout_score), 2),
        "hard_gates_passed": passed,
        "device_overlaps": int(page.metrics.device_overlaps),
        "wire_device_crossings": int(page.metrics.wire_device_crossings),
        "label_collisions": int(page.metrics.label_collisions),
        "wire_bends": int(page.metrics.wire_bends),
        "distant_net_stubs": int(page.metrics.distant_net_stubs),
        "audit": audit,
    }
    return page.svg, passed, float(page.metrics.layout_score), defects, metrics_dict


def _make_default_vlm_transport(
    *,
    api_key: str,
    model: str,
    base_url: str | None = None,
    timeout: int = 90,
) -> VlmTransport:
    """Create a stdlib-only OpenAI-compatible or Gemini REST multimodal transport."""
    is_gemini = (base_url is None and model.lower().startswith("gemini")) or (
        base_url is not None and "generativelanguage.googleapis.com" in base_url
    )

    def _transport(image_bytes: bytes, image_mime: str, payload_ctx: dict[str, Any]) -> str:
        prompt_text = json.dumps(payload_ctx, ensure_ascii=False)
        b64_img = base64.b64encode(image_bytes).decode("ascii")
        if is_gemini:
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
                f"?key={api_key}"
            )
            parts: list[dict[str, Any]] = [{"text": f"{_VLM_SYSTEM_PROMPT}\n\n{prompt_text}"}]
            if image_mime == "image/png":
                parts.append({"inline_data": {"mime_type": image_mime, "data": b64_img}})
            else:
                parts.append({"text": f"Rendered SVG:\n{image_bytes.decode('utf-8', errors='replace')[:12000]}"})
            body = json.dumps(
                {"contents": [{"role": "user", "parts": parts}], "generationConfig": {"temperature": 0.1}}
            ).encode("utf-8")
            req = urllib.request.Request(
                url, data=body, headers={"Content-Type": "application/json", "User-Agent": _USER_AGENT}
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            return str(data["candidates"][0]["content"]["parts"][0]["text"])

        url = (base_url or "https://api.openai.com/v1").rstrip("/") + "/chat/completions"
        user_content: list[dict[str, Any]] = [{"type": "text", "text": prompt_text}]
        if image_mime == "image/png":
            user_content.append(
                {"type": "image_url", "image_url": {"url": f"data:{image_mime};base64,{b64_img}"}}
            )
        else:
            user_content.append(
                {"type": "text", "text": f"Rendered SVG:\n{image_bytes.decode('utf-8', errors='replace')[:12000]}"}
            )
        body = json.dumps(
            {
                "model": model,
                "temperature": 0.1,
                "messages": [
                    {"role": "system", "content": _VLM_SYSTEM_PROMPT},
                    {"role": "user", "content": user_content},
                ],
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
                "User-Agent": _USER_AGENT,
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return str(data["choices"][0]["message"]["content"])

    return _transport


def run_vlm_refine_loop(
    module: Module,
    initial_plan: Mapping[str, Any],
    *,
    transport: VlmTransport,
    max_iters: int = 2,
    rasterizer: Callable[[str], tuple[bytes, str]] = rasterize_svg_optional,
) -> VlmRefineResult:
    """Run bounded VLM visual self-reflection with monotonic Layer D SVS acceptance gating."""
    compiler = FlowSchematicCompiler()
    cur_plan: dict[str, Any] = copy.deepcopy(dict(initial_plan))
    cur_svg, cur_passed, cur_score, cur_defects, cur_metrics = _evaluate_plan(compiler, module, cur_plan)
    if not cur_passed:
        raise SemanticPlanError(
            "baseline_plan_invalid",
            f"Initial plan failed Layer D hard gates before VLM refinement: {cur_metrics}",
            details=cur_metrics,
        )

    init_score = cur_score
    init_defects = cur_defects
    accepted_count = 0
    history: list[VlmRefineIteration] = []

    for idx in range(1, max(0, int(max_iters)) + 1):
        img_bytes, img_mime = rasterizer(cur_svg)
        prompt_ctx = {
            "module": module.name,
            "iteration": idx,
            "current_plan": cur_plan,
            "layer_d_metrics": cur_metrics,
        }
        try:
            raw_resp = transport(img_bytes, img_mime, prompt_ctx)
            patch = extract_json_object(raw_resp)
        except Exception as exc:
            history.append(
                VlmRefineIteration(
                    iteration=idx, accepted=False, reason=f"parse_error: {exc}",
                    score_before=cur_score, score_after=cur_score,
                    defects_before=cur_defects, defects_after=cur_defects,
                )
            )
            continue

        if not any(k in patch and patch[k] for k in ("set_placements", "add_stub_nets", "add_groups", "set_waypoints", "set_port_sides")):
            history.append(
                VlmRefineIteration(
                    iteration=idx, accepted=False, reason="no_op_patch",
                    score_before=cur_score, score_after=cur_score,
                    defects_before=cur_defects, defects_after=cur_defects, patch=patch,
                )
            )
            break

        try:
            cand_plan = apply_vlm_patch(cur_plan, patch)
            cand_svg, cand_passed, cand_score, cand_defects, cand_metrics = _evaluate_plan(
                compiler, module, cand_plan
            )
        except Exception as exc:
            history.append(
                VlmRefineIteration(
                    iteration=idx, accepted=False, reason=f"gate_rejected: {exc}",
                    score_before=cur_score, score_after=cur_score,
                    defects_before=cur_defects, defects_after=cur_defects, patch=patch,
                )
            )
            continue

        improved = cand_passed and (
            cand_defects < cur_defects
            or (cand_defects == cur_defects and cand_score >= cur_score)
        )
        if improved:
            history.append(
                VlmRefineIteration(
                    iteration=idx, accepted=True, reason="accepted",
                    score_before=cur_score, score_after=cand_score,
                    defects_before=cur_defects, defects_after=cand_defects, patch=patch,
                )
            )
            cur_plan = cand_plan
            cur_svg = cand_svg
            cur_score = cand_score
            cur_defects = cand_defects
            cur_metrics = cand_metrics
            accepted_count += 1
        else:
            history.append(
                VlmRefineIteration(
                    iteration=idx, accepted=False, reason="monotonic_gate_rejected",
                    score_before=cur_score, score_after=cand_score,
                    defects_before=cur_defects, defects_after=cand_defects, patch=patch,
                )
            )

    return VlmRefineResult(
        final_plan=cur_plan,
        final_svg=cur_svg,
        initial_score=init_score,
        final_score=cur_score,
        initial_defects=init_defects,
        final_defects=cur_defects,
        accepted_count=accepted_count,
        history=tuple(history),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Level 3 VLM-in-the-loop visual refinement for cktir-flow plans.")
    parser.add_argument("input", type=Path, help="Input .ckt.json or SPICE netlist")
    parser.add_argument("--plan", type=Path, required=True, help="Baseline semantic layout plan JSON")
    parser.add_argument("-o", "--output", type=Path, required=True, help="Output refined plan JSON path")
    parser.add_argument("--render-svg", type=Path, default=None, help="Optional output SVG path")
    parser.add_argument("--subckt", type=str, default=None, help="Target subckt/module name")
    parser.add_argument("--max-iters", type=int, default=2, help="Maximum VLM critique iterations (default: 2)")
    parser.add_argument("--model", type=str, default=os.environ.get("VLM_MODEL") or os.environ.get("LLM_MODEL") or "gemini-2.5-pro")
    parser.add_argument("--base-url", type=str, default=os.environ.get("VLM_BASE_URL") or os.environ.get("LLM_BASE_URL"))
    args = parser.parse_args(argv)

    api_key = os.environ.get("VLM_API_KEY") or os.environ.get("GEMINI_API_KEY") or os.environ.get("LLM_API_KEY") or ""
    if not api_key:
        print("Error: set VLM_API_KEY, GEMINI_API_KEY, or LLM_API_KEY.", file=sys.stderr)
        return 2

    module = load_target_module(args.input, subckt=args.subckt)
    initial_plan = json.loads(args.plan.read_text(encoding="utf-8"))
    transport = _make_default_vlm_transport(api_key=api_key, model=args.model, base_url=args.base_url)
    res = run_vlm_refine_loop(module, initial_plan, transport=transport, max_iters=args.max_iters)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(res.final_plan, indent=2) + "\n", encoding="utf-8")
    if args.render_svg is not None:
        args.render_svg.parent.mkdir(parents=True, exist_ok=True)
        args.render_svg.write_text(res.final_svg, encoding="utf-8")
    print(
        json.dumps(
            {
                "output": str(args.output),
                "initial_score": round(res.initial_score, 2),
                "final_score": round(res.final_score, 2),
                "initial_defects": res.initial_defects,
                "final_defects": res.final_defects,
                "accepted_patches": res.accepted_count,
                "iterations": len(res.history),
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
