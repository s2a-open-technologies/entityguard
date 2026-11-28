"""
Image input through the document pipeline, with a fake analyzer/OCR (no Tesseract needed).
Copyright (C) 2026  Christopher Abanilla
"""

import io

import pytest

pytest.importorskip("PIL")
pytest.importorskip("presidio_analyzer")

from PIL import Image  # noqa: E402

from backend.components import document_sanitizer  # noqa: E402
from backend.components.document_sanitizer import DocumentSanitizerError, sanitize_document_bytes  # noqa: E402
from backend.components.ocr import OcrLine, OcrResult, OcrToken  # noqa: E402
from backend.ocr_settings import OcrSettings  # noqa: E402


class FakeResult:
    def __init__(self, start, end, entity_type="PERSON", score=0.99):
        self.start = start
        self.end = end
        self.entity_type = entity_type
        self.score = score


class FakeAnalyzer:
    def __init__(self, results=None, placeholders=None):
        self.results = results or []
        self.placeholders = placeholders or {"PERSON": "[NAME]"}
        self.calls = []

    def analyze_text(self, text):
        self.calls.append(text)
        return self.results, self.placeholders


def make_settings(**overrides):
    values = dict(
        enabled=True,
        engine="tesseract",
        device="cpu",
        lang="deu+eng",
        redaction="line",
        min_confidence=0.5,
        verify=False,
        max_bytes=1024 * 1024,
        max_pixels=1_000_000,
        timeout_seconds=10,
        tesseract_cmd=None,
        env_overrides=frozenset(),
        warnings=(),
    )
    values.update(overrides)
    return OcrSettings(**values)


def png_bytes(width=240, height=80, color="white"):
    image = Image.new("RGB", (width, height), color)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def fake_ocr(text="Max Mustermann", box=(10, 10, 210, 40), engine="tesseract"):
    token = OcrToken(text=text, start=0, end=len(text), box=box, confidence=0.9, line_id=0)
    line = OcrLine(
        line_id=0, text=text, start=0, end=len(text), box=box,
        confidence=0.9, tokens=[token],
    )
    return OcrResult(
        text=text, lines=[line], engine=engine, device="cpu",
        confidence=0.9, duration_ms=1.0, warnings=[],
    )


def fake_multiline_ocr():
    lines = []
    cursor = 0
    for line_id, (text, box) in enumerate((
        ("Max", (10, 10, 60, 30)),
        ("Mustermann", (10, 40, 150, 60)),
    )):
        token = OcrToken(
            text=text, start=cursor, end=cursor + len(text), box=box,
            confidence=0.9, line_id=line_id,
        )
        lines.append(OcrLine(
            line_id=line_id, text=text, start=cursor, end=cursor + len(text),
            box=box, confidence=0.9, tokens=[token],
        ))
        cursor += len(text) + 1
    return OcrResult(
        text="Max\nMustermann", lines=lines, engine="rapidocr", device="cuda",
        confidence=0.9, duration_ms=1.0, warnings=[],
    )


LIMITS = dict(max_bytes=1024 * 1024, max_pages=5, dpi=150, min_text_words=8)


def run(png, analyzer, settings, **kwargs):
    """One masked image as a one-page document (with boxes for inspection)."""
    result = sanitize_document_bytes(png, analyzer, settings, True, want_preview=True, **LIMITS, **kwargs)
    return result, result.pages[0]


def patch_ocr(monkeypatch, fn):
    monkeypatch.setattr(document_sanitizer, "run_ocr", fn)


def test_wrapped_entity_is_analyzed_as_joined_text(monkeypatch):
    patch_ocr(monkeypatch, lambda image, settings: fake_multiline_ocr())
    analyzer = FakeAnalyzer([FakeResult(0, len("Max Mustermann"))])

    _, page = run(png_bytes(), analyzer, make_settings(redaction="line"))

    assert analyzer.calls == ["Max Mustermann"]
    assert page.sanitized_text == "[NAME_1]"
    assert len(page.redaction_boxes) == 2


