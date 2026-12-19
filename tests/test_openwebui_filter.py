"""
Tests for the ready-to-use OpenWebUI filter (text + images).
Copyright (C) 2026  Christopher Abanilla
"""

import importlib.util
from pathlib import Path

import pytest

pytest.importorskip("requests")
pytest.importorskip("pydantic")

_PATH = (
    Path(__file__).resolve().parent.parent
    / "docs"
    / "integrations"
    / "openwebui"
    / "entityguard_filter.py"
)
_SPEC = importlib.util.spec_from_file_location("entityguard_filter", _PATH)
filter_module = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(filter_module)


class FakeResponse:
    def __init__(self, data):
        self._data = data

    def raise_for_status(self):
        return None

    def json(self):
        return self._data


def test_block_mode_rejects_images_without_calling_the_service():
    messages = [{
        "role": "user",
        "content": [{
            "type": "image_url",
            "image_url": {"url": "data:image/png;base64,AAAA"},
        }],
    }]

    with pytest.raises(ValueError):
        filter_module.mask_messages(
            messages, "http://example/api/v1/sanitize", image_mode="block"
        )


def test_remote_image_urls_are_rejected():
    messages = [{
        "role": "user",
        "content": [{
            "type": "image_url",
            "image_url": {"url": "https://example.test/secret.png"},
        }],
    }]

    with pytest.raises(ValueError):
        filter_module.mask_messages(
            messages, "http://example/api/v1/sanitize", image_mode="redact"
        )


def test_text_is_masked_and_image_is_replaced(monkeypatch):
    calls = []

    def fake_post(url, json=None, headers=None, timeout=None, files=None, data=None):
        calls.append((url, json, files, data))
        if json and "text" in json:
            return FakeResponse({"sanitized_text": json["text"], "mapping": {"[NAME_1]": "Max"}})
        return FakeResponse({"pages": [{"sanitized_image_base64": "REDACTED"}], "mapping": {}})

    monkeypatch.setattr(filter_module.requests, "post", fake_post)

    messages = [{
        "role": "user",
        "content": [
            {"type": "text", "text": "Hallo Max"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,QUFBQQ=="}},
        ],
    }]

    mapping = filter_module.mask_messages(
        messages,
        "http://example/api/v1/sanitize",
        "eg_test",
        documents_api_url="http://example/api/v1/sanitize/documents",
        image_mode="redact",
    )

    assert messages[0]["content"][0]["text"] == "Hallo Max"
    assert messages[0]["content"][1]["image_url"]["url"] == "data:image/png;base64,REDACTED"
    assert mapping == {"[NAME_1]": "Max"}
    assert calls[0][0].endswith("/api/v1/sanitize")
    url, _, files, data = calls[1]
    assert url.endswith("/api/v1/sanitize/documents")
    assert files["file"][1] == b"AAAA" and files["file"][2] == "image/png"  # multipart, decoded bytes
    assert data["output"] == "images"


def test_default_documents_url_points_to_the_documents_endpoint():
    assert filter_module.Filter().valves.documents_api_url.endswith("/api/v1/sanitize/documents")
    # without an explicit URL it is derived from the text endpoint
    messages = [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,QUFBQQ=="}}]}]
    seen = []

    def fake_post(url, **kwargs):
        seen.append(url)
        return FakeResponse({"pages": [{"sanitized_image_base64": "X"}]})

    import pytest as _pytest
    mp = _pytest.MonkeyPatch()
    mp.setattr(filter_module.requests, "post", fake_post)
    try:
        filter_module.mask_messages(messages, "http://example/api/v1/sanitize", image_mode="redact")
    finally:
        mp.undo()
    assert seen == ["http://example/api/v1/sanitize/documents"]
