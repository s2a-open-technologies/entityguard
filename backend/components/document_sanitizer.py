"""
Document masking (PDF or image): text layer where there is one, OCR where there is not.
Copyright (C) 2026  Christopher Abanilla

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU Affero General Public License as
published by the Free Software Foundation, either version 3 of the
License, or (at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU Affero General Public License for more details.

You should have received a copy of the GNU Affero General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>.

A document is a PDF or a single image (PNG, JPEG, WebP; treated as a one-page document).
Every page is rendered to an image in memory and the masked page is returned
as an image (the original PDF, its text layer and its metadata never leave
the process). Per page the server decides itself where the text comes from:

* **text layer** - the words and their exact boxes come from the PDF (fast,
  no OCR errors), used only when the layer is plausible *and* the page has no
  significant embedded images (an image could carry text the layer does not
  know about);
* **OCR** - everything else, including searchable scans (the hidden OCR layer
  of a scan is not trusted, the rendered pixels are what a reader sees).

All pages are analysed separately (bounded NLP input) but placeholders are
numbered across the whole document, so ``[NAME_1]`` is the same person on
page 1 and page 7 with ``reuse_placeholders``. Any failure aborts the whole
request: no partially masked document is ever returned (fail-closed).
"""

import io
import logging
import re
import time
from dataclasses import dataclass, field
from types import SimpleNamespace

import pymupdf
from PIL import Image

from backend.components.cstm_analyzer import CustomAnalyzer
from backend.components.image_sanitizer import (
    ImageSanitizerError,
    _analysis_text,
    _analyze,
    _draw_redactions,
    _redactions_for_results,
    decode_image_bytes,
)
from backend.components.ocr import (
    OcrError,
    OcrLine,
    OcrResult,
    OcrTimeoutError,
    OcrToken,
    OcrUnavailableError,
    _tighten_line_box,
    run_ocr,
)
from backend.components.placeholders import apply_matches
from backend.ocr_settings import OcrSettings

logger = logging.getLogger("uvicorn.error")

# Letter-free page separator (spaCy tags letter markers like "MSG-1" as entities).
PAGE_MARKER = "\n=====#{}=====\n"
_PAGE_MARKER_RE = re.compile(r"\n=====#\d+=====\n")
# Pages whose embedded images cover more than this share are read with OCR.
IMAGE_COVERAGE_LIMIT = 0.10