def test_line_redaction_draws_black_box_and_returns_mapping(monkeypatch):
    patch_ocr(monkeypatch, lambda image, settings: fake_ocr())
    analyzer = FakeAnalyzer([FakeResult(0, len("Max Mustermann"))])

    result, page = run(png_bytes(), analyzer, make_settings(redaction="line"))

    assert page.sanitized_text == "[NAME_1]" and page.source == "ocr"
    assert result.mapping == {"[NAME_1]": "Max Mustermann"}
    assert page.redaction_boxes[0]["box"] == [8, 8, 212, 42]

    redacted = Image.open(io.BytesIO(page.image_png))
    assert redacted.getpixel((10, 10)) == (0, 0, 0)
    assert redacted.getpixel((5, 5)) == (255, 255, 255)


def test_entity_mode_redacts_only_the_recognized_token(monkeypatch):
    patch_ocr(monkeypatch, lambda image, settings: fake_ocr())
    analyzer = FakeAnalyzer([FakeResult(0, 3)])

    _, page = run(png_bytes(), analyzer, make_settings(redaction="entity"))

    assert page.sanitized_text == "[NAME_1] Mustermann"
    assert page.redaction_boxes[0]["box"] == [8, 8, 212, 42]


def test_all_text_redacts_every_ocr_line(monkeypatch):
    patch_ocr(monkeypatch, lambda image, settings: fake_ocr())

    _, page = run(png_bytes(), FakeAnalyzer([]), make_settings(redaction="all_text"))

    assert page.sanitized_text == "Max Mustermann"
    assert page.redaction_boxes[0]["entity_types"] == ["TEXT"]


def test_low_confidence_line_is_conservatively_redacted(monkeypatch):
    low = fake_ocr()
    low.lines[0].confidence = 0.2
    low.lines[0].tokens = [
        OcrToken(
            text=t.text, start=t.start, end=t.end, box=t.box,
            confidence=0.2, line_id=t.line_id,
        )
        for t in low.lines[0].tokens
    ]
    patch_ocr(monkeypatch, lambda image, settings: low)

    _, page = run(png_bytes(), FakeAnalyzer([]), make_settings(min_confidence=0.5))

    assert page.redaction_boxes[0]["entity_types"] == ["UNSICHER"]


def test_no_text_returns_an_unmodified_image(monkeypatch):
    patch_ocr(monkeypatch, lambda image, settings: OcrResult("", [], "tesseract", "cpu", 0.0, 1.0, []))

    result, page = run(png_bytes(), FakeAnalyzer([]), make_settings())

    assert page.source == "no-text" and page.sanitized_text == "" and page.redactions == 0
    assert result.mapping == {} and page.warnings


def test_verification_failure_is_fail_closed(monkeypatch):
    patch_ocr(monkeypatch, lambda image, settings: fake_ocr())
    analyzer = FakeAnalyzer([FakeResult(0, len("Max Mustermann"))])

    with pytest.raises(DocumentSanitizerError) as exc:
        run(png_bytes(), analyzer, make_settings(verify=True))
    assert exc.value.status_code == 500


def test_invalid_and_oversized_images_are_rejected():
    with pytest.raises(DocumentSanitizerError) as exc:
        run(b"not an image", FakeAnalyzer([]), make_settings())
    assert exc.value.status_code == 415

    with pytest.raises(DocumentSanitizerError) as exc:
        run(png_bytes(300, 300), FakeAnalyzer([]), make_settings(max_pixels=1000))
    assert exc.value.status_code == 413


def test_image_as_pdf_output_keeps_the_page_size(monkeypatch):
    import pymupdf

    patch_ocr(monkeypatch, lambda image, settings: fake_ocr())
    result = sanitize_document_bytes(
        png_bytes(300, 150), FakeAnalyzer([FakeResult(0, 3)]), make_settings(), True,
        want_pdf=True, want_images=False, **LIMITS,
    )
    out = pymupdf.open(stream=result.pdf_bytes, filetype="pdf")
    assert out.page_count == 1
    assert abs(out[0].rect.width - 300 * 72 / 150) < 0.5
