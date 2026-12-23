"""Unit tests for PR triptych visual diff and changed-only batch mode (Track F1)."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

import visual_diff_check as vdc  # noqa: E402

_HAS_RENDER_DEPS = bool(importlib.util.find_spec("PIL") and importlib.util.find_spec("cairosvg"))


def _svg(x2: int = 160) -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 160">'
        '<rect x="20" y="20" width="40" height="40" fill="none" stroke="#000"/>'
        f'<path d="M 60 40 L {x2} 40 L {x2} 100" fill="none" stroke="#0f766e"/></svg>'
    )


def test_svg_normalization_and_triptych_panels(tmp_path: Path) -> None:
    assert vdc.svg_content_sha256("<!-- a -->\n" + _svg(160)) == vdc.svg_content_sha256(_svg(160).replace(" ", "  "))
    assert vdc.svg_content_sha256(_svg(160)) != vdc.svg_content_sha256(_svg(180))
    p2, p3 = tmp_path / "two.png", tmp_path / "three.png"
    ok2 = vdc.render_triptych_png(_svg(140), _svg(160), p2, title="C2", panel_width=200)
    ok3 = vdc.render_triptych_png(_svg(140), _svg(160), p3, ref_svg=_svg(120), title="C3", panel_width=200)
    if _HAS_RENDER_DEPS:
        from PIL import Image

        assert ok2 and ok3
        assert Image.open(p3).size[0] > Image.open(p2).size[0]
    else:
        assert not ok2 and not ok3


def test_batch_only_changed_skips_identical_and_emits_html_and_summary(tmp_path: Path) -> None:
    base_dir, head_dir, ref_dir, out_dir = tmp_path / "base", tmp_path / "head", tmp_path / "ref", tmp_path / "out"
    for d in (base_dir, head_dir, ref_dir):
        d.mkdir()
    (ref_dir / "c_changed.svg").write_text(_svg(120), encoding="utf-8")
    (base_dir / "c_changed.svg").write_text(_svg(140), encoding="utf-8")
    (head_dir / "c_changed.svg").write_text(_svg(180), encoding="utf-8")
    (base_dir / "c_same.svg").write_text(_svg(150), encoding="utf-8")
    (head_dir / "c_same.svg").write_text("<!-- same --> " + _svg(150), encoding="utf-8")

    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"entries": [
        {"id": "c_changed", "svg_path": str(ref_dir / "c_changed.svg")},
        {"id": "c_same", "svg_path": str(ref_dir / "c_changed.svg")},
    ]}), encoding="utf-8")
    assert vdc.main([
        "--batch-manifest", str(manifest), "--base-svg-dir", str(base_dir),
        "--head-svg-dir", str(head_dir), "--out-dir", str(out_dir), "--only-changed",
    ]) == 0
    summary = json.loads((out_dir / "summary.json").read_text(encoding="utf-8"))
    assert summary["total_circuits"] == 2 and summary["changed_count"] == 1 and summary["skipped_unchanged_count"] == 1
    assert [c["circuit_id"] for c in summary["circuits"]] == ["c_changed"]
    assert not (out_dir / "triptychs" / "c_same.png").exists()
    if _HAS_RENDER_DEPS:
        assert (out_dir / "triptychs" / "c_changed.png").is_file()
    html_text = (out_dir / "pr_visual_diff.html").read_text(encoding="utf-8")
    assert "c_changed" in html_text and "c_same" not in html_text