class DocumentSanitizerError(RuntimeError):
    """A PDF that cannot be processed; ``public_message`` is safe to return."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code
        self.public_message = message


@dataclass
class DocumentPageResult:
    page: int
    source: str  # "text-layer" | "ocr" | "no-text"
    width: int
    height: int
    sanitized_text: str
    redactions: int
    image_png: bytes | None = None
    warnings: list[str] = field(default_factory=list)
    # Admin preview only (want_preview): the rendered original page and the boxes,
    # never part of the public API response.
    original_jpeg: bytes | None = None
    redaction_boxes: list[dict] | None = None


@dataclass
class DocumentSanitizeResult:
    pages: list[DocumentPageResult]
    mapping: dict[str, str]
    page_count: int
    text_layer_pages: int
    ocr_pages: int
    input_text: str  # original text, only for the content-free trace (never returned)
    latency_ms: float
    pdf_bytes: bytes | None = None


def preview_payload(result: "DocumentSanitizeResult") -> dict:
    """JSON for the sanitize page (admin and public): pages with the rendered original,
    the redaction boxes and the masked page PNG, plus mapping and the masked PDF.
    Call with ``want_images``, ``want_pdf`` and ``want_preview`` set."""
    import base64

    return {
        "pages": [
            {
                "page": p.page,
                "source": p.source,
                "width": p.width,
                "height": p.height,
                "sanitized_text": p.sanitized_text,
                "redactions": p.redaction_boxes or [],
                "original_image_base64": base64.b64encode(p.original_jpeg).decode("ascii"),
                "sanitized_image_base64": base64.b64encode(p.image_png).decode("ascii"),
                "warnings": p.warnings,
            }
            for p in result.pages
        ],
        "mapping": result.mapping,
        "page_count": result.page_count,
        "text_layer_pages": result.text_layer_pages,
        "ocr_pages": result.ocr_pages,
        "latency_ms": result.latency_ms,
        "sanitized_pdf_base64": base64.b64encode(result.pdf_bytes).decode("ascii"),
    }


# ----------------------------------------------------------------------------
# Text layer detection
# ----------------------------------------------------------------------------

def _usable_text_layer(words: list, min_words: int) -> bool:
    """Plausibility check for a page's text layer.

    Enough real words, mostly letters/digits (not mojibake or ``(cid:12)``
    junk from broken fonts) and a sane average word length.
    """
    texts = [w[4] for w in words if w[4].strip()]
    if len(texts) < min_words:
        return False
    joined = "".join(texts)
    if not joined:
        return False
    alnum = sum(ch.isalnum() for ch in joined) / len(joined)
    if alnum < 0.6 or "�" in joined or "(cid:" in joined:
        return False
    avg = len(joined) / len(texts)
    return 1.2 <= avg <= 25


def _image_coverage(page: "pymupdf.Page") -> float:
    """Share of the page area covered by embedded raster images (0..1)."""
    area = abs(page.rect.width * page.rect.height) or 1.0
    covered = 0.0
    try:
        infos = page.get_image_info()
    except Exception:  # broken image objects: treat as "could be an image page"
        return 1.0
    for info in infos:
        bbox = pymupdf.Rect(info.get("bbox") or (0, 0, 0, 0)) & page.rect
        if not bbox.is_empty:
            covered += bbox.width * bbox.height
    return min(1.0, covered / area)


def _render(page: "pymupdf.Page", dpi: int) -> Image.Image:
    pix = page.get_pixmap(dpi=dpi, alpha=False)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def _text_layer_result(page: "pymupdf.Page", words: list, image: Image.Image, dpi: int) -> OcrResult:
    """Build an OcrResult from the PDF's own words (boxes in image pixels)."""
    scale = dpi / 72.0
    matrix = page.rotation_matrix
    groups: dict[tuple[int, int], list] = {}
    for w in words:  # keep the PDF's reading order (table cells stay together)
        if w[4].strip():
            groups.setdefault((w[5], w[6]), []).append(w)

    lines: list[OcrLine] = []
    cursor = 0
    for line_id, members in enumerate(groups.values()):
        members.sort(key=lambda w: w[7])
        tokens: list[OcrToken] = []
        text_parts: list[str] = []
        line_start = cursor
        offset = 0
        for w in members:
            rect = pymupdf.Rect(w[:4]) * matrix
            box = (int(rect.x0 * scale), int(rect.y0 * scale), int(rect.x1 * scale + 0.5), int(rect.y1 * scale + 0.5))
            word = w[4].strip()
            tokens.append(OcrToken(word, line_start + offset, line_start + offset + len(word), box, 1.0, line_id))
            text_parts.append(word)
            offset += len(word) + 1
        text = " ".join(text_parts)
        left = min(t.box[0] for t in tokens)
        top = min(t.box[1] for t in tokens)
        right = max(t.box[2] for t in tokens)
        bottom = max(t.box[3] for t in tokens)
        # PDF word boxes are font boxes (taller than the ink): shrink to the ink band
        # so a redaction does not eat the neighbouring lines.
        box = _tighten_line_box(image, (left, top, right, bottom))
        tokens = [
            OcrToken(t.text, t.start, t.end, (t.box[0], box[1], t.box[2], box[3]), 1.0, line_id)
            for t in tokens
        ]
        lines.append(OcrLine(line_id, text, line_start, line_start + len(text), box, 1.0, tokens))
        cursor = line_start + len(text) + 1

    return OcrResult(
        text="\n".join(line.text for line in lines),
        lines=lines,
        engine="text-layer",
        device="-",
        confidence=1.0,
        duration_ms=0.0,
        warnings=[],
    )


# ----------------------------------------------------------------------------
# Main entry
# ----------------------------------------------------------------------------

