"""
PDF masking: text layer vs OCR decision, document-wide placeholders, fail-closed.
Copyright (C) 2026  Christopher Abanilla
"""

import io

import pytest

pytest.importorskip("PIL")
pytest.importorskip("pymupdf")
pytest.importorskip("presidio_analyzer")

import pymupdf  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from backend.components import document_sanitizer  # noqa: E402
from backend.components.ocr import OcrLine, OcrResult, OcrToken  # noqa: E402
from backend.components.document_sanitizer import DocumentSanitizerError, sanitize_document_bytes  # noqa: E402
from backend.ocr_settings import OcrSettings  # noqa: E402

FILLER = "und weitere Angaben zum Verlauf der Behandlung im Haus."
LIMITS = dict(max_bytes=5 * 1024 * 1024, max_pages=10, dpi=100, min_text_words=8)


class FakeResult:
    def __init__(self, start, end, entity_type="PERSON", score=0.99):
        self.start, self.end, self.entity_type, self.score = start, end, entity_type, score


class FakeAnalyzer:
    """Flags every 'Max Mustermann' as PERSON."""

    def analyze_text(self, text):
        results, pos = [], 0
        while (i := text.find("Max Mustermann", pos)) >= 0:
            results.append(FakeResult(i, i + len("Max Mustermann")))
            pos = i + 1
        return results, {"PERSON": "[NAME]"}


def settings(**overrides):
    values = dict(
        enabled=True, engine="tesseract", device="cpu", lang="deu+eng", redaction="entity",
        min_confidence=0.5, verify=False, max_bytes=1024 * 1024, max_pixels=5_000_000,
        timeout_seconds=10, tesseract_cmd=None, env_overrides=frozenset(), warnings=(),
    )
    values.update(overrides)
    return OcrSettings(**values)


def text_pdf(texts):
    doc = pymupdf.open()
    for text in texts:
        page = doc.new_page()
        page.insert_text((72, 100), text, fontsize=14)
        page.insert_text((72, 130), FILLER, fontsize=14)
    data = doc.tobytes()
    doc.close()
    return data


def image_pdf(lines=("scan",)):
    """A page that is one big image (a scan) with a hidden-less text layer."""
    image = Image.new("RGB", (800, 1100), "white")
    draw = ImageDraw.Draw(image)
    for i, line in enumerate(lines):
        draw.text((60, 80 + i * 40), line, fill="black")
    buf = io.BytesIO()
    image.save(buf, "PNG")
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_image(page.rect, stream=buf.getvalue())
    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture
def fake_ocr(monkeypatch):
    calls = []

    def run(image, st):
        calls.append(image.size)
        text = "Max Mustermann aus Berlin"
        token = OcrToken("Max Mustermann", 0, 14, (60, 80, 300, 110), 0.99, 0)
        line = OcrLine(0, text, 0, len(text), (60, 80, 500, 110), 0.99, [token])
        return OcrResult(text, [line], "fake", "cpu", 0.99, 1.0, [])

    monkeypatch.setattr(document_sanitizer, "run_ocr", run)
    return calls


def run(data, **overrides):
    kwargs = dict(LIMITS, reuse_placeholders=True)
    kwargs.update(overrides)
    reuse = kwargs.pop("reuse_placeholders")
    return sanitize_document_bytes(data, FakeAnalyzer(), settings(), reuse, **kwargs)


def test_text_layer_page_is_read_without_ocr_and_redacted_in_place(fake_ocr):
    data = text_pdf(["Patient Max Mustermann wohnt in Berlin."])
    result = run(data)
    page = result.pages[0]
    assert page.source == "text-layer" and fake_ocr == []
    assert "[NAME_1]" in page.sanitized_text and "Mustermann" not in page.sanitized_text
    assert result.mapping == {"[NAME_1]": "Max Mustermann"}

    # the black box sits where the name is on the page
    source = pymupdf.open(stream=data, filetype="pdf")[0]
    rect = source.search_for("Mustermann")[0]
    image = Image.open(io.BytesIO(page.image_png)).convert("RGB")
    scale = LIMITS["dpi"] / 72
    cx, cy = int((rect.x0 + rect.x1) / 2 * scale), int((rect.y0 + rect.y1) / 2 * scale)
    assert image.getpixel((cx, cy)) == (0, 0, 0)
    # a word that is not sensitive stays readable (white background around "Behandlung")
    other = source.search_for("Behandlung")[0]
    ox, oy = int(other.x0 * scale) - 1, int((other.y0 + other.y1) / 2 * scale)
    assert image.getpixel((ox, oy)) != (0, 0, 0)


def test_scan_page_uses_ocr(fake_ocr):
    result = run(image_pdf())
    assert result.pages[0].source == "ocr" and len(fake_ocr) == 1
    assert result.ocr_pages == 1 and result.text_layer_pages == 0


