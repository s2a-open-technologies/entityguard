import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, ImageDraw  # noqa: E402

from backend.components.ocr import _tighten_line_box  # noqa: E402


def page_with_text():
    image = Image.new("RGB", (400, 120), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((50, 50, 300, 68), fill="black")  # the line's ink
    draw.rectangle((50, 20, 300, 30), fill="black")  # line above
    draw.rectangle((50, 90, 300, 100), fill="black")  # line below
    return image


def test_dilated_detector_box_shrinks_to_ink_and_ignores_neighbours():
    # Detector box reaches into the neighbouring lines' ink on both sides.
    left, top, right, bottom = _tighten_line_box(page_with_text(), (40, 28, 312, 92))
    assert 48 <= left <= 50 and 298 <= right + 0 <= 303
    assert 47 <= top <= 50 and 68 <= bottom <= 72


def test_box_without_contrast_is_returned_unchanged():
    blank = Image.new("RGB", (100, 50), "white")
    assert _tighten_line_box(blank, (5, 5, 90, 40)) == (5, 5, 90, 40)
