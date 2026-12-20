"""Shared helpers for cktir-flow developer and CI scripts."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from .llm_client import (
    extract_json_object,
    make_multimodal_transport,
    make_text_transport,
    make_vlm_image_transport,
)
from .netlist import (
    SPICE_SUFFIXES,
    load_manifest_entries,
    load_root_module,
    load_target_module,
)


def git_sha(repo_dir: Path | None = None, *, default: str = "unknown", use_env: bool = False) -> str:
    """Return the short Git HEAD SHA for ``repo_dir`` (or ``GITHUB_SHA`` when ``use_env=True``)."""
    if use_env:
        env_sha = os.environ.get("GITHUB_SHA", "").strip()
        if env_sha:
            return env_sha[:7]
    cwd = repo_dir or Path(__file__).resolve().parents[2]
    try:
        out = subprocess.check_output(
            ["git", "-C", str(cwd), "rev-parse", "--short", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=5,
        ).strip()
        return out[:7] if out else default
    except Exception:
        return default


__all__ = [
    "SPICE_SUFFIXES",
    "extract_json_object",
    "git_sha",
    "load_manifest_entries",
    "load_root_module",
    "load_target_module",
    "make_multimodal_transport",
    "make_text_transport",
    "make_vlm_image_transport",
]
