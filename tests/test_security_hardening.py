"""Security hardening: login throttle, one-time flash, regex tester limits, response headers."""

import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
pytest.importorskip("fastapi")
pytest.importorskip("httpx")
pytest.importorskip("presidio_analyzer")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend.admin import auth, routes  # noqa: E402


@pytest.fixture(autouse=True)
def clean_state():
    auth._failed_logins.clear()
    auth._flash.clear()
    yield
    auth._failed_logins.clear()
    auth._flash.clear()


# ---- login throttle --------------------------------------------------------

def test_login_is_blocked_after_repeated_failures_for_the_same_user_and_address():
    for _ in range(auth.LOGIN_MAX_FAILURES):
        assert auth.login_retry_after("1.2.3.4", "admin") == 0
        auth.register_failed_login("1.2.3.4", "admin")
    assert 0 < auth.login_retry_after("1.2.3.4", "Admin") <= auth.LOGIN_WINDOW_SECONDS  # case-insensitive


def test_another_address_can_still_log_in_so_nobody_can_lock_the_admin_out_remotely():
    for _ in range(auth.LOGIN_MAX_FAILURES):
        auth.register_failed_login("6.6.6.6", "admin")
    assert auth.login_retry_after("6.6.6.6", "admin") > 0
    assert auth.login_retry_after("10.0.0.5", "admin") == 0


def test_a_successful_login_clears_the_counter():
    for _ in range(auth.LOGIN_MAX_FAILURES - 1):
        auth.register_failed_login("1.2.3.4", "admin")
    auth.clear_failed_logins("1.2.3.4", "admin")
    auth.register_failed_login("1.2.3.4", "admin")
    assert auth.login_retry_after("1.2.3.4", "admin") == 0


def test_failures_expire_after_the_window(monkeypatch):
    for _ in range(auth.LOGIN_MAX_FAILURES):
        auth.register_failed_login("1.2.3.4", "admin")
    later = time.time() + auth.LOGIN_WINDOW_SECONDS + 5
    monkeypatch.setattr(auth.time, "time", lambda: later)
    assert auth.login_retry_after("1.2.3.4", "admin") == 0


def test_many_users_from_one_address_hit_the_per_address_limit():
    for i in range(auth.LOGIN_MAX_FAILURES_PER_IP):
        auth.register_failed_login("1.2.3.4", f"user{i}")
    assert auth.login_retry_after("1.2.3.4", "someone-new") > 0


# ---- flash ------------------------------------------------------------------

def test_flash_is_readable_once_and_dies_with_the_session():
    auth.set_flash("sid", "new_api_key", "eg_secret")
    assert auth.pop_flash("sid", "new_api_key") == "eg_secret"
    assert auth.pop_flash("sid", "new_api_key") is None  # one-time
    auth.set_flash("sid", "new_api_key", "eg_secret")
    auth.delete_session("sid")
    assert auth.pop_flash("sid", "new_api_key") is None
    assert auth.pop_flash(None, "new_api_key") is None


# ---- regex tester -----------------------------------------------------------

@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(routes.admin_router)
    app.dependency_overrides[routes.require_auth] = lambda: {"id": 1, "username": "t", "role": "viewer"}
    return TestClient(app)


def test_preview_returns_matches(client):
    r = client.post("/admin/preview", data={"text": "Max und Moritz", "pattern": r"M\w+"})
    assert r.json() == {"success": True, "count": 2, "matches": [
        {"start": 0, "end": 3, "match": "Max"}, {"start": 8, "end": 14, "match": "Moritz"}]}


def test_catastrophic_pattern_times_out_instead_of_hanging(client, monkeypatch):
    monkeypatch.setattr(routes, "PREVIEW_TIMEOUT_SECONDS", 0.3)
    started = time.time()
    r = client.post("/admin/preview", data={"text": "a" * 40 + "!", "pattern": r"(a|aa)+$"})
    assert time.time() - started < 5
    assert r.json()["success"] is False and "Zeitlimit" in r.json()["error"]


def test_invalid_pattern_reports_only_a_position_not_internals(client):
    body = client.post("/admin/preview", data={"text": "x", "pattern": "(unclosed"}).json()
    assert body["success"] is False and "Position" in body["error"] and "Traceback" not in body["error"]


def test_preview_limits_input_size(client):
    assert client.post("/admin/preview", data={"text": "x", "pattern": "a" * 2000}).json()["success"] is False
    assert client.post("/admin/preview", data={"text": "x" * 60_000, "pattern": "x"}).json()["success"] is False


def test_preview_is_not_an_async_function():
    import inspect
    assert not inspect.iscoroutinefunction(routes.preview_pattern)  # would freeze the event loop on ReDoS


# ---- headers / cookie ---------------------------------------------------------

def test_security_headers_are_set_on_every_response():
    from main import create_app

    r = TestClient(create_app()).get("/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["referrer-policy"] == "no-referrer"
    assert "cache-control" not in r.headers  # only /admin is no-store


def test_admin_pages_are_not_cached():
    from main import create_app

    r = TestClient(create_app(), follow_redirects=False).get("/admin/login")
    assert r.headers["cache-control"] == "no-store"


def test_cookie_is_secure_behind_https_proxy_only():
    from types import SimpleNamespace

    def req(scheme, forwarded=""):
        return SimpleNamespace(url=SimpleNamespace(scheme=scheme), headers={"x-forwarded-proto": forwarded} if forwarded else {})

    assert routes._is_https(req("https")) is True
    assert routes._is_https(req("http", "https")) is True
    assert routes._is_https(req("http")) is False


# ---- redirects ------------------------------------------------------------------

def test_entity_redirect_uses_the_database_id_and_404s_for_unknown_entities(monkeypatch):
    from types import SimpleNamespace

    from fastapi import HTTPException

    monkeypatch.setattr(routes, "get_entity", lambda db, i: SimpleNamespace(id=7) if i == 7 else None)
    response = routes._entity_redirect(object(), 7)
    assert response.status_code == 303 and response.headers["location"] == "/admin/entities/7"
    with pytest.raises(HTTPException) as exc:
        routes._entity_redirect(object(), 999)
    assert exc.value.status_code == 404
