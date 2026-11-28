"""
.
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

import logging
import threading
import time
from typing import Optional

import base64

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from backend.components import CustomAnalyzer
from backend.components.cstm_analyzer import release_gpu_memory
from backend.components.document_sanitizer import DocumentSanitizerError, sanitize_document_bytes
from backend.config import (
    DOCUMENT_DPI,
    DOCUMENT_MAX_BYTES,
    DOCUMENT_MAX_PAGES,
    DOCUMENT_MIN_TEXT_WORDS,
)
from backend.database import SessionLocal
from backend.ocr_settings import get_ocr_settings
from backend.security import require_api_key
from backend.tracing import record_trace

# Router Blueprint
entityguard_router = APIRouter(prefix="/api/v1", tags=["Anonymizer"])

# Logger
logger = logging.getLogger("uvicorn.error")

# Lazily-created singleton analyzer, rebuilt on /reload
_analyzer: Optional[CustomAnalyzer] = None
# The endpoints run in a threadpool, so two first requests could build the
# analyzer (and load the spaCy model) twice without this lock.
_analyzer_lock = threading.Lock()


def _get_or_create_analyzer() -> CustomAnalyzer:
    """
    Get or create the analyzer.

    The analyzer is cached and reloaded from the database on /reload.
    """
    global _analyzer
    if _analyzer is None:
        with _analyzer_lock:
            if _analyzer is None:
                db = SessionLocal()
                try:
                    _analyzer = CustomAnalyzer(language="de", db=db)
                    logger.info("Created analyzer")
                finally:
                    db.close()
    return _analyzer


class SanitizeRequest(BaseModel):
    """
    Request model for text sanitization.

    Attributes:
        text (str): The text to be anonymized.
        reuse_placeholders (bool): When true, identical values of the same
            entity type get the same placeholder within this request
            (``[NAME_1]`` for every "Max Mustermann") and the mapping has one
            entry per distinct value. Default false: one unique placeholder
            per occurrence. Useful when several messages of one conversation
            are sent as a single text, so a model can tell it is one person.
    """
    text: str
    reuse_placeholders: bool = False


class SanitizeResponse(BaseModel):
    """
    Response model for text sanitization.

    Attributes:
        sanitized_text (str): The anonymized text with sensitive entities masked.
        mapping (dict[str, str]): Mapping of placeholder to original value,
            for each masked entity occurrence.
    """
    sanitized_text: str
    mapping: dict[str, str]


class DocumentPageResponse(BaseModel):
    """One masked page of a document. ``source`` tells where its text came from."""
    page: int
    source: str  # "text-layer" | "ocr" | "no-text"
    width: int
    height: int
    sanitized_text: str
    redactions: int
    sanitized_image_base64: Optional[str] = None
    warnings: list[str]


class DocumentSanitizeResponse(BaseModel):
    """Response for ``POST /sanitize/documents`` with ``output=images`` or ``text``.

    ``mapping`` is document-wide: with ``reuse_placeholders`` the same value
    has the same placeholder on every page.
    """
    pages: list[DocumentPageResponse]
    mapping: dict[str, str]
    page_count: int
    text_layer_pages: int
    ocr_pages: int
    latency_ms: float


class ReloadResponse(BaseModel):
    """
    Response model for pattern reload.

    Attributes:
        success (bool): Whether the reload was successful.
        recognizers_count (int): Number of recognizers loaded.
        message (str): Status message.
    """
    success: bool
    recognizers_count: int
    message: str


@entityguard_router.post("/sanitize/documents", response_model=DocumentSanitizeResponse)
def sanitize_documents(
    file: UploadFile = File(..., description="PDF oder Bild (PNG, JPEG, WebP), multipart/form-data"),
    output: str = Form("images", description="images | text | pdf"),
    reuse_placeholders: bool = Form(True),
    api_key=Depends(require_api_key),
):
    """
    Mask a document (PDF or image): text layer where there is one, OCR where not.

    Multipart upload. An image is treated as a one-page document. Per PDF page the
    server decides itself whether the PDF's text layer is usable (pages with large embedded images are read with OCR so no
    text hidden in an image is missed). ``output``:

    * ``images`` (default) - JSON with a masked PNG per page plus the text and
      one document-wide mapping;
    * ``text`` - the same without images (fastest);
    * ``pdf`` - the masked pages as a PDF file (``application/pdf``, pages are
      images, no text layer, no metadata).

    Processing is in memory only. Any error aborts the whole request, a
    partially masked document is never returned (fail-closed). Plain ``def``
    on purpose (threadpool): the work is CPU/GPU bound.
    """
    if output not in ("images", "text", "pdf"):
        raise HTTPException(status_code=422, detail="output muss images, text oder pdf sein")
    start = time.perf_counter()
    prefix = (api_key or {}).get("key_prefix")
    data = file.file.read(DOCUMENT_MAX_BYTES + 1)
    if len(data) > DOCUMENT_MAX_BYTES:
        raise HTTPException(status_code=413, detail="Datei ist zu groß")

    db = SessionLocal()
    try:
        settings = get_ocr_settings(db)
    finally:
        db.close()

    try:
        result = sanitize_document_bytes(
            data,
            _get_or_create_analyzer(),
            settings,
            reuse_placeholders,
            max_bytes=DOCUMENT_MAX_BYTES,
            max_pages=DOCUMENT_MAX_PAGES,
            dpi=DOCUMENT_DPI,
            min_text_words=DOCUMENT_MIN_TEXT_WORDS,
            want_images=(output == "images"),
            want_pdf=(output == "pdf"),
        )
        record_trace("api-document", result.input_text, result.mapping,
                     (time.perf_counter() - start) * 1000, True, api_key_prefix=prefix)
        if output == "pdf":
            return Response(
                content=result.pdf_bytes,
                media_type="application/pdf",
                headers={
                    "Content-Disposition": 'attachment; filename="sanitized.pdf"',
                    "X-EntityGuard-Pages": str(result.page_count),
                    "X-EntityGuard-Text-Layer-Pages": str(result.text_layer_pages),
                    "X-EntityGuard-OCR-Pages": str(result.ocr_pages),
                },
            )
        return DocumentSanitizeResponse(
            pages=[
                DocumentPageResponse(
                    page=p.page, source=p.source, width=p.width, height=p.height,
                    sanitized_text=p.sanitized_text, redactions=p.redactions,
                    sanitized_image_base64=(
                        base64.b64encode(p.image_png).decode("ascii") if p.image_png else None
                    ),
                    warnings=p.warnings,
                )
                for p in result.pages
            ],
            mapping=result.mapping,
            page_count=result.page_count,
            text_layer_pages=result.text_layer_pages,
            ocr_pages=result.ocr_pages,
            latency_ms=result.latency_ms,
        )
    except DocumentSanitizerError as e:
        logger.error("Document sanitization failed: %s", e)
        record_trace("api-document", "", {}, (time.perf_counter() - start) * 1000, False, api_key_prefix=prefix)
        raise HTTPException(status_code=e.status_code, detail=e.public_message)
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Error in document sanitization: %s", e)
        record_trace("api-document", "", {}, (time.perf_counter() - start) * 1000, False, api_key_prefix=prefix)
        raise HTTPException(status_code=500, detail="Security abort: Document sanitization failed")


@entityguard_router.post("/reload", response_model=ReloadResponse)
def reload_patterns(api_key=Depends(require_api_key)):
    """
    Reload pattern recognizers from the database.

    This endpoint allows hot-reloading of patterns after modifying
    the database via the admin interface. It clears the cached
    analyzers and reloads from the database on next request.

    Requires a valid API key (see the API-keys page in the admin UI).

    Returns:
        ReloadResponse: Status of the reload operation.

    Raises:
        HTTPException: Status code 401 if no valid API key is supplied,
            status code 500 if the reload fails.
    """
    global _analyzer
    try:
        # Create a fresh analyzer to verify it works and get count
        db = SessionLocal()
        try:
            analyzer = CustomAnalyzer(language="de", db=db)
            recognizers_list = list(analyzer.analyzer.registry.recognizers)
            # Subtract built-in recognizers (spacy_nlp, pattern_recognizer)
            custom_count = max(0, len(recognizers_list) - 1)
            _analyzer = analyzer
            release_gpu_memory()
            return ReloadResponse(
                success=True,
                recognizers_count=custom_count,
                message=f"Successfully reloaded {custom_count} recognizers from database"
            )
        finally:
            db.close()
    except Exception as e:
        logger.error(f"Error reloading patterns: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Failed to reload patterns: {str(e)}"
        )


@entityguard_router.post("/sanitize", response_model=SanitizeResponse)
def sanitize(request: SanitizeRequest, api_key=Depends(require_api_key)):
    """
    Receive text and return the anonymized version along with a mapping.

    This endpoint accepts text input and processes it through the CustomAnalyzer
    to detect and mask sensitive entities. The response includes a mapping of
    placeholder to original value for each masked entity occurrence, allowing
    the masked text to be de-anonymized later.

    Requires a valid API key (see the API-keys page in the admin UI).

    Deliberately a plain ``def`` (not ``async def``): the analysis (spaCy,
    Presidio) is CPU-bound and blocking, so FastAPI runs it in its worker
    threadpool. As ``async def`` it would freeze the whole event loop - every
    other request, ``/health`` included - for the duration of each call, which
    matters for long texts such as a whole chat history.

    Args:
        request (SanitizeRequest): The sanitization request containing text.

    Returns:
        SanitizeResponse: The anonymized text and the placeholder-to-original mapping.

    Raises:
        HTTPException: Status code 401 if no valid API key is supplied,
            status code 500 if the sanitization process fails.
            Implements fail-closed principle - returns error instead of
            passing through unprocessed text.
    """
    try:
        start = time.perf_counter()
        analyzer = _get_or_create_analyzer()

        sanitized_text, mapping = analyzer.process_text(
            request.text, reuse_placeholders=request.reuse_placeholders
        )

        record_trace(
            "api",
            request.text,
            mapping,
            (time.perf_counter() - start) * 1000,
            True,
            api_key_prefix=(api_key or {}).get("key_prefix"),
        )

        return SanitizeResponse(
            sanitized_text=sanitized_text,
            mapping=mapping
        )

    except Exception as e:
        logger.error(f"Error in guardrail routing: {e}")
        raise HTTPException(
            status_code=500,
            detail="Security abort: Data sanitization failed"
        )