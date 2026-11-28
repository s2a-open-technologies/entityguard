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

import secrets
import time
from datetime import datetime, timedelta
from typing import Optional

from fastapi import Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse

from backend.database import SessionLocal
from backend.database.crud import authenticate_admin_user, get_admin_user


# In-memory session store (sufficient for single user)
# Maps session_id -> {user_id, expires_at}
_sessions: dict[str, dict] = {}

# Session configuration
SESSION_COOKIE_NAME = "admin_session"
SESSION_EXPIRY_HOURS = 8


# One-time messages per session (e.g. a freshly created API key). Kept in memory
# and consumed on the next read, so a secret never travels in a URL (history,
# access logs, Referer) and cannot be injected by a crafted link.
_flash: dict[str, dict[str, str]] = {}


def set_flash(session_id: str | None, key: str, value: str) -> None:
    if session_id:
        _flash.setdefault(session_id, {})[key] = value


def pop_flash(session_id: str | None, key: str) -> str | None:
    if not session_id:
        return None
    values = _flash.get(session_id)
    return values.pop(key, None) if values else None


# Brute-force protection for the login form (in memory, per process): after
# LOGIN_MAX_FAILURES wrong passwords for the same user from the same address,
# or LOGIN_MAX_FAILURES_PER_IP from one address, the address is locked out for
# LOGIN_WINDOW_SECONDS. Keyed by address (and user) so a stranger cannot lock the
# real admin out of their own account from elsewhere.
LOGIN_WINDOW_SECONDS = 15 * 60
LOGIN_MAX_FAILURES = 5
LOGIN_MAX_FAILURES_PER_IP = 20
_failed_logins: dict[str, list[float]] = {}


def _recent_failures(key: str, now: float) -> list[float]:
    recent = [t for t in _failed_logins.get(key, []) if now - t < LOGIN_WINDOW_SECONDS]
    if recent:
        _failed_logins[key] = recent
    else:
        _failed_logins.pop(key, None)
    return recent


def login_retry_after(ip: str | None, username: str) -> int:
    """Seconds until another attempt is allowed (0 = allowed now)."""
    now = time.time()
    wait = 0
    for key, limit in ((f"{ip}|{username.lower()}", LOGIN_MAX_FAILURES), (f"{ip}|*", LOGIN_MAX_FAILURES_PER_IP)):
        recent = _recent_failures(key, now)
        if len(recent) >= limit:
            wait = max(wait, int(recent[-limit] + LOGIN_WINDOW_SECONDS - now) + 1)
    return wait


def register_failed_login(ip: str | None, username: str) -> None:
    now = time.time()
    for key in (f"{ip}|{username.lower()}", f"{ip}|*"):
        _failed_logins.setdefault(key, []).append(now)


def clear_failed_logins(ip: str | None, username: str) -> None:
    _failed_logins.pop(f"{ip}|{username.lower()}", None)


def create_session(user_id: int) -> str:
    """
    Create a new session for a user.

    Args:
        user_id: The ID of the authenticated user.

    Returns:
        str: A new session ID.
    """
    session_id = secrets.token_urlsafe(32)
    expires_at = time.time() + (SESSION_EXPIRY_HOURS * 3600)
    _sessions[session_id] = {
        "user_id": user_id,
        "expires_at": expires_at
    }
    return session_id


def validate_session(session_id: str) -> Optional[int]:
    """
    Validate a session and return the user ID if valid.

    Args:
        session_id: The session ID to validate.

    Returns:
        Optional[int]: The user ID if the session is valid, None otherwise.
    """
    session = _sessions.get(session_id)
    if not session:
        return None

    if time.time() > session["expires_at"]:
        del _sessions[session_id]
        return None

    return session["user_id"]


def delete_session(session_id: str) -> None:
    """
    Delete a session (logout).

    Args:
        session_id: The session ID to delete.
    """
    _sessions.pop(session_id, None)
    _flash.pop(session_id, None)


def get_current_user(request: Request) -> Optional[dict]:
    """
    Get the current user from the session cookie.

    This is a dependency that can be used to optionally get the user.

    Args:
        request: The FastAPI request object.

    Returns:
        Optional[dict]: The user info if authenticated, None otherwise.
    """
    session_id = request.cookies.get(SESSION_COOKIE_NAME)
    if not session_id:
        return None

    user_id = validate_session(session_id)
    if not user_id:
        return None

    with SessionLocal() as db:
        user = get_admin_user(db, user_id)
        if not user or not user.is_active:
            return None
        return {"id": user.id, "username": user.username, "role": user.role}


def require_auth(request: Request) -> dict:
    """
    Require authentication for a route.

    This is a dependency that will raise an HTTPException if the user
    is not authenticated.

    Args:
        request: The FastAPI request object.

    Returns:
        dict: The user info if authenticated.

    Raises:
        HTTPException: If the user is not authenticated.
    """
    user = get_current_user(request)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_307_TEMPORARY_REDIRECT,
            headers={"Location": "/admin/login"}
        )
    return user


def require_admin(user: dict = Depends(require_auth)) -> dict:
    """
    Require the 'admin' role for a route.

    Viewers pass require_auth but are rejected here with HTTP 403, so all
    mutating configuration routes can be locked down with a single
    dependency.

    Args:
        user: The authenticated user (from require_auth).

    Returns:
        dict: The user info if it has the admin role.

    Raises:
        HTTPException: 403 if the user is not an admin.
    """
    if user.get("role") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Zugriff verweigert: Administratorrechte erforderlich",
        )
    return user


def authenticate_user(username: str, password: str) -> Optional[int]:
    """
    Authenticate a user by username and password.

    Args:
        username: The username to authenticate.
        password: The password to verify.

    Returns:
        Optional[int]: The user ID if authenticated, None otherwise.
    """
    with SessionLocal() as db:
        user = authenticate_admin_user(db, username, password)
        if user:
            return user.id
        return None