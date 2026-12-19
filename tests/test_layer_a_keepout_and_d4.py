"""Unit tests for Layer A unified label-keepout geometry & consolidated D4 pin-normal transforms (PR-5)."""
from __future__ import annotations

import pytest
from cktir.model import Device

from cktir_flow.layer_a import (
    ALL_D4,
    D4_FLIP_X,
    D4_IDENTITY,
    D4_ROT90,
    Direction,
    build_device_box,
    compute_label_keepout,
    transform_pin_normals_d4,
)


def test_compute_label_keepout_respects_svg_text_anchors() -> None:
    """Label keepout boxes must honor start, middle, and end text anchors with positive area."""
    b_mid = compute_label_keepout("M1", 100.0, 200.0, font_size=10.0, text_anchor="middle")
    b_start = compute_label_keepout("M1", 100.0, 200.0, font_size=10.0, text_anchor="start")
    b_end = compute_label_keepout("M1", 100.0, 200.0, font_size=10.0, text_anchor="end")

    assert b_mid[0] < 100.0 < b_mid[2]
    assert b_start[0] <= 100.0 and b_start[2] > 100.0
    assert b_end[0] < 100.0 and b_end[2] >= 100.0
    for box in (b_mid, b_start, b_end):
        assert box[0] < box[2] and box[1] < box[3]


def test_geometric_box_world_label_keepout_clears_device_body_on_all_sides() -> None:
    """Device world_label_keepout must sit outside the transformed keepout body for every cardinal side."""
    dev = Device(ref="R1", kind="res", variant="ideal", pins={"P": "a", "N": "b"})
    box = build_device_box(dev).with_transform(D4_ROT90)
    body = box.world_keepout_bbox(200.0, 300.0)

    east = box.world_label_keepout(200.0, 300.0, side=Direction.RIGHT)
    west = box.world_label_keepout(200.0, 300.0, side=Direction.LEFT)
    north = box.world_label_keepout(200.0, 300.0, side=Direction.UP)
    south = box.world_label_keepout(200.0, 300.0, side=Direction.DOWN)

    assert east[0] >= body[2]
    assert west[2] <= body[0]
    assert north[3] <= body[1]
    assert south[1] >= body[3]


def test_d4_pin_normal_transforms_satisfy_group_laws_and_pin_invariance() -> None:
    """Every D4 transform must preserve pin names, satisfy g * g^-1 = id, and match world_pin_normals."""
    dev = Device(ref="M1", kind="nmos", variant="nmos", pins={"D": "out", "G": "in", "S": "vss", "B": "vss"})
    base_box = build_device_box(dev)
    base_normals = {p: d for p, (_, _, d) in base_box.world_pin_normals(100.0, 100.0).items()}

    for g in ALL_D4:
        t_box = base_box.with_transform(g)
        t_normals = {p: d for p, (_, _, d) in t_box.world_pin_normals(100.0, 100.0).items()}
        assert t_normals == transform_pin_normals_d4(base_normals, g)
        # Group inverse restores exact original normals
        restored = transform_pin_normals_d4(t_normals, g.inverse())
        assert restored == base_normals
        # Identity invariance
        assert transform_pin_normals_d4(t_normals, D4_IDENTITY) == t_normals

    # MOSFET pin-swap remains strictly forbidden even under D4 mirror
    with pytest.raises(ValueError):
        base_box.with_transform(D4_FLIP_X).with_pin_swap(True)
