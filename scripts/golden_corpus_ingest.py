#!/usr/bin/env python3
"""Rights-filtered external golden-corpus ingestion script (strict clean-room boundary).

Reads a local external directory produced outside this repository (for example, by
``analog-canvas/scripts/gallery-download.mjs --verified 1 --netlistable 1``), enforces an
explicit CC0-1.0 / whitelisted open-license gate, and emits a deterministic 70/30
calibration/held-out ``manifest.json`` outside the repository.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

DEFAULT_ALLOWED_LICENSES: frozenset[str] = frozenset({"CC0-1.0"})


def _extract_license(meta: dict[str, Any]) -> str | None:
    """Return explicit license identifier from entry ``rights`` metadata, or None if absent."""
    rights = meta.get("rights")
    if isinstance(rights, dict):
        lic = rights.get("license") or rights.get("spdx") or rights.get("dedication")
        if isinstance(lic, str) and lic.strip():
            return lic.strip()
        if rights.get("cc0") is True or rights.get("cc0_receipt") or rights.get("dedicationReceipt"):
            return "CC0-1.0"
    elif isinstance(rights, str) and rights.strip():
        return rights.strip()
    return None


def _is_entry_allowed(meta: dict[str, Any], allowed_licenses: frozenset[str]) -> tuple[bool, str]:
    """Enforce strict rights gate: never infer licenses on legacy entries lacking rights metadata."""
    lic = _extract_license(meta)
    if not lic:
        return False, "missing_rights_receipt"
    norm = {x.upper() for x in allowed_licenses}
    if lic.upper() not in norm:
        return False, f"disallowed_license:{lic}"
    return True, lic


def _assign_split(entry_id: str, calibration_ratio: float = 0.70) -> str:
    """Deterministically partition entry IDs by SHA-256 into 70% calibration / 30% heldout."""
    digest = hashlib.sha256(entry_id.encode("utf-8")).digest()
    bucket = int.from_bytes(digest[:4], "big") / float(2**32)
    return "calibration" if bucket < calibration_ratio else "heldout"


def _discover_entries(input_dir: Path) -> list[dict[str, Any]]:
    """Discover gallery entries from index.json or per-entry metadata JSON files."""
    index_file = input_dir / "index.json"
    if index_file.is_file():
        raw = json.loads(index_file.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            return [e for e in raw if isinstance(e, dict)]
        if isinstance(raw, dict) and isinstance(raw.get("entries"), list):
            return [e for e in raw["entries"] if isinstance(e, dict)]

    entries: list[dict[str, Any]] = []
    for meta_path in sorted(input_dir.rglob("*.json")):
        if meta_path.name in {"manifest.json", "index.json"}:
            continue
        try:
            data = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(data, dict) and ("id" in data or "svg" in data or "netlist" in data or "rights" in data):
            data = dict(data)
            data.setdefault("_meta_dir", str(meta_path.parent))
            data.setdefault("id", meta_path.stem)
            entries.append(data)
    return entries


def _resolve_asset(entry: dict[str, Any], key: str, base_dir: Path, exts: tuple[str, ...]) -> str | None:
    val = entry.get(key)
    if isinstance(val, str) and val.strip():
        p = Path(val)
        if not p.is_absolute():
            p = base_dir / p
        if p.is_file():
            return str(p.resolve())
    eid = str(entry.get("id", ""))
    for ext in exts:
        cand = base_dir / f"{eid}{ext}"
        if cand.is_file():
            return str(cand.resolve())
    return None


def ingest_golden_corpus(
    input_dir: Path,
    out_manifest: Path,
    *,
    allowed_licenses: frozenset[str] = DEFAULT_ALLOWED_LICENSES,
    calibration_ratio: float = 0.70,
) -> dict[str, Any]:
    """Filter external corpus by explicit rights receipts and emit deterministic 70/30 manifest."""
    raw_entries = _discover_entries(input_dir)
    accepted: list[dict[str, Any]] = []
    skipped_reasons: dict[str, int] = {}

    for entry in raw_entries:
        eid = str(entry.get("id") or entry.get("slug") or "")
        if not eid:
            skipped_reasons["missing_id"] = skipped_reasons.get("missing_id", 0) + 1
            continue
        ok, reason = _is_entry_allowed(entry, allowed_licenses)
        if not ok:
            skipped_reasons[reason] = skipped_reasons.get(reason, 0) + 1
            continue

        base_dir = Path(entry.get("_meta_dir") or input_dir)
        svg_path = _resolve_asset(entry, "svg", base_dir, (".svg",))
        netlist_path = _resolve_asset(entry, "netlist", base_dir, (".sp", ".spice", ".cir", ".ckt.json"))
        if not svg_path or not netlist_path:
            skipped_reasons["missing_svg_or_netlist"] = skipped_reasons.get("missing_svg_or_netlist", 0) + 1
            continue

        accepted.append(
            {
                "id": eid,
                "license": reason,
                "split": _assign_split(eid, calibration_ratio=calibration_ratio),
                "svg_path": svg_path,
                "netlist_path": netlist_path,
                "subckt": entry.get("subckt") or entry.get("module"),
            }
        )

    accepted.sort(key=lambda item: item["id"])
    cal_count = sum(1 for e in accepted if e["split"] == "calibration")
    held_count = len(accepted) - cal_count
    manifest = {
        "schema": "cktir-flow-golden-manifest-v1",
        "source_dir": str(input_dir.resolve()),
        "allowed_licenses": sorted(allowed_licenses),
        "calibration_ratio": calibration_ratio,
        "summary": {
            "scanned": len(raw_entries),
            "accepted": len(accepted),
            "skipped": len(raw_entries) - len(accepted),
            "calibration": cal_count,
            "heldout": held_count,
            "skipped_reasons": dict(sorted(skipped_reasons.items())),
        },
        "entries": accepted,
    }
    out_manifest.parent.mkdir(parents=True, exist_ok=True)
    out_manifest.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Rights-filtered golden corpus ingestion for cktir-flow.")
    parser.add_argument("--input", type=Path, required=True, help="External downloaded gallery/dataset directory.")
    parser.add_argument("--out", type=Path, required=True, help="Output manifest.json path (outside repo).")
    parser.add_argument("--cc0-only", action="store_true", help="Accept only explicit CC0-1.0 dedication receipts.")
    parser.add_argument(
        "--allow-license",
        action="append",
        default=[],
        help="Additional whitelisted open-dataset license SPDX ID (ignored if --cc0-only is set).",
    )
    parser.add_argument("--calibration-ratio", type=float, default=0.70, help="Calibration split ratio (default 0.70).")
    args = parser.parse_args(argv)

    if not args.input.is_dir():
        print(f"error: input directory not found: {args.input}", file=sys.stderr)
        return 2

    allowed = DEFAULT_ALLOWED_LICENSES if args.cc0_only else (DEFAULT_ALLOWED_LICENSES | set(args.allow_license))
    manifest = ingest_golden_corpus(
        args.input,
        args.out,
        allowed_licenses=frozenset(allowed),
        calibration_ratio=args.calibration_ratio,
    )
    s = manifest["summary"]
    print(
        f"ingested: scanned={s['scanned']} accepted={s['accepted']} skipped={s['skipped']} "
        f"(calibration={s['calibration']}, heldout={s['heldout']}) -> {args.out}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
