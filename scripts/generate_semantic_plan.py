#!/usr/bin/env python3
"""Standalone LLM Plan-Verify-Repair CLI loop for `semantic-layout-plan-v1` (E2).

Zero core runtime dependencies: uses only Python stdlib (``urllib.request``, ``json``,
``subprocess``) + OpenAI-compatible or Gemini REST endpoints configured via environment
variables (``LLM_API_KEY`` / ``GEMINI_API_KEY``, ``LLM_BASE_URL``, ``LLM_MODEL``).

Example:
    python scripts/generate_semantic_plan.py dut.ckt.json -o dut.plan.json --render-svg dut.svg
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from cktir.motifs import detect_motifs

from _common import (
    SPICE_SUFFIXES,
    extract_json_object,
    load_target_module,
    make_text_transport,
)
from cktir_flow.layer_b.rulebook import compile_system_prompt, load_semantic_rulebook

_PROMPT_PATH = Path(__file__).resolve().parents[1] / "docs/semantic-layout-plan-prompt.md"
_DEFAULT_SYSTEM_PROMPT = (
    "You are an analog IC schematic architect. Output ONLY a valid JSON object conforming to "
    "`semantic-layout-plan-v1` with keys `schema`, `circuit_role`, `symmetry_pairs`, and `placements`. "
    "Do NOT output markdown fences or prose."
)
_USER_AGENT = "cktir-flow-generate-semantic-plan/0.23"

LlmTransport = Callable[[list[dict[str, str]]], str]


def load_system_prompt(
    prompt_doc: Path = _PROMPT_PATH,
    *,
    motifs: list[str] | None = None,
    disabled_rules: list[str] | None = None,
    include_v2: bool = False,
) -> str:
    """Compile the system prompt from the structured rulebook (or fallback to prompt_doc if overridden)."""
    if prompt_doc == _PROMPT_PATH:
        return compile_system_prompt(
            load_semantic_rulebook(),
            motifs=motifs,
            disabled_ids=disabled_rules or (),
            include_v2=include_v2,
        )
    if not prompt_doc.is_file():
        return _DEFAULT_SYSTEM_PROMPT
    text = prompt_doc.read_text(encoding="utf-8")
    match = re.search(r"## System Prompt\s*```text\s*(.*?)\s*```", text, flags=re.DOTALL)
    return match.group(1).strip() if match else _DEFAULT_SYSTEM_PROMPT


def compute_motif_signature(input_path: Path, *, subckt: str | None = None) -> set[str]:
    """Compute a motif tag set for an input SPICE or .ckt.json module via ``cktir.motifs.detect_motifs``."""
    summary = summarize_netlist_for_llm(input_path, subckt=subckt)
    tags: set[str] = set()
    if summary["instances"]:
        tags.add("hierarchical")
    if input_path.suffix.lower() not in SPICE_SUFFIXES:
        mod = load_target_module(input_path, subckt=subckt)
        for m in detect_motifs(mod):
            tags.add(m.kind.lower())
    return tags


def retrieve_few_shot_examples(
    target_tags: set[str],
    golden_dir: Path,
    *,
    k: int = 2,
    exclude_stem: str = "",
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Retrieve top-k motif-similar ``(summary, plan)`` pairs strictly from the external ``cal`` split."""
    if k <= 0 or not golden_dir.is_dir():
        return []
    cal_dir = golden_dir / "cal" if (golden_dir / "cal").is_dir() else golden_dir
    scored: list[tuple[float, str, dict[str, Any], dict[str, Any]]] = []
    for plan_file in sorted(cal_dir.rglob("*.plan.json")):
        if "heldout" in [p.lower() for p in plan_file.parts]:
            continue
        stem = plan_file.name.removesuffix(".plan.json")
        if exclude_stem and stem.lower() == exclude_stem.lower():
            continue
        ckt_file = plan_file.with_name(f"{stem}.ckt.json")
        if not ckt_file.is_file():
            continue
        try:
            cand_tags = compute_motif_signature(ckt_file)
            union = target_tags | cand_tags
            sim = (len(target_tags & cand_tags) / len(union)) if union else 0.0
            cand_sum = summarize_netlist_for_llm(ckt_file)
            cand_plan = json.loads(plan_file.read_text(encoding="utf-8"))
            scored.append((sim, stem, cand_sum, cand_plan))
        except Exception:
            continue
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [(item[2], item[3]) for item in scored[:k]]


