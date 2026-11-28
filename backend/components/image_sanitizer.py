"""
Image helpers for document masking: validation, span-to-box mapping and black boxes.

The pipeline itself lives in ``document_sanitizer`` (PDF and images).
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
"""

import io
import logging
from typing import Iterable

from PIL import Image, ImageDraw, ImageOps, UnidentifiedImageError

from backend.components.cstm_analyzer import CustomAnalyzer
from backend.components.ocr import OcrLine, OcrResult, OcrToken
from backend.ocr_settings import OcrSettings

logger = logging.getLogger("uvicorn.error")

ALLOWED_FORMATS = {"PNG", "JPEG", "WEBP"}


class ImageSanitizerError(RuntimeError):
    """Error that is safe to report to the caller without leaking content."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.public_message = message
        self.status_code = status_code


def decode_image_bytes(data: bytes, settings: OcrSettings) -> Image.Image:
    """Decode and validate an uploaded image without keeping it on disk."""
    if not data:
        raise ImageSanitizerError("Leeres Bild", 400)
    if len(data) > settings.max_bytes:
        raise ImageSanitizerError("Bild ist zu groß", 413)

    previous_limit = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = settings.max_pixels
    try:
        try:
            with Image.open(io.BytesIO(data)) as probe:
                probe.verify()
                image_format = (probe.format or "").upper()
        except Image.DecompressionBombError as exc:
            raise ImageSanitizerError("Bild hat zu viele Pixel", 413) from exc
        except (UnidentifiedImageError, OSError) as exc:
            raise ImageSanitizerError("Bildformat nicht erkannt", 415) from exc
        if image_format not in ALLOWED_FORMATS:
            raise ImageSanitizerError("Nur PNG, JPEG und WebP werden unterstützt", 415)

        try:
            image = Image.open(io.BytesIO(data))
            image.load()
        except Image.DecompressionBombError as exc:
            raise ImageSanitizerError("Bild hat zu viele Pixel", 413) from exc
        except (UnidentifiedImageError, OSError) as exc:
            raise ImageSanitizerError("Bild konnte nicht gelesen werden", 415) from exc

        if image.width * image.height > settings.max_pixels:
            raise ImageSanitizerError("Bild hat zu viele Pixel", 413)

        image = ImageOps.exif_transpose(image)
        if image.mode in ("RGBA", "LA"):
            background = Image.new("RGB", image.size, "white")
            background.paste(image, mask=image.split()[-1])
            image = background
        else:
            image = image.convert("RGB")
        return image
    finally:
        Image.MAX_IMAGE_PIXELS = previous_limit


def _expand_box(
    box: tuple[int, int, int, int],
    width: int,
    height: int,
    padding: int,
) -> tuple[int, int, int, int]:
    return (
        max(0, box[0] - padding),
        max(0, box[1] - padding),
        min(width, box[2] + padding),
        min(height, box[3] + padding),
    )


def _line_for_result(result, lines: Iterable[OcrLine]) -> list[OcrLine]:
    return [
        line for line in lines
        if line.end > result.start and line.start < result.end
    ]


def _tokens_for_result(result, lines: Iterable[OcrLine]) -> list[OcrToken]:
    tokens: list[OcrToken] = []
    for line in _line_for_result(result, lines):
        for token in line.tokens:
            if token.end > result.start and token.start < result.end:
                tokens.append(token)
    return tokens


def _redactions_for_results(
    results,
    ocr: OcrResult,
    redaction: str,
    width: int,
    height: int,
    min_confidence: float = 0.0,
) -> tuple[list[dict], list[dict]]:
    padding = max(2, round(min(width, height) * 0.004))
    redactions: dict[tuple[int, int, int, int], dict] = {}
    entities: list[dict] = []

    def add_box(
        box: tuple[int, int, int, int],
        entity_type: str,
        original: str,
    ) -> None:
        expanded = _expand_box(box, width, height, padding)
        entry = redactions.setdefault(expanded, {
            "box": list(expanded),
            "entity_types": [],
            "texts": [],
        })
        if entity_type not in entry["entity_types"]:
            entry["entity_types"].append(entity_type)
        if original not in entry["texts"]:
            entry["texts"].append(original)

    if redaction == "all_text":
        for line in ocr.lines:
            add_box(line.box, "TEXT", line.text)
        return list(redactions.values()), entities

    if min_confidence > 0:
        for line in ocr.lines:
            if line.confidence < min_confidence:
                add_box(line.box, "UNSICHER", line.text)

    for result in results:
        lines = _line_for_result(result, ocr.lines)
        if not lines:
            continue
        if redaction == "line":
            boxes = [line.box for line in lines]
        else:
            tokens = _tokens_for_result(result, lines)
            boxes = [token.box for token in tokens] or [line.box for line in lines]
        boxes = list(dict.fromkeys(boxes))
        original = ocr.text[result.start:result.end]
        for box in boxes:
            add_box(box, result.entity_type, original)
        if boxes:
            entities.append({
                "type": result.entity_type,
                "text": ocr.text[result.start:result.end],
                "score": float(result.score),
                "box": [
                    min(box[0] for box in boxes),
                    min(box[1] for box in boxes),
                    max(box[2] for box in boxes),
                    max(box[3] for box in boxes),
                ],
            })

    ordered = sorted(redactions.values(), key=lambda item: (item["box"][1], item["box"][0]))
    return ordered, entities


def _draw_redactions(image: Image.Image, redactions: list[dict]) -> None:
    draw = ImageDraw.Draw(image)
    for redaction in redactions:
        draw.rectangle(redaction["box"], fill="black")


def _analysis_text(text: str) -> str:
    """Join OCR lines for NER while keeping character offsets unchanged.

    OCR newlines describe the image layout, not sentence boundaries. Names,
    addresses or IBANs wrapped across lines are otherwise split for the
    analyzer. Replacing one character with another keeps span offsets valid
    for the original text.
    """
    return text.replace("\n", " ")


def _analyze(analyzer: CustomAnalyzer, text: str):
    analyze_text = getattr(analyzer, "analyze_text", None)
    if callable(analyze_text):
        return analyze_text(text)
    results = analyzer.analyzer.analyze(text=text, language=analyzer.language)
    return results, {}
