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
from collections import defaultdict, deque
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

import backend.views.anonymizer as anonymizer_module
from backend import config
from backend.assets import asset_url
from backend.components.document_sanitizer import (
    DocumentSanitizerError, preview_payload, sanitize_document_bytes,
)
from backend.database import SessionLocal
from backend.database.crud import get_public_page_state, touch_api_key
from backend.ocr_settings import get_ocr_settings
from backend.tracing import record_trace
from backend.version import get_version

logger = logging.getLogger("uvicorn.error")

public_page_router = APIRouter(tags=["public-page"])

TEMPLATES_DIR = Path(__file__).resolve().parents[2] / "frontend" / "templates"
templates = Jinja2Templates(directory=TEMPLATES_DIR)
templates.env.globals["asset_url"] = asset_url
templates.env.globals["app_version"] = get_version()

# Sliding-window rate limit per client IP (in-memory, per process).
_RATE_WINDOW_S = 60.0
_hits: dict[tuple[str, str], deque] = defaultdict(deque)
# The text tab analyses live while typing, so it gets a larger allowance than uploads.
TEXT_RATE_FACTOR = 6
MAX_TEXT_CHARS = 500_000
_hits_lock = threading.Lock()


def _rate_limited(ip: str, bucket: str, factor: int = 1) -> bool:
    limit = config.PUBLIC_PAGE_RATE_LIMIT * factor
    if config.PUBLIC_PAGE_RATE_LIMIT <= 0:
        return False
    client = (ip, bucket)
    now = time.monotonic()
    with _hits_lock:
        queue = _hits[client]
        while queue and now - queue[0] > _RATE_WINDOW_S:
            queue.popleft()
        if len(queue) >= limit:
            return True
        queue.append(now)
        # drop idle clients so the dict cannot grow without bound
        if len(_hits) > 1024:
            for key in [k for k, q in _hits.items() if not q or now - q[-1] > _RATE_WINDOW_S]:
                _hits.pop(key, None)
        return False


def _live_key() -> dict:
    """Return the public page's key info, or raise 404 while the page is offline.

    404 (not 403) so an offline page is indistinguishable from a missing one.
    """
    db = SessionLocal()
    try:
        state = get_public_page_state(db)
        if not state["live"]:
            raise HTTPException(status_code=404, detail="Not Found")
        return state
    finally:
        db.close()


class PublicTextRequest(BaseModel):
    text: str


def _too_many() -> HTTPException:
    return HTTPException(
        status_code=429,
        detail="Zu viele Anfragen – bitte kurz warten",
        headers={"Retry-After": "60"},
    )


@public_page_router.get("/anonymisieren", response_class=HTMLResponse)
def public_page(request: Request):
    """The public anonymisation page: same page as /admin/sanitize (text + document),
    wired to the public endpoints below. 404 while switched off."""
    _live_key()
    response = templates.TemplateResponse(
        request,
        "sanitize.html",
        {
            "request": request,
            "user": None,
            "public_mode": True,
            "text_api_url": "/anonymisieren/api",
            "doc_api_url": "/anonymisieren/api/document",
        },
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@public_page_router.post("/anonymisieren/api")
def public_text(request: Request, payload: PublicTextRequest):
    """Mask text for the public page's live preview.

    Served only while the page's API key is active. Not traced (one request per
    typing pause would flood the log, same as the admin proxy). Plain ``def``
    (threadpool). Never returns raw text on failure.
    """
    ip = request.client.host if request.client else "unknown"
    _live_key()
    if len(payload.text) > MAX_TEXT_CHARS:
        raise HTTPException(status_code=413, detail="Text ist zu lang")
    if _rate_limited(ip, "text", TEXT_RATE_FACTOR):
        raise _too_many()
    try:
        sanitized_text, mapping = anonymizer_module._get_or_create_analyzer().process_text(payload.text)
        return {"sanitized_text": sanitized_text, "mapping": mapping}
    except Exception as e:
        logger.error("Error in public page text sanitization: %s", e)
        raise HTTPException(status_code=500, detail="Security abort: Data sanitization failed")


@public_page_router.post("/anonymisieren/api/document")
def public_document(request: Request, file: UploadFile = File(...)):
    """Mask one PDF or image for the public page (same response as the admin preview).

    Authenticates with the page's own API key *server-side*: served only while
    that key exists and is active, traced and counted under its prefix. The
    browser never sees a key. Plain ``def`` (threadpool). Fail-closed: any error
    aborts, no partial document is returned.
    """
    ip = request.client.host if request.client else "unknown"
    state = _live_key()
    if _rate_limited(ip, "document"):
        raise _too_many()

    start = time.perf_counter()
    prefix = state["key_prefix"]
    data = file.file.read(config.DOCUMENT_MAX_BYTES + 1)
    if len(data) > config.DOCUMENT_MAX_BYTES:
        raise HTTPException(status_code=413, detail="Datei ist zu groß")

    db = SessionLocal()
    try:
        settings = get_ocr_settings(db)
        touch_api_key(db, state["key_id"])
    finally:
        db.close()

    try:
        result = sanitize_document_bytes(
            data,
            anonymizer_module._get_or_create_analyzer(),
            settings,
            True,
            max_bytes=config.DOCUMENT_MAX_BYTES,
            max_pages=config.DOCUMENT_MAX_PAGES,
            dpi=config.DOCUMENT_DPI,
            min_text_words=config.DOCUMENT_MIN_TEXT_WORDS,
            want_images=True,
            want_pdf=True,
            want_preview=True,
        )
        record_trace(
            "public-page", result.input_text, result.mapping,
            (time.perf_counter() - start) * 1000, True, api_key_prefix=prefix,
        )
        return preview_payload(result)
    except DocumentSanitizerError as e:
        logger.error("Public page document sanitization failed: %s", e)
        raise HTTPException(status_code=e.status_code, detail=e.public_message)
    except Exception as e:
        logger.error("Error in public page document sanitization: %s", e)
        record_trace("public-page", "", {}, (time.perf_counter() - start) * 1000, False,
                     api_key_prefix=prefix)
        raise HTTPException(status_code=500, detail="Security abort: Document sanitization failed")
