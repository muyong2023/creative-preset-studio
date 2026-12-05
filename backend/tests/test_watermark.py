"""Tests for the custom node's image logic (no torch needed)."""

from __future__ import annotations

import importlib.util

import pytest
from PIL import Image

from app.config import REPO_ROOT

_spec = importlib.util.spec_from_file_location(
    "studio_watermark", REPO_ROOT / "comfy_nodes" / "studio_nodes" / "watermark.py"
)
wm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(wm)


def _changed_box(a: Image.Image, b: Image.Image):
    from PIL import ImageChops

    return ImageChops.difference(a.convert("RGB"), b.convert("RGB")).getbbox()


@pytest.mark.parametrize("position", wm.POSITIONS)
def test_watermark_lands_in_requested_region(position):
    img = Image.new("RGB", (400, 300), (60, 90, 120))
    out = wm.apply_watermark(img, "INTERNAL DRAFT", 0.8, position)
    assert out.size == img.size and out.mode == "RGB"
    box = _changed_box(img, out)
    assert box is not None
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    if "right" in position:
        assert cx > 200
    if "left" in position:
        assert cx < 200
    if "top" in position:
        assert cy < 150
    if "bottom" in position:
        assert cy > 150
    if position == "center":
        assert 100 < cx < 300 and 75 < cy < 225


def test_empty_text_or_zero_opacity_is_noop():
    img = Image.new("RGB", (100, 100), (1, 2, 3))
    assert _changed_box(img, wm.apply_watermark(img, "", 0.5)) is None
    assert _changed_box(img, wm.apply_watermark(img, "X", 0.0)) is None


def test_rejects_unknown_position():
    with pytest.raises(ValueError):
        wm.apply_watermark(Image.new("RGB", (10, 10)), "X", 0.5, "middle")
