#!/usr/bin/env python3
"""Stage 1: Dual-Modality Golden-Diff Critic CLI (`golden-diff-cluster-v1`).

Compiles calibration-only circuits (`split == "calibration"`), pairs side-by-side
Golden vs. Flow visual diff PNGs with structured `LayoutFeatureVector` deltas,
`SemanticReadabilityReport` audits, and router `history` congestion hotspots,
and clusters recurring structural defects (`support_count >= min_support`).

Zero core runtime dependencies: uses only Python stdlib (`urllib.request`, `base64`,
`json`) for Gemini or OpenAI-compatible multimodal REST calls.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import tempfile
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from cktir.import_spice import import_spice_file
from cktir.model import Module
from cktir.parser import load_design

from cktir_flow import FlowSchematicCompiler
from cktir_flow.layer_b.snapshot import PassSnapshot
from cktir_flow.layer_d import (
    DEFAULT_CALIBRATION_WEIGHTS,
    evaluate_calibration_pairs,
    extract_layout_features,
    extract_svg_wire_segments,
    render_visual_diff_png,
)
from cktir_flow.layer_d.semantic_audit import audit_semantic_readability

_USER_AGENT = "cktir-flow-golden-diff-critic/0.26"
_SCHEMA_VERSION = "golden-diff-cluster-v1"

CriticTransport = Callable[[list[dict[str, Any]]], str]

CRITIC_SYSTEM_PROMPT = (
    "You are an analog IC schematic compiler architect auditing `cktir-flow` against human-drawn "
    "Golden schematics strictly on the calibration split.\n"
    "MANDATORY INVARIANT — Coordinate-Free Invariant Comparison:\n"
    "- NEVER compare raw (x, y) pixel coordinates or pixel overlap against Golden SVGs.\n"
    "- State every defect strictly in circuit-engineering and topological invariants: "
    "signal-flow monotonicity, symmetry axis alignment, common-gate bias co-linearity, "
    "bridge-chord span, inter-column bus track order, wire crossings, bend counts, and "
    "router congestion hotspots.\n"
    "- Only cite circuit_ids present in the provided calibration diff payload.\n"
    "- Group recurring defects across circuits into clusters. Mark a cluster as "
    "`recommended_track: \"algorithm\"` only when it reflects a general placement/routing flaw "
    "recurring across >= 3 calibration circuits; mark single-circuit macro intent preferences "
    "as `recommended_track: \"sidecar_plan\"`.\n"
    "- Always cross-check the 4 deterministic micro-geometry readability invariants: "
    "(1) edge port immediate exit bends, (2) facing collinear mirror gates lacking a direct 0-bend spine, "
    "(3) vertically stacked channel/2-terminal series pairs with 16-32px x-jogs, and "
    "(4) vertical shunt passives off-span from their connected horizontal net.\n"
    "- For every cluster, include a device-name-free, coordinate-free `generic_invariant_rule` "
    "stating the general compiler rule (NEVER cite concrete device refs like XM1/R1/C2 or raw pixel coords).\n"
    "Output ONLY a valid JSON object with key `clusters` (a list of objects containing "
    "`cluster_id`, `defect_category`, `cal_circuit_ids`, `invariant_violated`, "
    "`generic_invariant_rule`, `recommended_track`, and `target_modules`). Do NOT output markdown prose."
)


def _detect_repo_commit() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(Path(__file__).resolve().parents[1]),
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        return out or "unknown"
    except Exception:
        return "unknown"



_REF_TOKEN_RE = re.compile(r"\b(?:XM|M|Q|R|C|L|I|V)\d+\b")
_PIXEL_COORD_RE = re.compile(r"(?:\(\s*\d+(?:\.\d+)?\s*,\s*\d+(?:\.\d+)?\s*\)|\b\d+(?:\.\d+)?\s*px\b)", re.IGNORECASE)


def validate_generic_invariant_rule(rule: str) -> tuple[bool, str]:
    """Ensure an algorithm-track rule contains no concrete device designators or raw pixel coordinates."""
    cleaned = rule.strip()
    if not cleaned:
        return True, ""
    ref_hit = _REF_TOKEN_RE.search(cleaned)
    if ref_hit:
        return False, f"concrete_device_ref:{ref_hit.group(0)}"
    px_hit = _PIXEL_COORD_RE.search(cleaned)
    if px_hit:
        return False, f"raw_pixel_coord:{px_hit.group(0)}"
    return True, ""


def _load_plan_for_circuit(
    cid: str,
    *,
    plan_source: str,
    plan_dir: Path | None,
) -> dict[str, Any] | None:
    if plan_source == "none":
        return None
    if plan_source == "curated":
        import sys

        sdir = str(Path(__file__).resolve().parent)
        if sdir not in sys.path:
            sys.path.insert(0, sdir)
        from build_pages_showcase import CURATED_CALIBRATION_PLANS

        raw = CURATED_CALIBRATION_PLANS.get(cid)
        return dict(raw) if isinstance(raw, dict) else None
    if plan_source == "dir" and plan_dir is not None:
        cand = plan_dir / f"{cid}.plan.json"
        if cand.is_file():
            loaded = json.loads(cand.read_text(encoding="utf-8"))
            return loaded if isinstance(loaded, dict) else None
    return None


def _load_root_module(netlist_path: Path) -> Module | None:
    if netlist_path.suffix.lower() == ".json":
        design = load_design(netlist_path)
        mod = design.root
        return mod if (mod.devices or mod.instances) else None
    with tempfile.TemporaryDirectory(prefix="cktir_critic_") as tmp:
        written = import_spice_file(netlist_path, Path(tmp))
        for ckt_file in written:
            design = load_design(ckt_file)
            mod = design.root
            if mod.devices or mod.instances:
                return mod
    return None


def _hotspots_from_snapshot(snap: PassSnapshot, *, grid_unit: int) -> list[dict[str, float | int]]:
    step = float(grid_unit)
    return [
        {
            "x": round(gx * step, 1),
            "y": round(gy * step, 1),
            "grid_x": int(gx),
            "grid_y": int(gy),
            "cost": round(float(cost), 3),
            "occupancy": int(occ),
        }
        for gx, gy, cost, occ in snap.congestion_hotspots
    ]


def extract_json_object(raw_text: str) -> dict[str, Any]:
    """Parse a JSON object from LLM text, stripping optional ```json ... ``` fences."""
    cleaned = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence:
        cleaned = fence.group(1).strip()
    elif "{" in cleaned and "}" in cleaned:
        cleaned = cleaned[cleaned.index("{") : cleaned.rindex("}") + 1]
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError(f"Expected JSON object from Critic transport, got {type(parsed).__name__}")
    return parsed


def make_multimodal_transport(
    *,
    provider: str = "auto",
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
    timeout_s: float = 120.0,
) -> CriticTransport:
    """Create a stdlib-only multimodal REST transport for Gemini or OpenAI-compatible VLM APIs."""
    key = api_key or os.environ.get("LLM_API_KEY") or os.environ.get("GEMINI_API_KEY") or ""
    if not key:
        raise RuntimeError(
            "Missing VLM API key. Set GEMINI_API_KEY or LLM_API_KEY in the environment."
        )
    resolved_base = (base_url or os.environ.get("LLM_BASE_URL") or "").strip().rstrip("/")
    resolved_model = (model or os.environ.get("LLM_MODEL") or "").strip()

    prov = provider.strip().lower()
    use_gemini = prov == "gemini" or (
        prov == "auto"
        and (
            (not resolved_base and bool(os.environ.get("GEMINI_API_KEY")) and not os.environ.get("LLM_API_KEY"))
            or ("generativelanguage.googleapis.com" in resolved_base)
        )
    )

    if use_gemini:
        gem_model = resolved_model or "gemini-2.5-pro"
        gem_base = resolved_base or "https://generativelanguage.googleapis.com/v1beta"

        def _call_gemini(messages: list[dict[str, Any]]) -> str:
            sys_parts: list[str] = []
            contents: list[dict[str, Any]] = []
            for msg in messages:
                role = str(msg.get("role", "user"))
                if role == "system":
                    sys_parts.append(str(msg.get("content", "")))
                    continue
                parts: list[dict[str, Any]] = []
                content = msg.get("content", "")
                if isinstance(content, str):
                    parts.append({"text": content})
                elif isinstance(content, list):
                    for item in content:
                        if item.get("type") == "text":
                            parts.append({"text": str(item.get("text", ""))})
                        elif item.get("type") == "image_b64":
                            parts.append(
                                {
                                    "inlineData": {
                                        "mimeType": str(item.get("mime_type", "image/png")),
                                        "data": str(item.get("data", "")),
                                    }
                                }
                            )
                contents.append({"role": "model" if role == "assistant" else "user", "parts": parts})

            payload: dict[str, Any] = {
                "contents": contents,
                "generationConfig": {"temperature": 0.0, "responseMimeType": "application/json"},
            }
            if sys_parts:
                payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(sys_parts)}]}
            url = f"{gem_base}/models/{gem_model}:generateContent?key={key}"
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "User-Agent": _USER_AGENT},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            return str(data["candidates"][0]["content"]["parts"][0]["text"])

        return _call_gemini

    oai_base = resolved_base or "https://api.openai.com/v1"
    oai_model = resolved_model or "gpt-4o"

    def _call_openai(messages: list[dict[str, Any]]) -> str:
        oai_msgs: list[dict[str, Any]] = []
        for msg in messages:
            role = str(msg.get("role", "user"))
            content = msg.get("content", "")
            if isinstance(content, list):
                parts: list[dict[str, Any]] = []
                for item in content:
                    if item.get("type") == "text":
                        parts.append({"type": "text", "text": str(item.get("text", ""))})
                    elif item.get("type") == "image_b64":
                        mime = str(item.get("mime_type", "image/png"))
                        parts.append(
                            {
                                "type": "image_url",
                                "image_url": {"url": f"data:{mime};base64,{item.get('data', '')}"},
                            }
                        )
                oai_msgs.append({"role": role, "content": parts})
            else:
                oai_msgs.append({"role": role, "content": str(content)})

        payload = {
            "model": oai_model,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
            "messages": oai_msgs,
        }
        req = urllib.request.Request(
            f"{oai_base}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "User-Agent": _USER_AGENT,
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return str(data["choices"][0]["message"]["content"])

    return _call_openai


def _build_critic_messages(
    top_diffs: list[dict[str, Any]],
    *,
    png_paths: dict[str, Path],
    min_support: int,
) -> list[dict[str, Any]]:
    compact_items = [
        {
            "circuit_id": d["circuit_id"],
            "golden_score": d["golden_score"],
            "flow_score": d["flow_score"],
            "gap": d["gap"],
            "feature_deltas": d["feature_deltas"],
            "semantic_readability": d["semantic_readability"],
            "micro_geometry": d.get("micro_geometry"),
            "congestion_hotspots": d["congestion_hotspots"][:6],
            "routing_strategy": d["routing_strategy"],
            "stubbed_nets_count": len(d["stubbed_nets"]),
        }
        for d in top_diffs
    ]
    user_parts: list[dict[str, Any]] = [
        {
            "type": "text",
            "text": (
                f"Analyze these {len(compact_items)} worst calibration-split Golden vs. Flow diffs.\n"
                f"Minimum support for recurring algorithm clusters: {min_support}.\n"
                "Structured Metrics Diff JSON (LayoutFeatureVector deltas + SemanticReadabilityReport + "
                "router congestion hotspots):\n"
                + json.dumps(compact_items, indent=2, ensure_ascii=False)
            ),
        }
    ]
    for item in compact_items:
        cid = item["circuit_id"]
        png_path = png_paths.get(cid)
        if png_path is not None and png_path.is_file():
            b64 = base64.b64encode(png_path.read_bytes()).decode("ascii")
            user_parts.append({"type": "text", "text": f"Side-by-side Golden vs Flow PNG for `{cid}`:"})
            user_parts.append({"type": "image_b64", "mime_type": "image/png", "data": b64})

    return [
        {"role": "system", "content": CRITIC_SYSTEM_PROMPT},
        {"role": "user", "content": user_parts},
    ]


def _verify_and_quantify_clusters(
    raw_clusters: list[dict[str, Any]],
    diff_by_id: dict[str, dict[str, Any]],
    *,
    min_support: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Ground Critic clusters in verified calibration circuit IDs and real measured feature deltas."""
    recurring: list[dict[str, Any]] = []
    below_threshold: list[dict[str, Any]] = []

    for idx, raw in enumerate(raw_clusters, start=1):
        if not isinstance(raw, dict):
            continue
        raw_ids = raw.get("cal_circuit_ids") or []
        valid_ids = sorted({str(cid) for cid in raw_ids if str(cid) in diff_by_id})
        if not valid_ids:
            continue

        n = len(valid_ids)
        wire_deltas = [float(diff_by_id[cid]["feature_deltas"].get("wire_len_per_net", 0.0)) for cid in valid_ids]
        bend_deltas = [float(diff_by_id[cid]["feature_deltas"].get("wire_bends_per_net", 0.0)) for cid in valid_ids]
        cross_deltas = [
            float(diff_by_id[cid]["feature_deltas"].get("wire_crossings_per_net", 0.0)) for cid in valid_ids
        ]

        rec_track = str(raw.get("recommended_track") or ("algorithm" if n >= min_support else "sidecar_plan"))
        if n < min_support:
            rec_track = "sidecar_plan"

        generic_rule = str(raw.get("generic_invariant_rule") or "").strip()
        rule_ok, reject_reason = validate_generic_invariant_rule(generic_rule)
        if not rule_ok and rec_track == "algorithm":
            rec_track = "sidecar_plan"

        target_modules = [str(m) for m in (raw.get("target_modules") or []) if isinstance(m, str) and m.strip()]
        verified: dict[str, Any] = {
            "cluster_id": str(raw.get("cluster_id") or f"cluster-{idx:03d}"),
            "defect_category": str(raw.get("defect_category") or "routing_channel_congestion"),
            "support_count": n,
            "cal_circuit_ids": valid_ids,
            "invariant_violated": str(raw.get("invariant_violated") or "Unspecified structural invariant violation"),
            "generic_invariant_rule": generic_rule,
            "quantitative_evidence": {
                "mean_wire_len_delta_px": round(sum(wire_deltas) / n, 2),
                "mean_bends_delta": round(sum(bend_deltas) / n, 3),
                "mean_crossings_delta": round(sum(cross_deltas) / n, 3),
            },
            "recommended_track": rec_track,
            "target_modules": target_modules,
        }
        if reject_reason:
            verified["anti_patch_rejected_reason"] = reject_reason
        if n >= min_support and rec_track == "algorithm":
            recurring.append(verified)
        else:
            below_threshold.append(verified)

    recurring.sort(key=lambda c: (-int(c["support_count"]), c["cluster_id"]))
    below_threshold.sort(key=lambda c: (-int(c["support_count"]), c["cluster_id"]))
    return recurring, below_threshold