def summarize_netlist_for_llm(input_path: Path, *, subckt: str | None = None) -> dict[str, Any]:
    """Convert a SPICE or .ckt.json input into a compact coordinate-free topology summary."""
    mod = load_target_module(input_path, subckt=subckt)

    return {
        "module": mod.name,
        "ports": [
            {"name": p.name, "direction": p.direction}
            for p in sorted(mod.ports.values(), key=lambda x: x.name)
        ],
        "devices": [
            {"ref": d.ref, "kind": d.kind, "pins": dict(sorted(d.pins.items()))}
            for d in sorted(mod.devices.values(), key=lambda x: x.ref)
        ],
        "instances": [
            {
                "ref": inst.name,
                "module_name": inst.module_name,
                "pin_bindings": dict(sorted(inst.pin_bindings.items())),
            }
            for inst in sorted(mod.instances.values(), key=lambda x: x.name)
        ],
    }


def _make_default_transport(
    *,
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
    timeout_s: float = 90.0,
) -> LlmTransport:
    return make_text_transport(
        api_key=api_key,
        base_url=base_url,
        model=model,
        timeout_s=timeout_s,
        user_agent=_USER_AGENT,
    )


def _verify_plan_with_cli(
    input_path: Path,
    plan_path: Path,
    *,
    render_svg: Path | None = None,
    subckt: str | None = None,
) -> tuple[int, dict[str, Any] | None, str]:
    """Invoke `python -m cktir_flow.cli render --plan <plan> --strict-plan --strict --json`."""
    with tempfile.TemporaryDirectory(prefix="cktir_verify_") as tmp:
        out_svg = render_svg if render_svg is not None else (Path(tmp) / "verify.svg")
        cmd = [
            sys.executable,
            "-m",
            "cktir_flow.cli",
            "render",
            str(input_path),
            "--plan",
            str(plan_path),
            "--strict-plan",
            "--strict",
            "--json",
            "-o",
            str(out_svg),
        ]
        if subckt:
            cmd.extend(["--subckt", subckt])
        proc = subprocess.run(cmd, capture_output=True, text=True)
        stdout = proc.stdout.strip()
        parsed: dict[str, Any] | None = None
        if stdout:
            try:
                parsed = json.loads(stdout.splitlines()[-1])
            except json.JSONDecodeError:
                parsed = None
        return proc.returncode, parsed, (stdout or proc.stderr.strip())


