import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, ImageDraw  # noqa: E402

from backend.components.ocr import OcrToken, _snap_word_boxes  # noqa: E402

# Three solid "words" separated by 14px gaps on a 40px high line.
WORDS = [(10, 70), (84, 160), (174, 230)]
LINE_BOX = (10, 5, 230, 35)


def make_image(dark_on_light=True):
    bg, fg = ("white", "black") if dark_on_light else ("black", "white")
    image = Image.new("RGB", (260, 40), bg)
    draw = ImageDraw.Draw(image)
    for x0, x1 in WORDS:
        # letters with 2px inner gaps, like real glyphs
        for x in range(x0, x1, 12):
            draw.rectangle((x, 10, min(x + 9, x1), 30), fill=fg)
    return image


def tokens(boxes):
    return [
        OcrToken(text=f"w{i}", start=i * 3, end=i * 3 + 2, box=(b[0], 5, b[1], 35),
                 confidence=0.9, line_id=0)
        for i, b in enumerate(boxes)
    ]


def assert_boundaries_in_gaps(result):
    for left, right in zip(result, result[1:]):
        assert left.box[2] == right.box[0]
    assert 70 < result[0].box[2] < 84
    assert 160 < result[1].box[2] < 174
    assert result[0].box[0] == LINE_BOX[0] and result[-1].box[2] == LINE_BOX[2]


def test_shifted_estimates_snap_to_real_gaps():
    # estimates shifted ~10px to the right: would clip the next word's first letter
    shifted = [(10, 82), (96, 172), (186, 230)]
    assert_boundaries_in_gaps(_snap_word_boxes(make_image(), tokens(shifted), LINE_BOX))


def test_light_on_dark_text():
    shifted = [(10, 60), (74, 150), (164, 230)]
    assert_boundaries_in_gaps(_snap_word_boxes(make_image(False), tokens(shifted), LINE_BOX))


def test_blank_image_keeps_estimates():
    blank = Image.new("RGB", (260, 40), "white")
    original = tokens([(10, 70), (84, 160), (174, 230)])
    assert _snap_word_boxes(blank, original, LINE_BOX) == original


def test_single_token_untouched():
    original = tokens([(10, 230)])
    assert _snap_word_boxes(make_image(), original, LINE_BOX) == original
