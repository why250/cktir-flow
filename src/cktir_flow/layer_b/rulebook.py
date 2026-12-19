"""Layer B — Stdlib JSON structured rulebook & dynamic prompt compiler for semantic layout plans."""
from __future__ import annotations

import json
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_DEFAULT_RULES_PATH = Path(__file__).resolve().parents[1] / "data/semantic_rules.json"


@dataclass(frozen=True)
class SemanticRule:
    """Single versioned semantic layout rule with optional validator hook and unit example."""

    id: str
    title: str
    applies_to: tuple[str, ...]
    severity: str
    prompt: str
    validator_check: str | None = None
    unit_example: dict[str, Any] | None = None


@dataclass(frozen=True)
class SemanticRulebook:
    """Complete structured rulebook loaded from ``data/semantic_rules.json``."""

    schema_version: str
    header: str
    rules: tuple[SemanticRule, ...]
    footer_v1: str
    footer_v2: str
    footer_v3: str = ""


def load_semantic_rulebook(path: Path | None = None) -> SemanticRulebook:
    """Load the structured semantic layout rulebook using Python stdlib JSON only."""
    target = path or _DEFAULT_RULES_PATH
    raw = json.loads(target.read_text(encoding="utf-8"))
    rules = tuple(
        SemanticRule(
            id=str(item["id"]),
            title=str(item["title"]),
            applies_to=tuple(str(tag) for tag in item.get("applies_to", ())),
            severity=str(item.get("severity", "soft")),
            prompt=str(item["prompt"]).strip(),
            validator_check=item.get("validator_check"),
            unit_example=item.get("unit_example"),
        )
        for item in raw.get("rules", ())
    )
    return SemanticRulebook(
        schema_version=str(raw.get("schema_version", "1.0")),
        header=str(raw.get("header", "")).strip(),
        rules=rules,
        footer_v1=str(raw.get("footer_v1", "")).strip(),
        footer_v2=str(raw.get("footer_v2", "")).strip(),
        footer_v3=str(raw.get("footer_v3", "")).strip(),
    )


def load_semantic_rules(path: Path | None = None) -> tuple[SemanticRule, ...]:
    """Return all structured ``SemanticRule`` entries from the rulebook."""
    return load_semantic_rulebook(path).rules


def compile_system_prompt(
    rulebook: SemanticRulebook | Sequence[SemanticRule] | None = None,
    *,
    motifs: Collection[str] | None = None,
    disabled_ids: Collection[str] = (),
    include_v2: bool = False,
    include_v3: bool = False,
) -> str:
    """Compile a deterministic LLM system prompt from structured rules with motif filtering and ablation."""
    if rulebook is None:
        rb = load_semantic_rulebook()
        rules = rb.rules
    elif isinstance(rulebook, SemanticRulebook):
        rb = rulebook
        rules = rb.rules
    else:
        rb = load_semantic_rulebook()
        rules = tuple(rulebook)

    disabled = {d.strip().upper() for d in disabled_ids if d.strip()}
    motif_set = {m.strip().lower() for m in motifs} if motifs is not None else None
    eff_v2 = include_v2 or include_v3
    schema_name = "semantic-layout-plan-v3" if include_v3 else ("semantic-layout-plan-v2" if include_v2 else "semantic-layout-plan-v1")

    selected: list[SemanticRule] = []
    for rule in rules:
        if rule.id.upper() in disabled:
            continue
        tags = {t.lower() for t in rule.applies_to}
        if "v2" in tags and not eff_v2:
            continue
        if "v3" in tags and not include_v3:
            continue
        if motif_set is not None and "all" not in tags and "v2" not in tags and "v3" not in tags and not (tags & motif_set):
            continue
        selected.append(rule)

    lines: list[str] = [
        rb.header.format(schema=schema_name),
        "",
        "Strict Layout Priority Hierarchy (NEVER violate a higher priority for a lower one):",
    ]
    for idx, rule in enumerate(selected, start=1):
        lines.append(f"{idx}. {rule.title}:")
        lines.append(rule.prompt)
    lines.append("")
    lines.append((rb.footer_v3 or rb.footer_v2) if include_v3 else (rb.footer_v2 if include_v2 else rb.footer_v1))
    return "\n".join(lines).strip()


def render_prompt_markdown(rulebook: SemanticRulebook | None = None) -> str:
    """Render the canonical ``docs/semantic-layout-plan-prompt.md`` document from the rulebook."""
    rb = rulebook or load_semantic_rulebook()
    prompt_v1 = compile_system_prompt(rb, include_v2=False)
    prompt_v2 = compile_system_prompt(rb, include_v2=True)
    prompt_v3 = compile_system_prompt(rb, include_v3=True)
    return (
        "# Semantic Layout Plan (`semantic-layout-plan-v1` / `v2` / `v3`) — LLM Prompt Contract\n\n"
        "<!-- Generated from src/cktir_flow/data/semantic_rules.json via scripts/build_semantic_prompt.py -->\n\n"
        "Use this prompt contract when pairing an LLM / agent with `cktir-flow` (`--plan plan.json --strict-plan`). "
        "The LLM owns **macro circuit semantics** (left-to-right signal stages, DC VDD-to-VSS conduction order, "
        "intra-stage bilateral symmetry, shared-gate mirror orientation, and optional `v2` stage groups / bias stub hints); "
        "`cktir-flow` owns **strict schema validation, integer-lattice placement, orthogonal routing, zero-overlap stepping, "
        "and Layer D SVS + semantic readability verification**.\n\n"
        "## System Prompt\n\n"
        "```text\n"
        f"{prompt_v1}\n"
        "```\n\n"
        "## System Prompt (`semantic-layout-plan-v2`)\n\n"
        "```text\n"
        f"{prompt_v2}\n"
        "```\n\n"
        "## System Prompt (`semantic-layout-plan-v3` — Progressive Override & Partial Anchors)\n\n"
        "```text\n"
        f"{prompt_v3}\n"
        "```\n\n"
        "## Single-Turn Self-Correction Feedback (`--strict-plan --json`)\n\n"
        "When `cktir-flow render <netlist> --plan plan.json --strict-plan --json` exits with code `2`, "
        "feed the structured JSON error back to the LLM:\n\n"
        "```text\n"
        "Previous semantic layout plan failed cktir-flow verification:\n"
        "<paste JSON error object from stdout>\n\n"
        "Fix ONLY the violating fields (`unknown_field`, `missing_refs`, `slot_collision`, `dc_inversions`, "
        "`input_intrusions`, `outward_mirror_gates`, or hard-gate failures) and return the updated JSON object.\n"
        "```\n"
    )


__all__ = [
    "SemanticRule",
    "SemanticRulebook",
    "compile_system_prompt",
    "load_semantic_rulebook",
    "load_semantic_rules",
    "render_prompt_markdown",
]
