#!/usr/bin/env python3
"""Sync or check docs/semantic-layout-plan-prompt.md against src/cktir_flow/data/semantic_rules.json."""
from __future__ import annotations

import argparse
from pathlib import Path

from cktir_flow.layer_b.rulebook import load_semantic_rulebook, render_prompt_markdown

_REPO_ROOT = Path(__file__).resolve().parents[1]
_DOC_PATH = _REPO_ROOT / "docs/semantic-layout-plan-prompt.md"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build or check semantic-layout-plan-prompt.md from rulebook JSON.")
    parser.add_argument("--check", action="store_true", help="Exit non-zero if docs/semantic-layout-plan-prompt.md is out of sync.")
    parser.add_argument("--output", type=Path, default=_DOC_PATH, help="Target markdown output path.")
    args = parser.parse_args(argv)

    rendered = render_prompt_markdown(load_semantic_rulebook())
    if args.check:
        if not args.output.is_file() or args.output.read_text(encoding="utf-8") != rendered:
            print(f"OUT OF SYNC: {args.output}. Run `python scripts/build_semantic_prompt.py` to regenerate.")
            return 1
        print(f"OK: {args.output} matches semantic_rules.json")
        return 0

    args.output.write_text(rendered, encoding="utf-8")
    print(f"Wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
