"""POST /api/v1/sanitize/documents: multipart upload (PDF or image), output modes, fail-closed."""

import base64

import pytest

pytest.importorskip("presidio_analyzer")
pytest.importorskip("fastapi")
pytest.importorskip("httpx")
pytest.importorskip("pymupdf")

import pymupdf  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import backend.views.anonymizer as anonymizer  # noqa: E402
from backend.security import require_api_key  # noqa: E402
from tests.test_document_sanitizer import FakeAnalyzer, settings, text_pdf  # noqa: E402


class FakeSession:
    def close(self):
        pass


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(anonymizer, "_analyzer", FakeAnalyzer())
    monkeypatch.setattr(anonymizer, "SessionLocal", lambda: FakeSession())
    monkeypatch.setattr(anonymizer, "get_ocr_settings", lambda db: settings())
    traces = []
    monkeypatch.setattr(anonymizer, "record_trace", lambda *a, **k: traces.append((a, k)))
    app = FastAPI()
    app.include_router(anonymizer.entityguard_router)
    app.dependency_overrides[require_api_key] = lambda: {"key_prefix": "eg_test"}
    return TestClient(app), traces


def upload(c, data, **fields):
    return c.post("/api/v1/sanitize/documents", files={"file": ("a.pdf", data, "application/pdf")}, data=fields)


def test_images_output_returns_masked_png_per_page_and_one_mapping(client):
    c, traces = client
    r = upload(c, text_pdf(["Max Mustermann eins.", "Max Mustermann zwei."]))
    assert r.status_code == 200
    body = r.json()
    assert body["page_count"] == 2 and body["text_layer_pages"] == 2 and body["ocr_pages"] == 0
    assert body["mapping"] == {"[NAME_1]": "Max Mustermann"}
    assert all("[NAME_1]" in p["sanitized_text"] for p in body["pages"])
    png = base64.b64decode(body["pages"][0]["sanitized_image_base64"])
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert traces and traces[0][0][0] == "api-document" and traces[0][0][4] is True


def test_text_output_has_no_images(client):
    c, _ = client
    body = upload(c, text_pdf(["Max Mustermann."]), output="text").json()
    assert body["pages"][0]["sanitized_image_base64"] is None
    assert body["pages"][0]["sanitized_text"].startswith("[NAME_1]")


def test_pdf_output_is_a_pdf_file(client):
    c, _ = client
    r = upload(c, text_pdf(["Max Mustermann.", "Zwei."]), output="pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.headers["x-entityguard-pages"] == "2"
    assert pymupdf.open(stream=r.content, filetype="pdf").page_count == 2


def test_invalid_output_and_non_pdf_are_rejected(client):
    c, _ = client
    assert upload(c, text_pdf(["x"]), output="zip").status_code == 422
    assert upload(c, b"hello").status_code == 415


def test_too_large_upload_is_rejected(client, monkeypatch):
    c, _ = client
    monkeypatch.setattr(anonymizer, "DOCUMENT_MAX_BYTES", 50)
    assert upload(c, text_pdf(["Max Mustermann."])).status_code == 413


def test_errors_are_fail_closed_and_leak_no_text(client, monkeypatch):
    c, traces = client

    def boom(text):
        raise RuntimeError("secret Max Mustermann leaked")

    monkeypatch.setattr(anonymizer._analyzer, "analyze_text", boom)
    r = upload(c, text_pdf(["Max Mustermann."]))
    assert r.status_code == 500 and "Mustermann" not in r.text
    assert traces[-1][0][4] is False


def test_image_upload_is_a_one_page_document(client, monkeypatch):
    import io

    from PIL import Image

    from backend.components import document_sanitizer
    from backend.components.ocr import OcrLine, OcrResult, OcrToken

    c, _ = client

    def fake_run_ocr(image, st):
        token = OcrToken("Max Mustermann", 0, 14, (10, 10, 200, 40), 0.9, 0)
        line = OcrLine(0, "Max Mustermann", 0, 14, (10, 10, 200, 40), 0.9, [token])
        return OcrResult("Max Mustermann", [line], "fake", "cpu", 0.9, 1.0, [])

    monkeypatch.setattr(document_sanitizer, "run_ocr", fake_run_ocr)
    buffer = io.BytesIO()
    Image.new("RGB", (240, 80), "white").save(buffer, "PNG")
    r = c.post("/api/v1/sanitize/documents", files={"file": ("a.png", buffer.getvalue(), "image/png")})
    assert r.status_code == 200
    body = r.json()
    assert body["page_count"] == 1 and body["pages"][0]["source"] == "ocr"
    assert body["mapping"] == {"[NAME_1]": "Max Mustermann"}


def test_ocr_disabled_blocks_images_with_404(client, monkeypatch):
    import io

    from PIL import Image

    c, _ = client
    monkeypatch.setattr(anonymizer, "get_ocr_settings", lambda db: settings(enabled=False))
    buffer = io.BytesIO()
    Image.new("RGB", (50, 50), "white").save(buffer, "PNG")
    r = c.post("/api/v1/sanitize/documents", files={"file": ("a.png", buffer.getvalue(), "image/png")})
    assert r.status_code == 404


def test_old_image_endpoint_is_gone(client):
    c, _ = client
    assert c.post("/api/v1/sanitize/image", json={"image_base64": "x"}).status_code in (404, 405)