def test_text_page_with_a_big_image_is_read_with_ocr(fake_ocr):
    # text layer present, but an embedded image could hide more text
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 100), "Max Mustermann " + FILLER, fontsize=12)
    buf = io.BytesIO()
    Image.new("RGB", (400, 400), "gray").save(buf, "PNG")
    page.insert_image(pymupdf.Rect(50, 200, 500, 700), stream=buf.getvalue())
    data = doc.tobytes()
    assert run(data).pages[0].source == "ocr" and len(fake_ocr) == 1


def test_page_without_text_is_passed_through_with_a_warning(monkeypatch):
    monkeypatch.setattr(document_sanitizer, "run_ocr",
                        lambda image, st: OcrResult("", [], "fake", "cpu", 0.0, 1.0, []))
    blank = pymupdf.open(); blank.new_page(); data = blank.tobytes()
    page = run(data).pages[0]
    assert page.source == "no-text" and page.redactions == 0 and page.warnings


def test_placeholders_are_numbered_across_the_whole_document(fake_ocr):
    data = text_pdf(["Max Mustermann kam an.", "Max Mustermann ging heim."])
    shared = run(data, reuse_placeholders=True)
    assert [p.sanitized_text.count("[NAME_1]") for p in shared.pages] == [1, 1]
    assert shared.mapping == {"[NAME_1]": "Max Mustermann"}
    separate = run(data, reuse_placeholders=False)
    assert "[NAME_1]" in separate.pages[0].sanitized_text
    assert "[NAME_2]" in separate.pages[1].sanitized_text


def test_pdf_output_has_one_image_page_each_and_no_text_or_metadata(fake_ocr):
    data = text_pdf(["Max Mustermann eins.", "Zwei."])
    result = run(data, want_pdf=True, want_images=False)
    out = pymupdf.open(stream=result.pdf_bytes, filetype="pdf")
    assert out.page_count == 2
    assert all(p.get_text().strip() == "" for p in out)  # nothing selectable survives
    assert not any((out.metadata or {}).get(k) for k in ("author", "title", "subject", "keywords"))
    assert result.pages[0].image_png is None


def test_preview_adds_original_page_and_boxes_only_when_asked(fake_ocr):
    data = text_pdf(["Max Mustermann."])
    plain = run(data).pages[0]
    assert plain.original_jpeg is None and plain.redaction_boxes is None
    preview = run(data, want_preview=True).pages[0]
    assert preview.original_jpeg[:2] == b"\xff\xd8" and preview.redaction_boxes
    assert all(len(r["box"]) == 4 for r in preview.redaction_boxes)


def test_text_only_mode_skips_images(fake_ocr):
    result = run(text_pdf(["Max Mustermann."]), want_images=False)
    assert result.pages[0].image_png is None and result.pdf_bytes is None


@pytest.mark.parametrize("data,status", [
    (b"", 400),
    (b"not a pdf at all", 415),
])
def test_invalid_input_is_rejected(data, status):
    with pytest.raises(DocumentSanitizerError) as exc:
        run(data)
    assert exc.value.status_code == status


def test_encrypted_pdf_is_rejected():
    doc = pymupdf.open(); doc.new_page()
    data = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="u", owner_pw="o")
    with pytest.raises(DocumentSanitizerError) as exc:
        run(data)
    assert exc.value.status_code == 400


def test_page_and_size_limits():
    data = text_pdf(["a", "b", "c"])
    with pytest.raises(DocumentSanitizerError) as exc:
        run(data, max_pages=2)
    assert exc.value.status_code == 413
    with pytest.raises(DocumentSanitizerError) as exc:
        run(data, max_bytes=100)
    assert exc.value.status_code == 413


def test_ocr_disabled_blocks_only_pages_that_need_it(fake_ocr):
    scan = image_pdf()
    with pytest.raises(DocumentSanitizerError) as exc:
        sanitize_document_bytes(scan, FakeAnalyzer(), settings(enabled=False), True, **LIMITS)
    assert exc.value.status_code == 404
    # a text PDF still works with OCR switched off
    ok = sanitize_document_bytes(text_pdf(["Max Mustermann"]), FakeAnalyzer(), settings(enabled=False), True, **LIMITS)
    assert ok.pages[0].source == "text-layer"


@pytest.mark.parametrize("words,expected", [
    ([(0, 0, 1, 1, "Wort", 0, 0, i) for i in range(10)], True),
    ([(0, 0, 1, 1, "Wort", 0, 0, i) for i in range(3)], False),            # too few words
    ([(0, 0, 1, 1, "(cid:12)(cid:7)", 0, 0, i) for i in range(10)], False),  # broken fonts
    ([(0, 0, 1, 1, "���", 0, 0, i) for i in range(10)], False),
    ([(0, 0, 1, 1, "#$%&/()", 0, 0, i) for i in range(10)], False),        # symbol soup
])
def test_text_layer_plausibility(words, expected):
    assert document_sanitizer._usable_text_layer(words, 8) is expected
