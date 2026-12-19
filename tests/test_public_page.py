"""Public anonymisation page: live switch bound to an API key, server-side proxy, rate limit."""

import base64

import pytest

pytest.importorskip("presidio_analyzer")
pytest.importorskip("fastapi")
pytest.importorskip("httpx")
pytest.importorskip("pymupdf")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

import backend.views.anonymizer as anonymizer  # noqa: E402
import backend.views.public_page as public_page  # noqa: E402
from backend.database import crud  # noqa: E402
from backend.database.models import Base  # noqa: E402
from tests.test_document_sanitizer import FakeAnalyzer, settings, text_pdf  # noqa: E402


@pytest.fixture
def env(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(public_page, "SessionLocal", factory)
    monkeypatch.setattr(public_page, "get_ocr_settings", lambda db: settings())
    monkeypatch.setattr(anonymizer, "_analyzer", FakeAnalyzer())
    traces = []
    monkeypatch.setattr(public_page, "record_trace", lambda *a, **k: traces.append((a, k)))
    public_page._hits.clear()
    app = FastAPI()
    app.include_router(public_page.public_page_router)
    return TestClient(app), factory, traces


def upload(c, **fields):
    return c.post(
        "/anonymisieren/api/document",
        files={"file": ("a.pdf", text_pdf(["Max Mustermann hier."]), "application/pdf")},
        data=fields,
    )


def test_offline_by_default_is_404(env):
    c, _, _ = env
    assert c.get("/anonymisieren").status_code == 404
    assert upload(c).status_code == 404


def test_enable_creates_one_key_and_goes_live(env):
    c, factory, _ = env
    with factory() as db:
        first = crud.enable_public_page(db)
        second = crud.enable_public_page(db)
        assert first.id == second.id and first.name == crud.PUBLIC_PAGE_KEY_NAME
        assert len(crud.get_api_keys(db)) == 1
        assert crud.get_public_page_state(db)["live"] is True
    assert c.get("/anonymisieren").status_code == 200


def test_deactivating_or_deleting_the_key_takes_page_offline(env):
    c, factory, _ = env
    with factory() as db:
        key = crud.enable_public_page(db)
        crud.set_api_key_active(db, key.id, False)
    assert c.get("/anonymisieren").status_code == 404
    with factory() as db:
        crud.enable_public_page(db)  # re-activates the same key
        assert crud.get_public_page_state(db)["live"] is True
        crud.delete_api_key(db, crud.get_public_page_key(db).id)
        state = crud.get_public_page_state(db)
        assert state["enabled"] and not state["live"]
    assert upload(c).status_code == 404


def test_disable_switches_off(env):
    c, factory, _ = env
    with factory() as db:
        crud.enable_public_page(db)
        crud.disable_public_page(db)
        assert crud.get_public_page_state(db)["live"] is False
    assert c.get("/anonymisieren").status_code == 404


def test_upload_returns_preview_traces_with_key_prefix(env):
    c, factory, traces = env
    with factory() as db:
        prefix = crud.enable_public_page(db).key_prefix
    body = upload(c).json()
    assert "[NAME_1]" in body["pages"][0]["sanitized_text"]
    assert body["mapping"] == {"[NAME_1]": "Max Mustermann"}
    page = body["pages"][0]
    assert page["redactions"] and base64.b64decode(page["original_image_base64"])[:2] == b"\xff\xd8"
    assert base64.b64decode(body["sanitized_pdf_base64"])[:5] == b"%PDF-"
    assert traces[0][0][0] == "public-page" and traces[0][1]["api_key_prefix"] == prefix
    with factory() as db:
        assert crud.get_public_page_key(db).last_used_at is not None


def test_page_is_the_admin_sanitize_page_wired_to_public_endpoints(env):
    c, factory, _ = env
    with factory() as db:
        crud.enable_public_page(db)
    html = c.get("/anonymisieren").text
    assert "/anonymisieren/api/document" in html and '"/anonymisieren/api"' in html
    assert "/admin/sanitize/api" not in html and 'id="mode-text-btn"' in html and 'id="mode-image-btn"' in html


def test_text_endpoint_masks_and_is_offline_when_off(env, monkeypatch):
    c, factory, traces = env
    assert c.post("/anonymisieren/api", json={"text": "Max Mustermann"}).status_code == 404
    with factory() as db:
        crud.enable_public_page(db)
    monkeypatch.setattr(anonymizer._analyzer, "process_text",
                        lambda t: (t.replace("Max Mustermann", "[NAME_1]"), {"[NAME_1]": "Max Mustermann"}), raising=False)
    r = c.post("/anonymisieren/api", json={"text": "Hallo Max Mustermann"})
    assert r.status_code == 200 and r.json()["sanitized_text"] == "Hallo [NAME_1]"
    assert not traces  # live typing is deliberately not traced


def test_rate_limit(env, monkeypatch):
    c, factory, _ = env
    monkeypatch.setattr(public_page.config, "PUBLIC_PAGE_RATE_LIMIT", 2)
    with factory() as db:
        crud.enable_public_page(db)
    assert [upload(c).status_code for _ in range(3)] == [200, 200, 429]


def test_failure_is_fail_closed_without_raw_text(env, monkeypatch):
    c, factory, traces = env
    with factory() as db:
        crud.enable_public_page(db)

    def boom(*a, **k):
        raise RuntimeError("Max Mustermann leaked")

    monkeypatch.setattr(public_page, "sanitize_document_bytes", boom)
    r = upload(c)
    assert r.status_code == 500 and "Mustermann" not in r.text
    assert traces[-1][0][4] is False