def run_plan_verify_repair_loop(
    input_path: Path,
    output_plan: Path,
    *,
    render_svg: Path | None = None,
    subckt: str | None = None,
    max_repairs: int = 1,
    transport: LlmTransport | None = None,
    disabled_rules: list[str] | None = None,
    filter_by_motifs: bool = False,
    schema_v2: bool = False,
    golden_dir: Path | None = None,
    few_shot_k: int = 0,
) -> dict[str, Any]:
    """Execute end-to-end netlist -> LLM -> plan.json -> cktir-flow verify -> repair loop."""
    summary = summarize_netlist_for_llm(input_path, subckt=subckt)
    target_tags = compute_motif_signature(input_path, subckt=subckt) if (filter_by_motifs or few_shot_k > 0) else set()
    sys_prompt = load_system_prompt(
        motifs=sorted(target_tags) if filter_by_motifs else None,
        disabled_rules=disabled_rules,
        include_v2=schema_v2,
    )
    llm = transport or _make_default_transport()

    few_shots = (
        retrieve_few_shot_examples(
            target_tags,
            golden_dir,
            k=few_shot_k,
            exclude_stem=input_path.name.removesuffix(".ckt.json"),
        )
        if golden_dir is not None and few_shot_k > 0
        else []
    )
    target_schema = "semantic-layout-plan-v2" if schema_v2 else "semantic-layout-plan-v1"
    messages: list[dict[str, str]] = [{"role": "system", "content": sys_prompt}]
    for ex_sum, ex_plan in few_shots:
        messages.append(
            {
                "role": "user",
                "content": f"Example circuit topology:\n{json.dumps(ex_sum, ensure_ascii=False)}",
            }
        )
        messages.append({"role": "assistant", "content": json.dumps(ex_plan, ensure_ascii=False)})
    messages.append(
        {
            "role": "user",
            "content": (
                f"Generate a `{target_schema}` JSON plan for this circuit topology:\n"
                + json.dumps(summary, indent=2, ensure_ascii=False)
            ),
        }
    )

    output_plan.parent.mkdir(parents=True, exist_ok=True)
    last_error: dict[str, Any] | str = {}
    attempts = 0

    for attempt in range(max(0, int(max_repairs)) + 1):
        attempts = attempt + 1
        raw_reply = llm(messages)
        messages.append({"role": "assistant", "content": raw_reply})

        try:
            plan_obj = extract_json_object(raw_reply)
        except Exception as exc:
            last_error = {"error": "invalid_json", "message": str(exc)}
            messages.append(
                {
                    "role": "user",
                    "content": (
                        f"Your previous response was not a valid JSON object ({exc}). "
                        "Return ONLY a valid `semantic-layout-plan-v1` JSON object."
                    ),
                }
            )
            continue

        output_plan.write_text(json.dumps(plan_obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        rc, cli_json, raw_out = _verify_plan_with_cli(
            input_path,
            output_plan,
            render_svg=render_svg,
            subckt=subckt,
        )
        if rc == 0 and cli_json is not None and cli_json.get("hard_gates_passed"):
            return {
                "status": "passed",
                "attempts": attempts,
                "plan": str(output_plan),
                "render": cli_json,
            }

        last_error = cli_json if cli_json is not None else raw_out
        if attempt < max_repairs:
            messages.append(
                {
                    "role": "user",
                    "content": (
                        "Previous `semantic-layout-plan-v1` failed cktir-flow Layer D verification:\n"
                        + (json.dumps(last_error, ensure_ascii=False) if isinstance(last_error, dict) else str(last_error))
                        + "\n\nFix ONLY the violating `col`, `tier`, `flip_x`, or missing `ref` entries and return the updated JSON object."
                    ),
                }
            )

    return {
        "status": "failed",
        "attempts": attempts,
        "plan": str(output_plan),
        "error": last_error,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate & verify semantic-layout-plan-v1 via LLM repair loop.")
    parser.add_argument("input", type=Path, help="Input SPICE (.sp/.spice/.cir) or .ckt.json file.")
    parser.add_argument("-o", "--output", type=Path, required=True, help="Output .plan.json sidecar path.")
    parser.add_argument("--render-svg", type=Path, default=None, help="Optional verified output SVG path.")
    parser.add_argument("--subckt", default=None, help="Optional target subcircuit/module name.")
    parser.add_argument("--max-repairs", type=int, default=1, help="Maximum single-turn LLM repair attempts (default: 1).")
    parser.add_argument("--disable-rules", default="", help="Comma-separated rule IDs to disable for ablation.")
    parser.add_argument("--filter-by-motifs", action="store_true", help="Filter non-global rules by detected circuit motifs.")
    parser.add_argument("--schema-v2", action="store_true", help="Compile prompt targeting semantic-layout-plan-v2.")
    parser.add_argument("--golden-dir", type=Path, default=None, help="External cktir-golden-schematics path for cal-only few-shot retrieval.")
    parser.add_argument("--few-shot-k", type=int, default=0, help="Number of motif-similar cal few-shot examples to inject (default: 0).")
    args = parser.parse_args(argv)

    disabled = [r.strip() for r in args.disable_rules.split(",") if r.strip()]
    result = run_plan_verify_repair_loop(
        args.input,
        args.output,
        render_svg=args.render_svg,
        subckt=args.subckt,
        max_repairs=args.max_repairs,
        disabled_rules=disabled,
        filter_by_motifs=args.filter_by_motifs,
        schema_v2=args.schema_v2,
        golden_dir=args.golden_dir,
        few_shot_k=args.few_shot_k,
    )
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