def _encode_png(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", compress_level=3)
    return buffer.getvalue()


def _encode_jpeg(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=85)
    return buffer.getvalue()


@dataclass
class _PageInput:
    """One page ready for analysis: the rendered image, optionally its text-layer
    result (otherwise OCR runs), and the size of the page in PDF points."""

    image: Image.Image
    layer: OcrResult | None
    points: tuple[float, float]


def _open_pdf(data: bytes, max_pages: int) -> "pymupdf.Document":
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise DocumentSanitizerError("PDF konnte nicht gelesen werden", 400) from exc
    if doc.needs_pass or doc.is_encrypted:
        doc.close()
        raise DocumentSanitizerError("Passwortgeschützte PDFs werden nicht unterstützt", 400)
    if doc.page_count == 0:
        doc.close()
        raise DocumentSanitizerError("PDF enthält keine Seiten", 400)
    if doc.page_count > max_pages:
        count = doc.page_count
        doc.close()
        raise DocumentSanitizerError(f"PDF hat {count} Seiten (erlaubt: {max_pages})", 413)
    return doc


def _pdf_pages(data: bytes, settings: OcrSettings, max_pages: int, dpi: int, min_text_words: int) -> list[_PageInput]:
    doc = _open_pdf(data, max_pages)
    try:
        pages: list[_PageInput] = []
        for index, page in enumerate(doc):
            image = _render(page, dpi)
            if image.width * image.height > settings.max_pixels:
                raise DocumentSanitizerError(f"Seite {index + 1} hat zu viele Pixel", 413)
            words = page.get_text("words")
            layer = None
            if _usable_text_layer(words, min_text_words) and _image_coverage(page) < IMAGE_COVERAGE_LIMIT:
                layer = _text_layer_result(page, words, image, dpi)
            pages.append(_PageInput(image, layer, (page.rect.width, page.rect.height)))
        return pages
    finally:
        doc.close()


def _image_pages(data: bytes, settings: OcrSettings, dpi: int) -> list[_PageInput]:
    try:
        image = decode_image_bytes(data, settings)
    except ImageSanitizerError as exc:
        raise DocumentSanitizerError(exc.public_message, exc.status_code) from exc
    return [_PageInput(image, None, (image.width * 72.0 / dpi, image.height * 72.0 / dpi))]


def _verify_masked(masked: Image.Image, analyzer: CustomAnalyzer, settings: OcrSettings, number: int) -> None:
    """OCR the masked page again; anything sensitive still readable aborts (fail-closed)."""
    try:
        verification = run_ocr(masked, settings)
        if verification.text.strip():
            leftovers, _ = _analyze(analyzer, _analysis_text(verification.text))
            if leftovers:
                raise DocumentSanitizerError(
                    f"OCR-Verifikation fehlgeschlagen (Seite {number}): nach der Redaktion wurden noch sensible Stellen erkannt",
                    500,
                )
    except DocumentSanitizerError:
        raise
    except Exception as exc:
        raise DocumentSanitizerError(f"OCR-Verifikation fehlgeschlagen (Seite {number}): {exc}", 500) from exc


def sanitize_document_bytes(
    data: bytes,
    analyzer: CustomAnalyzer,
    settings: OcrSettings,
    reuse_placeholders: bool = True,
    *,
    max_bytes: int,
    max_pages: int,
    dpi: int,
    min_text_words: int,
    want_images: bool = True,
    want_pdf: bool = False,
    want_preview: bool = False,
) -> DocumentSanitizeResult:
    """Mask a PDF or an image and return masked page images (and optionally a PDF)."""
    started = time.perf_counter()
    if not data:
        raise DocumentSanitizerError("Leere Datei", 400)
    if len(data) > max_bytes:
        raise DocumentSanitizerError("Datei ist zu groß", 413)
    if data.lstrip()[:5] == b"%PDF-":
        inputs = _pdf_pages(data, settings, max_pages, dpi, min_text_words)
    else:
        # anything else must be a supported image (PNG, JPEG, WebP), else 415
        inputs = _image_pages(data, settings, dpi)

    images: list[Image.Image] = []
    ocr_results: list[OcrResult] = []
    sources: list[str] = []
    page_texts: list[str] = []
    page_matches: list[list] = []
    placeholders: dict[str, str] = {}

    for index, item in enumerate(inputs):
        if item.layer is not None:
            result, source = item.layer, "text-layer"
        else:
            if not settings.enabled:
                raise DocumentSanitizerError("Bildverarbeitung ist deaktiviert (Seite ohne Textebene)", 404)
            try:
                result = run_ocr(item.image, settings)
            except OcrTimeoutError as exc:
                raise DocumentSanitizerError(f"Seite {index + 1}: {exc}", 504) from exc
            except OcrUnavailableError as exc:
                raise DocumentSanitizerError(str(exc), 503) from exc
            except OcrError as exc:
                raise DocumentSanitizerError(f"OCR fehlgeschlagen (Seite {index + 1}): {exc}", 500) from exc
            source = "ocr" if result.text.strip() else "no-text"

        matches: list = []
        if result.text.strip():
            matches, page_placeholders = _analyze(analyzer, _analysis_text(result.text))
            placeholders.update(page_placeholders)
        images.append(item.image)
        ocr_results.append(result)
        sources.append(source)
        page_texts.append(result.text)
        page_matches.append(matches)

    # Placeholder numbering across the whole document: shift each page's spans into
    # the combined text and apply them once.
    combined_parts: list[str] = []
    shifted: list = []
    offset = 0
    for number, (text, matches) in enumerate(zip(page_texts, page_matches), start=1):
        if number > 1:
            marker = PAGE_MARKER.format(number)
            combined_parts.append(marker)
            offset += len(marker)
        combined_parts.append(text)
        for m in matches:
            shifted.append(SimpleNamespace(
                start=m.start + offset, end=m.end + offset,
                entity_type=m.entity_type, score=getattr(m, "score", 0.0),
            ))
        offset += len(text)
    combined = "".join(combined_parts)
    sanitized_combined, mapping = apply_matches(combined, shifted, placeholders, reuse_placeholders)
    sanitized_pages = _PAGE_MARKER_RE.split(sanitized_combined)
    if len(sanitized_pages) != len(page_texts):
        raise DocumentSanitizerError("Maskierung konnte den Seiten nicht zugeordnet werden", 500)

    pages: list[DocumentPageResult] = []
    out_doc = pymupdf.open() if want_pdf else None
    try:
        for number, (item, result, source, matches) in enumerate(
            zip(inputs, ocr_results, sources, page_matches), start=1
        ):
            image = item.image
            reds, _ = _redactions_for_results(
                matches, result, settings.redaction, image.width, image.height, settings.min_confidence
            )
            masked = image.copy()
            _draw_redactions(masked, reds)
            if settings.verify:
                _verify_masked(masked, analyzer, settings, number)
            png = _encode_png(masked) if (want_images or want_pdf) else None
            warnings = list(result.warnings)
            if source == "no-text":
                warnings.append("Auf dieser Seite wurde kein Text erkannt; sie ist unverändert (Bilder, Handschrift?).")
            pages.append(DocumentPageResult(
                page=number, source=source, width=image.width, height=image.height,
                sanitized_text=sanitized_pages[number - 1], redactions=len(reds),
                image_png=png if want_images else None, warnings=warnings,
                original_jpeg=_encode_jpeg(image) if want_preview else None,
                redaction_boxes=reds if want_preview else None,
            ))
            if out_doc is not None:
                new_page = out_doc.new_page(width=item.points[0], height=item.points[1])
                new_page.insert_image(new_page.rect, stream=png)

        pdf_bytes = None
        if out_doc is not None:
            out_doc.set_metadata({})
            pdf_bytes = out_doc.tobytes(garbage=4, deflate=True)
    finally:
        if out_doc is not None:
            out_doc.close()

    return DocumentSanitizeResult(
        pages=pages,
        mapping=mapping,
        page_count=len(pages),
        text_layer_pages=sources.count("text-layer"),
        ocr_pages=sources.count("ocr") + sources.count("no-text"),
        input_text="\n".join(page_texts),
        latency_ms=(time.perf_counter() - started) * 1000,
        pdf_bytes=pdf_bytes,
    )