def _normalize_circuit_ids(circuit_ids: list[str] | tuple[str, ...] | str | None) -> list[str]:
    """Normalize comma-separated or repeatable circuit_id arguments while preserving order."""
    if circuit_ids is None:
        return []
    raw_items = [circuit_ids] if isinstance(circuit_ids, str) else list(circuit_ids)
    seen: set[str] = set()
    out: list[str] = []
    for item in raw_items:
        for part in str(item).split(","):
            cid = part.strip()
            if cid and cid not in seen:
                seen.add(cid)
                out.append(cid)
    return out


def run_golden_diff_critic(
    manifest_path: Path,
    out_dir: Path,
    *,
    split: str = "calibration",
    top_k: int = 10,
    min_support: int = 3,
    render_png: bool = True,
    transport: CriticTransport | None = None,
    provider: str = "auto",
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
    baseline_commit: str | None = None,
    plan_source: str = "none",
    plan_dir: Path | None = None,
    include_micro_geometry: bool = True,
    circuit_ids: list[str] | tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """Run Stage 1 Dual-Modality Golden-Diff Critic strictly on the calibration split."""
    if split != "calibration":
        raise ValueError(
            f"golden_diff_critic strictly forbids split={split!r}; only 'calibration' is allowed "
            "(blind held-out air-gap)."
        )
    if min_support < 1:
        raise ValueError(f"min_support must be >= 1, got {min_support}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_dir = manifest_path.resolve().parent
    compiler = FlowSchematicCompiler()
    records = manifest.get("entries", [])
    pinned_ids = _normalize_circuit_ids(circuit_ids)
    if pinned_ids:
        split_by_id = {
            str(rec.get("id") or rec["circuit_id"]): str(rec.get("split", "calibration"))
            for rec in records
        }
        for cid in pinned_ids:
            rec_split = split_by_id.get(cid)
            if rec_split is None:
                raise ValueError(f"Requested circuit_id={cid!r} was not found in manifest.")
            if rec_split != "calibration":
                raise ValueError(
                    f"golden_diff_critic strictly forbids circuit_id={cid!r} in split={rec_split!r}; "
                    "only 'calibration' circuits are allowed (blind held-out air-gap)."
                )

    pairs = []
    per_circuit: dict[str, dict[str, Any]] = {}
    svgs_by_id: dict[str, tuple[str, str]] = {}
    failed_compile: list[dict[str, str]] = []

    for rec in records:
        rec_split = str(rec.get("split", "calibration"))
        if rec_split != "calibration":
            continue
        cid = str(rec.get("id") or rec["circuit_id"])
        raw_svg = Path(rec.get("svg_path") or rec["golden_svg"])
        raw_sp = Path(rec.get("netlist_path") or rec["spice_path"])
        if any("heldout" in part.lower() for part in (*raw_svg.parts, *raw_sp.parts)):
            continue
        g_svg_path = raw_svg if raw_svg.is_absolute() or raw_svg.exists() else (manifest_dir / raw_svg)
        sp_path = raw_sp if raw_sp.is_absolute() or raw_sp.exists() else (manifest_dir / raw_sp)
        if not g_svg_path.exists() or not sp_path.exists():
            failed_compile.append({"circuit_id": cid, "error": "missing_svg_or_netlist"})
            continue

        g_svg = g_svg_path.read_text(encoding="utf-8")
        try:
            mod = _load_root_module(sp_path)
            if mod is None:
                failed_compile.append({"circuit_id": cid, "error": "empty_compiled_module"})
                continue
            sem_plan = _load_plan_for_circuit(cid, plan_source=plan_source, plan_dir=plan_dir)
            snap, comp = compiler.compile_with_snapshot(mod, solver="flow", semantic_plan=sem_plan)
        except Exception as exc:
            failed_compile.append({"circuit_id": cid, "error": f"{type(exc).__name__}: {exc}"})
            continue

        g_vec = extract_layout_features(g_svg)
        f_vec = extract_layout_features(comp.svg)
        wire_segs = extract_svg_wire_segments(comp.svg) if include_micro_geometry else None
        sem_rep = audit_semantic_readability(
            mod,
            dict(snap.placed_devs),
            snap.power_rails,
            snap.ground_rails,
            placed_insts=dict(snap.placed_insts),
            sym_pairs=[(sp.left_ref, sp.right_ref) for sp in snap.symmetry_pairs],
            wire_segments=wire_segs,
        )
        hotspots = _hotspots_from_snapshot(snap, grid_unit=compiler.config.grid_unit)
        pairs.append((cid, "calibration", g_vec, f_vec))
        svgs_by_id[cid] = (g_svg, comp.svg)
        per_circuit[cid] = {
            "circuit_id": cid,
            "netlist_path": str(sp_path),
            "hard_gates_passed": bool(comp.metrics.hard_gates_passed),
            "routing_strategy": snap.routing_strategy,
            "stubbed_nets": list(snap.stubbed_nets),
            "semantic_readability": sem_rep.to_dict(),
            "micro_geometry": sem_rep.micro_geometry.to_dict() if sem_rep.micro_geometry is not None else None,
            "congestion_hotspots": hotspots,
        }

    report = evaluate_calibration_pairs(
        pairs,
        split="calibration",
        top_k=max(1, top_k),
        weights=DEFAULT_CALIBRATION_WEIGHTS,
    )

    diffs: list[dict[str, Any]] = []
    for entry in report.entries:
        rec_info = per_circuit[entry.circuit_id]
        rec_info.update(
            {
                "golden_score": entry.golden_score,
                "flow_score": entry.flow_score,
                "gap": entry.gap,
                "inverted": entry.inverted,
                "feature_deltas": entry.feature_deltas,
                "golden_features": entry.golden_features,
                "flow_features": entry.flow_features,
            }
        )
        diffs.append(rec_info)

    # Rank Top-K worst gaps (largest positive Golden-Flow gap and wire-length excess first)
    diffs.sort(
        key=lambda d: (
            -float(d["gap"]),
            -float(d["feature_deltas"].get("wire_len_per_net", 0.0)),
            d["circuit_id"],
        )
    )
    diff_by_id = {d["circuit_id"]: d for d in diffs}
    if pinned_ids and diffs:
        pinned_set = set(pinned_ids)
        pinned_diffs = [diff_by_id[cid] for cid in pinned_ids if cid in diff_by_id]
        other_diffs = [d for d in diffs if d["circuit_id"] not in pinned_set]
        limit = max(len(pinned_diffs), max(1, top_k))
        top_diffs = (pinned_diffs + other_diffs)[:limit]
    else:
        top_diffs = diffs[: max(1, top_k)] if diffs else []

    out_dir.mkdir(parents=True, exist_ok=True)
    png_paths: dict[str, Path] = {}
    rendered_pngs = 0
    if render_png:
        for d in top_diffs:
            cid = d["circuit_id"]
            g_svg, f_svg = svgs_by_id[cid]
            png_out = out_dir / "visual_diffs" / f"{cid}.png"
            ok = render_visual_diff_png(
                g_svg,
                f_svg,
                png_out,
                title=cid,
                golden_score=float(d["golden_score"]),
                flow_score=float(d["flow_score"]),
            )
            if ok:
                png_paths[cid] = png_out
                rendered_pngs += 1

    active_transport = transport or make_multimodal_transport(
        provider=provider,
        api_key=api_key,
        base_url=base_url,
        model=model,
    )
    raw_clusters: list[dict[str, Any]] = []
    if top_diffs:
        messages = _build_critic_messages(top_diffs, png_paths=png_paths, min_support=min_support)
        raw_reply = active_transport(messages)
        parsed = extract_json_object(raw_reply)
        if isinstance(parsed.get("clusters"), list):
            raw_clusters = parsed["clusters"]

    recurring_clusters, single_findings = _verify_and_quantify_clusters(
        raw_clusters, diff_by_id, min_support=min_support
    )

    payload: dict[str, Any] = {
        "schema_version": _SCHEMA_VERSION,
        "baseline_commit": baseline_commit or _detect_repo_commit(),
        "split": "calibration",
        "sample_size": len(diffs),
        "failed_compile_count": len(failed_compile),
        "top_k_inspected": len(top_diffs),
        "inspected_circuit_ids": [d["circuit_id"] for d in top_diffs],
        "pinned_circuit_ids": pinned_ids,
        "min_support": int(min_support),
        "rendered_pngs": rendered_pngs,
        "plan_source": plan_source,
        "micro_geometry_summary": {
            "total_defects": sum(
                int((d.get("micro_geometry") or {}).get("total_defects", 0)) for d in diffs
            ),
            "port_immediate_bends": sum(
                len((d.get("micro_geometry") or {}).get("port_immediate_bends", ())) for d in diffs
            ),
            "unbridged_mirror_gates": sum(
                len((d.get("micro_geometry") or {}).get("unbridged_mirror_gates", ())) for d in diffs
            ),
            "misaligned_vertical_stacks": sum(
                len((d.get("micro_geometry") or {}).get("misaligned_vertical_stacks", ())) for d in diffs
            ),
            "off_span_shunt_passives": sum(
                len((d.get("micro_geometry") or {}).get("off_span_shunt_passives", ())) for d in diffs
            ),
        },
        "clusters": recurring_clusters,
        "single_circuit_findings": single_findings,
    }

    (out_dir / "clusters.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (out_dir / "circuit_diffs.json").write_text(
        json.dumps({"split": "calibration", "diffs": diffs, "failed_compile": failed_compile}, indent=2) + "\n",
        encoding="utf-8",
    )

    md_lines = [
        f"# Golden-Diff Critic Summary (`{_SCHEMA_VERSION}`)",
        "",
        f"- **Baseline commit**: `{payload['baseline_commit']}`",
        f"- **Split**: `calibration` (`sample_size={payload['sample_size']}`, `top_k_inspected={payload['top_k_inspected']}`, `rendered_pngs={rendered_pngs}`)",
        f"- **Recurring algorithm clusters (`support >= {min_support}`)**: **{len(recurring_clusters)}**",
        f"- **Single-circuit / sidecar findings (`support < {min_support}`)**: **{len(single_findings)}**",
        "",
    ]
    if recurring_clusters:
        md_lines.extend(
            [
                "## Recurring Clusters (Track B Candidates)",
                "",
                "| Cluster | Category | Support | Mean Wire Δ (px) | Mean Bends Δ | Mean Crossings Δ |",
                "| :--- | :--- | ---: | ---: | ---: | ---: |",
            ]
        )
        for c in recurring_clusters:
            qe = c["quantitative_evidence"]
            md_lines.append(
                f"| `{c['cluster_id']}` | `{c['defect_category']}` | {c['support_count']} | "
                f"{qe['mean_wire_len_delta_px']:+.1f} | {qe['mean_bends_delta']:+.2f} | "
                f"{qe['mean_crossings_delta']:+.2f} |"
            )
        md_lines.append("")
    (out_dir / "critic_summary.md").write_text("\n".join(md_lines), encoding="utf-8")
    return payload


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Stage 1 Dual-Modality Golden-Diff Critic (strictly calibration-only)."
    )
    ap.add_argument("--manifest", type=Path, required=True, help="Path to golden-corpus/manifest.json")
    ap.add_argument(
        "--split",
        default="calibration",
        help="Corpus split to inspect (strictly rejects anything other than 'calibration')",
    )
    ap.add_argument("--top-k", type=int, default=10, help="Top-K worst calibration diffs to inspect (default: 10)")
    ap.add_argument(
        "--min-support",
        type=int,
        default=3,
        help="Minimum distinct calibration circuits required to form a recurring cluster (default: 3)",
    )
    ap.add_argument("--out", type=Path, required=True, help="Output directory for clusters.json and diffs")
    ap.add_argument(
        "--provider",
        choices=("auto", "gemini", "openai"),
        default="auto",
        help="Multimodal VLM provider (default: auto)",
    )
    ap.add_argument("--model", default=None, help="Optional model name override")
    ap.add_argument("--base-url", default=None, help="Optional API base URL override")
    ap.add_argument("--no-render-png", action="store_true", help="Skip side-by-side PNG rendering")
    ap.add_argument(
        "--plan-source",
        choices=("none", "curated", "dir"),
        default="none",
        help="Optional semantic-layout-plan source for calibration renders (default: none)",
    )
    ap.add_argument("--plan-dir", type=Path, default=None, help="Directory of <circuit_id>.plan.json files")
    ap.add_argument(
        "--no-micro-geometry",
        action="store_true",
        help="Disable deterministic micro-geometry readability audit attachment",
    )
    ap.add_argument(
        "--circuit-ids",
        action="append",
        default=None,
        help=(
            "Optional calibration circuit ID(s) to pin to the front of Stage 1 review "
            "(comma-separated or repeatable; strictly rejects non-calibration/held-out IDs)"
        ),
    )
    args = ap.parse_args(argv)

    if args.split != "calibration":
        ap.error("golden_diff_critic strictly rejects --split values other than 'calibration' (blind air-gap).")

    result = run_golden_diff_critic(
        args.manifest,
        args.out,
        split=args.split,
        top_k=args.top_k,
        min_support=args.min_support,
        render_png=not args.no_render_png,
        provider=args.provider,
        base_url=args.base_url,
        model=args.model,
        plan_source=args.plan_source,
        plan_dir=args.plan_dir,
        include_micro_geometry=not args.no_micro_geometry,
        circuit_ids=_normalize_circuit_ids(args.circuit_ids),
    )
    print(
        json.dumps(
            {
                "schema_version": result["schema_version"],
                "sample_size": result["sample_size"],
                "clusters": len(result["clusters"]),
                "single_circuit_findings": len(result["single_circuit_findings"]),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
